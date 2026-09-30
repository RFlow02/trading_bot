"""Fill correctness regressions from the e808617 freeze audit.

Loops deliberately work with both pytest and the repository's function runner.
"""
from decimal import Decimal

import pytest

from oms.oms_files.execution_response_handler import apply_execution_response
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperOrderStatus
from paper_execution.paper_tests.test_paper_exchange_fixes import (
    SYMBOL, fills, grid_exchange, place, schedule_book, schedule_top, schedule_trade,
)


def test_same_ms_contradiction_is_unknown_in_both_insertion_orders_and_sides():
    for side, taker, better_price in (("BID", "SELL", 100.5), ("ASK", "BUY", 99.5)):
        for top_first in (False, True):
            clock, queue, exchange = grid_exchange()
            schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
            place(exchange, "resting", side, 100.0, 1.0)
            exchange.advance_to(1040)
            assert exchange.get_order("resting").queue_initialized
            if top_first:
                schedule_top(queue, clock, 1045, 99.0, 101.0, 1045)
            schedule_book(queue, clock, 1045, side, better_price, 5.0, 1045)
            if not top_first:
                schedule_top(queue, clock, 1045, 99.0, 101.0, 1045)
            exchange.advance_to(1045)
            assert not exchange.get_order("resting").queue_initialized
            schedule_trade(queue, clock, 1050, taker, 100.0, 1.0, 1050)
            result = exchange.advance_to(1060)
            assert fills(result) == []
            assert exchange.get_order("resting").filled_quantity == 0.0
            assert len(exchange.unmodeled_fill_opportunities()) == 1


def test_zero_level_restores_unknown_queue_for_resting_and_new_orders():
    for side, taker, bid, ask in (("BID", "SELL", 100.0, 101.0), ("ASK", "BUY", 99.0, 100.0)):
        for arrival_ms in (1040, 1047):
            clock, queue, exchange = grid_exchange()
            exchange.submit_place("order", SYMBOL, side, 100.0, 1.0, arrival_ms - 1000, 70)
            schedule_book(queue, clock, 1045, side, 100.0, 0.0, 1045)
            schedule_top(queue, clock, 1046, bid, ask, 1046)
            exchange.advance_to(1047)
            assert exchange.get_order("order").queue_initialized
            assert exchange.get_order("order").queue_ahead_quantity == 0.0
            schedule_trade(queue, clock, 1050, taker, 100.0, 1.0, 1050)
            assert fills(exchange.advance_to(1060)) == [("order", 1.0)]


def test_zero_level_restores_queue_after_a_crossing_top():
    for side, taker, crossing_bid, crossing_ask in (
        ("BID", "SELL", 99.0, 100.0), ("ASK", "BUY", 100.0, 101.0)
    ):
        clock, queue, exchange = grid_exchange()
        schedule_book(queue, clock, 1010, side, 100.0, 0.0, 1010)
        place(exchange, "order", side, 100.0, 1.0)
        schedule_top(queue, clock, 1045, crossing_bid, crossing_ask, 1045)
        exchange.advance_to(1045)
        assert not exchange.get_order("order").queue_initialized
        schedule_book(queue, clock, 1046, side, 100.0, 0.0, 1046)
        schedule_trade(queue, clock, 1050, taker, 100.0, 1.0, 1050)
        assert fills(exchange.advance_to(1060)) == [("order", 1.0)]


def test_positive_snapshot_does_not_invent_an_unknown_fifo_position():
    for side in ("BID", "ASK"):
        clock, queue, exchange = grid_exchange()
        place(exchange, "order", side, 100.0, 1.0)
        schedule_book(queue, clock, 1045, side, 100.0, 5.0, 1045)
        exchange.advance_to(1045)
        assert not exchange.get_order("order").queue_initialized


