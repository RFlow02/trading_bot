import pytest

from paper_execution.paper_files.paper_models import (
    PaperOrder,
    PaperOrderStatus,
    AggressiveTradeEvent,
    PaperEventType,
    ScheduledEvent,
    BookLevelUpdate,
)


def test_pending_arrival_valid():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
        status=PaperOrderStatus.PENDING_ARRIVAL,
        submitted_at_ms=1000,
        arrival_at_ms=None,
        acknowledged_at_ms=None,
        cancel_submitted_at_ms=None,
        cancel_arrival_at_ms=None,
        cancel_effective_at_ms=None,
    )

    assert order.status is PaperOrderStatus.PENDING_ARRIVAL


def test_pending_arrival_rejects_arrival_timestamp():
    with pytest.raises(ValueError):
        PaperOrder(
            client_order_id="paper-000001",
            exchange_order_id=None,
            symbol="BTC/USDT",
            side="BID",
            price=100.0,
            quantity=1.0,
            status=PaperOrderStatus.PENDING_ARRIVAL,
            submitted_at_ms=1000,
            arrival_at_ms=1040,
            acknowledged_at_ms=None,
            cancel_submitted_at_ms=None,
            cancel_arrival_at_ms=None,
            cancel_effective_at_ms=None,
        )


def test_resting_valid_before_ack():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id="exchange-001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
        status=PaperOrderStatus.RESTING,
        submitted_at_ms=1000,
        arrival_at_ms=1040,
        acknowledged_at_ms=None,
        cancel_submitted_at_ms=None,
        cancel_arrival_at_ms=None,
        cancel_effective_at_ms=None,
    )

    assert order.status is PaperOrderStatus.RESTING
    assert order.acknowledged_at_ms is None


def test_resting_rejects_missing_exchange_order_id():
    with pytest.raises(ValueError):
        PaperOrder(
            client_order_id="paper-000001",
            exchange_order_id=None,
            symbol="BTC/USDT",
            side="BID",
            price=100.0,
            quantity=1.0,
            status=PaperOrderStatus.RESTING,
            submitted_at_ms=1000,
            arrival_at_ms=1040,
            acknowledged_at_ms=None,
            cancel_submitted_at_ms=None,
            cancel_arrival_at_ms=None,
            cancel_effective_at_ms=None,
        )


def test_cancel_pending_valid_before_cancel_arrival():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id="exchange-001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
        status=PaperOrderStatus.CANCEL_PENDING,
        submitted_at_ms=1000,
        arrival_at_ms=1040,
        acknowledged_at_ms=1070,
        cancel_submitted_at_ms=1500,
        cancel_arrival_at_ms=None,
        cancel_effective_at_ms=None,
    )

    assert order.status is PaperOrderStatus.CANCEL_PENDING
    assert order.cancel_arrival_at_ms is None


def test_cancel_pending_valid_after_cancel_arrival():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id="exchange-001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
        status=PaperOrderStatus.CANCEL_PENDING,
        submitted_at_ms=1000,
        arrival_at_ms=1040,
        acknowledged_at_ms=1070,
        cancel_submitted_at_ms=1500,
        cancel_arrival_at_ms=1540,
        cancel_effective_at_ms=None,
    )

    assert order.cancel_arrival_at_ms == 1540


def test_removed_valid():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id="exchange-001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
        status=PaperOrderStatus.REMOVED,
        submitted_at_ms=1000,
        arrival_at_ms=1040,
        acknowledged_at_ms=1070,
        cancel_submitted_at_ms=1500,
        cancel_arrival_at_ms=1540,
        cancel_effective_at_ms=1580,
    )

    assert order.status is PaperOrderStatus.REMOVED


def test_rejects_ack_before_arrival():
    with pytest.raises(ValueError):
        PaperOrder(
            client_order_id="paper-000001",
            exchange_order_id="exchange-001",
            symbol="BTC/USDT",
            side="BID",
            price=100.0,
            quantity=1.0,
            status=PaperOrderStatus.RESTING,
            submitted_at_ms=1000,
            arrival_at_ms=1040,
            acknowledged_at_ms=1030,
            cancel_submitted_at_ms=None,
            cancel_arrival_at_ms=None,
            cancel_effective_at_ms=None,
        )


