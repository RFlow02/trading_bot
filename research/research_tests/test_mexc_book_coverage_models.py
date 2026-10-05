import ast
from copy import deepcopy
from pathlib import Path

import pytest

from research.mexc_book_coverage_models import (
    COVERAGE_COLUMNS, PairedCoverageBook, frozen_bands, in_region, native_relation, ratio, structural_state,
)


def seed():
    return dict(bids=[[99.99, 5], [99.98, 8], [99.9, 3], [99.8, 2], [99.6, 4]],
                asks=[[100.01, 6], [100.02, 7], [100.1, 3], [100.2, 2], [100.4, 4]], nonce=1012)


def update(start=1010, tail=1016, **sides):
    return dict(fromVersion=str(start), toVersion=str(tail), **{
        side: [dict(price=str(price), quantity=str(quantity)) for price, quantity in sides.get(side, [])]
        for side in ('bids', 'asks')})


def test_one_snapshot_same_nonce_bbo_and_no_input_aliasing():
    source = seed()
    original = deepcopy(source)
    models = PairedCoverageBook(source, 2)
    assert models.shallow['nonce'] == models.deep['nonce'] == 1012
    assert models.shallow['bids'][0] == models.deep['bids'][0]
    assert models.shallow['asks'][0] == models.deep['asks'][0]
    models.apply(update(bids=[(99.99, 9)]))
    assert source == original


def test_shallow_is_exact_top_n_and_deep_full_returned_snapshot():
    models = PairedCoverageBook(seed(), 2)
    assert list(models.shallow['bids']) == seed()['bids'][:2]
    assert list(models.shallow['asks']) == seed()['asks'][:2]
    assert list(models.deep['bids']) == seed()['bids']
    assert list(models.deep['asks']) == seed()['asks']


def test_inner_state_identical_at_seed_on_both_sides():
    row = PairedCoverageBook(seed(), 2).observations[0]
    for side in ('bid', 'ask'):
        assert row[f'inner_{side}_level_difference_count'] == 0
        assert row[f'inner_{side}_quantity_mismatch_count'] == 0
        assert row[f'inner_{side}_notional_ratio'] == 1


def test_outer_initial_absence_and_explicit_denominator():
    row = PairedCoverageBook(seed(), 2).observations[0]
    for side in ('bid', 'ask'):
        assert row[f'outer_{side}_shallow_count'] == 0
        assert row[f'outer_{side}_deep_count'] == 3
        assert row[f'outer_{side}_level_coverage_ratio'] == 0
        assert row[f'outer_{side}_missing_deep_count'] == 3


def test_same_native_push_is_applied_to_both_using_tail_semantics():
    models = PairedCoverageBook(seed(), 2)
    assert models.apply(update(bids=[(99.99, 12)], asks=[(100.01, 9)]))
    assert models.shallow['nonce'] == models.deep['nonce'] == 1016
    assert dict(models.shallow['bids'])[99.99] == dict(models.deep['bids'])[99.99] == 12


def test_outer_missing_price_revealed_when_touched_positive():
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(bids=[(99.9, 7)], asks=[(100.1, 8)]))
    row = models.observe(1)
    assert row['outer_bid_level_coverage_ratio'] == row['outer_ask_level_coverage_ratio'] == 1/3
    assert models.summary(35)['revealed_initial_missing_count'] == dict(bids=1, asks=1)


def test_zero_quantity_deletes_level_from_both_without_claiming_revelation():
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(bids=[(99.99, 0), (99.9, 0)]))
    models.observe(1)
    assert 99.99 not in dict(models.shallow['bids']) and 99.99 not in dict(models.deep['bids'])
    assert 99.9 not in dict(models.deep['bids'])
    summary = models.summary(35)
    assert summary['deleted_initial_missing_count']['bids'] == 1
    assert summary['revealed_initial_missing_count']['bids'] == 0


def test_quantity_update_has_exact_overlapping_equality():
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(asks=[(100.02, 123.5)]))
    row = models.observe(1)
    assert dict(models.shallow['asks'])[100.02] == dict(models.deep['asks'])[100.02] == 123.5
    assert row['inner_ask_quantity_mismatch_count'] == 0


def test_untouched_outer_price_stays_absent_from_shallow():
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(bids=[(99.9, 7)]))
    assert 99.8 not in dict(models.shallow['bids']) and dict(models.deep['bids'])[99.8] == 2


def test_many_identical_updates_preserve_exact_inner_equality():
    models = PairedCoverageBook(seed(), 2)
    for index in range(12):
        models.apply(update(1013+index, 1013+index, bids=[(99.99, index+1), (99.7, index)], asks=[(100.02, 13-index)]))
        models.observe(index+1)
    assert not models.summary(35)['inner_correctness_divergence']
    assert not models.summary(35)['nonce_divergence']


def test_native_first_and_contiguous_are_distinct():
    assert native_relation(1010, 1016, None) == ('FIRST_OBSERVATION', None)
    assert native_relation(1017, 1021, 1016) == ('CONTIGUOUS', 0)


def test_positive_gap_has_exact_size_and_is_not_repaired():
    assert native_relation(1020, 1025, 1016) == ('GAP', 3)
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(1020, 1025, bids=[(99.99, 9)]))
    assert models.deep['nonce'] == 1025


