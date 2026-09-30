import pytest

from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_models import PaperEventType, AggressiveTradeEvent, BookLevelUpdate


def test_empty_queue_returns_none():
    queue = EventQueue()

    assert queue.peek_next() is None
    assert queue.pop_next() is None


def test_schedule_returns_created_event():
    queue = EventQueue()

    event = queue.schedule(
        scheduled_at_ms=1100,
        event_type=PaperEventType.PLACE_ARRIVAL,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    assert event.scheduled_at_ms == 1100
    assert event.sequence_id == 1
    assert event.event_type is PaperEventType.PLACE_ARRIVAL
    assert event.client_order_id == "paper-000001"


def test_events_are_ordered_by_timestamp():
    queue = EventQueue()

    queue.schedule(
        scheduled_at_ms=1200,
        event_type=PaperEventType.ORDER_ACK,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    queue.schedule(
        scheduled_at_ms=1100,
        event_type=PaperEventType.PLACE_ARRIVAL,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    first = queue.pop_next()
    second = queue.pop_next()

    assert first.scheduled_at_ms == 1100
    assert second.scheduled_at_ms == 1200


def test_same_timestamp_uses_sequence_id_order():
    queue = EventQueue()

    first_created = queue.schedule(
        scheduled_at_ms=1100,
        event_type=PaperEventType.PLACE_ARRIVAL,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    second_created = queue.schedule(
        scheduled_at_ms=1100,
        event_type=PaperEventType.ORDER_ACK,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    first_popped = queue.pop_next()
    second_popped = queue.pop_next()

    assert first_created.sequence_id == 1
    assert second_created.sequence_id == 2

    assert first_popped == first_created
    assert second_popped == second_created


def test_peek_does_not_remove_event():
    queue = EventQueue()

    event = queue.schedule(
        scheduled_at_ms=1100,
        event_type=PaperEventType.PLACE_ARRIVAL,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    peeked = queue.peek_next()
    popped = queue.pop_next()

    assert peeked == event
    assert popped == event
    assert queue.peek_next() is None


def test_schedule_rejects_event_in_the_past():
    queue = EventQueue()

    with pytest.raises(ValueError):
        queue.schedule(
            scheduled_at_ms=999,
            event_type=PaperEventType.PLACE_ARRIVAL,
            client_order_id="paper-000001",
            current_time_ms=1000,
        )


def test_schedule_accepts_event_at_current_time():
    queue = EventQueue()

    event = queue.schedule(
        scheduled_at_ms=1000,
        event_type=PaperEventType.PLACE_ARRIVAL,
        client_order_id="paper-000001",
        current_time_ms=1000,
    )

    assert event.scheduled_at_ms == 1000


def test_event_queue_schedules_market_trade_with_payload():
    queue = EventQueue()

    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=3.0, exchange_timestamp_ms=1060)

    event = queue.schedule(scheduled_at_ms=1060, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=1000, trade=trade)

    assert event.event_type is PaperEventType.MARKET_TRADE
    assert event.trade == trade
    assert event.client_order_id is None
    assert event.scheduled_at_ms == 1060
    assert event.sequence_id == 1
    assert queue.peek_next() == event


def test_event_queue_schedules_book_update_with_payload():
    queue = EventQueue()
    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1040)

    event = queue.schedule(scheduled_at_ms=1040, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=1000, book_update=update)

    assert event.event_type is PaperEventType.BOOK_UPDATE
    assert event.book_update == update
    assert event.client_order_id is None
    assert event.trade is None
    assert event.scheduled_at_ms == 1040
    assert event.sequence_id == 1
    assert queue.peek_next() == event