def test_rejects_cancel_before_arrival():
    # was test_rejects_cancel_before_ack: the exchange knows the order from its
    # arrival, so the invariant is now "no cancel before arrival".
    with pytest.raises(ValueError, match="cancel_submitted_at_ms cannot be before arrival_at_ms"):
        PaperOrder(
            client_order_id="paper-000001",
            exchange_order_id="exchange-001",
            symbol="BTC/USDT",
            side="ASK",
            price=101.0,
            quantity=1.0,
            status=PaperOrderStatus.CANCEL_PENDING,
            submitted_at_ms=1000,
            arrival_at_ms=1040,
            acknowledged_at_ms=1070,
            cancel_submitted_at_ms=1030,
            cancel_arrival_at_ms=None,
            cancel_effective_at_ms=None,
        )


def test_accepts_cancel_after_arrival_before_ack():
    order = PaperOrder(
        client_order_id="paper-000001",
        exchange_order_id="exchange-001",
        symbol="BTC/USDT",
        side="ASK",
        price=101.0,
        quantity=1.0,
        status=PaperOrderStatus.CANCEL_PENDING,
        submitted_at_ms=1000,
        arrival_at_ms=1040,
        acknowledged_at_ms=1070,
        cancel_submitted_at_ms=1060,
        cancel_arrival_at_ms=None,
        cancel_effective_at_ms=None,
    )

    assert order.cancel_submitted_at_ms == 1060


def test_rejects_cancel_effective_before_cancel_arrival():
    with pytest.raises(ValueError):
        PaperOrder(
            client_order_id="paper-000001",
            exchange_order_id="exchange-001",
            symbol="BTC/USDT",
            side="ASK",
            price=101.0,
            quantity=1.0,
            status=PaperOrderStatus.REMOVED,
            submitted_at_ms=1000,
            arrival_at_ms=1040,
            acknowledged_at_ms=1070,
            cancel_submitted_at_ms=1500,
            cancel_arrival_at_ms=1580,
            cancel_effective_at_ms=1540,
        )


def test_paper_order_accepts_nonnegative_queue_ahead_quantity():
    order = PaperOrder(client_order_id="paper-000001", exchange_order_id="paper-exchange-00000001", symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.RESTING, submitted_at_ms=1000, arrival_at_ms=1040, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=0.0, queue_ahead_quantity=3.5, queue_initialized=True)

    assert order.queue_ahead_quantity == 3.5


def test_paper_order_rejects_negative_queue_ahead_quantity():
    with pytest.raises(ValueError, match="queue_ahead_quantity must be finite and non-negative"):
        PaperOrder(client_order_id="paper-000001", exchange_order_id=None, symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0, status=PaperOrderStatus.PENDING_ARRIVAL, submitted_at_ms=1000, arrival_at_ms=None, acknowledged_at_ms=None, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None, filled_quantity=0.0, queue_ahead_quantity=-0.1)



def test_scheduled_market_trade_event_valid():
    trade = AggressiveTradeEvent(symbol="BTC/USDT", taker_side="SELL", price=100.0, quantity=3.0, exchange_timestamp_ms=1050)
    event = ScheduledEvent(scheduled_at_ms=1050, sequence_id=1, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, trade=trade)

    assert event.event_type is PaperEventType.MARKET_TRADE
    assert event.trade == trade
    assert event.client_order_id is None


def test_scheduled_market_trade_requires_payload():
    with pytest.raises(ValueError, match="MARKET_TRADE requires AggressiveTradeEvent"):
        ScheduledEvent(scheduled_at_ms=1050, sequence_id=1, event_type=PaperEventType.MARKET_TRADE, client_order_id=None)


def test_book_level_update_valid():
    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1030)

    assert update.side == "BID"
    assert update.price == 100.0
    assert update.displayed_quantity == 5.0


def test_book_level_update_rejects_negative_quantity():
    with pytest.raises(ValueError, match="displayed_quantity must be finite and non-negative"):
        BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=-1.0, exchange_timestamp_ms=1030)


def test_scheduled_book_update_event_valid():
    update = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1040)
    event = ScheduledEvent(scheduled_at_ms=1040, sequence_id=1, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, book_update=update)

    assert event.event_type is PaperEventType.BOOK_UPDATE
    assert event.book_update == update
    assert event.client_order_id is None
    assert event.trade is None


def test_scheduled_book_update_requires_payload():
    with pytest.raises(ValueError, match="BOOK_UPDATE requires BookLevelUpdate"):
        ScheduledEvent(scheduled_at_ms=1040, sequence_id=1, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None)