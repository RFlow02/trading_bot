from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange, PaperBookState
from paper_execution.paper_files.paper_models import PaperOrderStatus, PaperEventType, PaperOrder, AggressiveTradeEvent, BookLevelUpdate
from oms.oms_files.execution_response import ExecutionResponseType

import pytest


def test_submit_place_creates_pending_arrival_order():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    order = exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)

    assert order.status is PaperOrderStatus.PENDING_ARRIVAL
    assert order.submitted_at_ms == 1000
    assert order.arrival_at_ms is None
    assert order.exchange_order_id is None


def test_advance_before_arrival_changes_only_clock():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    result = exchange.advance_to(1039)
    order = exchange.get_order("paper-000001")

    assert result.final_time_ms == 1039
    assert result.processed_events == ()
    assert result.execution_responses == ()
    assert order.status is PaperOrderStatus.PENDING_ARRIVAL


def test_place_arrival_moves_order_to_resting():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    result = exchange.advance_to(1040)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 1
    assert result.processed_events[0].event_type is PaperEventType.PLACE_ARRIVAL
    assert result.execution_responses == ()
    assert order.status is PaperOrderStatus.RESTING
    assert order.arrival_at_ms == 1040
    assert order.exchange_order_id == "paper-exchange-00000001"
    assert order.acknowledged_at_ms is None


def test_order_ack_returns_order_accepted():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    result = exchange.advance_to(1070)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.PLACE_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.ORDER_ACK
    assert len(result.execution_responses) == 1

    response = result.execution_responses[0]

    assert response.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert response.client_order_id == "paper-000001"
    assert response.exchange_order_id == "paper-exchange-00000001"
    assert response.processed_at_ms == 1070
    assert order.status is PaperOrderStatus.RESTING
    assert order.acknowledged_at_ms == 1070


def test_submit_cancel_moves_order_to_cancel_pending():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    order = exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    assert order.status is PaperOrderStatus.CANCEL_PENDING
    assert order.cancel_submitted_at_ms == 1070
    assert order.cancel_arrival_at_ms is None
    assert order.cancel_effective_at_ms is None


def test_advance_before_cancel_arrival_keeps_cancel_pending():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    result = exchange.advance_to(1099)
    order = exchange.get_order("paper-000001")

    assert result.processed_events == ()
    assert result.execution_responses == ()
    assert order.status is PaperOrderStatus.CANCEL_PENDING
    assert order.cancel_arrival_at_ms is None


def test_cancel_arrival_records_arrival_but_keeps_cancel_pending():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    result = exchange.advance_to(1100)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 1
    assert result.processed_events[0].event_type is PaperEventType.CANCEL_ARRIVAL
    assert result.execution_responses == ()
    assert order.status is PaperOrderStatus.CANCEL_PENDING
    assert order.cancel_arrival_at_ms == 1100
    assert order.cancel_effective_at_ms is None


def test_cancel_effective_removes_order_and_returns_cancel_confirmed():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    result = exchange.advance_to(1130)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.CANCEL_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.CANCEL_EFFECTIVE
    assert len(result.execution_responses) == 1

    response = result.execution_responses[0]

    assert response.response_type is ExecutionResponseType.CANCEL_CONFIRMED
    assert response.client_order_id == "paper-000001"
    assert response.exchange_order_id == "paper-exchange-00000001"
    assert response.processed_at_ms == 1130
    assert order.status is PaperOrderStatus.REMOVED
    assert order.cancel_arrival_at_ms == 1100
    assert order.cancel_effective_at_ms == 1130


def test_submit_cancel_rejects_unknown_client_order_id():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    with pytest.raises(ValueError, match="client_order_id does not exist"):
        exchange.submit_cancel(client_order_id="missing-order", arrival_latency_ms=30, effective_latency_ms=60)


def test_submit_cancel_rejects_order_before_arrival():
    # was test_submit_cancel_rejects_order_before_ack: a cancel is valid once the
    # order reached the exchange (fill-before-ACK path); before arrival it is not.
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1039)

    with pytest.raises(ValueError, match="status must be RESTING"):
        exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)


