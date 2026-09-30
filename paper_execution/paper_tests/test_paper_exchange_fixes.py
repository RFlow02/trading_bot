"""Regression tests for the PaperExchange microstructure fixes.

Each group names the fix it pins. Payload classes that did not exist before
the fixes are imported inside the helpers, so every test fails on its own.
"""
import pytest

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
    PaperOrderStatus,
)
from oms.oms_files.execution_response import ExecutionResponseType

SYMBOL = "BTC/USDT"


def make_exchange(max_book_age_ms: int = 1000):
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    return clock, queue, PaperExchange(clock, queue, max_book_age_ms=max_book_age_ms, amount_steps={SYMBOL: 1e-15, "ETH/USDT": 1e-15})


def schedule_book(queue, clock, at_ms, side, price, quantity, exchange_ms):
    update = BookLevelUpdate(symbol=SYMBOL, side=side, price=price, displayed_quantity=quantity, exchange_timestamp_ms=exchange_ms)
    return queue.schedule(scheduled_at_ms=at_ms, event_type=PaperEventType.BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), book_update=update)


def schedule_trade(queue, clock, at_ms, taker_side, price, quantity, exchange_ms):
    trade = AggressiveTradeEvent(symbol=SYMBOL, taker_side=taker_side, price=price, quantity=quantity, exchange_timestamp_ms=exchange_ms)
    return queue.schedule(scheduled_at_ms=at_ms, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)


def schedule_top(queue, clock, at_ms, best_bid, best_ask, exchange_ms):
    from paper_execution.paper_files.paper_models import TopOfBookUpdate

    top = TopOfBookUpdate(symbol=SYMBOL, best_bid=best_bid, best_ask=best_ask, exchange_timestamp_ms=exchange_ms)
    return queue.schedule(scheduled_at_ms=at_ms, event_type=PaperEventType.TOP_OF_BOOK_UPDATE, client_order_id=None, current_time_ms=clock.now_ms(), top_of_book=top)


def place(exchange, client_order_id, side, price, quantity):
    # arrival at +40 ms, ack at +70 ms from the current time
    return exchange.submit_place(client_order_id=client_order_id, symbol=SYMBOL, side=side, price=price, quantity=quantity, arrival_latency_ms=40, ack_latency_ms=70)


def fills(result):
    return [(r.client_order_id, r.fill_quantity) for r in result.execution_responses if r.response_type is ExecutionResponseType.FILL_RECEIVED]


# --- 1. trades through our price ------------------------------------------------

def test_sell_through_our_bid_fills_it():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 99.0, 50.0, 1050)

    result = exchange.advance_to(1060)
    order = exchange.get_order("bid")

    assert fills(result) == [("bid", 1.0)]
    assert order.status is PaperOrderStatus.FILLED
    assert order.queue_ahead_quantity == 0.0


def test_buy_through_our_ask_fills_it_up_to_trade_quantity():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "ASK", 101.0, 5.0, 1010)
    place(exchange, "ask", "ASK", 101.0, 1.0)
    schedule_trade(queue, clock, 1050, "BUY", 102.0, 0.4, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("ask", 0.4)]
    assert exchange.get_order("ask").status is PaperOrderStatus.RESTING


def test_crossing_trade_is_shared_best_price_first():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_book(queue, clock, 1010, "BID", 99.5, 5.0, 1010)
    place(exchange, "far", "BID", 99.5, 1.0)
    place(exchange, "near", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 99.0, 1.5, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("near", 1.0), ("far", 0.5)]


def test_order_at_trade_price_gets_only_the_leftover():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_book(queue, clock, 1010, "BID", 99.0, 0.0, 1010)
    place(exchange, "crossed", "BID", 100.0, 1.0)
    place(exchange, "at_price", "BID", 99.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 99.0, 1.5, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("crossed", 1.0), ("at_price", 0.5)]


def test_crossing_trade_fills_order_with_unknown_queue():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 99.0, 2.0, 1050)

    result = exchange.advance_to(1060)
    order = exchange.get_order("bid")

    assert fills(result) == [("bid", 1.0)]
    assert order.queue_initialized is True


# --- 2. new levels inside the spread ------------------------------------------------

def test_new_level_strictly_inside_fresh_spread_has_empty_queue():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.4, 1050)

    result = exchange.advance_to(1060)
    order = exchange.get_order("bid")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 0.0
    assert fills(result) == [("bid", 0.4)]


