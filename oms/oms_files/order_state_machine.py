from dataclasses import replace
from decimal import Decimal
import math

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
    FillEvent,
)


def accept_order(order: OrderState, exchange_order_id: str, timestamp_ms: int,) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status is not OrderStatus.PENDING_NEW:
        raise ValueError("only PENDING_NEW orders can be accepted")

    if (type(exchange_order_id) is not str or not exchange_order_id or exchange_order_id != exchange_order_id.strip()):
        raise ValueError("exchange_order_id must be a non-empty string without surrounding whitespace")

    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")

    if timestamp_ms < order.updated_at_ms:
        raise ValueError("timestamp_ms cannot be earlier than order updated_at_ms")

    return replace(order, exchange_order_id=exchange_order_id, status=OrderStatus.OPEN, updated_at_ms=timestamp_ms,)


def reject_order(order: OrderState, timestamp_ms: int,) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status is not OrderStatus.PENDING_NEW:
        raise ValueError(
            "only PENDING_NEW orders can be rejected"
        )

    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError(
            "timestamp_ms must be a nonnegative integer"
        )

    if timestamp_ms < order.updated_at_ms:
        raise ValueError(
            "timestamp_ms cannot be earlier than order updated_at_ms"
        )

    return replace(order, status=OrderStatus.REJECTED, updated_at_ms=timestamp_ms,)


def apply_fill(order: OrderState, fill_quantity: float, timestamp_ms: int,) -> OrderState:
    """Apply a real fill.

    - Quantities are summed in Decimal, so 0.1 + 0.2 on a 0.3 order is FILLED.
    - A late fill on a CANCELLED order (it happened before the cancel took effect
      but was reported after) still updates filled_quantity; the order never goes
      back to OPEN/PARTIAL, and becomes FILLED only if nothing remains.
    - timestamp_ms is exchange event time, while updated_at_ms is set by local
      transitions: an earlier fill time is accepted and updated_at_ms keeps the max.
    """
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL, OrderStatus.CANCELLED,):
        raise ValueError("fills can only be applied to OPEN, PARTIAL or CANCELLED orders")

    if not math.isfinite(fill_quantity) or fill_quantity <= 0:
        raise ValueError("fill_quantity must be finite and positive")

    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")

    original = Decimal(str(order.original_quantity))
    new_filled = Decimal(str(order.filled_quantity)) + Decimal(str(fill_quantity))

    if new_filled > original:
        raise ValueError("fill would exceed original_quantity")

    if new_filled == original:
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
        filled_quantity=float(new_filled),
        status=new_status,
        cancel_pending=new_cancel_pending,
        updated_at_ms=max(order.updated_at_ms, timestamp_ms),
    )


def apply_fill_event(order: OrderState, event: FillEvent, processed_fill_ids: frozenset[str],) -> tuple[OrderState, frozenset[str]]:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if not isinstance(event, FillEvent):
        raise ValueError("event must be a FillEvent")

    if type(processed_fill_ids) is not frozenset:
        raise ValueError("processed_fill_ids must be a frozenset")

    if event.fill_id in processed_fill_ids:
        return order, processed_fill_ids

    if event.exchange_order_id != order.exchange_order_id:
        raise ValueError("fill event does not belong to this order")

    updated_order = apply_fill(order, fill_quantity=event.quantity, timestamp_ms=event.timestamp_ms,)

    updated_fill_ids = (processed_fill_ids | {event.fill_id})

    return updated_order, updated_fill_ids


def request_cancel(order: OrderState, timestamp_ms: int,) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if order.status not in (
        OrderStatus.OPEN,
        OrderStatus.PARTIAL,
    ):
        raise ValueError("only OPEN or PARTIAL orders can request cancellation")

    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")

    if timestamp_ms < order.updated_at_ms:
        raise ValueError("timestamp_ms cannot be earlier than order updated_at_ms")

    if order.cancel_pending:
        return order

    return replace(order, cancel_pending=True, updated_at_ms=timestamp_ms,)


def confirm_cancel(order: OrderState, timestamp_ms: int,) -> OrderState:
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")

    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")

    if timestamp_ms < order.updated_at_ms:
        raise ValueError("timestamp_ms cannot be earlier than order updated_at_ms")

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

    return replace(order, status=OrderStatus.CANCELLED, cancel_pending=False, updated_at_ms=timestamp_ms,)