def test_submit_cancel_rejects_second_cancel_while_cancel_pending():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    with pytest.raises(ValueError, match="status must be RESTING"):
        exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)


def test_submit_cancel_rejects_negative_arrival_latency():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    with pytest.raises(ValueError, match="arrival_latency_ms must be a non-negative integer"):
        exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=-1, effective_latency_ms=60)


def test_submit_cancel_rejects_effective_latency_before_arrival_latency():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    with pytest.raises(ValueError, match="effective_latency_ms must be a non-negative integer greater than or equal to arrival_latency_ms"):
        exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=60, effective_latency_ms=30)


def test_submit_cancel_rejects_removed_order():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)
    exchange.advance_to(1130)

    with pytest.raises(ValueError, match="status must be RESTING"):
        exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)


def test_place_arrival_and_ack_same_timestamp_are_processed_in_sequence():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=0, ack_latency_ms=0)

    result = exchange.advance_to(1000)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.PLACE_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.ORDER_ACK
    assert len(result.execution_responses) == 1
    assert order.status is PaperOrderStatus.RESTING
    assert order.arrival_at_ms == 1000
    assert order.acknowledged_at_ms == 1000


def test_cancel_arrival_and_effective_same_timestamp_are_processed_in_sequence():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=0, ack_latency_ms=0)
    exchange.advance_to(1000)
    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=0, effective_latency_ms=0)

    result = exchange.advance_to(1000)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.CANCEL_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.CANCEL_EFFECTIVE
    assert len(result.execution_responses) == 1
    assert result.execution_responses[0].response_type is ExecutionResponseType.CANCEL_CONFIRMED
    assert order.status is PaperOrderStatus.REMOVED
    assert order.cancel_arrival_at_ms == 1000
    assert order.cancel_effective_at_ms == 1000


def test_paper_order_accepts_zero_filled_quantity():
    order = PaperOrder(client_order_id="paper-1", exchange_order_id=None, symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.PENDING_ARRIVAL, submitted_at_ms=1000, arrival_at_ms=None, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=0.0)
    assert order.filled_quantity == 0.0


