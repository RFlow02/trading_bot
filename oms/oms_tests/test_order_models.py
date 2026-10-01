from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
    FillEvent,
)


def build_order_state(**overrides):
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

def test_open_order_is_valid():
    order = build_order_state()

    assert order.status is OrderStatus.OPEN
    assert order.remaining_quantity == 1.0


def test_partial_order_is_valid():
    order = build_order_state(
        status=OrderStatus.PARTIAL,
        filled_quantity=0.35,
    )

    assert order.remaining_quantity == 0.65


def test_filled_order_is_valid():
    order = build_order_state(
        status=OrderStatus.FILLED,
        filled_quantity=1.0,
    )

    assert order.remaining_quantity == 0.0


def test_cancelled_order_can_be_partially_filled():
    order = build_order_state(
        status=OrderStatus.CANCELLED,
        filled_quantity=0.35,
    )

    assert order.remaining_quantity == 0.65


def test_pending_new_does_not_require_exchange_order_id():
    order = build_order_state(
        status=OrderStatus.PENDING_NEW,
        exchange_order_id=None,
    )

    assert order.exchange_order_id is None


def test_partial_order_can_have_cancel_pending():
    order = build_order_state(
        status=OrderStatus.PARTIAL,
        filled_quantity=0.35,
        cancel_pending=True,
    )

    assert order.cancel_pending is True


def test_partial_rejects_zero_filled_quantity():
    try:
        build_order_state(
            status=OrderStatus.PARTIAL,
            filled_quantity=0.0,
        )
    except ValueError:
        return

    raise AssertionError(
        "PARTIAL must reject zero filled_quantity"
    )


def test_filled_requires_full_quantity():
    try:
        build_order_state(
            status=OrderStatus.FILLED,
            filled_quantity=0.5,
        )
    except ValueError:
        return

    raise AssertionError(
        "FILLED must require full filled_quantity"
    )


def test_open_requires_exchange_order_id():
    try:
        build_order_state(
            status=OrderStatus.OPEN,
            exchange_order_id=None,
        )
    except ValueError:
        return

    raise AssertionError(
        "OPEN must require exchange_order_id"
    )


def test_filled_cannot_have_cancel_pending():
    try:
        build_order_state(
            status=OrderStatus.FILLED,
            filled_quantity=1.0,
            cancel_pending=True,
        )
    except ValueError:
        return

    raise AssertionError(
        "FILLED must reject cancel_pending"
    )


def test_fill_event_is_valid():
    event = FillEvent(
        fill_id="fill_001",
        exchange_order_id="exchange_001",
        quantity=0.25,
        exchange_timestamp_ms=1200,
        price=100.0,
    )

    assert event.fill_id == "fill_001"
    assert event.quantity == 0.25


def test_fill_event_rejects_invalid_quantity():
    try:
        FillEvent(
            fill_id="fill_001",
            exchange_order_id="exchange_001",
            quantity=0.0,
            exchange_timestamp_ms=1200,
            price=100.0,
        )
    except ValueError:
        return

    raise AssertionError(
        "FillEvent must reject non-positive quantity"
    )


def test_remaining_quantity_preserves_exact_supported_decimal():
    order = build_order_state(
        status=OrderStatus.PARTIAL,
        original_quantity=1.0,
        filled_quantity=0.7,
    )

    assert order.remaining_quantity == 0.3


def test_remaining_quantity_rejects_unrepresentable_float_result():
    order = build_order_state(
        status=OrderStatus.PARTIAL,
        original_quantity=1.0,
        filled_quantity=1e-17,
    )

    try:
        order.remaining_quantity
    except ValueError as error:
        assert "represented exactly" in str(error)
        return

    raise AssertionError(
        "remaining_quantity must reject a result that the float contract cannot represent exactly"
    )