"""Pure R3.4 composition of caller snapshots into complete Risk-owned inputs."""

from decimal import (
    Context, Decimal, DivisionByZero, Inexact, InvalidOperation, MAX_EMAX,
    MIN_EMIN, Overflow, ROUND_HALF_EVEN, Rounded, localcontext,
)

from accounting.accounting_files.accounting_models import AccountingState
from common.quantities import to_decimal
from integration.integration_files.risk_accounting_inputs import build_position_inputs, build_session_inputs
from integration.integration_files.risk_market_inputs import build_market_inputs, build_mark_price
from integration.integration_files.risk_order_inputs import build_order_inputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditEntry
from oms.oms_files.order_models import OrderState
from oms.oms_files.order_normalizer import DesiredOrderSet
from risk.risk_files.risk_models import (
    ControlInputs, HealthInputs, HealthSignal, HealthState, Reading, RiskInputs,
    RiskLatch, SideNotionals, validate_decimal, validate_int, validate_reading,
    validate_text,
)


def _validate_desired_orders(symbol, desired_orders):
    if desired_orders is not None:
        if not isinstance(desired_orders, DesiredOrderSet):
            raise ValueError("desired_orders must be DesiredOrderSet or None")
        if desired_orders.symbol != symbol:
            raise ValueError("desired order symbol must match symbol")


def _exact_notional(price, quantity):
    price, quantity = to_decimal(price), to_decimal(quantity)
    # The sum of coefficient lengths suffices for an exact product. Specify all
    # settings so neither caller context nor mutable DefaultContext is inherited.
    context = Context(
        prec=len(price.as_tuple().digits) + len(quantity.as_tuple().digits),
        rounding=ROUND_HALF_EVEN, Emax=MAX_EMAX, Emin=MIN_EMIN,
        capitals=1, clamp=0, flags=[],
        traps=[Inexact, Rounded, InvalidOperation, DivisionByZero, Overflow],
    )
    with localcontext(context):
        return price * quantity


def build_proposed_order_notionals(
    symbol: str,
    desired_orders: DesiredOrderSet | None,
) -> Reading[SideNotionals]:
    """Maximum normalized single-order notional per side; missing quotes stay unknown."""
    validate_text(symbol, "symbol")
    _validate_desired_orders(symbol, desired_orders)
    if desired_orders is None:
        return Reading.unavailable("QUOTE_UNAVAILABLE")

    maxima = {"BID": Decimal("0"), "ASK": Decimal("0")}
    for order in desired_orders.orders:
        maxima[order.side] = max(maxima[order.side], _exact_notional(order.price, order.quantity))
    return Reading.available(SideNotionals(BID=maxima["BID"], ASK=maxima["ASK"]))


def require_timed_health_config(config):
    """Timed decisions need all three native gates and fail-closed missing-data policy."""
    from risk.risk_files.risk_models import UnavailablePolicy
    for name in ("stream_failure", "reconciliation_mismatch", "exchange_clock_anomaly"):
        rule = getattr(config, name)
        if not rule.enabled or rule.unavailable_policy not in (UnavailablePolicy.VETO_NEW_ORDERS, UnavailablePolicy.HARD_STOP):
            raise ValueError("timed Health requires an enabled fail-closed policy: " + name)


def build_health_inputs(health_inputs: HealthInputs | None = None) -> HealthInputs:
    """Preserve explicit Health values; omission retains the legacy NOT_WIRED contract.

    This validates values, not source ownership, cutoff evidence or live authority.
    Those checks belong to the supervised owner before supplying this snapshot.
    """
    if health_inputs is not None:
        if type(health_inputs) is not HealthInputs:
            raise ValueError("health_inputs must be HealthInputs or None")
        health_inputs.__post_init__()
        for signal in (health_inputs.stream_health, health_inputs.reconciliation,
                       health_inputs.exchange_clock_skew):
            if type(signal) is not HealthSignal:
                raise ValueError("health inputs must be original HealthSignal values")
            signal.__post_init__()
        return health_inputs
    return HealthInputs(
        stream_health=HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED"),
        reconciliation=HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED"),
        exchange_clock_skew=HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED"),
    )


def _validate_tuple(value, name, kind):
    if type(value) is not tuple or any(not isinstance(item, kind) for item in value):
        raise ValueError(f"{name} must be an immutable tuple of {kind.__name__}")


def build_risk_inputs(
    *,
    symbol: str,
    evaluated_at_ms: int,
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
    health_inputs: HealthInputs | None = None,
) -> RiskInputs:
    """Compose R3.1–R3.3 using explicit snapshots, controls and session baselines.

    Market ages remain in the MarketState domain; order ages use evaluated_at_ms.
    Snapshot acquisition, latch carry and the common Risk/Capital handoff belong
    to the caller, not this builder. No Risk evaluation or execution occurs here.
    """
    validate_text(symbol, "symbol")
    validate_int(evaluated_at_ms, "evaluated_at_ms")
    for value, name, kind in (
        (market_state, "market_state", MarketState),
        (accounting_state, "accounting_state", AccountingState),
        (latch, "latch", RiskLatch),
        (control, "control", ControlInputs),
    ):
        if not isinstance(value, kind):
            raise ValueError(f"{name} must be {kind.__name__}")
    _validate_tuple(active_orders, "active_orders", OrderState)
    _validate_tuple(reject_timestamps_ms, "reject_timestamps_ms", int)
    _validate_tuple(audit_entries, "audit_entries", AuditEntry)
    for timestamp in reject_timestamps_ms:
        validate_int(timestamp, "reject timestamp")
    for value in (market_state, accounting_state, *active_orders):
        if value.symbol != symbol:
            raise ValueError("snapshot symbol must match symbol")
    _validate_desired_orders(symbol, desired_orders)
    validate_decimal(baseline_realized_pnl, "baseline_realized_pnl")
    validate_reading(baseline_equity_quote, "baseline_equity_quote", Decimal, nonnegative=True)

    health = build_health_inputs() if health_inputs is None else build_health_inputs(health_inputs)
    market = build_market_inputs(market_state)
    mark = build_mark_price(market_state)
    position = build_position_inputs(accounting_state, mark)
    session = build_session_inputs(accounting_state, mark, baseline_realized_pnl, baseline_equity_quote)
    proposed = build_proposed_order_notionals(symbol, desired_orders)
    orders = build_order_inputs(symbol, evaluated_at_ms, active_orders, reject_timestamps_ms, audit_entries, proposed)
    return RiskInputs(
        symbol=symbol, evaluated_at_ms=evaluated_at_ms, latch=latch, control=control,
        position=position, orders=orders, market=market, health=health, session=session,
    )