def test_paper_order_rejects_negative_filled_quantity():
    with pytest.raises(ValueError, match="filled_quantity must be finite and between zero and quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id=None, symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.PENDING_ARRIVAL, submitted_at_ms=1000, arrival_at_ms=None, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=-0.1)


def test_paper_order_rejects_filled_quantity_above_quantity():
    with pytest.raises(ValueError, match="filled_quantity must be finite and between zero and quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id=None, symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.PENDING_ARRIVAL, submitted_at_ms=1000, arrival_at_ms=None, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=1.1)


def test_filled_status_requires_full_quantity():
    with pytest.raises(ValueError, match="FILLED order must have filled_quantity equal to quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.FILLED, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=1070, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=0.5)


def test_pending_arrival_rejects_nonzero_filled_quantity():
    with pytest.raises(ValueError, match="PENDING_ARRIVAL order must have filled_quantity equal to zero"):
        PaperOrder(client_order_id="paper-1", exchange_order_id=None, symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.PENDING_ARRIVAL, submitted_at_ms=1000, arrival_at_ms=None, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=0.5)


def test_resting_rejects_fully_filled_quantity():
    with pytest.raises(ValueError, match="RESTING order must have remaining quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.RESTING, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=1070, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=1.0)


def test_cancel_pending_rejects_fully_filled_quantity():
    with pytest.raises(ValueError, match="CANCEL_PENDING order must have remaining quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.CANCEL_PENDING, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=1070, cancel_submitted_at_ms=1080, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=1.0)


def test_removed_rejects_fully_filled_quantity():
    with pytest.raises(ValueError, match="REMOVED order must have remaining quantity"):
        PaperOrder(client_order_id="paper-1", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.REMOVED, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=1070, cancel_submitted_at_ms=1080, cancel_arrival_at_ms=1100, cancel_effective_at_ms=1130, filled_quantity=1.0)


def test_filled_order_accepts_full_filled_quantity():
    order = PaperOrder(client_order_id="paper-1", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.FILLED, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=1070, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=1.0)
    assert order.status is PaperOrderStatus.FILLED
    assert order.filled_quantity == 1.0


def test_apply_partial_fill_updates_order_and_returns_fill_received():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    response = exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.4, exchange_timestamp_ms=1070)
    order = exchange.get_order("paper-000001")

    assert order.status is PaperOrderStatus.RESTING
    assert order.filled_quantity == 0.4
    assert response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert response.client_order_id == "paper-000001"
    assert response.exchange_order_id == "paper-exchange-00000001"
    assert response.fill_id == "paper-fill-00000001"
    assert response.fill_quantity == 0.4
    assert response.fill_price == 100.0
    assert response.exchange_timestamp_ms == 1070
    assert response.processed_at_ms == 1070


def test_apply_full_fill_moves_order_to_filled_and_handles_float_precision():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=0.3, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    first_response = exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.1, exchange_timestamp_ms=1070)
    second_response = exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.2, exchange_timestamp_ms=1071)
    order = exchange.get_order("paper-000001")

    assert first_response.fill_id == "paper-fill-00000001"
    assert second_response.fill_id == "paper-fill-00000002"
    assert second_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert second_response.fill_quantity == 0.2
    assert second_response.fill_price == 100.0
    assert order.status is PaperOrderStatus.FILLED
    assert order.filled_quantity == 0.3


def test_apply_fill_rejects_unknown_client_order_id():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    with pytest.raises(ValueError, match="client_order_id does not exist in PaperExchange"):
        exchange._apply_fill(client_order_id="missing-order", fill_quantity=0.1, exchange_timestamp_ms=1000)


def test_apply_fill_rejects_order_before_arrival():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)

    with pytest.raises(ValueError, match="only RESTING or CANCEL_PENDING orders can receive fills"):
        exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.1, exchange_timestamp_ms=1000)


def test_apply_fill_rejects_nonpositive_quantity():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    with pytest.raises(ValueError, match="fill_quantity must be finite and positive"):
        exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.0, exchange_timestamp_ms=1070)


def test_apply_fill_rejects_quantity_above_remaining_quantity():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.8, exchange_timestamp_ms=1070)

    with pytest.raises(ValueError, match="fill_quantity cannot exceed remaining quantity"):
        exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.3, exchange_timestamp_ms=1071)


def test_apply_fill_rejects_fill_after_order_is_filled():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange._apply_fill(client_order_id="paper-000001", fill_quantity=1.0, exchange_timestamp_ms=1070)

    with pytest.raises(ValueError, match="only RESTING or CANCEL_PENDING orders can receive fills"):
        exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.1, exchange_timestamp_ms=1071)


def test_full_fill_wins_cancel_race_and_cancel_is_rejected():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    exchange.advance_to(1080)
    fill_response = exchange._apply_fill(client_order_id="paper-000001", fill_quantity=1.0, exchange_timestamp_ms=1080)

    result = exchange.advance_to(1130)
    order = exchange.get_order("paper-000001")

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert order.status is PaperOrderStatus.FILLED
    assert order.filled_quantity == 1.0
    assert order.cancel_submitted_at_ms == 1070
    assert order.cancel_arrival_at_ms == 1100
    assert order.cancel_effective_at_ms is None

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.CANCEL_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.CANCEL_EFFECTIVE

    assert len(result.execution_responses) == 1

    cancel_response = result.execution_responses[0]

    assert cancel_response.response_type is ExecutionResponseType.CANCEL_REJECTED
    assert cancel_response.client_order_id == "paper-000001"
    assert cancel_response.exchange_order_id == "paper-exchange-00000001"
    assert cancel_response.reason == "order_already_filled"


