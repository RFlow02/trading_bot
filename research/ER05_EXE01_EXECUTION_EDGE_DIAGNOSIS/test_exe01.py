"""ER05-EXE-01 deterministic tests.

Part 1: minimal reproducible examples of the CURRENT PaperExchange matching rules
(characterisation only; the engine is not modified). Part 2: the research-scoped
classifications and calculations of diagnose.py / reexecute.py.
"""
from collections import Counter
from fractions import Fraction

import pytest

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (AggressiveTradeEvent, BookLevelUpdate, PaperEventType,
    PaperOrderStatus, PlaceArrivalPolicy, TopOfBookUpdate)
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import (age_bucket, bootstrap_difference, bps_markout,
    classify_event, classify_reach, decompose, distance_bucket, fill_class, first_cross, gap_cause, group_stats,
    matched_difference, tercile, tercile_edges, trend_class)
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.reexecute import recorded_commands

SYMBOL = 'TST/USDT'


# ---------------------------------------------------------------------------
# Part 1: matching characterisation (Stage A minimal examples)
# ---------------------------------------------------------------------------

class Venue:
    def __init__(self, start_ms=1000):
        self.paper = PaperExchange(SimulatedClock(start_ms), EventQueue(), amount_steps={SYMBOL: 0.01},
                                   place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        self.trades = 0

    def top(self, t, bid, ask):
        self.paper.event_queue.schedule(t, PaperEventType.TOP_OF_BOOK_UPDATE, None, self.paper.current_time_ms,
                                        top_of_book=TopOfBookUpdate(SYMBOL, bid, ask, t))

    def level(self, t, side, price, quantity):
        self.paper.event_queue.schedule(t, PaperEventType.BOOK_UPDATE, None, self.paper.current_time_ms,
                                        book_update=BookLevelUpdate(SYMBOL, side, price, quantity, t))

    def trade(self, t, taker, price, quantity):
        self.trades += 1
        self.paper.event_queue.schedule(t, PaperEventType.MARKET_TRADE, None, self.paper.current_time_ms,
                                        trade=AggressiveTradeEvent(SYMBOL, taker, price, quantity, t, f'tr{self.trades}'))

    def place(self, client, side, price, quantity, latency=100):
        return self.paper.submit_place(client, SYMBOL, side, price, quantity, latency, latency)

    def run(self, t):
        return [r for r in self.paper.advance_to(t).execution_responses if r.fill_id is not None]


def test_through_print_fills_an_unknown_queue_order_at_its_own_price():
    v = Venue()
    v.place('o1', 'BID', 100.0, 1.0)            # no book information at all: queue UNKNOWN
    v.run(1100)
    assert v.paper.get_order('o1').queue_initialized is False
    v.trade(1200, 'SELL', 99.0, 0.4)
    fills = v.run(1200)
    assert [(f.fill_price, f.fill_quantity) for f in fills] == [(100.0, 0.4)]   # our price, print quantity


def test_print_at_price_with_unknown_queue_is_only_an_unmodeled_opportunity():
    v = Venue()
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    v.trade(1200, 'SELL', 100.0, 5.0)
    assert v.run(1200) == []
    [opportunity] = v.paper.unmodeled_fill_opportunities()
    assert opportunity.reason == 'unknown_queue' and opportunity.available_quantity == 5.0


def test_fresh_level_gives_a_known_fifo_queue_that_prints_must_exhaust_first():
    v = Venue()
    v.top(1050, 100.0, 101.0)
    v.level(1050, 'BID', 100.0, 2.0)            # fresh (<= 1000 ms) displayed size at our price
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    order = v.paper.get_order('o1')
    assert order.queue_initialized and order.queue_ahead_quantity == 2.0      # we join the back
    v.trade(1200, 'SELL', 100.0, 1.5)
    assert v.run(1200) == [] and v.paper.get_order('o1').queue_ahead_quantity == 0.5
    v.trade(1300, 'SELL', 100.0, 1.0)
    assert [f.fill_quantity for f in v.run(1300)] == [0.5]                   # queue first, then us


def test_level_older_than_max_book_age_leaves_the_queue_unknown():
    v = Venue()
    v.top(1095, 100.0, 101.0)
    v.level(1050, 'BID', 100.0, 2.0)
    v.run(1060)
    v.place('o1', 'BID', 100.0, 1.0, latency=1000)                        # arrives 1001 ms after the level
    v.run(2060)
    assert v.paper.get_order('o1').queue_initialized is False


def test_price_strictly_inside_a_fresh_spread_is_an_empty_known_queue():
    v = Venue()
    v.top(1050, 99.0, 101.0)
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    assert v.paper.get_order('o1').queue_initialized and v.paper.get_order('o1').queue_ahead_quantity == 0.0
    v.trade(1200, 'SELL', 100.0, 0.3)
    assert [f.fill_quantity for f in v.run(1200)] == [0.3]


def test_top_crossing_a_resting_order_without_a_print_does_not_fill_it():
    v = Venue()
    v.top(1050, 99.0, 101.0)
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    v.top(1200, 99.0, 100.0)                    # someone now offers at our bid: a real venue would match us
    assert v.run(1200) == []
    assert v.paper.get_order('o1').queue_initialized is False                # queue becomes UNKNOWN
    v.trade(1300, 'SELL', 100.0, 1.0)
    assert v.run(1300) == [] and len(v.paper.unmodeled_fill_opportunities()) == 1


def test_through_fill_is_capped_by_the_single_print_quantity():
    v = Venue()
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    v.trade(1200, 'SELL', 99.0, 0.3)
    assert [f.fill_quantity for f in v.run(1200)] == [0.3]
    assert v.paper.get_order('o1').status is PaperOrderStatus.RESTING


def test_shrinking_displayed_level_moves_the_queue_to_the_new_size():
    v = Venue()
    v.top(1050, 100.0, 101.0)
    v.level(1050, 'BID', 100.0, 2.0)
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    v.level(1200, 'BID', 100.0, 0.5)            # every cancellation is assumed to be ahead of us
    v.run(1200)
    assert v.paper.get_order('o1').queue_ahead_quantity == 0.5


def test_one_print_is_shared_by_our_crossed_orders_best_price_first():
    v = Venue()
    v.place('a', 'BID', 101.0, 1.0)
    v.place('b', 'BID', 100.0, 1.0)
    v.run(1100)
    v.trade(1200, 'SELL', 99.0, 1.5)
    assert [(f.client_order_id, f.fill_quantity) for f in v.run(1200)] == [('a', 1.0), ('b', 0.5)]


def test_cancel_pending_order_still_fills_before_the_cancel_is_effective():
    v = Venue()
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    v.paper.submit_cancel('o1', 100, 150)        # effective at 1250
    v.trade(1200, 'SELL', 99.0, 1.0)
    assert [f.fill_quantity for f in v.run(1300)] == [1.0]


def test_crossing_arrival_is_rejected_and_never_rests():
    v = Venue()
    v.top(1050, 99.0, 100.0)
    v.place('o1', 'BID', 100.0, 1.0)
    v.run(1100)
    assert v.paper.get_order('o1').status is PaperOrderStatus.REJECTED
    v.trade(1200, 'SELL', 98.0, 1.0)
    assert v.run(1200) == []


def test_print_in_the_arrival_millisecond_precedes_the_arrival():
    v = Venue()
    v.place('o1', 'BID', 100.0, 1.0)
    v.trade(1100, 'SELL', 99.0, 1.0)
    assert v.run(1100) == []


# ---------------------------------------------------------------------------
# Part 2: research calculations
# ---------------------------------------------------------------------------

def test_fill_class_by_side():
    assert fill_class('BID', Fraction(100), Fraction(99)) == 'THROUGH'
    assert fill_class('ASK', Fraction(100), Fraction(101)) == 'THROUGH'
    assert fill_class('ASK', Fraction(100), Fraction(100)) == 'AT_PRICE'
    with pytest.raises(ValueError):
        fill_class('BID', Fraction(100), Fraction(101))


def test_decomposition_is_exact_and_signed():
    q, p = Fraction(2), Fraction(100)
    for side in ('BID', 'ASK'):
        parts = decompose(side, q, p, Fraction(1005, 10), Fraction(99), Fraction(98), Fraction(101))
        s = 1 if side == 'BID' else -1
        assert sum(parts.values()) == s * q * (Fraction(101) - p)
    bid = decompose('BID', q, p, Fraction(1005, 10), Fraction(99), Fraction(98), Fraction(101))
    assert bid == dict(A=Fraction(1), B=Fraction(-3), C=Fraction(-2), D=Fraction(6))   # edge, selection, post, holding


def test_reach_and_event_classes():
    assert classify_reach('BID', 99, 100) == 'THROUGH' and classify_reach('ASK', 99, 100) == 'NOT_REACHED'
    assert classify_reach('BID', 100, 100) == 'AT_PRICE' and classify_reach('BID', 100, None) == 'NO_ACTIVE_ORDER'
    assert classify_event('BID', 99, 100, ['THROUGH', 'AT_PRICE'], False) == 'FILLED_THROUGH'
    assert classify_event('BID', 100, 100, ['AT_PRICE'], False) == 'FILLED_AT_PRICE'
    assert classify_event('BID', 100, 100, None, True) == 'AT_PRICE_UNKNOWN_QUEUE'
    assert classify_event('BID', 100, 100, None, False) == 'AT_PRICE_QUEUE_AHEAD'
    assert classify_event('BID', 99, 100, None, False) == 'THROUGH_NOT_FILLED'
    assert classify_event('ASK', 99, 100, None, False) == 'NOT_REACHED'
    assert classify_event('ASK', 99, None, None, False) == 'NO_ACTIVE_ORDER'


def test_gap_cause_priority():
    side = lambda **kw: dict(dict(desired=True, blocked=Counter(), rejected=False, no_desired_cause='NO_BASE_INVENTORY'), **kw)
    assert gap_cause(True, side(rejected=True), True) == 'IN_FLIGHT'
    assert gap_cause(False, None, True) == 'BEFORE_FIRST_ORDER'
    assert gap_cause(False, side(rejected=True, blocked=Counter(x=1)), True) == 'MAKER_REJECTED'
    assert gap_cause(False, side(blocked=Counter(recent_reject_cooldown=2, other=1)), True) == 'NOT_PLACED:recent_reject_cooldown'
    assert gap_cause(False, side(desired=False), True) == 'NO_DESIRED:NO_BASE_INVENTORY'
    assert gap_cause(False, side(), True) == 'FILLED_NOT_REPLACED'
    assert gap_cause(False, side(), False) == 'OTHER'


def test_first_cross_window_and_side():
    times, bids, asks = [10, 20, 30, 40], [99, 99, 100, 101], [101, 100, 101, 102]
    assert first_cross('BID', 100, 10, 40, times, bids, asks) == 20       # ask reaches our bid
    assert first_cross('BID', 100, 20, 40, times, bids, asks) is None     # start is exclusive
    assert first_cross('ASK', 100, 0, 40, times, bids, asks) == 30        # bid reaches our ask
    assert first_cross('ASK', 100, 0, 25, times, bids, asks) is None


def test_markout_sign_and_buckets():
    assert bps_markout('BID', Fraction(100), Fraction(101)) == pytest.approx(100.0)
    assert bps_markout('ASK', Fraction(100), Fraction(101)) == pytest.approx(-100.0)
    assert bps_markout('ASK', Fraction(100), None) is None
    assert [distance_bucket(x) for x in (-1, 0, 10, 10.5)] == ['INSIDE', 'AT_TOUCH', 'NEAR', 'DEEP']
    assert [age_bucket(x) for x in (0, 499, 500, 1999, 2000)] == ['0-500', '0-500', '500-2000', '500-2000', '2000+']
    assert [trend_class(x) for x in (-1, 0, 1)] == ['ADVERSE', 'NEUTRAL', 'FAVOURABLE']
    edges = tercile_edges(list(range(9)))
    assert edges == (3, 6) and [tercile(x, edges) for x in (2, 3, 6)] == ['LOW', 'MID', 'HIGH']


def test_group_evaluability_threshold():
    items = [(i * 100_000, 1.0, 1.0) for i in range(29)]                  # 29 events on 10 blocks
    assert group_stats(items)['evaluable'] is False
    items.append((2_900_000, 1.0, 1.0))
    stats = group_stats(items)
    assert stats['evaluable'] and stats['mean'] == 1.0 and stats['ci95'] == [1.0, 1.0]
    assert group_stats([(0, 1.0, 1.0)] * 40)['evaluable'] is False          # one block only


def test_bootstrap_difference_is_deterministic_and_centred():
    a = [(i * 60_000, 2.0 + (i % 3), 1.0) for i in range(60)]
    b = [(i * 60_000, 1.0 + (i % 3), 1.0) for i in range(60)]
    ci = bootstrap_difference(a, b)
    assert ci == bootstrap_difference(a, b) and ci[0] == pytest.approx(1.0) and ci[1] == pytest.approx(1.0)


def test_matched_difference_uses_common_cells_only():
    a = [(0, 3.0, 1.0, 'x'), (0, 5.0, 1.0, 'x'), (0, 9.0, 1.0, 'y')]
    b = [(0, 1.0, 1.0, 'x'), (0, 0.0, 1.0, 'z')]
    result = matched_difference(a, b, lambda item: item[3])
    assert result == dict(cells=1, weight=1, difference=3.0)


def test_recorded_commands_reproduce_latencies_and_submission_order():
    orders = [dict(client_order_id='b', symbol=SYMBOL, side='ASK', price=1.0, quantity=1.0, submitted_at_ms=10, arrival_at_ms=160,
                   acknowledged_at_ms=160, cancel_submitted_at_ms=1010, cancel_arrival_at_ms=1160, cancel_effective_at_ms=None),
              dict(client_order_id='a', symbol=SYMBOL, side='BID', price=1.0, quantity=1.0, submitted_at_ms=10, arrival_at_ms=160,
                   acknowledged_at_ms=160, cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None)]
    commands = recorded_commands(orders, 200)
    assert [(c[0], c[3]['kind'], c[2]) for c in commands] == [(10, 'PLACE', 'a'), (10, 'PLACE', 'b'), (1010, 'CANCEL', 'b')]
    assert commands[0][3]['arrival_latency_ms'] == 150 and commands[2][3]['effective_latency_ms'] == 200
