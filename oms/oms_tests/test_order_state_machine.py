from oms.oms_files.order_models import OrderState, OrderStatus, FillEvent
from oms.oms_files.order_state_machine import accept_order, reject_order, apply_fill, apply_fill_event, confirm_cancel, request_cancel



def test_accept_order_moves_pending_new_to_open():
    order = OrderState(
        client_order_id="client_001",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )

    accepted = accept_order(
        order,
        exchange_order_id="exchange_001",
        timestamp_ms=1100,
    )

    assert accepted.status is OrderStatus.OPEN
    assert accepted.exchange_order_id == "exchange_001"
    assert accepted.updated_at_ms == 1100

    # Lo snapshot precedente non è stato mutato.
    assert order.status is OrderStatus.PENDING_NEW
    assert order.exchange_order_id is None


def test_accept_order_rejects_non_pending_order():
    order = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )

    try:
        accept_order(
            order,
            exchange_order_id="exchange_002",
            timestamp_ms=1100,
        )
    except ValueError:
        return

    raise AssertionError(
        "accept_order must reject non-PENDING_NEW orders"
    )


def test_reject_order_moves_pending_new_to_rejected():
    order = OrderState(
        client_order_id="client_001",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )

    rejected = reject_order(
        order,
        timestamp_ms=1100,
    )

    assert rejected.status is OrderStatus.REJECTED
    assert rejected.exchange_order_id is None
    assert rejected.updated_at_ms == 1100

    assert order.status is OrderStatus.PENDING_NEW


def test_reject_order_rejects_non_pending_order():
    order = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )

    try:
        reject_order(
            order,
            timestamp_ms=1100,
        )
    except ValueError:
        return

    raise AssertionError(
        "reject_order must reject non-PENDING_NEW orders"
    )


def test_apply_fill_moves_open_to_partial():
    order = build_open_order()

    updated = apply_fill(
        order,
        fill_quantity=0.3,
        timestamp_ms=1100,
    )

    assert updated.status is OrderStatus.PARTIAL
    assert updated.filled_quantity == 0.3
    assert updated.remaining_quantity == 0.7


def test_apply_fill_moves_partial_to_filled():
    order = build_open_order()

    partial = apply_fill(
        order,
        fill_quantity=0.3,
        timestamp_ms=1100,
    )

    filled = apply_fill(
        partial,
        fill_quantity=0.7,
        timestamp_ms=1200,
    )

    assert filled.status is OrderStatus.FILLED
    assert filled.filled_quantity == 1.0
    assert filled.remaining_quantity == 0.0


def test_partial_fill_preserves_cancel_pending():
    order = build_open_order(
        cancel_pending=True,
    )

    updated = apply_fill(
        order,
        fill_quantity=0.3,
        timestamp_ms=1100,
    )

    assert updated.status is OrderStatus.PARTIAL
    assert updated.cancel_pending is True


def test_full_fill_clears_cancel_pending():
    order = build_open_order(
        cancel_pending=True,
    )

    updated = apply_fill(
        order,
        fill_quantity=1.0,
        timestamp_ms=1100,
    )

    assert updated.status is OrderStatus.FILLED
    assert updated.cancel_pending is False

def build_open_order(**overrides):
    data = {
        "client_order_id": "client_001",
        "exchange_order_id": "exchange_001",
        "symbol": "BTC/USDT",
        "side": "BID",
        "price": 100.0,
        "original_quantity": 1.0,
        "filled_quantity": 0.0,
        "status": OrderStatus.OPEN,
        "cancel_pending": False,
        "created_at_ms": 1000,
        "updated_at_ms": 1000,
    }

    data.update(overrides)

    return OrderState(**data)


def test_apply_fill_rejects_overfill():
    order = build_open_order()

    try:
        apply_fill(
            order,
            fill_quantity=1.1,
            timestamp_ms=1100,
        )
    except ValueError:
        return

    raise AssertionError(
        "apply_fill must reject a fill exceeding original_quantity"
    )


