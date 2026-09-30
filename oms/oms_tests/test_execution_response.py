import pytest

from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from oms.oms_files.audit_trail import (
    AuditEventType,
    AuditTrail,
)

from oms.oms_files.execution_response_handler import (
    apply_execution_response,
    apply_execution_response_with_audit,
)

def test_order_accepted_requires_exchange_order_id():
    with pytest.raises(ValueError):
        ExecutionResponse(
            response_type=ExecutionResponseType.ORDER_ACCEPTED,
            client_order_id="client_001",
            exchange_order_id=None,
            processed_at_ms=1000,
        )

from oms.oms_files.order_store import OrderStore, OrderState, OrderStatus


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



def test_valid_order_accepted_response():
    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1000,
        exchange_timestamp_ms=990,
    )

    assert response.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert response.client_order_id == "client_001"
    assert response.exchange_order_id == "exchange_001"
    assert response.processed_at_ms == 1000
    assert response.exchange_timestamp_ms == 990


def test_cancel_confirmed_requires_exchange_order_id():
    with pytest.raises(ValueError):
        ExecutionResponse(
            response_type=ExecutionResponseType.CANCEL_CONFIRMED,
            client_order_id="client_001",
            exchange_order_id=None,
            processed_at_ms=1100,
        )


def test_fill_received_requires_fill_fields():
    with pytest.raises(ValueError):
        ExecutionResponse(
            response_type=ExecutionResponseType.FILL_RECEIVED,
            client_order_id="client_001",
            exchange_order_id="exchange_001",
            processed_at_ms=1200,
            exchange_timestamp_ms=1190,
            fill_id=None,
            fill_quantity=0.5,
            fill_price=100.0,
        )

    with pytest.raises(ValueError):
        ExecutionResponse(
            response_type=ExecutionResponseType.FILL_RECEIVED,
            client_order_id="client_001",
            exchange_order_id="exchange_001",
            processed_at_ms=1200,
            exchange_timestamp_ms=1190,
            fill_id="fill_001",
            fill_quantity=None,
            fill_price=100.0,
        )

    with pytest.raises(ValueError):
        ExecutionResponse(
            response_type=ExecutionResponseType.FILL_RECEIVED,
            client_order_id="client_001",
            exchange_order_id="exchange_001",
            processed_at_ms=1200,
            exchange_timestamp_ms=None,
            fill_id="fill_001",
            fill_quantity=0.5,
            fill_price=100.0,
        )


def test_valid_fill_received_response():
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

    assert response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert response.client_order_id == "client_001"
    assert response.exchange_order_id == "exchange_001"
    assert response.fill_id == "fill_001"
    assert response.fill_quantity == 0.4
    assert response.exchange_timestamp_ms == 1190
    assert response.processed_at_ms == 1200


def test_apply_execution_response_with_audit_records_response_and_state():
    pending = build_pending_order()

    store = OrderStore()
    store.add(pending)

    audit_trail = AuditTrail()

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
        exchange_timestamp_ms=1090,
    )

    result = apply_execution_response_with_audit(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
        audit_trail=audit_trail,
        decision_id="decision_001",
    )

    assert result.order.status is OrderStatus.OPEN

    entries = audit_trail.entries_for_decision(
        "decision_001"
    )

    assert len(entries) == 2

    assert (
        entries[0].event_type
        is AuditEventType.EXECUTION_RESPONSE_RECEIVED
    )
    assert entries[0].execution_response == response

    assert (
        entries[1].event_type
        is AuditEventType.ORDER_STATE_UPDATED
    )
    assert entries[1].order_state == result.order


def test_apply_fill_response_with_audit_preserves_fill_idempotency():
    opened = build_open_order()

    store = OrderStore()
    store.add(opened)

    audit_trail = AuditTrail()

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

    first_result = apply_execution_response_with_audit(
        response=response,
        store=store,
        processed_fill_ids=frozenset(),
        audit_trail=audit_trail,
        decision_id="decision_001",
    )

    second_result = apply_execution_response_with_audit(
        response=response,
        store=store,
        processed_fill_ids=first_result.processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision_002",
    )

    assert first_result.order.filled_quantity == 0.4
    assert second_result.order.filled_quantity == 0.4

    assert second_result.processed_fill_ids == frozenset(
        {"fill_001"}
    )

    first_entries = audit_trail.entries_for_decision(
        "decision_001"
    )

    second_entries = audit_trail.entries_for_decision(
        "decision_002"
    )

    assert len(first_entries) == 2
    assert len(second_entries) == 2

    assert (
        first_entries[0].event_type
        is AuditEventType.EXECUTION_RESPONSE_RECEIVED
    )

    assert (
        first_entries[1].event_type
        is AuditEventType.ORDER_STATE_UPDATED
    )

    assert (
        second_entries[0].event_type
        is AuditEventType.EXECUTION_RESPONSE_RECEIVED
    )

    assert (
        second_entries[1].event_type
        is AuditEventType.ORDER_STATE_UPDATED
    )


def test_cancel_rejected_requires_exchange_order_id():
    try:
        ExecutionResponse(
            response_type=ExecutionResponseType.CANCEL_REJECTED,
            client_order_id="client_001",
            exchange_order_id=None,
            processed_at_ms=1000,
        )
    except ValueError:
        return

    raise AssertionError("expected ValueError")
