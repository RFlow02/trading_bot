"""R3.5 RiskDecision translation and a single Risk -> OMS preparation cycle."""

from dataclasses import dataclass
from contextlib import contextmanager
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.risk_inputs_builder import build_health_inputs, build_risk_inputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditEntry, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.oms_engine import OmsCycleResult, run_oms_cycle
from oms.oms_files.order_models import OrderState
from oms.oms_files.order_normalizer import DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.place_gate import PlaceGate
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget, ProjectedCapitalBudget
from integration.integration_files.risk_market_inputs import build_mark_price
from risk.risk_files.risk_config import RiskConfig
from risk.risk_files.risk_engine import evaluate_risk, synthesize_error_decision
from risk.risk_files.risk_models import (
    ControlInputs, HealthInputs, Reading, RiskAction, RiskDecision, RiskInputs, RiskLatch, SIDES,
    validate_codes,
)


class DesiredOrdersUnavailableError(ValueError):
    """Normal quoting is unavailable and Risk has not requested a cancellation."""

    def __init__(self, *args, risk_decision=None, risk_inputs=None):
        super().__init__(*args)
        self.risk_decision = risk_decision
        self.risk_inputs = risk_inputs


@contextmanager
def oms_preparation_boundary():
    """Attach explicit failure-phase context without wrapping the original error.

    This ephemeral exception attribute is not session state. It lets the Paper
    caller distinguish OMS entry from pure Risk failures while preserving the
    existing runner signature, exception type, args and identity. No retries.
    """
    try:
        yield
    except BaseException as error:
        BaseException.__setattr__(error, "oms_preparation_started", True)
        raise


@dataclass(frozen=True)
class RiskOmsCycleResult:
    decision_id: str
    risk_inputs: RiskInputs | None
    risk_decision: RiskDecision
    original_desired_orders: DesiredOrderSet | None
    effective_desired_orders: DesiredOrderSet
    place_gate: PlaceGate | None
    oms_result: OmsCycleResult
    risk_error: str | None = None


def _place_gate(decision):
    if not decision.blocked_sides:
        return None
    reason = decision.primary_reason
    if reason is None and decision.reason_codes:
        reason = decision.reason_codes[0]
    if reason is None or reason not in decision.reason_codes:
        raise ValueError("blocking RiskDecision requires an existing reason code")
    validate_codes((reason,), "PlaceGate reason")
    return PlaceGate(decision.blocked_sides, reason)


def apply_risk_decision(
    decision: RiskDecision,
    desired_orders: DesiredOrderSet | None,
) -> tuple[DesiredOrderSet | None, PlaceGate | None]:
    """Preserve proposals unless Risk explicitly requests pull/cancel-all.

    None remains unavailable when cancellation is not requested; the runner
    reports that expected condition outside its unexpected-Risk-error boundary.
    """
    if not isinstance(decision, RiskDecision):
        raise ValueError("decision must be RiskDecision")
    if desired_orders is not None:
        if not isinstance(desired_orders, DesiredOrderSet):
            raise ValueError("desired_orders must be DesiredOrderSet or None")
        if desired_orders.symbol != decision.symbol:
            raise ValueError("desired order symbol must match RiskDecision symbol")
    effective = desired_orders
    if decision.cancel_all or decision.cancel_resting:
        effective = DesiredOrderSet(symbol=decision.symbol, orders=())
    return effective, _place_gate(decision)


def _validate_cycle_decision(decision, symbol, evaluated_at_ms):
    if not isinstance(decision, RiskDecision):
        raise ValueError("evaluation must return RiskDecision")
    if decision.symbol != symbol or decision.evaluated_at_ms != evaluated_at_ms:
        raise ValueError("RiskDecision must identify the same symbol and cycle timestamp")


def _emergency_mapping(decision, symbol, evaluated_at_ms):
    # Do not retry apply_risk_decision: it may be the failing component. This is
    # only a mapping of the Risk-owned error decision, not another policy evaluation.
    _validate_cycle_decision(decision, symbol, evaluated_at_ms)
    if (decision.action is not RiskAction.HARD_STOP or not decision.cancel_all
            or decision.blocked_sides != SIDES or "RISK_EVALUATION_ERROR" not in decision.reason_codes):
        raise ValueError("synthetic RiskDecision must request the error HARD_STOP protocol")
    return DesiredOrderSet(symbol=symbol, orders=()), _place_gate(decision)


