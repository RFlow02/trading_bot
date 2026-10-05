from copy import deepcopy

from research.mexc_book_coverage_fidelity import compare_reference, find_bracket, quantity_agrees, reconstruct_pre
from research.mexc_book_coverage_models import PairedCoverageBook
from research.research_tests.test_mexc_book_coverage_models import seed, update
from research.run_mexc_book_coverage_ab import load_config


def config():
    result = load_config()
    result['shallow_depth'] = 2
    return result


def events(*deltas):
    return [dict(index=index, from_version=int(delta['fromVersion']), to_version=int(delta['toVersion']),
                 received_monotonic_ns=1000+index, delta=delta) for index, delta in enumerate(deltas)]


def reference_at(nonce, **overrides):
    reference = seed()
    reference['nonce'] = nonce
    reference.update(overrides)
    return reference


def test_reference_exact_tail_boundary_reconstructs_observable_pre():
    data = events(update(bids=[(99.99, 8)]), update(1017, 1021, asks=[(100.02, 9)]))
    bracket = find_bracket(1012, data, 1016, 1002, 2)
    assert bracket['aligned'] and not bracket['straddles'] and bracket['alignment_kind'] == 'EXACT_BOUNDARY'
    assert bracket['pre_event_indices'] == [0] and bracket['pre_version'] == 1016
    pre = reconstruct_pre(seed(), data, bracket, config())
    assert pre.deep['nonce'] == 1016 and dict(pre.deep['bids'])[99.99] == 8


def test_reference_inside_aggregate_does_not_invent_intermediate_state():
    data = events(update(bids=[(99.99, 8)]))
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    assert bracket['straddles'] and bracket['alignment_kind'] == 'STRADDLE'
    assert pre.deep['nonce'] == 1012 and dict(pre.deep['bids'])[99.99] == 5


def test_straddle_touched_quantity_difference_is_explained():
    data = events(update(bids=[(99.99, 8)]))
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    reference = reference_at(1014)
    reference['bids'][0][1] = 7
    result = compare_reference(pre, reference, bracket, data, config())
    bid = result['arms']['deep']['bids']
    assert bid['counts']['EXPLAINED_BY_STRADDLE_PUSH']['QUANTITY_MISMATCH'] == 1
    assert bid['counts']['UNEXPLAINED']['MATERIAL_QUANTITY_MISMATCH'] == 0
    assert bid['eligible_shared_positive_quantity_count'] == 4


def test_untouched_price_quantity_difference_remains_unexplained():
    data = events(update(bids=[(99.99, 8)]))
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    reference = reference_at(1014)
    reference['bids'][3][1] = 9
    result = compare_reference(pre, reference, bracket, data, config())
    assert result['arms']['deep']['bids']['counts']['UNEXPLAINED']['MATERIAL_QUANTITY_MISMATCH'] == 1


def test_straddle_deletion_explains_ws_only_presence():
    data = events(update(bids=[(99.99, 0)]))
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    result = compare_reference(pre, reference_at(1014, bids=seed()['bids'][1:]), bracket, data, config())
    assert result['arms']['deep']['bids']['counts']['EXPLAINED_BY_STRADDLE_PUSH']['WS_ONLY'] == 1