def test_apply_fill_rejects_earlier_local_timestamp():
    order = build_open_order(
        updated_at_ms=1200,
    )

    try:
        apply_fill(
            order,
            fill_quantity=0.2,
            timestamp_ms=1100,
        )
    except ValueError:
        return

    raise AssertionError(
        "apply_fill must reject a local timestamp earlier than updated_at_ms"
    )


def test_apply_fill_accepts_exchange_time_earlier_than_local_update():
    # The fill happened on the exchange (1100) before our last local
    # transition (1200); it is processed locally at 1300. Two clocks, two fields.
    order = build_open_order(
        updated_at_ms=1200,
    )

    updated = apply_fill(
        order,
        fill_quantity=0.2,
        timestamp_ms=1300,
        exchange_timestamp_ms=1100,
    )

    assert updated.status is OrderStatus.PARTIAL
    assert updated.filled_quantity == 0.2
    assert updated.updated_at_ms == 1300
    assert updated.last_exchange_event_ms == 1100


def test_apply_fill_event_applies_new_fill():
    order = build_open_order()

    event = FillEvent(
        fill_id="fill_001",
        exchange_order_id="exchange_001",
        quantity=0.3,
        exchange_timestamp_ms=1100,
        price=100.0,
    )

    updated, processed_ids = apply_fill_event(
        order,
        event,
        frozenset(),
        processed_at_ms=1100,
    )

    assert updated.status is OrderStatus.PARTIAL
    assert updated.filled_quantity == 0.3
    assert processed_ids == frozenset({"fill_001"})


def test_apply_fill_event_ignores_duplicate_fill():
    order = build_open_order()

    event = FillEvent(
        fill_id="fill_001",
        exchange_order_id="exchange_001",
        quantity=0.3,
        exchange_timestamp_ms=1100,
        price=100.0,
    )

    updated, processed_ids = apply_fill_event(
        order,
        event,
        frozenset(),
        processed_at_ms=1100,
    )

    duplicate_result, duplicate_ids = apply_fill_event(
        updated,
        event,
        processed_ids,
        processed_at_ms=1200,
    )

    assert duplicate_result == updated
    assert duplicate_ids == processed_ids
    assert duplicate_result.filled_quantity == 0.3


def test_apply_fill_event_rejects_wrong_exchange_order_id():
    order = build_open_order()

    event = FillEvent(
        fill_id="fill_001",
        exchange_order_id="exchange_WRONG",
        quantity=0.3,
        exchange_timestamp_ms=1100,
        price=100.0,
    )

    try:
        apply_fill_event(
            order,
            event,
            frozenset(),
            processed_at_ms=1100,
        )
    except ValueError:
        return

    raise AssertionError(
        "apply_fill_event must reject a fill belonging to another order"
    )


def test_request_cancel_marks_open_order_pending():
    order = build_open_order()

    updated = request_cancel(
        order,
        timestamp_ms=1100,
    )

    assert updated.status is OrderStatus.OPEN
    assert updated.cancel_pending is True
    assert updated.updated_at_ms == 1100


def test_request_cancel_is_idempotent():
    order = build_open_order(
        cancel_pending=True,
        updated_at_ms=1100,
    )

    updated = request_cancel(
        order,
        timestamp_ms=1200,
    )

    assert updated == order


def test_confirm_cancel_moves_open_to_cancelled():
    order = build_open_order(
        cancel_pending=True,
        updated_at_ms=1100,
    )

    cancelled = confirm_cancel(
        order,
        timestamp_ms=1200,
    )

    assert cancelled.status is OrderStatus.CANCELLED
    assert cancelled.cancel_pending is False
    assert cancelled.remaining_quantity == 1.0


def test_late_cancel_confirmation_does_not_override_filled():
    order = build_open_order(
        cancel_pending=True,
    )

    filled = apply_fill(
        order,
        fill_quantity=1.0,
        timestamp_ms=1100,
    )

    result = confirm_cancel(
        filled,
        timestamp_ms=1200,
    )

    assert result.status is OrderStatus.FILLED
    assert result.filled_quantity == 1.0
    assert result.cancel_pending is False


