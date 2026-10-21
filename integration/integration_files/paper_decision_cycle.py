from dataclasses import dataclass, replace
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import (
    CapitalCycleSnapshot,
    build_capital_cycle_snapshot,
)
from integration.integration_files.risk_gate import (
    DesiredOrdersUnavailableError, RiskOmsCycleResult, run_risk_oms_cycle,
)
from integration.integration_files.risk_inputs_builder import build_health_inputs
from accounting.accounting_files.balance_engine import calculate_available_balance
from integration.integration_files.risk_market_inputs import build_mark_price
from oms.oms_files.pre_trade_capital import ProjectedInventoryContext, ProjectedCapitalBudget
from integration.integration_files.risk_session_state import RiskSessionState, validate_risk_mode
from risk.risk_files.risk_models import ControlInputs, HealthInputs, LatchPhase
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.oms_engine import OmsCycleResult, run_oms_cycle
from oms.oms_files.order_normalizer import (
    DesiredOrderSet,
    ExecutionConstraints,
    normalize_quote_decision,
)
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import (
    PaperLatencyConfig,
    route_prepared_command,
)
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PaperOrder
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
    QuoteDecision,
    generate_quotes,
)
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig


@dataclass(frozen=True)
class PaperDecisionCycleResult:
    capital_snapshot: CapitalCycleSnapshot
    quote_decision: QuoteDecision | None
    desired_orders: DesiredOrderSet | None
    oms_result: OmsCycleResult
    routed_orders: tuple[PaperOrder, ...]
    risk_result: RiskOmsCycleResult | None = None


def run_paper_decision_cycle(
    market_state: MarketState,
    accounting_state: AccountingState,
    order_store: OrderStore,
    fee_schedule: FeeSchedule,
    quote_config: QuoteConfig,
    instrument_constraints: InstrumentConstraints,
    execution_constraints: ExecutionConstraints,
    inventory_config: InventoryConfig,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    paper_exchange: PaperExchange,
    latency_config: PaperLatencyConfig,
    decision_id: str,
    processed_at_ms: int,
    volatility_config: VolatilityConfig | None = None,
    sizing_config: SizingConfig | None = None,
    risk_session: RiskSessionState | None = None,
    risk_control: ControlInputs | None = None,
    before_route=None,
    *,
    health_inputs: HealthInputs | None = None,
) -> PaperDecisionCycleResult:
    """Route one decision; the caller owns MarketState freshness/health validation.

    This function does not advance Paper time or consume execution responses.
    New BID PLACE commands are always guarded before OMS preparation (ER05-D2),
    using total Accounting, the captured active tuple, venue grid and enabled
    limits. The public contract has no opt-out (ER05-D3).
    Constraint provenance preflight is pure and precedes the capital snapshot.
    Failures in preflight, the capital snapshot, quote generation or normalization are
    recoverable and do not invalidate Paper. Once OMS preparation begins, any
    failure (including interrupts/exits) is fail-stop: partial OrderStore/AuditTrail
    mutations may exist. Routing failures are also fail-stop. No rollback is
    attempted; discard the whole runtime.

    Explicit session/control enables one RiskGate pass using the same active
    tuple as capital. Kill/latched hard stop skips quoting. Ordinary quote errors
    still permit Risk-requested cancellation; otherwise the original error is
    propagated without OMS. Risk interrupts and emergency failures before OMS
    remain recoverable here. Snapshot freshness remains caller-owned (G10).
    An optional synchronous before_route(prepared_commands, risk_result) runs
    once, even for an empty batch, inside the post-preparation fail-stop boundary.
    """
    return _run_paper_decision_cycle(
        market_state, accounting_state, order_store, fee_schedule, quote_config,
        instrument_constraints, execution_constraints, inventory_config, id_generator,
        audit_trail, paper_exchange, latency_config, decision_id, processed_at_ms,
        volatility_config, sizing_config, risk_session, risk_control, before_route,
        health_inputs=health_inputs, projected_inventory_guard=True,
    )


def run_policy_paper_decision_cycle(*args, desired_order_policy, **kwargs):
    """Explicit policy ingress; the frozen public legacy signature stays intact.

    Bind the SAME public inputs, require Risk, and force the same capital guard.
    No global monkeypatch and no second OMS or execution engine.
    """
    import inspect
    bound=inspect.signature(run_paper_decision_cycle).bind(*args,**kwargs)
    bound.apply_defaults()
    if not callable(desired_order_policy) or not validate_risk_mode(bound.arguments['risk_session'],bound.arguments['risk_control']):
        raise ValueError('policy ingress requires callable policy and explicit Risk session/control')
    return _run_paper_decision_cycle(**bound.arguments,projected_inventory_guard=True,
                                    desired_order_policy=desired_order_policy)