def test_stale_top_of_book_does_not_make_level_empty():
    clock, queue, exchange = make_exchange(max_book_age_ms=20)
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_price_equal_to_best_bid_without_level_stays_unknown():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 100.0, 101.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_order_crossing_the_spread_at_arrival_stays_unknown():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 100.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_same_ms_top_and_contradicting_level_make_the_level_unknown():
    # was test_fresh_level_takes_precedence_over_top_of_book: at the same exchange
    # ms a top saying "empty" and a level showing 3 contradict each other, and
    # ambiguity is UNKNOWN (agreed rule), not the level's size.
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    schedule_book(queue, clock, 1010, "BID", 100.0, 3.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_level_newer_than_top_takes_precedence():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    schedule_book(queue, clock, 1020, "BID", 100.0, 3.0, 1020)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_ahead_quantity == 3.0


def test_top_of_book_rejects_crossed_book():
    from paper_execution.paper_files.paper_models import TopOfBookUpdate

    with pytest.raises(ValueError, match="best_bid must be below best_ask"):
        TopOfBookUpdate(symbol=SYMBOL, best_bid=101.0, best_ask=100.0, exchange_timestamp_ms=1)


def test_top_of_book_event_requires_payload():
    from paper_execution.paper_files.paper_models import ScheduledEvent

    with pytest.raises(ValueError, match="TOP_OF_BOOK_UPDATE requires TopOfBookUpdate"):
        ScheduledEvent(scheduled_at_ms=1, sequence_id=1, event_type=PaperEventType.TOP_OF_BOOK_UPDATE, client_order_id=None)


def test_book_state_rejects_top_of_book_going_back_in_exchange_time():
    from paper_execution.paper_files.book_state import PaperBookState
    from paper_execution.paper_files.paper_models import TopOfBookUpdate

    book = PaperBookState()
    book.apply_top_of_book(TopOfBookUpdate(symbol=SYMBOL, best_bid=99.0, best_ask=101.0, exchange_timestamp_ms=20), received_at_ms=25)

    with pytest.raises(ValueError, match="cannot move backward"):
        book.apply_top_of_book(TopOfBookUpdate(symbol=SYMBOL, best_bid=99.0, best_ask=101.0, exchange_timestamp_ms=10))

    assert book.get_top_received_at_ms(SYMBOL) == 25


# --- 3. queue follows the book, without double counting ----------------------------

def test_book_update_lowers_queue_ahead():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 10.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_book(queue, clock, 1045, "BID", 100.0, 1.0, 1045)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 2.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 1.0)]
    assert exchange.get_order("bid").queue_ahead_quantity == 0.0


def test_book_update_never_raises_queue_ahead():
    # guard: orders joining after us are behind us
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_book(queue, clock, 1045, "BID", 100.0, 8.0, 1045)

    exchange.advance_to(1060)

    assert exchange.get_order("bid").queue_ahead_quantity == 5.0


def test_trade_then_book_update_counts_each_reduction_once():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 10.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1045, "SELL", 100.0, 3.0, 1045)         # queue 10 -> 7
    schedule_book(queue, clock, 1047, "BID", 100.0, 6.0, 1047)           # trade already in it, plus 1 cancelled ahead -> 6
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 6.5, 1050)         # 6 ahead, 0.5 to us

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 0.5)]


# --- 4. no float residue in the queue --------------------------------------------------

def test_queue_residue_does_not_create_micro_fill():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.3, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.1, 1050)
    schedule_trade(queue, clock, 1051, "SELL", 100.0, 0.2, 1051)

    result = exchange.advance_to(1060)

    assert fills(result) == []
    assert exchange.get_order("bid").queue_ahead_quantity == 0.0

    schedule_trade(queue, clock, 1061, "SELL", 100.0, 0.05, 1061)
    result = exchange.advance_to(1070)

    assert fills(result) == [("bid", 0.05)]


def test_partial_fills_accumulate_exactly():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1070)

    exchange._apply_fill(client_order_id="bid", fill_quantity=0.1, exchange_timestamp_ms=1070)
    exchange._apply_fill(client_order_id="bid", fill_quantity=0.2, exchange_timestamp_ms=1070)

    assert exchange.get_order("bid").filled_quantity == 0.3


# --- 5. explicit priorities at the same millisecond ---------------------------------

def test_event_queue_orders_same_ms_by_priority_then_sequence():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    queue.schedule(scheduled_at_ms=1100, event_type=PaperEventType.CANCEL_EFFECTIVE, client_order_id="a", current_time_ms=1000)
    queue.schedule(scheduled_at_ms=1100, event_type=PaperEventType.PLACE_ARRIVAL, client_order_id="b", current_time_ms=1000)
    schedule_book(queue, clock, 1100, "BID", 100.0, 1.0, 1100)
    schedule_trade(queue, clock, 1100, "SELL", 100.0, 1.0, 1100)

    order = [queue.pop_next().event_type for _ in range(4)]

    assert order == [PaperEventType.MARKET_TRADE, PaperEventType.BOOK_UPDATE, PaperEventType.PLACE_ARRIVAL, PaperEventType.CANCEL_EFFECTIVE]


