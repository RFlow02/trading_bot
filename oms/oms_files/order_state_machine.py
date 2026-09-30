from dataclasses import replace
from decimal import Decimal
from common.numbers import is_finite_number
from common.quantities import add_quantities, fill_completes, quantity_to_float

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
    FillEvent,
)

# Time semantics:
# - timestamp_ms / processed_at_ms: LOCAL clock, when the OMS processes the
#   transition. Must not go backwards for an order; stored in updated_at_ms.
# - exchange_timestamp_ms: EXCHANGE clock, optional; stored in
#   last_exchange_event_ms (max seen). The two clocks are never compared.


def _validate_local_time(order: OrderState, timestamp_ms: int) -> None:
    """Validate the local processing clock, independently of exchange event time."""
    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")
    if timestamp_ms < order.updated_at_ms:
        raise ValueError("timestamp_ms cannot be earlier than order updated_at_ms")


def _merge_exchange_time(current: int | None, new: int | None) -> int | None:
    if new is None:
        return current
    if type(new) is not int or new < 0:
        raise ValueError("exchange_timestamp_ms must be None or a nonnegative integer")
    return new if current is None else max(current, new)


def accept_order(
    order: OrderState,
    exchange_order_id: str,
    timestamp_ms: int,
    exchange_timestamp_ms: int | None = None,
) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    # Idempotent: a fill can arrive before the ack and accept the order first
    # (see execution_response_handler); the late ack with the same id is a no-op.
    if (
        order.status is not OrderStatus.PENDING_NEW
        and order.exchange_order_id == exchange_order_id
    ):
        return order

    if order.status is not OrderStatus.PENDING_NEW:
        raise ValueError("only PENDING_NEW orders can be accepted")

    if (
        type(exchange_order_id) is not str
        or not exchange_order_id
        or exchange_order_id != exchange_order_id.strip()
    ):
        raise ValueError(
            "exchange_order_id must be a non-empty string without surrounding whitespace"
        )

    _validate_local_time(order, timestamp_ms)

    return replace(
        order,
        exchange_order_id=exchange_order_id,
        status=OrderStatus.OPEN,
        updated_at_ms=timestamp_ms,
        last_exchange_event_ms=_merge_exchange_time(
            order.last_exchange_event_ms, exchange_timestamp_ms
        ),
    )


def reject_order(
    order: OrderState,
    timestamp_ms: int,
    exchange_timestamp_ms: int | None = None,
) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status is not OrderStatus.PENDING_NEW:
        raise ValueError("only PENDING_NEW orders can be rejected")

    _validate_local_time(order, timestamp_ms)

    return replace(
        order,
        status=OrderStatus.REJECTED,
        updated_at_ms=timestamp_ms,
        last_exchange_event_ms=_merge_exchange_time(
            order.last_exchange_event_ms, exchange_timestamp_ms
        ),
    )


def apply_fill(
    order: OrderState,
    fill_quantity: float,
    timestamp_ms: int,
    exchange_timestamp_ms: int | None = None,
) -> OrderState:
    """Apply a real fill.

    - Quantities are summed in Decimal, so 0.1 + 0.2 on a 0.3 order is FILLED.
      A cumulative quantity that cannot be stored exactly as a float is rejected;
      rounding must not hide a residual lot or manufacture completion.
    - A late fill on a CANCELLED order (it happened before the cancel took effect
      but was reported after) still updates filled_quantity; the order never goes
      back to OPEN/PARTIAL, and becomes FILLED only if nothing remains.
    - timestamp_ms is the LOCAL processing time (monotonic per order, like every
      other transition); the fill's own exchange time goes in exchange_timestamp_ms
      and may be earlier than any local time without being rejected.
    """
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status not in (
        OrderStatus.OPEN,
        OrderStatus.PARTIAL,
        OrderStatus.CANCELLED,
    ):
        raise ValueError(
            "fills can only be applied to OPEN, PARTIAL or CANCELLED orders"
        )

    if not is_finite_number(fill_quantity) or fill_quantity <= 0:
        raise ValueError("fill_quantity must be finite and positive")

    _validate_local_time(order, timestamp_ms)

    last_exchange_event_ms = _merge_exchange_time(
        order.last_exchange_event_ms, exchange_timestamp_ms
    )

    original = Decimal(str(order.original_quantity))
    new_filled = add_quantities(Decimal(str(order.filled_quantity)), Decimal(str(fill_quantity)))

    if new_filled > original:
        raise ValueError("fill would exceed original_quantity")

    if fill_completes(new_filled, order.original_quantity):
        new_filled = original
        new_status = OrderStatus.FILLED
        new_cancel_pending = False
    elif order.status is OrderStatus.CANCELLED:
        new_status = OrderStatus.CANCELLED
        new_cancel_pending = False
    else:
        new_status = OrderStatus.PARTIAL
        new_cancel_pending = order.cancel_pending

    return replace(
        order,
        filled_quantity=quantity_to_float(new_filled),
        status=new_status,
        cancel_pending=new_cancel_pending,
        updated_at_ms=timestamp_ms,
        last_exchange_event_ms=last_exchange_event_ms,
    )


