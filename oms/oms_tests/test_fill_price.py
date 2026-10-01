"""Execution price is required on fills, independent of the order limit price."""

from unittest.mock import patch

import pytest

from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.order_models import FillEvent, OrderState, OrderStatus
from oms.oms_files.order_state_machine import apply_fill_event
from oms.oms_files.order_store import OrderStore


def fill_response_fields():
    return dict(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1190,
        fill_id="fill_001",
        fill_quantity=0.4,
    )


def test_fill_response_requires_price():
    fields = fill_response_fields()
    with pytest.raises(ValueError, match="FILL_RECEIVED requires fill_price"):
        ExecutionResponse(**fields)
    with pytest.raises(ValueError, match="FILL_RECEIVED requires fill_price"):
        ExecutionResponse(**fields, fill_price=None)


def test_fill_response_rejects_invalid_price():
    for price in (0, -1, float("nan"), float("inf"), -float("inf"),
                  True, False, "99.5", [], 10**1000):
        with pytest.raises(ValueError, match="fill_price must be finite and positive"):
            ExecutionResponse(**fill_response_fields(), fill_price=price)


def test_fill_response_accepts_execution_price():
    for price in (99, 99.5):
        response = ExecutionResponse(**fill_response_fields(), fill_price=price)
        assert response.fill_price == price


def test_non_fill_responses_preserve_optional_price_and_positional_arguments():
    for response_type in ExecutionResponseType:
        if response_type is ExecutionResponseType.FILL_RECEIVED:
            continue
        exchange_id = None if response_type is ExecutionResponseType.ORDER_REJECTED else "exchange_001"
        response = ExecutionResponse(response_type, "client_001", exchange_id,
                                     1200, 1190, "reason", None, None)
        explicit = ExecutionResponse(response_type, "client_001", exchange_id,
                                     1200, 1190, "reason", None, None, fill_price=None)
        assert response == explicit
        assert response.fill_price is None
        assert response.reason == "reason"
        # As with fill_quantity, optional supplied prices still need validation.
        with pytest.raises(ValueError, match="fill_price"):
            ExecutionResponse(response_type, "client_001", exchange_id,
                              1200, fill_price=0)


def test_fill_event_requires_price():
    with pytest.raises(TypeError, match="price"):
        FillEvent("fill_001", "exchange_001", 0.4, 1190)


def test_fill_event_rejects_invalid_price():
    for price in (None, 0, -1, float("nan"), float("inf"), -float("inf"),
                  True, False, "99.5", [], 10**1000):
        with pytest.raises(ValueError, match="price must be finite and positive"):
            FillEvent("fill_001", "exchange_001", 0.4, 1190, price=price)


def test_fill_event_accepts_execution_price():
    for price in (99, 99.5):
        event = FillEvent("fill_001", "exchange_001", 0.4, 1190, price=price)
        assert event.price == price
        assert event.exchange_timestamp_ms == 1190


def test_handler_propagates_execution_price_without_changing_order_price():
    for status in (OrderStatus.PENDING_NEW, OrderStatus.OPEN):
        store = OrderStore()
        store.add(OrderState(
            client_order_id="client_001",
            exchange_order_id=None if status is OrderStatus.PENDING_NEW else "exchange_001",
            symbol="BTC/USDT", side="BID", price=100.0,
            original_quantity=1.0, filled_quantity=0.0, status=status,
            cancel_pending=False, created_at_ms=1000, updated_at_ms=1000,
        ))
        response = ExecutionResponse(**fill_response_fields(), fill_price=99.5)
        trail = AuditTrail()
        # Observe the real event while retaining the real state-machine behavior.
        with patch("oms.oms_files.execution_response_handler.apply_fill_event",
                   wraps=apply_fill_event) as apply_event:
            result = apply_execution_response_with_audit(
                response, store, frozenset(), trail, "decision_001")
            event = apply_event.call_args.args[1]
            assert isinstance(event, FillEvent)
            assert event.price == 99.5
            assert event.quantity == response.fill_quantity
            duplicate = apply_execution_response_with_audit(
                response, store, result.processed_fill_ids, trail, "decision_001")
        assert result.order.price == 100.0
        assert result.order.status is OrderStatus.PARTIAL
        assert result.order.filled_quantity == 0.4
        assert result.processed_fill_ids == frozenset({"fill_001"})
        assert duplicate.order == result.order
        assert duplicate.processed_fill_ids == result.processed_fill_ids
        assert result.applied_fill is not None
        assert duplicate.applied_fill is None
        assert trail.entries()[0].execution_response.fill_price == 99.5
