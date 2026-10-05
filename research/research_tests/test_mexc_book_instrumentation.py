import copy

import ccxt.pro
from research.mexc_book_instrumentation import StockInstrumentedMexc, range_relation, snapshot_relation


def test_stock_instrumentation_preserves_actual_ccxt_cache_selection():
    exchange = StockInstrumentedMexc()
    snapshot = dict(bids=[[100, 5]], asks=[[101, 2]], nonce=1012)
    cache = [dict(fromVersion='1010', toVersion='1016', bids=[], asks=[]),
             dict(fromVersion='1017', toVersion='1021', bids=[], asks=[])]
    before = copy.deepcopy((snapshot, cache))
    assert exchange.get_cache_index(snapshot, cache) == ccxt.pro.mexc.get_cache_index(exchange, snapshot, cache) == 1
    assert (snapshot, cache) == before
    attempt = exchange.bootstrap_attempts[0]
    assert attempt['buffered_push_count'] == 2
    assert attempt['buffered_ranges'][0]['snapshot_relation'] == 'STRADDLES_SNAPSHOT'


def test_stock_delta_delegates_and_preserves_nonce_and_ladder_state():
    exchange = StockInstrumentedMexc()
    plain = ccxt.pro.mexc()
    initial = dict(bids=[[100, 5], [99, 8]], asks=[[101, 2]], nonce=1012)
    observed, baseline = exchange.order_book(initial), plain.order_book(initial)
    delta = dict(fromVersion='1017', toVersion='1021', bids=[dict(price='99', quantity='9')], asks=[])
    exchange.handle_delta(observed, delta)
    plain.handle_delta(baseline, delta)
    assert list(observed['bids']) == list(baseline['bids']) and observed['nonce'] == baseline['nonce'] == 1017
    row = exchange.version_frames[0]
    assert row['received_monotonic_ns'] is None
    assert row['applications'][0]['previous_local_version'] == 1012
    assert row['applications'][0]['resulting_local_version'] == 1017


def test_raw_continuity_uses_tail_not_stock_local_head():
    exchange = StockInstrumentedMexc()
    first = dict(fromVersion='10', toVersion='16')
    second = dict(fromVersion='17', toVersion='21')
    exchange._observe(first, 'BTC/USDT', 1000, 1)
    row = exchange._observe(second, 'BTC/USDT', 1100, 2)
    assert row['previous_raw_tail'] == 16 and row['expected_next_from'] == 17
    assert row['continuity'] == 'CONTIGUOUS'
    assert range_relation(25, 30, 21) == ('GAP', 3)
    assert range_relation(20, 25, 21) == ('OVERLAP', 0)
    assert range_relation(17, 21, 21) == ('BACKWARDS_OR_STALE', 0)


def test_missing_version_fields_never_imply_continuity():
    exchange = StockInstrumentedMexc()
    exchange._observe(dict(fromVersion='10', toVersion='16'), 'BTC/USDT')
    row = exchange._observe(dict(fromVersion='17'), 'BTC/USDT')
    assert row['continuity'] == 'MISSING_VERSION_FIELDS'
    row = exchange._observe(dict(fromVersion='20', toVersion='25'), 'BTC/USDT')
    assert row['previous_raw_tail'] is None and row['continuity'] != 'CONTIGUOUS'
    assert snapshot_relation(None, 20, 15) == 'UNKNOWN'


def test_installed_class_methods_and_configuration_not_globally_replaced():
    original = ccxt.pro.mexc.handle_delta
    exchange = StockInstrumentedMexc({'newUpdates': True, 'options': {'defaultType': 'spot'}})
    assert ccxt.pro.mexc.handle_delta is original
    assert exchange.options.get('watchOrderBook', {}).get('snapshotDelay', 25) == 25
    assert not exchange.apiKey and not exchange.secret