def test_decimal_fill_sum_completes_order():
    order = build_open_order(original_quantity=0.3)

    partial = apply_fill(order, fill_quantity=0.1, timestamp_ms=1100)
    filled = apply_fill(partial, fill_quantity=0.2, timestamp_ms=1200)

    assert filled.status is OrderStatus.FILLED
    assert filled.filled_quantity == 0.3
    assert filled.remaining_quantity == 0.0


def test_late_partial_fill_after_cancel_updates_quantity_and_stays_cancelled():
    cancelled = confirm_cancel(
        build_open_order(cancel_pending=True, updated_at_ms=1100),
        timestamp_ms=1200,
    )

    late = apply_fill(cancelled, fill_quantity=0.4, timestamp_ms=1250, exchange_timestamp_ms=1150)

    assert late.status is OrderStatus.CANCELLED
    assert late.filled_quantity == 0.4
    assert late.remaining_quantity == 0.6
    assert late.cancel_pending is False
    assert late.updated_at_ms == 1250
    assert late.last_exchange_event_ms == 1150


def test_late_fill_completing_cancelled_order_becomes_filled():
    cancelled = confirm_cancel(
        build_open_order(cancel_pending=True, updated_at_ms=1100),
        timestamp_ms=1200,
    )

    late = apply_fill(cancelled, fill_quantity=1.0, timestamp_ms=1250, exchange_timestamp_ms=1150)

    assert late.status is OrderStatus.FILLED
    assert late.filled_quantity == 1.0


def test_late_fill_event_after_cancel_is_applied_once():
    cancelled = confirm_cancel(
        build_open_order(cancel_pending=True, updated_at_ms=1100),
        timestamp_ms=1200,
    )
    event = FillEvent(
        fill_id="fill_late",
        exchange_order_id=cancelled.exchange_order_id,
        quantity=0.3,
        exchange_timestamp_ms=1150,
        price=100.0,
    )

    once, seen = apply_fill_event(cancelled, event, frozenset(), processed_at_ms=1250)
    twice, seen_again = apply_fill_event(once, event, seen, processed_at_ms=1300)

    assert once.filled_quantity == 0.3
    assert twice == once
    assert seen_again == seen


def test_exchange_event_time_keeps_the_latest_seen():
    order = build_open_order()

    first = apply_fill(order, fill_quantity=0.1, timestamp_ms=1100, exchange_timestamp_ms=1090)
    second = apply_fill(first, fill_quantity=0.1, timestamp_ms=1200, exchange_timestamp_ms=1050)

    assert second.last_exchange_event_ms == 1090
    assert second.updated_at_ms == 1200


# --- idempotent accept, cancel rejected -----------------------------------------

from dataclasses import replace as _replace
from oms.oms_files.order_state_machine import reject_cancel


def _open_order(**changes):
    order = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )
    return _replace(order, **changes)


def test_accept_order_is_idempotent_for_same_exchange_id():
    order = _open_order(status=OrderStatus.PARTIAL, filled_quantity=0.4)

    assert accept_order(order, exchange_order_id="exchange_001", timestamp_ms=1100) is order


def test_reject_cancel_clears_cancel_pending():
    order = _open_order(cancel_pending=True, updated_at_ms=1100)

    updated = reject_cancel(order, timestamp_ms=1200, exchange_timestamp_ms=1190)

    assert updated.cancel_pending is False
    assert updated.status is OrderStatus.OPEN
    assert updated.updated_at_ms == 1200
    assert updated.last_exchange_event_ms == 1190


def test_reject_cancel_on_final_order_is_noop():
    filled = _open_order(status=OrderStatus.FILLED, filled_quantity=1.0)
    cancelled = _open_order(status=OrderStatus.CANCELLED)

    assert reject_cancel(filled, timestamp_ms=1100) is filled
    assert reject_cancel(cancelled, timestamp_ms=1100) is cancelled


def test_reject_cancel_on_pending_new_raises():
    pending = _open_order(status=OrderStatus.PENDING_NEW, exchange_order_id=None)

    try:
        reject_cancel(pending, timestamp_ms=1100)
    except ValueError:
        return

    raise AssertionError("expected ValueError for PENDING_NEW")