def test_partial_fill_during_cancel_pending_then_cancel_removes_remaining_quantity():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)

    exchange.submit_cancel(client_order_id="paper-000001", arrival_latency_ms=30, effective_latency_ms=60)

    exchange.advance_to(1080)
    fill_response = exchange._apply_fill(client_order_id="paper-000001", fill_quantity=0.4, exchange_timestamp_ms=1080)

    order_after_fill = exchange.get_order("paper-000001")

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert order_after_fill.status is PaperOrderStatus.CANCEL_PENDING
    assert order_after_fill.filled_quantity == 0.4

    result = exchange.advance_to(1130)
    order = exchange.get_order("paper-000001")

    assert order.status is PaperOrderStatus.REMOVED
    assert order.filled_quantity == 0.4
    assert order.cancel_arrival_at_ms == 1100
    assert order.cancel_effective_at_ms == 1130

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.CANCEL_ARRIVAL
    assert result.processed_events[1].event_type is PaperEventType.CANCEL_EFFECTIVE

    assert len(result.execution_responses) == 1

    cancel_response = result.execution_responses[0]

    assert cancel_response.response_type is ExecutionResponseType.CANCEL_CONFIRMED
    assert cancel_response.client_order_id == "paper-000001"
    assert cancel_response.exchange_order_id == "paper-exchange-00000001"


def test_initialize_queue_ahead_for_resting_order():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)

    order = exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=5.0)

    assert order.status is PaperOrderStatus.RESTING
    assert order.queue_ahead_quantity == 5.0
    assert order.filled_quantity == 0.0


def test_aggressive_trade_consumes_queue_ahead_without_filling_order():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=5.0)
    exchange.advance_to(1050)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=2.0, exchange_timestamp_ms=1050)
    response = exchange._apply_aggressive_trade_to_order(client_order_id="paper-000001", trade=trade)
    order = exchange.get_order("paper-000001")

    assert response is None
    assert order.queue_ahead_quantity == 3.0
    assert order.filled_quantity == 0.0
    assert order.status is PaperOrderStatus.RESTING


def test_aggressive_trade_generates_partial_fill_after_consuming_queue():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=2.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1070)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=5.0)
    exchange.advance_to(1080)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=6.0, exchange_timestamp_ms=1080)
    response = exchange._apply_aggressive_trade_to_order(client_order_id="paper-000001", trade=trade)
    order = exchange.get_order("paper-000001")

    assert response is not None
    assert response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert response.fill_quantity == 1.0
    assert response.fill_price == 100.0
    assert response.fill_id == "paper-fill-00000001"

    assert order.queue_ahead_quantity == 0.0
    assert order.filled_quantity == 1.0
    assert order.status is PaperOrderStatus.RESTING


def test_full_fill_before_ack_preserves_filled_status():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=2.0)
    exchange.advance_to(1050)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=3.0, exchange_timestamp_ms=1050)
    fill_response = exchange._apply_aggressive_trade_to_order(client_order_id="paper-000001", trade=trade)

    order_before_ack = exchange.get_order("paper-000001")

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert order_before_ack.status is PaperOrderStatus.FILLED
    assert order_before_ack.acknowledged_at_ms is None

    result = exchange.advance_to(1070)
    order_after_ack = exchange.get_order("paper-000001")

    assert order_after_ack.status is PaperOrderStatus.FILLED
    assert order_after_ack.filled_quantity == 1.0
    assert order_after_ack.acknowledged_at_ms == 1070
    assert len(result.execution_responses) == 1
    assert result.execution_responses[0].response_type is ExecutionResponseType.ORDER_ACCEPTED


def test_process_aggressive_trade_routes_to_matching_order():
    # trade moved 1 ms after the processed arrival/ACK: a direct trade at an already processed ms is now a causality violation
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=2.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.submit_place(client_order_id="paper-000002", symbol="BTC/USDT", side="ASK", price=101.0, quantity=2.0, arrival_latency_ms=40, ack_latency_ms=70)

    exchange.advance_to(1071)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=1.0)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=2.0, exchange_timestamp_ms=1071)
    responses = exchange.process_aggressive_trade(trade)

    bid_order = exchange.get_order("paper-000001")
    ask_order = exchange.get_order("paper-000002")

    assert len(responses) == 1
    assert responses[0].response_type is ExecutionResponseType.FILL_RECEIVED
    assert responses[0].client_order_id == "paper-000001"
    assert responses[0].fill_quantity == 1.0

    assert bid_order.queue_ahead_quantity == 0.0
    assert bid_order.filled_quantity == 1.0
    assert ask_order.filled_quantity == 0.0
    assert ask_order.status is PaperOrderStatus.RESTING