def run_risk_oms_cycle(
    *,
    symbol: str,
    evaluated_at_ms: int,
    decision_id: str,
    market_state: MarketState,
    accounting_state: AccountingState,
    active_orders: tuple[OrderState, ...],
    reject_timestamps_ms: tuple[int, ...],
    audit_entries: tuple[AuditEntry, ...],
    desired_orders: DesiredOrderSet | None,
    latch: RiskLatch,
    control: ControlInputs,
    baseline_realized_pnl: Decimal,
    baseline_equity_quote: Reading[Decimal],
    risk_config: RiskConfig,
    order_store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    capital_budget: PreTradeCapitalBudget,
    health_inputs: HealthInputs | None = None,
) -> RiskOmsCycleResult:
    """Evaluate Risk once, translate it, then call OMS once with the same cycle clock.

    Unexpected Exception in construction/evaluation/translation synthesizes a
    HARD_STOP. Interrupts/exits, synthesis failures and emergency-mapping failures
    propagate. Missing quotes without a Risk cancellation are a controlled error.

    OMS runs outside the Risk catch: any OMS failure may follow partial store,
    ID or audit mutation and propagates without retry or rollback. Its explicit
    oms_preparation_started context lets Paper invalidate this phase only.
    """
    if health_inputs is not None:
        build_health_inputs(health_inputs)  # structural refusal before the Risk/OMS error boundary
    projected_inventory = (capital_budget.projected_inventory
                           if isinstance(capital_budget, ProjectedCapitalBudget) else None)
    if projected_inventory is not None:
        mark = build_mark_price(market_state)
        if (projected_inventory.active_orders is not active_orders
                or projected_inventory.symbol != symbol
                or projected_inventory.base_quantity != accounting_state.base_quantity
                or projected_inventory.quote_quantity != accounting_state.quote_quantity
                or projected_inventory.mark_price != (mark.value)):
            raise ValueError("projected inventory must share the Risk capital/order/mark snapshot")
    risk_inputs = None
    risk_error = None
    phase = "construction"
    try:
        built_inputs = build_risk_inputs(
            symbol=symbol, evaluated_at_ms=evaluated_at_ms, market_state=market_state,
            accounting_state=accounting_state, active_orders=active_orders,
            reject_timestamps_ms=reject_timestamps_ms, audit_entries=audit_entries,
            desired_orders=desired_orders, latch=latch, control=control,
            baseline_realized_pnl=baseline_realized_pnl, baseline_equity_quote=baseline_equity_quote,
            **({"health_inputs": health_inputs} if health_inputs is not None else {}),
        )
        if not isinstance(built_inputs, RiskInputs):
            raise ValueError("construction must return RiskInputs")
        risk_inputs = built_inputs
        phase = "evaluation"
        decision = evaluate_risk(risk_inputs, risk_config)
        _validate_cycle_decision(decision, symbol, evaluated_at_ms)
        phase = "translation"
        effective, place_gate = apply_risk_decision(decision, desired_orders)
    except Exception as error:
        # Only the bounded exception type, never its possibly sensitive message.
        kind = type(error).__name__
        kind = "".join(c for c in kind if c.isascii() and (c.isalnum() or c == "_"))[:80]
        risk_error = f"{phase}: {kind or 'Exception'}"
        decision = synthesize_error_decision(symbol, evaluated_at_ms, latch)
        effective, place_gate = _emergency_mapping(decision, symbol, evaluated_at_ms)

    if effective is None:
        raise DesiredOrdersUnavailableError(
            f"DESIRED_ORDERS_UNAVAILABLE: {symbol}; Risk did not request cancellation",
            risk_decision=decision, risk_inputs=risk_inputs,
        )
    # None would enable OMS legacy funding behavior; this runner requires an
    # explicit, typed budget. Structural OMS dependency errors propagate here.
    if not isinstance(capital_budget, PreTradeCapitalBudget):
        raise ValueError("capital_budget must be PreTradeCapitalBudget")
    with oms_preparation_boundary():
        oms_result = run_oms_cycle(
            desired=effective, store=order_store, id_generator=id_generator, audit_trail=audit_trail,
            decision_id=decision_id, processed_at_ms=evaluated_at_ms,
            capital_budget=capital_budget, place_gate=place_gate,
        )
        return RiskOmsCycleResult(
            decision_id=decision_id, risk_inputs=risk_inputs, risk_decision=decision,
            original_desired_orders=desired_orders, effective_desired_orders=effective,
            place_gate=place_gate, oms_result=oms_result, risk_error=risk_error,
        )
