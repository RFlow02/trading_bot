import ast
from pathlib import Path

from research.mexc_book_ab_models import analyze_bootstrap, replay_bootstrap
from research.mexc_book_instrumentation import StockInstrumentedMexc, range_relation
from research.mexc_book_patch import PatchedInstrumentedMexc


def snapshot():
    return dict(bids=[[100, 5], [99, 8], [98, 3]], asks=[[101, 2]], nonce=1012)


def deltas():
    return [dict(fromVersion='1010', toVersion='1016', bids=[dict(price='100', quantity='0'),
                 dict(price='99', quantity='9'), dict(price='97', quantity='2'), dict(price='96', quantity='1')], asks=[]),
            dict(fromVersion='1017', toVersion='1021', bids=[dict(price='95', quantity='4')], asks=[])]


def test_straddling_range_stock_skips_patched_keeps():
    stock = replay_bootstrap(snapshot(), deltas(), 'stock')
    patched = replay_bootstrap(snapshot(), deltas(), 'patched')
    assert stock['selected_index'] == 1 and patched['selected_index'] == 0
    assert stock['book']['nonce'] == 1017 and patched['book']['nonce'] == 1021


def test_straddle_deletion_stock_retains_phantom_patched_removes():
    stock = dict(replay_bootstrap(snapshot(), deltas(), 'stock')['book']['bids'])
    patched = dict(replay_bootstrap(snapshot(), deltas(), 'patched')['book']['bids'])
    assert stock[100] == 5 and 100 not in patched


def test_straddle_quantity_stock_stale_patched_updated():
    stock = dict(replay_bootstrap(snapshot(), deltas(), 'stock')['book']['bids'])
    patched = dict(replay_bootstrap(snapshot(), deltas(), 'patched')['book']['bids'])
    assert stock[99] == 8 and patched[99] == 9


def test_straddle_new_levels_missing_only_from_stock():
    stock = dict(replay_bootstrap(snapshot(), deltas(), 'stock')['book']['bids'])
    patched = dict(replay_bootstrap(snapshot(), deltas(), 'patched')['book']['bids'])
    assert 97 not in stock and 96 not in stock
    assert patched[97] == 2 and patched[96] == 1
    assert stock[95] == patched[95] == 4


def test_fully_stale_push_ignored_in_patched():
    exchange = PatchedInstrumentedMexc()
    maintained = exchange.order_book(snapshot())
    exchange.handle_delta(maintained, dict(fromVersion='1000', toVersion='1012', bids=[dict(price='100', quantity='0')], asks=[]))
    assert dict(maintained['bids'])[100] == 5 and maintained['nonce'] == 1012


def test_contiguous_steady_state_ladders_equivalent_nonce_semantics_intentionally_differ():
    updates = [dict(fromVersion='1013', toVersion='1016', bids=[dict(price='100', quantity='0')], asks=[]),
               dict(fromVersion='1017', toVersion='1021', bids=[dict(price='99', quantity='9')], asks=[])]
    states = [replay_bootstrap(snapshot(), updates, arm)['book'] for arm in ('stock', 'patched')]
    assert states[0]['bids'] == states[1]['bids'] and states[0]['asks'] == states[1]['asks']
    assert states[0]['nonce'] == 1017 and states[1]['nonce'] == 1021


def test_actual_midstream_gap_visible_without_adding_a_new_guard_or_resync():
    for cls in (StockInstrumentedMexc, PatchedInstrumentedMexc):
        exchange = cls()
        maintained = exchange.order_book(snapshot())
        updates = [dict(fromVersion='1013', toVersion='1016', bids=[], asks=[]),
                   dict(fromVersion='1020', toVersion='1025', bids=[], asks=[])]
        for delta in updates:
            exchange.handle_delta(maintained, delta)
        assert exchange.version_frames[1]['continuity'] == 'GAP'
        assert exchange.version_frames[1]['gap_size'] == 3


def test_overlap_without_loss_classified_separately():
    assert range_relation(1014, 1020, 1016) == ('OVERLAP', 0)
    assert range_relation(1010, 1016, 1020) == ('BACKWARDS_OR_STALE', 0)
    assert range_relation(1021, 1021, 1020) == ('CONTIGUOUS', 0)


def test_missing_versions_never_fabricate_native_continuity():
    assert range_relation(None, 1020, 1016) == ('MISSING_VERSION_FIELDS', None)
    assert range_relation(1017, None, 1016) == ('MISSING_VERSION_FIELDS', None)


def test_instrumentation_and_models_import_no_production_policy_modules():
    root = Path(__file__).resolve().parents[1]
    for name in ('mexc_book_instrumentation.py', 'mexc_book_patch.py', 'mexc_book_ab_models.py'):
        tree = ast.parse((root/name).read_text(encoding='utf-8'))
        imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert not any(module and module.split('.')[0] in ('market_data', 'quote_engine', 'oms', 'accounting', 'paper_execution', 'replay') for module in imports)


def test_same_input_model_attribution_and_actual_arm_state():
    exchange = StockInstrumentedMexc()
    exchange.get_cache_index(snapshot(), deltas())
    attempt = exchange.bootstrap_attempts[0]
    attempt['actual_post_splice'] = replay_bootstrap(snapshot(), deltas(), 'stock')['book']
    analysis = analyze_bootstrap(attempt, 'stock')
    assert analysis['causal_opportunity'] and analysis['actual_matches_own_arm']
    assert analysis['actual_differs_from_patched']
    assert analysis['stock_vs_patched_difference_count'] == 4
    deleted = next(row for row in analysis['stock_vs_patched_differences'] if row['price'] == 100)
    assert deleted['initial_quantity'] == 5 and deleted['right_quantity'] is None
    attempt['actual_post_splice'] = replay_bootstrap(snapshot(), deltas(), 'patched')['book']
    analysis = analyze_bootstrap(attempt, 'patched')
    assert analysis['actual_matches_own_arm'] and not analysis['actual_differs_from_patched']