def test_process_aggressive_trade_rejects_overlapping_orders_without_mutating_state():
    # trade moved 1 ms after the processed arrival/ACK: a direct trade at an already processed ms is now a causality violation
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.submit_place(client_order_id="paper-000002", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1071)

    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=2.0)
    exchange._initialize_queue_ahead(client_order_id="paper-000002", queue_ahead_quantity=3.0)

    first_before = exchange.get_order("paper-000001")
    second_before = exchange.get_order("paper-000002")

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=5.0, exchange_timestamp_ms=1071)

    with pytest.raises(ValueError, match="multiple active orders at the same price require a shared queue model"):
        exchange.process_aggressive_trade(trade)

    assert exchange.get_order("paper-000001") == first_before
    assert exchange.get_order("paper-000002") == second_before


def test_market_trade_is_processed_automatically_by_advance_to():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=2.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=1.0)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=2.0, exchange_timestamp_ms=1050)
    queue.schedule(scheduled_at_ms=1050, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)

    result = exchange.advance_to(1070)
    order = exchange.get_order("paper-000001")

    assert result.final_time_ms == 1070
    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.MARKET_TRADE
    assert result.processed_events[1].event_type is PaperEventType.ORDER_ACK

    assert len(result.execution_responses) == 2
    assert result.execution_responses[0].response_type is ExecutionResponseType.FILL_RECEIVED
    assert result.execution_responses[0].fill_quantity == 1.0
    assert result.execution_responses[1].response_type is ExecutionResponseType.ORDER_ACCEPTED

    assert order.status is PaperOrderStatus.RESTING
    assert order.filled_quantity == 1.0
    assert order.queue_ahead_quantity == 0.0


def test_initialized_zero_queue_allows_immediate_fill():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)
    exchange._initialize_queue_ahead(client_order_id="paper-000001", queue_ahead_quantity=0.0)
    exchange.advance_to(1050)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=0.4, exchange_timestamp_ms=1050)
    responses = exchange.process_aggressive_trade(trade)
    order = exchange.get_order("paper-000001")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 0.0
    assert order.filled_quantity == 0.4
    assert order.status is PaperOrderStatus.RESTING
    assert len(responses) == 1
    assert responses[0].response_type is ExecutionResponseType.FILL_RECEIVED


def test_unknown_queue_trade_is_recorded_as_unmodeled_without_mutating_order():
    # trade moved 1 ms after the processed arrival/ACK: a direct trade at an already processed ms is now a causality violation
    # was test_unknown_queue_rejects_trade_without_mutating_order: an unknown
    # queue no longer stops the simulation; the trade is skipped and recorded.
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1041)

    order_before = exchange.get_order("paper-000001")
    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=0.4, exchange_timestamp_ms=1041)

    responses = exchange.process_aggressive_trade(trade)
    unmodeled = exchange.unmodeled_fill_opportunities()

    assert responses == ()
    assert exchange.get_order("paper-000001") == order_before
    assert len(unmodeled) == 1
    assert unmodeled[0].client_order_id == "paper-000001"
    assert unmodeled[0].trade == trade
    assert unmodeled[0].available_quantity == 0.4
    assert unmodeled[0].reason == "unknown_queue"


def test_invalid_market_trade_does_not_consume_event_or_advance_clock():
    # invalid cause changed from "unknown queue" (now recorded as unmodeled) to
    # two orders at the same price, which still has no shared queue model.
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.submit_place(client_order_id="paper-000002", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)
    exchange.advance_to(1040)

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=1.0, exchange_timestamp_ms=1050)
    scheduled_event = queue.schedule(scheduled_at_ms=1050, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)

    first_before = exchange.get_order("paper-000001")
    second_before = exchange.get_order("paper-000002")

    with pytest.raises(ValueError, match="multiple active orders at the same price require a shared queue model"):
        exchange.advance_to(1060)

    assert clock.now_ms() == 1040
    assert queue.peek_next() == scheduled_event
    assert exchange.get_order("paper-000001") == first_before
    assert exchange.get_order("paper-000002") == second_before


