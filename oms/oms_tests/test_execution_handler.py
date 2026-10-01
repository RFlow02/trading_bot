from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from oms.oms_files.execution_response_handler import (
    apply_execution_response,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_store import OrderStore


def build_pending_order() -> OrderState:
    return OrderState(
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
        last_exchange_event_ms=None,
    )


def build_open_order(
    *,
    cancel_pending: bool = False,
) -> OrderState:
    return OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=cancel_pending,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )


def test_apply_order_accepted_updates_store_to_open():
    pending = build_pending_order()

    store = OrderStore()
    store.add(pending)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
        exchange_timestamp_ms=1090,
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.order.status is OrderStatus.OPEN
    assert result.order.exchange_order_id == "exchange_001"
    assert result.order.updated_at_ms == 1100
    assert result.order.last_exchange_event_ms == 1090
    assert result.processed_fill_ids == frozenset()

    assert store.get_by_client_id(
        "client_001"
    ) == result.order

    assert store.get_by_exchange_id(
        "exchange_001"
    ) == result.order


def test_apply_order_rejected_updates_store_to_rejected():
    pending = build_pending_order()

    store = OrderStore()
    store.add(pending)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_REJECTED,
        client_order_id="client_001",
        exchange_order_id=None,
        processed_at_ms=1100,
        exchange_timestamp_ms=1090,
        reason="exchange_rejected",
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.order.status is OrderStatus.REJECTED
    assert result.order.exchange_order_id is None
    assert result.order.updated_at_ms == 1100
    assert result.order.last_exchange_event_ms == 1090
    assert result.processed_fill_ids == frozenset()

    assert store.get_by_client_id(
        "client_001"
    ) == result.order


def test_apply_cancel_confirmed_updates_store_to_cancelled():
    cancelling = build_open_order(
        cancel_pending=True
    )

    store = OrderStore()
    store.add(cancelling)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.CANCEL_CONFIRMED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.order.status is OrderStatus.CANCELLED
    assert result.order.cancel_pending is False
    assert result.order.updated_at_ms == 1200
    assert result.order.last_exchange_event_ms == 1190

    assert store.get_by_client_id(
        "client_001"
    ) == result.order


def test_apply_fill_received_updates_order_and_fill_ids():
    opened = build_open_order()

    store = OrderStore()
    store.add(opened)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.order.status is OrderStatus.PARTIAL
    assert result.order.filled_quantity == 0.4
    assert result.order.remaining_quantity == 0.6
    assert result.order.updated_at_ms == 1200
    assert result.order.last_exchange_event_ms == 1190

    assert result.processed_fill_ids == frozenset(
        {"fill_001"}
    )

    assert store.get_by_client_id(
        "client_001"
    ) == result.order


def test_apply_duplicate_fill_is_idempotent():
    opened = build_open_order()

    store = OrderStore()
    store.add(opened)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    first_result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    second_result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=first_result.processed_fill_ids,
    )

    assert first_result.order.status is OrderStatus.PARTIAL
    assert first_result.order.filled_quantity == 0.4

    assert second_result.order == first_result.order
    assert second_result.order.filled_quantity == 0.4

    assert second_result.processed_fill_ids == frozenset(
        {"fill_001"}
    )


# --- fill before ack, cancel rejected ------------------------------------------

def test_fill_before_ack_accepts_order_and_late_ack_is_noop():
    store = OrderStore()
    store.add(build_pending_order())

    fill = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
        exchange_timestamp_ms=1090,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    result = apply_execution_response(fill, store, frozenset())

    assert result.order.status is OrderStatus.PARTIAL
    assert result.order.exchange_order_id == "exchange_001"
    assert store.get_by_exchange_id("exchange_001") == result.order
    assert result.processed_fill_ids == frozenset({"fill_001"})

    late_ack = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
    )

    after_ack = apply_execution_response(late_ack, store, result.processed_fill_ids)

    assert after_ack.order == result.order


def test_cancel_rejected_clears_cancel_pending():
    store = OrderStore()
    store.add(build_open_order(cancel_pending=True))

    response = ExecutionResponse(
        response_type=ExecutionResponseType.CANCEL_REJECTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
        reason="rate_limited",
    )

    result = apply_execution_response(response, store, frozenset())

    assert result.order.cancel_pending is False
    assert result.order.status is OrderStatus.OPEN
    assert store.get_by_client_id("client_001").cancel_pending is False


def test_new_fill_is_exposed_as_applied_fill():
    opened = build_open_order()

    store = OrderStore()
    store.add(opened)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.applied_fill is not None
    assert result.applied_fill.fill_id == "fill_001"
    assert result.applied_fill.exchange_order_id == "exchange_001"
    assert result.applied_fill.quantity == 0.4
    assert result.applied_fill.price == 100.0
    assert result.applied_fill.exchange_timestamp_ms == 1190


def test_duplicate_fill_is_not_exposed_as_applied_fill_twice():
    opened = build_open_order()

    store = OrderStore()
    store.add(opened)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    first = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    second = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=first.processed_fill_ids,
    )

    assert first.applied_fill is not None
    assert second.applied_fill is None

    assert second.order == first.order
    assert second.processed_fill_ids == first.processed_fill_ids


def test_non_fill_response_has_no_applied_fill():
    pending = build_pending_order()

    store = OrderStore()
    store.add(pending)

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
        exchange_timestamp_ms=1090,
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
    )

    assert result.applied_fill is None