def test_same_ms_trade_is_processed_before_cancel_effective():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1070)

    exchange.submit_cancel("bid", arrival_latency_ms=10, effective_latency_ms=10)   # both at 1080
    schedule_trade(queue, clock, 1080, "SELL", 100.0, 0.4, 1080)

    result = exchange.advance_to(1080)
    types = [r.response_type for r in result.execution_responses]

    assert types == [ExecutionResponseType.FILL_RECEIVED, ExecutionResponseType.CANCEL_CONFIRMED]
    assert exchange.get_order("bid").filled_quantity == 0.4


def test_same_ms_book_update_is_visible_to_place_arrival():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)                       # arrival at 1040, scheduled first
    schedule_book(queue, clock, 1040, "BID", 100.0, 5.0, 1040)

    exchange.advance_to(1040)
    order = exchange.get_order("bid")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 5.0


def test_same_ms_trade_does_not_hit_order_arriving_at_that_ms():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)                       # arrival at 1040
    schedule_trade(queue, clock, 1040, "SELL", 100.0, 0.4, 1040)

    result = exchange.advance_to(1045)

    assert fills(result) == []


# --- 6. cancel on an already filled order ---------------------------------------------

def filled_acknowledged_order():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)
    exchange.advance_to(1070)
    assert exchange.get_order("bid").status is PaperOrderStatus.FILLED
    return clock, queue, exchange


def test_cancel_on_filled_order_is_answered_cancel_rejected():
    clock, queue, exchange = filled_acknowledged_order()

    exchange.submit_cancel("bid", arrival_latency_ms=10, effective_latency_ms=20)
    result = exchange.advance_to(1090)
    response = result.execution_responses[-1]

    assert response.response_type is ExecutionResponseType.CANCEL_REJECTED
    assert response.reason == "order_already_filled"
    assert response.processed_at_ms == 1090
    assert exchange.get_order("bid").status is PaperOrderStatus.FILLED


def test_second_cancel_on_filled_order_raises():
    clock, queue, exchange = filled_acknowledged_order()
    exchange.submit_cancel("bid", arrival_latency_ms=10, effective_latency_ms=20)

    with pytest.raises(ValueError, match="cancel already submitted"):
        exchange.submit_cancel("bid", arrival_latency_ms=10, effective_latency_ms=20)


# --- 7. cancel before ACK (fill-before-ACK path) ---------------------------------------

def test_cancel_after_arrival_before_ack_is_accepted_and_ack_still_arrives():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)                        # arrival 1040, ack 1070
    schedule_trade(queue, clock, 1045, "SELL", 100.0, 0.4, 1045)     # fill before ACK
    exchange.advance_to(1045)

    exchange.submit_cancel("bid", arrival_latency_ms=5, effective_latency_ms=10)   # effective at 1055
    result = exchange.advance_to(1080)
    types = [r.response_type for r in result.execution_responses]
    order = exchange.get_order("bid")

    assert types == [ExecutionResponseType.CANCEL_CONFIRMED, ExecutionResponseType.ORDER_ACCEPTED]
    assert order.status is PaperOrderStatus.REMOVED
    assert order.filled_quantity == 0.4
    assert order.acknowledged_at_ms == 1070


# --- 8. unknown queue at the exact price inside advance_to --------------------------

def test_unknown_queue_trade_does_not_stop_advance_and_is_counted():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)                        # no book: queue unknown
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.4, 1050)
    schedule_trade(queue, clock, 1055, "SELL", 100.0, 0.6, 1055)

    result = exchange.advance_to(1060)

    assert fills(result) == []
    assert result.final_time_ms == 1060
    assert [u.available_quantity for u in exchange.unmodeled_fill_opportunities()] == [0.4, 0.6]


def test_crossed_fill_then_unknown_at_price_order_records_only_the_leftover():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "crossed", "BID", 100.0, 1.0)
    place(exchange, "unknown", "BID", 99.0, 1.0)                     # no book at 99
    schedule_trade(queue, clock, 1050, "SELL", 99.0, 1.5, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("crossed", 1.0)]
    assert [u.available_quantity for u in exchange.unmodeled_fill_opportunities()] == [0.5]


# --- 9. review reproductions (exchange-time causality, queue, top, clamp, fail-stop) ---

def schedule_trade_id(queue, clock, at_ms, taker_side, price, quantity, trade_id):
    trade = AggressiveTradeEvent(symbol=SYMBOL, taker_side=taker_side, price=price, quantity=quantity, exchange_timestamp_ms=at_ms, trade_id=trade_id)
    return queue.schedule(scheduled_at_ms=at_ms, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)