def test_book_update_is_processed_automatically_by_advance_to():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1040)
    queue.schedule(scheduled_at_ms=1040, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)

    result = exchange.advance_to(1040)
    stored_level = exchange._book_state.get_level("BTC/USDT", "BID", 100.0)

    assert result.final_time_ms == 1040
    assert len(result.processed_events) == 1
    assert result.processed_events[0].event_type is PaperEventType.BOOK_UPDATE
    assert result.execution_responses == ()
    assert stored_level == update
    assert stored_level.displayed_quantity == 5.0


def test_place_arrival_initializes_queue_from_book():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=40, ack_latency_ms=70)

    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1030)
    queue.schedule(scheduled_at_ms=1030, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)

    result = exchange.advance_to(1040)
    order = exchange.get_order("paper-000001")

    assert len(result.processed_events) == 2
    assert result.processed_events[0].event_type is PaperEventType.BOOK_UPDATE
    assert result.processed_events[1].event_type is PaperEventType.PLACE_ARRIVAL

    assert order.status is PaperOrderStatus.RESTING
    assert order.arrival_at_ms == 1040
    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 5.0
    assert order.filled_quantity == 0.0


def test_book_to_fill_automatic_execution_pipeline():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01})

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=2.0, arrival_latency_ms=40, ack_latency_ms=70)

    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1030)
    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=6.0, exchange_timestamp_ms=1050)

    queue.schedule(scheduled_at_ms=1030, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)
    queue.schedule(scheduled_at_ms=1050, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)

    result = exchange.advance_to(1070)
    order = exchange.get_order("paper-000001")

    assert [event.event_type for event in result.processed_events] == [PaperEventType.BOOK_UPDATE, PaperEventType.PLACE_ARRIVAL, PaperEventType.MARKET_TRADE, PaperEventType.ORDER_ACK]
    assert len(result.execution_responses) == 2
    assert result.execution_responses[0].response_type is ExecutionResponseType.FILL_RECEIVED
    assert result.execution_responses[0].fill_quantity == 1.0
    assert result.execution_responses[1].response_type is ExecutionResponseType.ORDER_ACCEPTED

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 0.0
    assert order.filled_quantity == 1.0
    assert order.status is PaperOrderStatus.RESTING


def test_book_state_tracks_reception_timestamp():
    book = PaperBookState()
    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1020)

    book.apply_update(update, received_at_ms=1030)

    assert book.get_level("BTC/USDT", "BID", 100.0) == update
    assert book.get_received_at_ms("BTC/USDT", "BID", 100.0) == 1030


def test_place_arrival_rejects_stale_book_for_queue_initialization():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01}, max_book_age_ms=20)

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=60, ack_latency_ms=80)

    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1010)
    queue.schedule(scheduled_at_ms=1010, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)

    exchange.advance_to(1060)
    order = exchange.get_order("paper-000001")

    assert order.status is PaperOrderStatus.RESTING
    assert order.arrival_at_ms == 1060
    assert order.queue_initialized is False
    assert order.queue_ahead_quantity == 0.0
    assert order.filled_quantity == 0.0


def test_place_arrival_accepts_book_exactly_at_max_age():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01}, max_book_age_ms=50)

    exchange.submit_place(client_order_id="paper-000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, arrival_latency_ms=60, ack_latency_ms=80)

    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1010)
    queue.schedule(scheduled_at_ms=1010, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)

    exchange.advance_to(1060)
    order = exchange.get_order("paper-000001")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 5.0


def test_paper_exchange_rejects_invalid_max_book_age_ms():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()

    with pytest.raises(ValueError, match="max_book_age_ms must be a non-negative integer"):
        PaperExchange(clock, queue, amount_steps={"BTC/USDT": 0.01}, max_book_age_ms=-1)