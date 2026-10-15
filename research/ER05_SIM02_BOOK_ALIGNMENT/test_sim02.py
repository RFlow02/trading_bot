"""ER05-SIM-02 deterministic tests: aligned venue stream, consecutive-X0 classification,
alignment curve helpers, fill-set comparison and the preregistered verdict rules."""
from fractions import Fraction as Fr
import json
import sqlite3

import pytest

from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import catalog_events
from research.ER05_SIM02_BOOK_ALIGNMENT.align import (aligned_catalog_events, classify_prints, compare_fill_sets, delta_star,
    is_consecutive_x0, market_verdict, overall)

SYMBOL = 'TST/USDT'


def row(event, publication_ms, seq, item, provenance):
    return dict(event=event, publication_exchange_ns=publication_ms * 1_000_000, receipt_sequence=seq, item_index=item,
                lineage=[SYMBOL, 'lineage', 1], provenance=provenance, original_receive_ns=None, payload_sha256=None,
                prefix_sha256=None, depth_version=None)


def make_catalog(path):
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE events(symbol TEXT, t INT, priority INT, seq INT, item INT, payload TEXT)')
    rows = [
        (100, 1, 1, 0, row(dict(symbol=SYMBOL, side='BID', price=99.0, displayed_quantity=1.0, exchange_timestamp_ms=100), 100, 1, 0,
                           'ORIGINAL_NATIVE_DEPTH_LEVEL_PUBLICATION_PROXY')),
        (100, 1, 1, 1, row(dict(symbol=SYMBOL, best_bid=99.0, best_ask=101.0, exchange_timestamp_ms=100), 100, 1, 1, 'OWNED_TOP_PUBLICATION_PROXY')),
        (105, 0, 2, 0, row(dict(symbol=SYMBOL, taker_side='SELL', price=99.0, quantity=0.5, exchange_timestamp_ms=105, trade_id='10X1_7X1'),
                           130, 2, 0, 'NATIVE_TRADE_EXECUTION_TIME')),
        (106, 0, 2, 1, row(dict(symbol=SYMBOL, taker_side='BUY', price=100.0, quantity=0.2, exchange_timestamp_ms=106, trade_id='20X0_21X0'),
                           130, 2, 1, 'NATIVE_TRADE_EXECUTION_TIME')),
        (200, 1, 3, 0, row(dict(symbol=SYMBOL, best_bid=98.0, best_ask=100.0, exchange_timestamp_ms=200), 200, 3, 0, 'OWNED_TOP_PUBLICATION_PROXY')),
    ]
    for t, priority, seq, item, payload in rows:
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)', (SYMBOL, t, priority, seq, item, json.dumps(payload)))
    db.commit()
    db.close()


def test_consecutive_x0_classification():
    assert is_consecutive_x0('738970333205221376X0_738970333205221377X0')
    assert not is_consecutive_x0('738970799255285760X1_738970797384577024X1')
    assert not is_consecutive_x0('5X0_7X0') and not is_consecutive_x0('6X0_5X0')
    assert not is_consecutive_x0('5X1_6X1') and not is_consecutive_x0(None) and not is_consecutive_x0('abc')


def test_aligned_stream_reproduces_shifts_and_filters(tmp_path):
    path = tmp_path / 'venue.sqlite'
    make_catalog(path)
    original = list(catalog_events(path, SYMBOL, end_exchange_ms=1000))
    assert list(aligned_catalog_events(path, SYMBOL, end_exchange_ms=1000)) == original
    shifted = list(aligned_catalog_events(path, SYMBOL, end_exchange_ms=1000, delta_ms=10))
    times = [(type(o.event).__name__, o.event.exchange_timestamp_ms) for o in shifted]
    assert times == [('BookLevelUpdate', 90), ('TopOfBookUpdate', 90), ('AggressiveTradeEvent', 105),
                     ('AggressiveTradeEvent', 106), ('TopOfBookUpdate', 190)]
    assert all(o.event.exchange_timestamp_ms * 1_000_000 <= o.publication_exchange_ns for o in shifted)
    filtered = list(aligned_catalog_events(path, SYMBOL, end_exchange_ms=1000, exclude_consecutive_x0=True))
    assert [o.event.trade_id for o in filtered if hasattr(o.event, 'trade_id')] == ['10X1_7X1']
    with pytest.raises(ValueError):
        list(aligned_catalog_events(path, SYMBOL, end_exchange_ms=1000, delta_ms=-1))


def test_alignment_shift_selects_a_later_published_top():
    trades = [(150, 'SELL', Fr(100))]                     # a sell at 100
    times, bids, asks = [100, 160], [Fr(99), Fr(100)], [Fr(101), Fr(101)]
    assert classify_prints(trades, times, bids, asks, 0) == {'INSIDE_SPREAD': 1}   # top at 100 shows bid 99
    assert classify_prints(trades, times, bids, asks, 20) == {'AT_TOUCH': 1}      # top published at 160, aligned to 140
    assert classify_prints([(50, 'BUY', Fr(1))], times, bids, asks, 0) == {'NO_TOP': 1}