def test_r01_trade_before_arrival_cannot_fill_and_consumes_the_level():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 1.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)                         # arrives 1040
    schedule_trade(queue, clock, 1030, "SELL", 100.0, 0.4, 1030)      # happened before arrival

    result = exchange.advance_to(1060)

    assert fills(result) == []
    assert exchange.get_order("bid").queue_ahead_quantity == 0.6


def test_r01_market_event_cannot_be_scheduled_at_receive_time():
    clock, queue, exchange = make_exchange()

    with pytest.raises(ValueError, match="scheduled at their exchange_timestamp_ms"):
        schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.4, 1030)


def test_r02_trade_through_before_arrival_cannot_fill_and_exhausts_better_levels():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1030, "SELL", 99.0, 10.0, 1030)

    result = exchange.advance_to(1060)

    assert fills(result) == []
    assert exchange.get_order("bid").queue_ahead_quantity == 0.0


def test_r03_trade_before_cancel_effective_is_not_omitted():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1070)
    exchange.submit_cancel("bid", arrival_latency_ms=5, effective_latency_ms=10)   # effective 1080
    schedule_trade(queue, clock, 1075, "SELL", 100.0, 0.4, 1075)

    result = exchange.advance_to(1090)

    assert fills(result) == [("bid", 0.4)]
    assert exchange.get_order("bid").status is PaperOrderStatus.REMOVED


def test_r04_trade_then_reflecting_book_gives_no_phantom_fill():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1045, "SELL", 100.0, 3.0, 1045)
    schedule_book(queue, clock, 1050, "BID", 100.0, 2.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == []
    assert exchange.get_order("bid").queue_ahead_quantity == 2.0


def test_r04_trade_older_than_a_processed_book_is_a_causality_violation():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_book(queue, clock, 1050, "BID", 100.0, 2.0, 1050)
    exchange.advance_to(1050)

    with pytest.raises(ValueError, match="current_time_ms|causality"):
        schedule_trade(queue, clock, 1045, "SELL", 100.0, 3.0, 1045)


def test_r05_trade_between_snapshot_and_arrival_lowers_initial_queue():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_trade(queue, clock, 1030, "SELL", 100.0, 5.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 1.0)]


def test_r06_newer_level_better_than_our_price_invalidates_top_of_book():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    schedule_book(queue, clock, 1030, "BID", 100.5, 2.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_r06_newer_opposite_level_at_our_price_invalidates_top_of_book():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    schedule_book(queue, clock, 1030, "ASK", 100.0, 2.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_r06_newer_level_worse_than_our_price_keeps_empty_queue():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1010, 99.0, 101.0, 1010)
    schedule_book(queue, clock, 1030, "BID", 99.5, 2.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)
    order = exchange.get_order("bid")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 0.0


def test_r07_book_from_the_future_cannot_be_scheduled_earlier():
    clock, queue, exchange = make_exchange()

    with pytest.raises(ValueError, match="scheduled at their exchange_timestamp_ms"):
        schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 2000)


def test_r08_partial_fill_reports_only_the_actual_quantity():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1070)

    response = exchange._apply_fill(client_order_id="bid", fill_quantity=0.9999999999995, exchange_timestamp_ms=1070)

    assert exchange.get_order("bid").status is PaperOrderStatus.RESTING
    assert exchange.get_order("bid").filled_quantity == 0.9999999999995
    assert response.fill_quantity == 0.9999999999995


def test_r08_paper_and_oms_agree_without_inventing_completion():
    from oms.oms_files.execution_response import ExecutionResponse
    from oms.oms_files.execution_response_handler import apply_execution_response
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_store import OrderStore

    clock, queue, exchange = make_exchange()
    store = OrderStore()
    store.add(OrderState("bid", None, SYMBOL, "BID", 100.0, 1.0, 0.0, OrderStatus.PENDING_NEW, False, 1000, 1000))
    place(exchange, "bid", "BID", 100.0, 1.0)

    fill_ids = frozenset()
    for response in exchange.advance_to(1070).execution_responses:
        fill_ids = apply_execution_response(response, store, fill_ids).processed_fill_ids

    response = exchange._apply_fill(client_order_id="bid", fill_quantity=0.9999999999995, exchange_timestamp_ms=1070)
    result = apply_execution_response(response, store, fill_ids)

    assert result.order.status is OrderStatus.PARTIAL
    assert exchange.get_order("bid").status is PaperOrderStatus.RESTING
    assert result.order.filled_quantity == exchange.get_order("bid").filled_quantity == 0.9999999999995


