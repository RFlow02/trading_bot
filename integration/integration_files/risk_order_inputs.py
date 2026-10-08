"""Pure R3.3 adapter from explicit OMS/audit snapshots to Risk OrderInputs."""

from decimal import (
    Context, Decimal, DivisionByZero, Inexact, InvalidOperation, MAX_EMAX,
    MIN_EMIN, Overflow, ROUND_HALF_EVEN, Rounded, localcontext,
)

from common.quantities import to_decimal
from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditEntry, AuditEventType
from oms.oms_files.order_models import OrderState, OrderStatus
from risk.risk_files.risk_models import (
    AgeReading, OrderInputs, Reading, SideNotionals, validate_int, validate_reading,
    validate_text,
)


def _exact_context(precision):
    # All settings explicit: neither caller context nor DefaultContext is inherited.
    return Context(
        prec=precision, rounding=ROUND_HALF_EVEN, Emax=MAX_EMAX, Emin=MIN_EMIN,
        capitals=1, clamp=0, flags=[],
        traps=[Inexact, Rounded, InvalidOperation, DivisionByZero, Overflow],
    )


def _add_exact(left, right):
    precision = max(left.adjusted(), right.adjusted()) - min(
        left.as_tuple().exponent, right.as_tuple().exponent,
    ) + 2
    with localcontext(_exact_context(precision)):
        return left + right


def _multiply_exact(left, right):
    precision = len(left.as_tuple().digits) + len(right.as_tuple().digits)
    with localcontext(_exact_context(precision)):
        return left * right


def _validate_tuple(value, name, kind):
    if type(value) is not tuple or any(not isinstance(item, kind) for item in value):
        raise ValueError(f"{name} must be an immutable tuple of {kind.__name__}")


def _active_notionals(active_orders):
    totals = {"BID": Decimal("0"), "ASK": Decimal("0")}
    for order in active_orders:
        # Use the public Decimal(str(number)) OMS contract, never the float-valued
        # remaining_quantity property or an ambient-context quantity helper.
        remaining = _add_exact(to_decimal(order.original_quantity), to_decimal(order.filled_quantity).copy_negate())
        if remaining < 0:
            raise ValueError("remaining quantity must be non-negative")
        notional = _multiply_exact(remaining, to_decimal(order.price))
        totals[order.side] = _add_exact(totals[order.side], notional)
    return Reading.available(SideNotionals(BID=totals["BID"], ASK=totals["ASK"]))


def _pending_new_age(active_orders, evaluated_at_ms):
    created = tuple(order.created_at_ms for order in active_orders if order.status is OrderStatus.PENDING_NEW)
    if not created:
        return AgeReading.available(None)
    if any(timestamp > evaluated_at_ms for timestamp in created):
        return AgeReading.unavailable("CLOCK_REGRESSION")
    return AgeReading.available(evaluated_at_ms - min(created))


def _cancel_pending_age(symbol, active_orders, audit_entries, evaluated_at_ms):
    pending_ids = tuple(order.client_order_id for order in active_orders if order.cancel_pending)
    if not pending_ids:
        return AgeReading.available(None)
    latest = {}
    for entry in audit_entries:
        if entry.event_type is not AuditEventType.COMMAND_PREPARED:
            continue
        prepared = entry.prepared_command
        if prepared.command.command_type is not CommandType.CANCEL or prepared.order.symbol != symbol:
            continue
        client_id = prepared.order.client_order_id
        latest[client_id] = max(latest.get(client_id, entry.recorded_at_ms), entry.recorded_at_ms)
    # Missing evidence takes precedence when some other order also has future evidence.
    if any(client_id not in latest for client_id in pending_ids):
        return AgeReading.unavailable("NO_CANCEL_PROVENANCE")
    if any(latest[client_id] > evaluated_at_ms for client_id in pending_ids):
        return AgeReading.unavailable("CLOCK_REGRESSION")
    return AgeReading.available(max(evaluated_at_ms - latest[client_id] for client_id in pending_ids))


def build_order_inputs(
    symbol: str,
    evaluated_at_ms: int,
    active_orders: tuple[OrderState, ...],
    reject_timestamps_ms: tuple[int, ...],
    audit_entries: tuple[AuditEntry, ...],
    max_proposed_order_notional_by_side: Reading[SideNotionals],
) -> OrderInputs:
    """Build Risk readings without stores, clocks, policy or snapshot mutation.

    Reject timestamps retain caller order and duplicates, without a time window.
    The future orchestrator can snapshot REJECTED.updated_at_ms using the existing
    store.rejected_since(symbol, 0), separately from the common active snapshot.
    CANCEL age uses the latest matching COMMAND_PREPARED CANCEL recorded_at_ms,
    never order update/creation/exchange timestamps. Proposals pass through unchanged.
    """
    validate_text(symbol, "symbol")
    validate_int(evaluated_at_ms, "evaluated_at_ms")
    _validate_tuple(active_orders, "active_orders", OrderState)
    _validate_tuple(reject_timestamps_ms, "reject_timestamps_ms", int)
    _validate_tuple(audit_entries, "audit_entries", AuditEntry)
    validate_reading(max_proposed_order_notional_by_side, "max_proposed_order_notional_by_side", SideNotionals)
    for timestamp in reject_timestamps_ms:
        validate_int(timestamp, "reject timestamp")

    client_ids = set()
    for order in active_orders:
        if order.symbol != symbol:
            raise ValueError("active order symbol must match symbol")
        if order.status not in (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL):
            raise ValueError("active_orders must contain only active order states")
        if order.client_order_id in client_ids:
            raise ValueError("active_orders must contain unique client_order_id values")
        client_ids.add(order.client_order_id)

    # PreparedCommand is frozen but does not validate its nested types itself.
    for entry in audit_entries:
        prepared = entry.prepared_command
        if prepared is None:
            continue
        if not isinstance(prepared.command, ExecutionCommand) or not isinstance(prepared.order, OrderState):
            raise ValueError("audit prepared command must contain ExecutionCommand and OrderState")
        if prepared.command.command_type is CommandType.CANCEL:
            actual = prepared.command.actual_order
            if (actual.client_order_id, actual.symbol) != (prepared.order.client_order_id, prepared.order.symbol):
                raise ValueError("audit CANCEL command and prepared order must identify the same order")

    return OrderInputs(
        active_order_count=Reading.available(len(active_orders)),
        active_notional_by_side=_active_notionals(active_orders),
        max_proposed_order_notional_by_side=max_proposed_order_notional_by_side,
        recent_reject_timestamps_ms=Reading.available(reject_timestamps_ms),
        oldest_pending_new_age_ms=_pending_new_age(active_orders, evaluated_at_ms),
        oldest_cancel_pending_age_ms=_cancel_pending_age(symbol, active_orders, audit_entries, evaluated_at_ms),
    )
