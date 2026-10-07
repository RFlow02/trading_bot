from dataclasses import dataclass

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import (
    CapitalCycleSnapshot,
    build_capital_cycle_snapshot,
)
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
    quote_decision: QuoteDecision
    desired_orders: DesiredOrderSet
    oms_result: OmsCycleResult
    routed_orders: tuple[PaperOrder, ...]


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
) -> PaperDecisionCycleResult:
    """Route one decision; the caller owns MarketState freshness/health validation.

    This function does not advance Paper time or consume execution responses.
    Constraint provenance preflight is pure and precedes the capital snapshot.
    Failures in preflight, the capital snapshot, quote generation or normalization are
    recoverable and do not invalidate Paper. Once OMS preparation begins, any
    failure (including interrupts/exits) is fail-stop: partial OrderStore/AuditTrail
    mutations may exist. Routing failures are also fail-stop. No rollback is
    attempted; discard the whole runtime.
    """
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

    capital_snapshot = build_capital_cycle_snapshot(
        accounting_state,
        order_store,
        fee_schedule,
    )
    quote_decision = generate_quotes(
        market_state=market_state,
        config=quote_config,
        constraints=instrument_constraints,
        inventory=capital_snapshot.total_inventory,
        inventory_config=inventory_config,
        volatility_config=volatility_config,
        sizing_config=sizing_config,
        executable_capacity=capital_snapshot.executable_capacity,
    )
    if quote_decision.symbol != market_state.symbol:
        raise ValueError("quote_decision.symbol must match market_state.symbol")
    desired_orders = normalize_quote_decision(quote_decision, execution_constraints)
    if desired_orders.symbol != market_state.symbol:
        raise ValueError("desired_orders.symbol must match market_state.symbol")
    try:
        oms_result = run_oms_cycle(
            desired=desired_orders,
            store=order_store,
            id_generator=id_generator,
            audit_trail=audit_trail,
            decision_id=decision_id,
            processed_at_ms=processed_at_ms,
            capital_budget=capital_snapshot.pre_trade_capital_budget,
        )
    except BaseException:
        paper_exchange.invalidate_run()
        raise
    routed_orders: list[PaperOrder] = []
    for prepared_command in oms_result.prepared_commands:
        try:
            routed_order = route_prepared_command(
                prepared_command=prepared_command,
                exchange=paper_exchange,
                latency_config=latency_config,
            )
        except BaseException:
            paper_exchange.invalidate_run()
            raise
        routed_orders.append(routed_order)
    return PaperDecisionCycleResult(
        capital_snapshot=capital_snapshot,
        quote_decision=quote_decision,
        desired_orders=desired_orders,
        oms_result=oms_result,
        routed_orders=tuple(routed_orders),
    )