def test_r09_error_after_applied_fill_stops_the_exchange():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    place(exchange, "ask1", "ASK", 101.0, 1.0)
    place(exchange, "ask2", "ASK", 101.0, 1.0)                         # no shared queue model
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.4, 1050)       # fills "bid"
    schedule_trade(queue, clock, 1051, "BUY", 101.0, 1.0, 1051)        # invalid: two orders at 101

    with pytest.raises(ValueError, match="multiple active orders"):
        exchange.advance_to(1060)

    assert exchange.failed is True

    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.advance_to(1070)


def test_r10_oms_never_plans_a_cancel_for_an_unacknowledged_order():
    # contract for the adapter: only OMS-prepared cancels reach the PaperExchange,
    # and the OMS waits on PENDING_NEW, so "cancel before ACK without fill" cannot occur
    from oms.oms_files.action_planner import PlanStatus
    from oms.oms_files.oms_engine import build_oms_plan
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_normalizer import DesiredOrderSet
    from oms.oms_files.order_store import OrderStore

    store = OrderStore()
    store.add(OrderState("bid", None, SYMBOL, "BID", 100.0, 1.0, 0.0, OrderStatus.PENDING_NEW, False, 1000, 1000))

    planned = build_oms_plan(DesiredOrderSet(symbol=SYMBOL, orders=()), store)

    assert [item.plan.status for item in planned] == [PlanStatus.WAIT]
    assert all(item.plan.commands == () for item in planned)


def test_r10_fill_before_ack_then_cancel_is_consistent_in_the_oms():
    from oms.oms_files.execution_response_handler import apply_execution_response
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_state_machine import request_cancel
    from oms.oms_files.order_store import OrderStore

    clock, queue, exchange = make_exchange()
    store = OrderStore()
    store.add(OrderState("bid", None, SYMBOL, "BID", 100.0, 1.0, 0.0, OrderStatus.PENDING_NEW, False, 1000, 1000))
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1045, "SELL", 100.0, 0.4, 1045)

    fill_ids = frozenset()
    for response in exchange.advance_to(1045).execution_responses:
        fill_ids = apply_execution_response(response, store, fill_ids).processed_fill_ids

    store.update(request_cancel(store.get_by_client_id("bid"), 1045))
    exchange.submit_cancel("bid", arrival_latency_ms=5, effective_latency_ms=10)

    statuses = []
    for response in exchange.advance_to(1080).execution_responses:
        result = apply_execution_response(response, store, fill_ids)
        fill_ids = result.processed_fill_ids
        statuses.append((response.response_type.value, result.order.status))

    assert statuses == [("CANCEL_CONFIRMED", OrderStatus.CANCELLED), ("ORDER_ACCEPTED", OrderStatus.CANCELLED)]
    assert store.get_by_client_id("bid").filled_quantity == 0.4


def test_r11_duplicate_trade_id_is_rejected_and_not_counted_twice():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)                          # unknown queue
    schedule_trade_id(queue, clock, 1050, "SELL", 100.0, 2.0, "t-1")
    exchange.advance_to(1050)

    schedule_trade_id(queue, clock, 1051, "SELL", 100.0, 2.0, "t-1")

    with pytest.raises(ValueError, match="duplicate trade_id"):
        exchange.advance_to(1060)

    assert [u.available_quantity for u in exchange.unmodeled_fill_opportunities()] == [2.0]


def test_r12_market_event_queued_after_its_ms_was_processed_is_rejected():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1040)                                          # arrival processed at 1040
    event = schedule_trade(queue, clock, 1040, "SELL", 100.0, 0.4, 1040)

    with pytest.raises(ValueError, match="causality violation"):
        exchange.advance_to(1050)

    assert queue.peek_next() == event
    assert exchange.get_order("bid").filled_quantity == 0.0


# --- 10. third review (volume reuse, direct API, newer TOP, OMS completion, fail-stop, tolerances, id scope) ---

def test_s01_volume_absorbed_by_our_better_bid_does_not_also_deplete_the_level():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_book(queue, clock, 1010, "BID", 101.0, 0.0, 1010)
    place(exchange, "better", "BID", 101.0, 4.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 5.0, 1050)      # 4 to us, only 1 to the level at 100
    exchange.advance_to(1050)

    place(exchange, "late", "BID", 100.0, 1.0)                         # arrives 1090: queue 5 - 1 = 4
    schedule_trade(queue, clock, 1100, "SELL", 100.0, 4.5, 1100)

    result = exchange.advance_to(1110)

    assert fills(result) == [("late", 0.5)]