def _run_paper_decision_cycle(
    market_state, accounting_state, order_store, fee_schedule, quote_config,
    instrument_constraints, execution_constraints, inventory_config, id_generator,
    audit_trail, paper_exchange, latency_config, decision_id, processed_at_ms,
    volatility_config=None, sizing_config=None, risk_session=None, risk_control=None,
    before_route=None, *, health_inputs=None, projected_inventory_guard: bool, desired_order_policy=None,
) -> PaperDecisionCycleResult:
    """Shared implementation; only the research-only historical closed-loop entry
    point passes projected_inventory_guard=False (ER05-C/D1 reproduction)."""
    if type(projected_inventory_guard) is not bool:
        raise ValueError("projected_inventory_guard must be bool")
    if health_inputs is not None:
        build_health_inputs(health_inputs)
        if not validate_risk_mode(risk_session, risk_control):
            raise ValueError("health_inputs requires an explicit Risk session/control")
    if not isinstance(market_state, MarketState):
        raise ValueError("market_state must be a MarketState")
    if not isinstance(instrument_constraints, InstrumentConstraints):
        raise ValueError("instrument_constraints must be an InstrumentConstraints")
    if not isinstance(execution_constraints, ExecutionConstraints):
        raise ValueError("execution_constraints must be an ExecutionConstraints")
    if not isinstance(paper_exchange, PaperExchange):
        raise ValueError("paper_exchange must be a PaperExchange")
    if instrument_constraints != execution_constraints.quote_constraints:
        fields = ", ".join(
            name for name in ("tick_size", "minimum_order_notional")
            if getattr(instrument_constraints, name) != getattr(execution_constraints.quote_constraints, name)
        )
        raise ValueError(f"instrument_constraints differ from execution_constraints.quote_constraints: {fields or 'type'}")
    # Preserve the existing inventory-symbol error before checking the venue grid.
    if isinstance(accounting_state, AccountingState) and accounting_state.symbol != market_state.symbol:
        raise ValueError("inventory symbol must match market_state symbol")
    paper_exchange.validate_amount_step(market_state.symbol, execution_constraints.amount_step)
    risk_enabled = validate_risk_mode(risk_session, risk_control)
    if not isinstance(order_store, OrderStore):
        raise ValueError("order_store must be an OrderStore")
    if risk_enabled:
        if paper_exchange.failed:
            raise RuntimeError("PaperExchange stopped after an error: this run is invalid")
        active_orders = order_store.active_orders(market_state.symbol)
        capital_snapshot = build_capital_cycle_snapshot(
            accounting_state, order_store, fee_schedule, active_orders=active_orders,
        )
        reject_timestamps = tuple(order.updated_at_ms for order in order_store.rejected_since(market_state.symbol, 0))
        # G2 (authorized contract change): Risk reads the audit only for the CANCEL
        # provenance of cancel-pending orders and for prepared-command structure.
        # The indexed subset yields identical RiskInputs; whenever the index cannot
        # prove that, the complete audit snapshot is used as before.
        audit_entries = audit_trail.latest_cancel_entries(
            market_state.symbol, tuple(order.client_order_id for order in active_orders if order.cancel_pending))
        if audit_entries is None:
            audit_entries = audit_trail.entries()
    else:
        # Frozen legacy call shape: here the snapshot performs its own read.
        capital_snapshot = build_capital_cycle_snapshot(accounting_state, order_store, fee_schedule)
        if projected_inventory_guard:
            # The guard's tuple replaces the legacy OMS diff read (same count),
            # verified against the snapshot before any quote, ID or Paper effect.
            active_orders = order_store.active_orders(market_state.symbol)
            _require_snapshot_tuple(capital_snapshot, accounting_state, active_orders, fee_schedule)

    quote_decision = desired_orders = quote_error = None
    skip_quotes = risk_enabled and (
        risk_control.manual_kill_switch or risk_session.latch.phase is not LatchPhase.NORMAL
    )
    if not skip_quotes:
        try:
            if desired_order_policy is not None:
                desired_orders = desired_order_policy(market_state, capital_snapshot, execution_constraints,
                    active_orders if projected_inventory_guard or risk_enabled
                    else order_store.active_orders(market_state.symbol))
                if not isinstance(desired_orders, DesiredOrderSet) or desired_orders.symbol != market_state.symbol:
                    raise ValueError('desired_order_policy must return matching DesiredOrderSet')
            else:
                quote_decision = generate_quotes(
                market_state=market_state, config=quote_config, constraints=instrument_constraints,
                inventory=capital_snapshot.total_inventory, inventory_config=inventory_config,
                volatility_config=volatility_config, sizing_config=sizing_config,
                executable_capacity=capital_snapshot.executable_capacity,
            )
            if desired_order_policy is None and quote_decision.symbol != market_state.symbol:
                raise ValueError("quote_decision.symbol must match market_state.symbol")
            if desired_order_policy is None:
                desired_orders = normalize_quote_decision(quote_decision, execution_constraints)
            if desired_orders.symbol != market_state.symbol:
                raise ValueError("desired_orders.symbol must match market_state.symbol")
        except Exception as error:
            if not risk_enabled:
                raise
            quote_error = error
            desired_orders = None

    projected_inventory = None
    if projected_inventory_guard:
        mark = build_mark_price(market_state)
        # A kill/error cancellation must not depend on an unavailable quote config.
        ratio = (Decimal(str(inventory_config.max_base_ratio))
                 if isinstance(inventory_config, InventoryConfig) else None)
        notional = None
        if risk_enabled and risk_session.risk_config.max_inventory.enabled:
            caps = risk_session.risk_config.max_inventory
            ratio = caps.hard_max_base_ratio if ratio is None else min(ratio, caps.hard_max_base_ratio)
            notional = caps.max_base_notional
        projected_inventory = ProjectedInventoryContext(
            symbol=market_state.symbol, base_quantity=accounting_state.base_quantity,
            quote_quantity=accounting_state.quote_quantity, maker_fee_rate=fee_schedule.maker_rate,
            mark_price=mark.value, max_base_ratio=ratio,
            max_base_notional=notional, execution_constraints=execution_constraints,
            active_orders=active_orders,
        )

    capital_budget = capital_snapshot.pre_trade_capital_budget
    if projected_inventory is not None:
        capital_budget = ProjectedCapitalBudget(capital_budget.symbol,
            capital_budget.base_quantity, capital_budget.quote_quantity,
            capital_budget.maker_fee_rate, projected_inventory)

    risk_result = None
    if risk_enabled:
        try:
            risk_result = run_risk_oms_cycle(
                symbol=market_state.symbol, evaluated_at_ms=processed_at_ms, decision_id=decision_id,
                market_state=market_state, accounting_state=accounting_state,
                active_orders=active_orders, reject_timestamps_ms=reject_timestamps,
                audit_entries=audit_entries, desired_orders=desired_orders,
                latch=risk_session.latch, control=risk_control,
                baseline_realized_pnl=risk_session.baseline_realized_pnl,
                baseline_equity_quote=risk_session.baseline_equity_quote,
                risk_config=risk_session.risk_config, order_store=order_store,
                id_generator=id_generator, audit_trail=audit_trail,
                capital_budget=capital_budget,
                **({"health_inputs": health_inputs} if health_inputs is not None else {}),
            )
        except BaseException as error:
            if getattr(error, "oms_preparation_started", False):
                paper_exchange.invalidate_run()
            elif isinstance(error, DesiredOrdersUnavailableError) and quote_error is not None:
                raise quote_error from None
            raise
        oms_result = risk_result.oms_result
    else:
        try:
            oms_result = run_oms_cycle(
                desired=desired_orders, store=order_store, id_generator=id_generator,
                audit_trail=audit_trail, decision_id=decision_id, processed_at_ms=processed_at_ms,
                capital_budget=capital_budget,
            )
        except BaseException:
            paper_exchange.invalidate_run()
            raise

    try:
        if before_route is not None:
            before_route(oms_result.prepared_commands, risk_result)
        routed_orders: list[PaperOrder] = []
        for prepared_command in oms_result.prepared_commands:
            routed_orders.append(route_prepared_command(
                prepared_command=prepared_command, exchange=paper_exchange, latency_config=latency_config,
            ))
        return PaperDecisionCycleResult(
            capital_snapshot=capital_snapshot, quote_decision=quote_decision,
            desired_orders=desired_orders, oms_result=oms_result,
            routed_orders=tuple(routed_orders), risk_result=risk_result,
        )
    except BaseException:
        paper_exchange.invalidate_run()
        raise


def _require_snapshot_tuple(capital_snapshot, accounting_state, active_orders, fee_schedule):
    """The guard tuple must reproduce the snapshot's reservations exactly."""
    available = calculate_available_balance(accounting_state, active_orders, fee_schedule)
    budget = capital_snapshot.pre_trade_capital_budget
    if (available.base_quantity, available.quote_quantity) != (budget.base_quantity, budget.quote_quantity):
        raise ValueError("projected inventory active orders differ from the capital snapshot")