def test_overlap_is_not_positive_gap():
    assert native_relation(1014, 1020, 1016) == ('OVERLAP', 0)


def test_backwards_and_stale_ranges_explicit():
    assert native_relation(1010, 1016, 1021) == ('BACKWARDS', 0)
    models = PairedCoverageBook(seed(), 2)
    assert not models.apply(update(1000, 1012, bids=[(99.99, 0)]))
    assert 99.99 in dict(models.deep['bids'])


def test_missing_or_invalid_native_ranges_are_unknown():
    assert native_relation(None, 1020, 1016) == ('UNKNOWN', None)
    assert native_relation(1017, None, 1016) == ('UNKNOWN', None)
    assert native_relation(1020, 1017, 1016) == ('UNKNOWN', None)


def test_absolute_bands_do_not_move_with_book_prices():
    models = PairedCoverageBook(seed(), 2)
    original = deepcopy(models.bands)
    models.apply(update(bids=[(100.1, 9)], asks=[(100.01, 0), (100.02, 0)]))
    models.observe(1)
    assert models.bands == original
    assert models.observations[-1]['bid_prices_above_initial_midpoint_count'] == 1


def test_inner_outer_boundary_belongs_only_to_inner():
    bands = frozen_bands(seed(), 2)
    assert in_region(99.98, 'bids', 'inner', bands) and not in_region(99.98, 'bids', 'outer', bands)
    assert in_region(100.02, 'asks', 'inner', bands) and not in_region(100.02, 'asks', 'outer', bands)


def test_empty_outer_is_reported_without_fabricated_ratio():
    models = PairedCoverageBook(seed(), 5, band_percent=.1)
    assert models.bands['bids']['outer_empty'] and models.bands['asks']['outer_empty']
    row = models.observations[0]
    assert row['outer_bid_deep_count'] == 0 and row['outer_bid_level_coverage_ratio'] is None
    assert models.summary(35)['time_to_level_coverage']['bids']['0.5']['applicable'] is False


def test_zero_denominator_is_none():
    assert ratio(0, 0) is None and ratio(10, 0) is None and ratio(0, 10) == 0


def test_no_initial_deep_outer_levels_is_not_a_censored_coverage_deficit():
    models = PairedCoverageBook(seed(), 5)
    assert models.observations[0]['outer_bid_level_coverage_ratio'] is None
    models.apply(update(bids=[(99.55, 4)]))
    models.observe(1)
    assert models.observations[-1]['outer_bid_level_coverage_ratio'] == 1
    result = models.summary(35)['time_to_level_coverage']['bids']['0.5']
    assert result['seconds'] is None and not result['right_censored'] and not result['applicable']


def test_unknown_initial_nonce_cannot_be_used_as_shared_version():
    source = seed()
    source['nonce'] = None
    with pytest.raises(ValueError, match='integer nonce'):
        PairedCoverageBook(source, 2)


def test_coverage_curve_and_change_times_track_native_touches():
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(bids=[(99.9, 7), (99.8, 2)]))
    models.observe(5)
    models.apply(update(1017, 1021, bids=[(99.6, 4)]))
    models.observe(15)
    assert [row['outer_bid_level_coverage_ratio'] for row in models.observations] == [0, 2/3, 1]
    assert [row['seconds'] for row in models.coverage_changes if row['side'] == 'bids'] == [0, 5, 15]
    times = models.summary(35)['time_to_level_coverage']['bids']
    assert times['0.5']['seconds'] == 5 and times['0.95']['seconds'] == 15
    assert len(models.compact_observations()[0]) == len(COVERAGE_COLUMNS)


def test_time_to_coverage_is_right_censored_not_assumed_at_end():
    models = PairedCoverageBook(seed(), 2)
    record = models.summary(35)['time_to_level_coverage']['bids']['0.99']
    assert record == dict(seconds=None, right_censored=True, applicable=True, observation_end_seconds=35)


def test_crossing_and_empty_unsorted_invalid_structure_are_detected():
    source = seed()
    source['bids'].reverse()
    assert not structural_state(source)['bids_sorted']
    source = seed()
    source['asks'] = []
    assert structural_state(source)['empty_ask'] and not structural_state(source)['valid']
    source = seed()
    source['bids'][0][1] = float('nan')
    assert not structural_state(source)['finite_positive']
    models = PairedCoverageBook(seed(), 2)
    models.apply(update(bids=[(100.02, 3)]))
    models.observe(1)
    models.observe(2)
    intervals = models.summary(35)['crossing_intervals']['deep']
    assert intervals[0] == dict(first_observed_seconds=1, last_observed_seconds=2, end_seconds=35,
                                observed_span_seconds=34, right_censored=True)


def test_bad_initial_seed_and_depth_rejected():
    for depth in (0, -1, True):
        with pytest.raises(ValueError):
            PairedCoverageBook(seed(), depth)
    source = seed()
    source['bids'][0][0] = 101
    with pytest.raises(ValueError):
        PairedCoverageBook(source, 2)


def test_models_reuse_patch_and_import_no_production_policy():
    path = Path(__file__).resolve().parents[1]/'mexc_book_coverage_models.py'
    tree = ast.parse(path.read_text())
    imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert 'research.mexc_book_patch' in imports
    assert not any(name and name.split('.')[0] in ('market_data', 'quote_engine', 'oms', 'paper_execution', 'accounting') for name in imports)