def test_s01_same_rule_on_the_ask_side():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "ASK", 101.0, 5.0, 1010)
    schedule_book(queue, clock, 1010, "ASK", 100.0, 0.0, 1010)
    place(exchange, "better", "ASK", 100.0, 4.0)
    schedule_trade(queue, clock, 1050, "BUY", 101.0, 5.0, 1050)
    exchange.advance_to(1050)

    place(exchange, "late", "ASK", 101.0, 1.0)
    schedule_trade(queue, clock, 1100, "BUY", 101.0, 4.5, 1100)

    result = exchange.advance_to(1110)

    assert fills(result) == [("late", 0.5)]


def test_s02_direct_trade_must_be_at_the_current_exchange_time():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1045)

    for exchange_ms in (1030, 2000):                                   # past and future
        fresh_clock, fresh_queue, fresh_exchange = make_exchange()
        schedule_book(fresh_queue, fresh_clock, 1010, "BID", 100.0, 0.0, 1010)
        place(fresh_exchange, "bid", "BID", 100.0, 1.0)
        fresh_exchange.advance_to(1045)

        with pytest.raises(ValueError, match="processed at its exchange time"):
            fresh_exchange.process_aggressive_trade(AggressiveTradeEvent(symbol=SYMBOL, taker_side="SELL", price=100.0, quantity=0.4, exchange_timestamp_ms=exchange_ms))

        assert fresh_exchange.get_order("bid").filled_quantity == 0.0


def test_s02_direct_trade_at_an_already_processed_ms_is_rejected():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1040)                                          # arrival processed at 1040

    with pytest.raises(ValueError, match="causality violation"):
        exchange.process_aggressive_trade(AggressiveTradeEvent(symbol=SYMBOL, taker_side="SELL", price=100.0, quantity=0.4, exchange_timestamp_ms=1040))

    assert exchange.get_order("bid").filled_quantity == 0.0


def test_s02_direct_trade_depletes_the_book_for_later_arrivals():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    exchange.advance_to(1020)
    exchange.process_aggressive_trade(AggressiveTradeEvent(symbol=SYMBOL, taker_side="SELL", price=100.0, quantity=3.0, exchange_timestamp_ms=1020))
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1060)

    assert exchange.get_order("bid").queue_ahead_quantity == 2.0


def test_s03_newer_top_of_book_empties_an_older_level_at_arrival():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_top(queue, clock, 1030, 99.0, 101.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 1.0)]


def test_s03_newer_top_of_book_empties_the_queue_of_a_resting_order():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "ASK", 101.0, 5.0, 1010)
    place(exchange, "ask", "ASK", 101.0, 1.0)
    schedule_top(queue, clock, 1045, 100.0, 102.0, 1045)
    schedule_trade(queue, clock, 1050, "BUY", 101.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("ask", 1.0)]


def test_s03_newer_top_of_book_initializes_an_unknown_resting_queue():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)                           # no book: unknown
    schedule_top(queue, clock, 1045, 99.0, 101.0, 1045)

    exchange.advance_to(1045)
    order = exchange.get_order("bid")

    assert order.queue_initialized is True
    assert order.queue_ahead_quantity == 0.0


def test_s03_newer_top_at_our_price_keeps_the_level_size():
    # guard: at the best price a top says nothing about the level size
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_top(queue, clock, 1030, 100.0, 101.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_ahead_quantity == 5.0


def test_s03_newer_top_our_order_crosses_makes_the_level_unknown():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 5.0, 1010)
    schedule_top(queue, clock, 1030, 98.0, 100.0, 1030)
    place(exchange, "bid", "BID", 100.0, 1.0)

    exchange.advance_to(1040)

    assert exchange.get_order("bid").queue_initialized is False


def test_s04_completion_after_long_decimal_partial_is_filled_in_paper_and_oms():
    from oms.oms_files.execution_response_handler import apply_execution_response
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_store import OrderStore

    clock, queue, exchange = make_exchange()
    store = OrderStore()
    store.add(OrderState("bid", None, SYMBOL, "BID", 100.0, 1.0, 0.0, OrderStatus.PENDING_NEW, False, 1000, 1000))
    place(exchange, "bid", "BID", 100.0, 1.0)

    fill_ids = frozenset()
    for response in exchange.advance_to(1070).execution_responses:
        fill_ids = apply_execution_response(response, store, fill_ids).processed_fill_ids

    for quantity in (0.123456789012345, 0.876543210987655):
        response = exchange._apply_fill(client_order_id="bid", fill_quantity=quantity, exchange_timestamp_ms=1070)
        result = apply_execution_response(response, store, fill_ids)
        fill_ids = result.processed_fill_ids

    assert exchange.get_order("bid").status is PaperOrderStatus.FILLED
    assert result.order.status is OrderStatus.FILLED
    assert result.order.filled_quantity == 1.0


