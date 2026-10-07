"""Interrupted mutating batches must obey the existing Paper fail-stop contract."""

from unittest.mock import patch

import pytest

from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType
from paper_execution.paper_tests import test_paper_exchange_fixes as fixtures


def _context():
    clock, queue, exchange = fixtures.make_exchange()
    fixtures.schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    fixtures.place(exchange, "interrupted", "BID", 100.0, 1.0)
    return clock, queue, exchange


def _assert_invalid(exchange, interruption, caught):
    assert caught.value is interruption
    assert exchange.current_time_ms == 1050
    assert exchange.get_order("interrupted").filled_quantity == 1.0
    assert exchange.failed is True
    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.advance_to(1070)


def test_advance_interrupt_after_fill_invalidates_partial_batch():
    for interruption in (KeyboardInterrupt("after fill"), SystemExit("after fill")):
        clock, queue, exchange = _context()
        fixtures.schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)
        original = exchange._process_event

        def process(event):
            responses = original(event)
            if event.event_type is PaperEventType.MARKET_TRADE:
                raise interruption
            return responses

        # Real EventQueue ordering and matching run before failure injection.
        with patch.object(exchange, "_process_event", side_effect=process), \
                pytest.raises(type(interruption)) as caught:
            exchange.advance_to(1070)
        _assert_invalid(exchange, interruption, caught)


def test_direct_trade_interrupt_after_fill_invalidates_run():
    for interruption in (KeyboardInterrupt("after trade"), SystemExit("after trade")):
        _, _, exchange = _context()
        exchange.advance_to(1050)
        original = exchange._process_aggressive_trade
        trade = AggressiveTradeEvent(fixtures.SYMBOL, "SELL", 100.0, 1.0, 1050, "interrupt-trade")

        def process(event):
            original(event)
            raise interruption

        # The public direct-trade API still enforces its exchange clock/priority.
        with patch.object(exchange, "_process_aggressive_trade", side_effect=process), \
                pytest.raises(type(interruption)) as caught:
            exchange.process_aggressive_trade(trade)
        _assert_invalid(exchange, interruption, caught)