def test_a_missing_lot_is_not_created_by_completion_tolerance():
    for side, taker in (("BID", "SELL"), ("ASK", "BUY")):
        for step, original, partial, remainder in (
            (1.0, 1e12, 999999999999.0, 1.0),
            (1e-13, 1.0, 0.9999999999995, 5e-13),
        ):
            clock, queue, exchange = grid_exchange(step)
            schedule_book(queue, clock, 1010, side, 100.0, 0.0, 1010)
            place(exchange, "order", side, 100.0, original)
            schedule_trade(queue, clock, 1050, taker, 100.0, partial, 1050)
            result = exchange.advance_to(1050)
            assert fills(result) == [("order", partial)]
            assert exchange.get_order("order").status is PaperOrderStatus.RESTING
            assert exchange.get_order("order").filled_quantity == partial
            schedule_trade(queue, clock, 1051, taker, 100.0, remainder, 1051)
            assert fills(exchange.advance_to(1060)) == [("order", remainder)]
            assert exchange.get_order("order").status is PaperOrderStatus.FILLED


def _store_for_order(side, quantity):
    store = OrderStore()
    store.add(OrderState("order", None, SYMBOL, side, 100.0, quantity, 0.0,
                         OrderStatus.PENDING_NEW, False, 1000, 1000))
    return store


def test_unrepresentable_remainder_stops_before_an_invalid_fill_is_reported():
    for side, taker in (("BID", "SELL"), ("ASK", "BUY")):
        for step, original, first in ((1e-17, 1.0, 1e-17), (0.07, 7e14, 0.07)):
            clock, queue, exchange = grid_exchange(step)
            store = _store_for_order(side, original)
            place(exchange, "order", side, 100.0, original)
            schedule_book(queue, clock, 1010, side, 100.0, 0.0, 1010)
            schedule_trade(queue, clock, 1050, taker, 100.0, first, 1050)
            fill_ids = frozenset()
            for response in exchange.advance_to(1070).execution_responses:
                fill_ids = apply_execution_response(response, store, fill_ids).processed_fill_ids
            assert store.get_by_client_id("order").filled_quantity == first
            clock.advance_to(1071)
            with pytest.raises(ValueError, match="represented exactly"):
                exchange.process_aggressive_trade(AggressiveTradeEvent(SYMBOL, taker, 100.0, original, 1071))
            assert exchange.failed
            assert exchange.get_order("order").filled_quantity == first
            assert exchange.get_order("order").status is PaperOrderStatus.RESTING
            assert store.get_by_client_id("order").status is OrderStatus.PARTIAL
            for mutate in (
                lambda: exchange.advance_to(1080),
                lambda: place(exchange, "new", side, 100.0, original),
                lambda: exchange.submit_cancel("order", 1, 2),
                lambda: exchange.process_aggressive_trade(AggressiveTradeEvent(SYMBOL, taker, 100.0, first, 1071)),
            ):
                with pytest.raises(RuntimeError, match="run is invalid"):
                    mutate()


def test_unrepresentable_cumulative_fill_is_rejected_by_paper_and_oms():
    from oms.oms_files.order_state_machine import apply_fill

    clock, queue, exchange = grid_exchange(1e-17)
    place(exchange, "order", "BID", 100.0, 1.0)
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1e-17, 1050)
    schedule_trade(queue, clock, 1051, "SELL", 100.0, 0.1, 1051)
    exchange.advance_to(1050)
    with pytest.raises(ValueError, match="represented exactly"):
        exchange.advance_to(1060)
    assert exchange.failed
    assert exchange.get_order("order").filled_quantity == 1e-17
    order = OrderState("order", "ex", SYMBOL, "BID", 100.0, 1.0, 1e-17,
                       OrderStatus.PARTIAL, False, 1000, 1000)
    with pytest.raises(ValueError, match="represented exactly"):
        apply_fill(order, 0.1, 1001)
    assert order.filled_quantity == 1e-17


def test_tiny_lot_is_not_lost_to_the_decimal_context_precision():
    clock, queue, exchange = grid_exchange(1e-300)
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "order", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1e-300, 1050)
    exchange.advance_to(1050)
    schedule_trade(queue, clock, 1051, "SELL", 100.0, 1.0, 1051)
    with pytest.raises(ValueError, match="represented exactly"):
        exchange.advance_to(1060)
    assert exchange.get_order("order").filled_quantity == 1e-300
    assert exchange.get_order("order").status is PaperOrderStatus.RESTING