def test_s05_every_mutating_call_is_refused_after_a_failure():
    clock, queue, exchange = make_exchange()
    place(exchange, "a1", "ASK", 101.0, 1.0)
    place(exchange, "a2", "ASK", 101.0, 1.0)
    exchange.advance_to(1070)
    schedule_trade(queue, clock, 1080, "BUY", 101.0, 1.0, 1080)

    with pytest.raises(ValueError, match="multiple active orders"):
        exchange.advance_to(1090)

    with pytest.raises(RuntimeError, match="run is invalid"):
        place(exchange, "new", "BID", 99.0, 1.0)
    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.submit_cancel("a1", arrival_latency_ms=1, effective_latency_ms=2)
    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.process_aggressive_trade(AggressiveTradeEvent(symbol=SYMBOL, taker_side="BUY", price=101.0, quantity=1.0, exchange_timestamp_ms=1080))


def test_s05_direct_trade_error_also_stops_the_exchange():
    clock, queue, exchange = make_exchange()
    place(exchange, "a1", "ASK", 101.0, 1.0)
    place(exchange, "a2", "ASK", 101.0, 1.0)
    exchange.advance_to(1071)

    with pytest.raises(ValueError, match="multiple active orders"):
        exchange.process_aggressive_trade(AggressiveTradeEvent(symbol=SYMBOL, taker_side="BUY", price=101.0, quantity=1.0, exchange_timestamp_ms=1071))

    assert exchange.failed is True


def test_s06_tiny_order_is_not_completed_by_a_much_smaller_fill():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1e-13)
    exchange.advance_to(1070)

    response = exchange._apply_fill(client_order_id="bid", fill_quantity=1e-15, exchange_timestamp_ms=1070)

    assert exchange.get_order("bid").status is PaperOrderStatus.RESTING
    assert response.fill_quantity == 1e-15


def test_s06_adjacent_ticks_of_a_micro_priced_coin_stay_distinct():
    # 1.2e-9 and 1.1999e-9 differ by 1e-13 (< the old absolute 1e-12): a sell
    # at the lower tick goes THROUGH our bid, it is not a print at our price
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 1.2e-9, 5.0, 1010)
    place(exchange, "bid", "BID", 1.2e-9, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 1.1999e-9, 2.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 1.0)]


def test_s07_same_trade_id_on_two_symbols_is_not_a_duplicate():
    clock, queue, exchange = make_exchange()
    for symbol in (SYMBOL, "ETH/USDT"):
        trade = AggressiveTradeEvent(symbol=symbol, taker_side="SELL", price=100.0, quantity=1.0, exchange_timestamp_ms=1050, trade_id="42")
        queue.schedule(scheduled_at_ms=1050, event_type=PaperEventType.MARKET_TRADE, client_order_id=None, current_time_ms=clock.now_ms(), trade=trade)

    result = exchange.advance_to(1060)

    assert len(result.processed_events) == 2
    assert exchange.failed is False


def test_s04_oms_rejects_a_sum_only_float_rounding_would_complete():
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_state_machine import apply_fill

    order = OrderState("bid", "ex-1", SYMBOL, "BID", 100.0, 1.0, 0.12345678901234568, OrderStatus.PARTIAL, False, 1000, 1000)

    with pytest.raises(ValueError, match="represented exactly"):
        apply_fill(order, fill_quantity=0.8765432109876543, timestamp_ms=1001)
    assert order.status is OrderStatus.PARTIAL
    assert order.filled_quantity == 0.12345678901234568


# --- 11. one rule for TOP / level / resting orders, and the lot grid --------------------------

def test_t01_top_then_same_ms_better_level_makes_new_level_unknown():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1030, 99.0, 101.0, 1030)
    schedule_book(queue, clock, 1030, "BID", 100.5, 5.0, 1030)       # inserted after the top
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert exchange.get_order("bid").queue_initialized is False
    assert fills(result) == []


def test_t01_same_rule_on_the_ask_side():
    clock, queue, exchange = make_exchange()
    schedule_top(queue, clock, 1030, 99.0, 101.0, 1030)
    schedule_book(queue, clock, 1030, "ASK", 99.5, 5.0, 1030)
    place(exchange, "ask", "ASK", 100.0, 1.0)

    exchange.advance_to(1060)

    assert exchange.get_order("ask").queue_initialized is False


def test_t01_resting_queue_emptied_by_top_becomes_unknown_on_same_ms_contradiction():
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)                          # arrives 1040, unknown
    schedule_top(queue, clock, 1045, 99.0, 101.0, 1045)                # empties the queue
    schedule_book(queue, clock, 1045, "BID", 100.5, 5.0, 1045)         # same ms, contradicts it
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert exchange.get_order("bid").queue_initialized is False
    assert fills(result) == []
    assert len(exchange.unmodeled_fill_opportunities()) == 1