def apply_fill_event(
    order: OrderState,
    event: FillEvent,
    processed_fill_ids: frozenset[str],
    processed_at_ms: int,
) -> tuple[OrderState, frozenset[str]]:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if not isinstance(event, FillEvent):
        raise ValueError("event must be a FillEvent")

    if type(processed_fill_ids) is not frozenset:
        raise ValueError("processed_fill_ids must be a frozenset")

    for fill_id in processed_fill_ids:
        if type(fill_id) is not str or not fill_id or fill_id != fill_id.strip():
            raise ValueError(
                "processed_fill_ids must contain non-empty strings without surrounding whitespace"
            )

    # A duplicate ID must not hide an event routed to the wrong order.
    if event.exchange_order_id != order.exchange_order_id:
        raise ValueError("fill event does not belong to this order")

    if event.fill_id in processed_fill_ids:
        return order, processed_fill_ids

    updated_order = apply_fill(
        order,
        fill_quantity=event.quantity,
        timestamp_ms=processed_at_ms,
        exchange_timestamp_ms=event.exchange_timestamp_ms,
    )

    updated_fill_ids = processed_fill_ids | {event.fill_id}

    return updated_order, updated_fill_ids


def request_cancel(
    order: OrderState,
    timestamp_ms: int,
) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status not in (
        OrderStatus.OPEN,
        OrderStatus.PARTIAL,
    ):
        raise ValueError("only OPEN or PARTIAL orders can request cancellation")

    _validate_local_time(order, timestamp_ms)

    if order.cancel_pending:
        return order

    return replace(
        order,
        cancel_pending=True,
        updated_at_ms=timestamp_ms,
    )


def confirm_cancel(
    order: OrderState,
    timestamp_ms: int,
    exchange_timestamp_ms: int | None = None,
) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    _validate_local_time(order, timestamp_ms)

    if order.status is OrderStatus.CANCELLED:
        return order

    if order.status is OrderStatus.FILLED:
        return order

    if order.status not in (
        OrderStatus.OPEN,
        OrderStatus.PARTIAL,
    ):
        raise ValueError("only OPEN or PARTIAL orders can be cancelled")

    if not order.cancel_pending:
        raise ValueError("cancel confirmation requires cancel_pending")

    return replace(
        order,
        status=OrderStatus.CANCELLED,
        cancel_pending=False,
        updated_at_ms=timestamp_ms,
        last_exchange_event_ms=_merge_exchange_time(
            order.last_exchange_event_ms, exchange_timestamp_ms
        ),
    )


def reject_cancel(
    order: OrderState,
    timestamp_ms: int,
    exchange_timestamp_ms: int | None = None,
) -> OrderState:
    """The exchange refused the cancel (rate limit, unknown order, ...).

    Clears cancel_pending so the order is managed again: the next cycle can
    retry the cancel. FILLED/CANCELLED orders already reached their final
    state (the cancel lost a race with a fill) and are returned unchanged.
    """
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    _validate_local_time(order, timestamp_ms)

    if order.status in (OrderStatus.FILLED, OrderStatus.CANCELLED):
        return order

    if order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL):
        raise ValueError("only OPEN or PARTIAL orders can have a cancel rejected")

    if not order.cancel_pending:
        return order

    return replace(
        order,
        cancel_pending=False,
        updated_at_ms=timestamp_ms,
        last_exchange_event_ms=_merge_exchange_time(
            order.last_exchange_event_ms, exchange_timestamp_ms
        ),
    )