def test_delta_star_ties_and_edges():
    assert delta_star({0: 0.3, 50: 0.1, 100: 0.1, 200: 0.4}) == (50, 'INTERIOR')
    assert delta_star({0: 0.0, 50: 0.1, 100: 0.2}) == (0, 'EDGE')
    assert delta_star({0: 0.3, 50: 0.2, 100: 0.1}) == (100, 'EDGE')


def test_fill_set_comparison_is_a_multiset():
    f = lambda c, t, q: dict(client_order_id=c, exchange_timestamp_ms=t, fill_quantity=q)
    original = [f('a', 1, 1.0), f('a', 1, 1.0), f('b', 2, 0.5)]
    replayed = [f('a', 1, 1.0), f('c', 3, 2.0)]
    assert compare_fill_sets(original, replayed) == dict(original=3, replayed=2, common=1, lost=2, new=1, change=1.0)


def test_verdict_rules():
    curve = dict(delta_star=0, delta_star_kind='EDGE', lag_identified=False)
    run = lambda change, status, mk: {100: dict(fills=dict(change=change), maker_status_changed_share=status,
                                                 quality=dict(markout_5s_bps=mk), quality_original_reference=dict(markout_5s_bps=-1.0))}
    assert market_verdict(curve, run(0.10, 0.02, -1.25))['verdict'] == 'ROBUST'
    assert market_verdict(curve, run(0.11, 0.0, -1.0))['verdict'] == 'SENSITIVE'
    assert market_verdict(curve, run(0.0, 0.03, -1.0))['verdict'] == 'SENSITIVE'
    assert market_verdict(curve, run(0.0, 0.0, -1.3))['verdict'] == 'SENSITIVE'
    assert market_verdict(dict(curve, delta_star=50, delta_star_kind='INTERIOR'), run(0.0, 0.0, -1.0))['verdict'] == 'NOT_EVALUABLE'
    assert overall(False, {}) == 'NOT_EVALUABLE'
    assert overall(True, dict(a=dict(verdict='ROBUST'), b=dict(verdict='SENSITIVE'))) == 'ADOPT_ALIGNED_BOOK_AS_RESEARCH_DEFAULT'
    assert overall(True, dict(a=dict(verdict='ROBUST'))) == 'KEEP_AS_DOCUMENTED_BIAS'


def test_consumption_and_priority_classes():
    from research.ER05_SIM02_BOOK_ALIGNMENT.align import consumption, priority_class
    assert consumption(Fr(5), Fr(2), Fr(3)) == 'CONSUMED_GE_PRINT'
    assert consumption(Fr(5), Fr(4), Fr(3)) == 'DROP_LT_PRINT'
    assert consumption(Fr(5), Fr(6), Fr(3)) == 'NO_DROP'
    assert priority_class(True, False, True) == 'BYPASS'            # better visible liquidity left intact
    assert priority_class(True, True, False) == 'CONSUMED_BETTER'
    assert priority_class(False, False, True) == 'CONSUMED_AT_PRICE'
    assert priority_class(False, False, False) == 'UNDETERMINED'


def test_priority_test_on_a_synthetic_catalog(tmp_path):
    from research.ER05_SIM02_BOOK_ALIGNMENT.align import priority_test
    path = tmp_path / 'venue.sqlite'
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE events(symbol TEXT, t INT, priority INT, seq INT, item INT, payload TEXT)')
    level = lambda t, price, q, seq: (t, 1, seq, 0, row(dict(symbol=SYMBOL, side='BID', price=price, displayed_quantity=q,
                                                              exchange_timestamp_ms=t), t, seq, 0, 'ORIGINAL_NATIVE_DEPTH_LEVEL_PUBLICATION_PROXY'))
    trade = lambda t, price, tid, seq: (t, 0, seq, 0, row(dict(symbol=SYMBOL, taker_side='SELL', price=price, quantity=1.0,
                                                               exchange_timestamp_ms=t, trade_id=tid), t, seq, 0, 'NATIVE_TRADE_EXECUTION_TIME'))
    rows = [level(1000, 100.0, 5.0, 1), level(1000, 99.0, 5.0, 2),
            trade(4000, 99.0, 'A', 3),                      # sells at 99 while the visible 100 bid stays intact -> BYPASS
            trade(6000, 99.0, 'B', 4), level(6100, 100.0, 1.0, 5)]   # the better bid is consumed -> CONSUMED_BETTER
    for t, priority, seq, item, payload in rows:
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)', (SYMBOL, t, priority, seq, item, json.dumps(payload)))
    db.commit()
    db.close()
    fills = [dict(trade_id=k, side='BID', print_price=Fr(99), print_quantity=Fr(1)) for k in ('A', 'B')]
    out = priority_test(tmp_path, SYMBOL, 10_000, fills)
    assert out['A']['REAL'] == 'BYPASS' and out['B']['REAL'] == 'CONSUMED_BETTER'
    assert out['A']['PLACEBO'] == 'BYPASS'                  # nothing moved 2 s before either