def test_t01_later_level_elsewhere_does_not_erase_an_established_queue():
    # guard: orders joining at better prices after us do not put anyone ahead of us
    clock, queue, exchange = make_exchange()
    place(exchange, "bid", "BID", 100.0, 1.0)
    schedule_top(queue, clock, 1045, 99.0, 101.0, 1045)
    schedule_book(queue, clock, 1046, "BID", 100.5, 5.0, 1046)
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert fills(result) == [("bid", 1.0)]


def test_t03_resting_order_crossed_by_newer_top_becomes_unknown():
    clock, queue, exchange = make_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)                          # known queue 0
    schedule_top(queue, clock, 1045, 98.0, 100.0, 1045)                # ask at our bid
    schedule_trade(queue, clock, 1050, "SELL", 100.0, 1.0, 1050)

    result = exchange.advance_to(1060)

    assert exchange.get_order("bid").queue_initialized is False
    assert fills(result) == []
    assert [u.reason for u in exchange.unmodeled_fill_opportunities()] == ["unknown_queue"]


def test_t03_resting_and_new_order_reach_the_same_state_under_a_crossing_top():
    # history independence: TOP before arrival or after arrival -> same knowledge
    def run(top_before_arrival):
        clock, queue, exchange = make_exchange()
        schedule_book(queue, clock, 1010, "ASK", 100.0, 0.0, 1010)
        schedule_top(queue, clock, 1030 if top_before_arrival else 1045, 100.0, 102.0, 1030 if top_before_arrival else 1045)
        place(exchange, "ask", "ASK", 100.0, 1.0)
        exchange.advance_to(1060)
        return exchange.get_order("ask").queue_initialized

    assert run(True) is False
    assert run(False) is False


def grid_exchange(step=0.01):
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    return clock, queue, PaperExchange(clock, queue, amount_steps={SYMBOL: step})


def test_g01_off_grid_order_quantity_is_rejected():
    clock, queue, exchange = grid_exchange()

    with pytest.raises(ValueError, match="not a multiple of amount_step"):
        place(exchange, "bid", "BID", 100.0, 0.30000000000000004)


def test_g01_off_grid_trade_is_rejected_before_any_change():
    clock, queue, exchange = grid_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.0, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    exchange.advance_to(1045)
    event = schedule_trade(queue, clock, 1050, "SELL", 100.0, 0.14345678901234568, 1050)

    with pytest.raises(ValueError, match="not a multiple of amount_step"):
        exchange.advance_to(1060)

    assert queue.peek_next() == event
    assert exchange.get_order("bid").filled_quantity == 0.0
    assert exchange.failed is True


def test_g01_off_grid_book_quantity_is_rejected():
    clock, queue, exchange = grid_exchange()
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.305, 1010)

    with pytest.raises(ValueError, match="not a multiple of amount_step"):
        exchange.advance_to(1020)


def test_g01_more_than_15_significant_digits_is_rejected():
    clock, queue, exchange = grid_exchange(step=1e-8)

    with pytest.raises(ValueError, match="15 significant digits"):
        place(exchange, "bid", "BID", 100.0, 123456789.12345678)


def test_g02_on_grid_partials_complete_exactly_in_paper_and_oms():
    from oms.oms_files.execution_response_handler import apply_execution_response
    from oms.oms_files.order_models import OrderState, OrderStatus
    from oms.oms_files.order_store import OrderStore

    clock, queue, exchange = grid_exchange()
    store = OrderStore()
    store.add(OrderState("bid", None, SYMBOL, "BID", 100.0, 1.0, 0.0, OrderStatus.PENDING_NEW, False, 1000, 1000))
    schedule_book(queue, clock, 1010, "BID", 100.0, 0.3, 1010)
    place(exchange, "bid", "BID", 100.0, 1.0)
    for at_ms, quantity in ((1050, 0.1), (1051, 0.2), (1052, 0.3), (1053, 0.7)):
        schedule_trade(queue, clock, at_ms, "SELL", 100.0, quantity, at_ms)

    fill_ids = frozenset()
    reported = []
    for response in exchange.advance_to(1080).execution_responses:
        result = apply_execution_response(response, store, fill_ids)
        fill_ids = result.processed_fill_ids
        if response.fill_quantity is not None:
            reported.append(response.fill_quantity)

    assert reported == [0.3, 0.7]                                       # queue 0.3 consumed exactly, no micro-fill
    assert exchange.get_order("bid").status is PaperOrderStatus.FILLED
    assert store.get_by_client_id("bid").status is OrderStatus.FILLED
    assert store.get_by_client_id("bid").filled_quantity == 1.0
