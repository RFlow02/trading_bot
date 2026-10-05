from research.mexc_book_instrumentation import StockInstrumentedMexc
from research.mexc_book_patch import PatchedInstrumentedMexc


def test_patch_selects_and_stores_range_tail():
    exchange = PatchedInstrumentedMexc()
    snapshot = dict(bids=[[100, 5]], asks=[[101, 2]], nonce=1012)
    cache = [dict(fromVersion='1010', toVersion='1016', bids=[], asks=[]),
             dict(fromVersion='1017', toVersion='1021', bids=[], asks=[])]
    assert exchange.get_cache_index(snapshot, cache) == 0
    assert exchange.bootstrap_attempts[0]['stock_selected_index'] == 1
    assert exchange.bootstrap_attempts[0]['patched_selected_index'] == 0
    maintained = exchange.order_book(snapshot)
    exchange.handle_deltas(maintained, cache)
    assert maintained['nonce'] == 1021
    assert exchange.bootstrap_attempts[0]['first_applied_push']['snapshot_relation'] == 'STRADDLES_SNAPSHOT'


def test_patch_ignores_tail_at_current_version():
    exchange = PatchedInstrumentedMexc()
    maintained = exchange.order_book(dict(bids=[[100, 5]], asks=[[101, 2]], nonce=1016))
    exchange.handle_delta(maintained, dict(fromVersion='1010', toVersion='1016', bids=[dict(price='100', quantity='0')], asks=[]))
    assert list(maintained['bids']) == [[100, 5]] and maintained['nonce'] == 1016
    assert exchange.version_frames[0]['applications'][0]['applied'] is False


def test_original_first_range_guard_preserved_in_both_arms():
    for cls in (StockInstrumentedMexc, PatchedInstrumentedMexc):
        exchange = cls()
        assert exchange.get_cache_index(dict(bids=[], asks=[], nonce=100),
                                        [dict(fromVersion='102', toVersion='110', bids=[], asks=[])]) == -1


def test_single_id_fallback_matches_both_arms_for_new_update():
    for key in ('r', 'version'):
        states = []
        for cls in (StockInstrumentedMexc, PatchedInstrumentedMexc):
            exchange = cls()
            maintained = exchange.order_book(dict(bids=[[100, 5]], asks=[[101, 2]], nonce=10))
            delta = {key: '11', 'bids': [dict(p='100', v='6')], 'asks': []}
            assert exchange.get_cache_index(maintained, [delta]) == 0
            exchange.handle_delta(maintained, delta)
            states.append((list(maintained['bids']), maintained['nonce']))
        assert states[0] == states[1] == ([[100, 6]], 11)