def test_long_decimal_and_tiny_supported_sequences_complete_in_paper_and_oms():
    for side, taker in (("BID", "SELL"), ("ASK", "BUY")):
        for step, original, parts in (
            (1e-12, 1.0, (0.123456789012, 0.222222222222, 0.654320988766)),
            (1e-302, 1e-300, (1e-302, 9.9e-301)),
        ):
            clock, queue, exchange = grid_exchange(step)
            store = _store_for_order(side, original)
            schedule_book(queue, clock, 1010, side, 100.0, 0.0, 1010)
            place(exchange, "order", side, 100.0, original)
            for offset, quantity in enumerate(parts):
                schedule_trade(queue, clock, 1050 + offset, taker, 100.0, quantity, 1050 + offset)
            result = exchange.advance_to(1070)
            assert [q for _, q in fills(result)] == list(parts)
            fill_ids = frozenset()
            for response in result.execution_responses:
                fill_ids = apply_execution_response(response, store, fill_ids).processed_fill_ids
            assert exchange.get_order("order").status is PaperOrderStatus.FILLED
            assert store.get_by_client_id("order").status is OrderStatus.FILLED
            assert store.get_by_client_id("order").filled_quantity == original


def test_amount_steps_is_required_and_validated():
    for mapping in (None, {}, [], {SYMBOL: None}, {SYMBOL: True}, {SYMBOL: 0.0},
                    {SYMBOL: float("nan")}, {SYMBOL: float("inf")}, {" BTC/USDT": 0.01}):
        with pytest.raises(ValueError, match="amount_steps"):
            PaperExchange(SimulatedClock(1000), EventQueue(), amount_steps=mapping)


def test_unconfigured_order_symbol_is_rejected_without_scheduling():
    clock = SimulatedClock(1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={"ETH/USDT": 0.01})
    with pytest.raises(ValueError, match="not configured"):
        place(exchange, "order", "BID", 100.0, 0.305)
    assert exchange.get_order("order") is None
    assert queue.peek_next() is None


def test_unconfigured_market_symbols_are_rejected_before_processing():
    for event_kind in ("book", "top", "trade"):
        clock = SimulatedClock(1000)
        queue = EventQueue()
        exchange = PaperExchange(clock, queue, amount_steps={"ETH/USDT": 0.01})
        if event_kind == "book":
            event = schedule_book(queue, clock, 1010, "BID", 100.0, 0.3, 1010)
        elif event_kind == "top":
            event = schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
        else:
            event = schedule_trade(queue, clock, 1010, "SELL", 100.0, 0.3, 1010)
        with pytest.raises(ValueError, match="not configured"):
            exchange.advance_to(1020)
        assert exchange.failed
        assert clock.now_ms() == 1000
        assert queue.peek_next() == event


def test_paper_uses_the_oms_execution_constraint_amount_step():
    from oms.oms_files.order_normalizer import ExecutionConstraints
    from quote_engine.quote_files.quote_engine import InstrumentConstraints

    constraints = ExecutionConstraints(InstrumentConstraints(0.01, 0.0), 0.07, 0.0)
    clock, queue, exchange = grid_exchange(constraints.amount_step)
    place(exchange, "valid", "BID", 100.0, 0.21)
    with pytest.raises(ValueError, match="not a multiple"):
        place(exchange, "off-grid", "ASK", 101.0, 0.20)


def test_shared_quantity_helpers_do_not_round_away_lots():
    from common.quantities import add_quantities, fill_completes, quantity_to_float

    original = Decimal("1")
    tiny = Decimal("1e-300")
    remaining = add_quantities(original, tiny.copy_negate())
    assert remaining != original
    assert add_quantities(remaining, tiny) == original
    assert not fill_completes(remaining, 1.0)
    with pytest.raises(ValueError, match="represented exactly"):
        quantity_to_float(remaining)
    assert quantity_to_float(Decimal("0.3")) == 0.3


def test_original_long_decimal_input_is_rejected_before_a_fill():
    clock, queue, exchange = grid_exchange(1e-18)
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "order", "BID", 100.0, 1.0)
    exchange.advance_to(1045)
    event = schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.12345678901234568, 1050)
    with pytest.raises(ValueError, match="15 significant digits"):
        exchange.advance_to(1060)
    assert exchange.failed
    assert exchange.get_order("order").filled_quantity == 0.0
    assert queue.peek_next() == event