def test_exact_boundary_does_not_excuse_price_touched_only_by_future_push():
    data = events(update(bids=[(99.99, 8)]), update(1017, 1021, bids=[(99.99, 10)]))
    bracket = find_bracket(1012, data, 1016, 1002, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    result = compare_reference(pre, reference_at(1016), bracket, data, config())
    assert result['arms']['deep']['bids']['counts']['UNEXPLAINED']['MATERIAL_QUANTITY_MISMATCH'] == 1
    assert result['arms']['deep']['bids']['counts']['EXPLAINED_BY_STRADDLE_PUSH']['QUANTITY_MISMATCH'] == 0


def test_missing_surrounding_push_is_unaligned_not_fidelity_failure():
    data = events(update())
    bracket = find_bracket(1012, data, 1030, 1001, 2)
    assert not bracket['aligned'] and bracket['reason'] == 'NO_NEXT_PUSH_WITHIN_TIMEOUT'
    assert reconstruct_pre(seed(), data, bracket, config()) is None
    pair = PairedCoverageBook(seed(), 2)
    result = compare_reference(pair, reference_at(1030), bracket, data, config())
    assert result['arms']['shallow']['bids']['counts']['UNALIGNED']['REST_ONLY'] == 3
    assert result['arms']['deep']['bids']['presence_error_rate'] is None
    assert result['outer_closure']['bids']['quantity_aware_closure_rate'] is None


def test_next_push_after_frozen_timeout_and_older_reference_are_unaligned():
    data = events(update())
    data[0]['received_monotonic_ns'] = 2_000_001_001
    assert not find_bracket(1012, data, 1014, 1000, 2)['aligned']
    assert find_bracket(1012, data, 1000, 1000, 2)['reason'] == 'REFERENCE_OLDER_THAN_SEED_OR_UNKNOWN_NONCE'


def test_gap_around_reference_is_not_a_valid_bracket():
    data = events(update(), update(1020, 1025))
    result = find_bracket(1012, data, 1018, 1002, 2)
    assert not result['aligned'] and result['reason'] == 'GAP_AROUND_REFERENCE'


def test_shallow_outer_rest_only_is_closed_by_deep_presence_and_quantity():
    data = events(update())
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    result = compare_reference(pre, reference_at(1014), bracket, data, config())
    closure = result['outer_closure']['bids']
    assert closure['shallow_rest_only_unexplained_count'] == 3
    assert closure['presence_closure_rate'] == closure['quantity_aware_closure_rate'] == 1


def test_outer_presence_closed_but_wrong_deep_quantity_not_fully_closed():
    data = events(update())
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    reference = reference_at(1014)
    reference['bids'][2][1] = 10
    result = compare_reference(pre, reference, bracket, data, config())
    closure = result['outer_closure']['bids']
    assert closure['presence_closure_rate'] == 1 and closure['quantity_aware_closure_rate'] == 2/3


def test_missing_deep_outer_price_is_not_closed():
    data = events(update())
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    reference = reference_at(1014)
    reference['bids'].insert(3, [99.85, 10])
    result = compare_reference(pre, reference, bracket, data, config())
    assert result['outer_closure']['bids']['presence_closure_rate'] == 3/4
    assert result['arms']['deep']['bids']['counts']['UNEXPLAINED']['REST_ONLY'] == 1


def test_unexplained_near_touch_ws_only_is_retained_above_rest_best():
    data = events(update(bids=[(100, 3)]), update(1017, 1021))
    bracket = find_bracket(1012, data, 1016, 1002, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    result = compare_reference(pre, reference_at(1016), bracket, data, config())
    assert result['arms']['deep']['bids']['counts']['UNEXPLAINED']['WS_ONLY'] == 1
    assert result['arms']['deep']['bids']['unexplained_near_touch']['WS_ONLY'] == 1


def test_rest_returned_frontier_does_not_make_far_model_levels_phantoms():
    data = events(update())
    bracket = find_bracket(1012, data, 1014, 1001, 2)
    pre = reconstruct_pre(seed(), data, bracket, config())
    result = compare_reference(pre, reference_at(1014, bids=seed()['bids'][:3]), bracket, data, config())
    assert result['arms']['deep']['bids']['counts']['UNEXPLAINED']['WS_ONLY'] == 0
    assert result['arms']['deep']['bids']['eligible_union_count'] == 3


def test_quantity_zero_missing_and_tolerance_boundary_are_explicit():
    assert quantity_agrees(0, 0, .05)
    assert not quantity_agrees(None, 0, .05) and not quantity_agrees(1, 0, .05)
    assert quantity_agrees(105, 100, .05) and not quantity_agrees(105.01, 100, .05)
