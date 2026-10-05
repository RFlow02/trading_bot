"""Pre-registered trial-level coverage/fidelity decisions and smoke gates."""

from collections import Counter
import math

from research.mexc_book_ab_analysis import distribution
from research.mexc_book_coverage_models import native_relation, ratio
from research.mexc_book_coverage_fidelity import KINDS, LABELS


def _external_pool(references, config):
    independent = [row for row in references if row['requested_seconds'] in config['independent_reference_times_seconds']]
    aligned = [row for row in independent if row['fidelity']['aligned']]
    closure, arms = {}, {}
    for side in ('bids', 'asks'):
        keys = ('shallow_rest_only_unexplained_count', 'presence_closed_count', 'quantity_closed_count')
        total = {key: sum(row['fidelity']['outer_closure'][side][key] for row in aligned) for key in keys}
        closure[side] = dict(**total, presence_closure_rate=ratio(total['presence_closed_count'], total[keys[0]]),
            quantity_aware_closure_rate=ratio(total['quantity_closed_count'], total[keys[0]]))
    for arm in ('shallow', 'deep'):
        arms[arm] = {}
        for side in ('bids', 'asks'):
            counts = {label: {kind: sum(row['fidelity']['arms'][arm][side]['counts'][label][kind] for row in independent)
                             for kind in KINDS} for label in LABELS}
            union = sum(row['fidelity']['arms'][arm][side]['eligible_union_count'] for row in aligned)
            shared = sum(row['fidelity']['arms'][arm][side]['eligible_shared_positive_quantity_count'] for row in aligned)
            near = {kind: sum(row['fidelity']['arms'][arm][side]['unexplained_near_touch'][kind] for row in aligned) for kind in KINDS}
            failure_points = sum(any(row['fidelity']['arms'][arm][side]['unexplained_near_touch'][kind]
                                    for kind in ('WS_ONLY', 'REST_ONLY', 'MATERIAL_QUANTITY_MISMATCH')) for row in aligned)
            unexplained = counts['UNEXPLAINED']
            arms[arm][side] = dict(counts=counts, eligible_union_observations=union, eligible_shared_positive_quantity_observations=shared,
                presence_error_rate=ratio(unexplained['WS_ONLY']+unexplained['REST_ONLY'], union),
                material_quantity_error_rate=ratio(unexplained['MATERIAL_QUANTITY_MISMATCH'], shared),
                unexplained_near_touch=near, near_touch_failure_checkpoint_count=failure_points)
    return dict(independent_checkpoint_count=len(independent), aligned_checkpoint_count=len(aligned),
                unaligned_checkpoint_count=len(independent)-len(aligned), arms=arms, outer_closure=closure,
                near_touch_band_fully_comparable=bool(aligned and all(row['fidelity']['near_touch_region_fully_inside_frozen_band'] for row in aligned)))


def summarize_trial(frames, paired, references, error, model_checks, config):
    counts = Counter()
    gaps = []
    for row in frames:
        relation, gap = native_relation(row['from_version'], row['to_version'], row['previous_raw_tail'])
        counts[relation] += 1
        if relation == 'GAP':
            gaps.append(dict(size=gap, received_monotonic_ns=row['received_monotonic_ns']))
    native_clean = bool(frames and set(counts) <= {'FIRST_OBSERVATION', 'CONTIGUOUS'})
    clean_input = native_clean and error is None
    external = _external_pool(references, config)
    model_match = bool(model_checks and all(row['matches'] for row in model_checks))
    interpretable = bool(clean_input and paired and model_match and external['near_touch_band_fully_comparable'] and
                         external['aligned_checkpoint_count'] >= config['minimum_independent_aligned_references_per_trial'])
    closure_rates = [row['quantity_aware_closure_rate'] for row in external['outer_closure'].values()
                     if row['shallow_rest_only_unexplained_count']]
    closure_pass = bool(closure_rates and all(value >= config['quantity_aware_closure_threshold'] for value in closure_rates))
    deep = external['arms']['deep']
    fidelity_pass = all(row['presence_error_rate'] is not None and row['presence_error_rate'] <= config['deep_presence_error_rate_max'] and
                        row['material_quantity_error_rate'] is not None and row['material_quantity_error_rate'] <= config['deep_material_quantity_error_rate_max']
                        for row in deep.values())
    presence_failure = any(row['presence_error_rate'] is not None and row['presence_error_rate'] > config['deep_presence_error_rate_max'] for row in deep.values())
    quantity_failure = any(row['material_quantity_error_rate'] is not None and row['material_quantity_error_rate'] > config['deep_material_quantity_error_rate_max'] for row in deep.values())
    repeated_near = any(row['near_touch_failure_checkpoint_count'] >= config['repeated_near_touch_failure_checkpoints'] for row in deep.values())
    fidelity_pass = bool(fidelity_pass and not repeated_near)
    initial_material = bool(paired and any(
        paired['initial'][f'outer_{side}_deep_count'] and paired['initial'][f'outer_{side}_missing_deep_count']/paired['initial'][f'outer_{side}_deep_count'] >= config['initial_outer_material_missing_fraction']
        for side in ('bid', 'ask')))
    outer_opportunity = bool(initial_material and closure_rates)
    inner_divergence = bool(paired and paired['inner_correctness_divergence'])
    deep_structural = bool(paired and paired['structural_error_observations']['deep'])
    recovery = bool(paired and sum(paired['revealed_initial_missing_count'].values()))
    flags = []
    if native_clean: flags.append('CLEAN_CONTINUITY')
    if gaps: flags.append('NATIVE_VERSION_GAP')
    if not native_clean: flags.append('NATIVE_EVIDENCE_NOT_CLEAN')
    flags.append('INNER_CORRECTNESS_DIVERGENCE' if inner_divergence else 'INNER_CONSISTENT' if paired else 'PAIRED_MODEL_UNAVAILABLE')
    if initial_material: flags.append('OUTER_INITIAL_COVERAGE_DEFICIT')
    if recovery: flags.append('OUTER_COVERAGE_RECOVERING')
    if paired and any(paired['final'][f'outer_{side}_missing_deep_count'] for side in ('bid', 'ask')): flags.append('OUTER_PERSISTENT_COVERAGE_DEFICIT')
    if interpretable and fidelity_pass: flags.append('DEEP_FIDELITY_CLEAN')
    if presence_failure: flags.append('DEEP_UNEXPLAINED_PRESENCE_ERROR')
    if quantity_failure: flags.append('DEEP_UNEXPLAINED_QUANTITY_ERROR')
    if repeated_near: flags.append('DEEP_REPEATED_NEAR_TOUCH_ERROR')
    if deep_structural: flags.append('DEEP_STRUCTURAL_INVALID')
    for arm in ('shallow', 'deep'):
        if paired and paired['crossing_intervals'][arm]: flags.append('CROSSED_'+arm.upper())
    if any(row['counts']['EXPLAINED_BY_STRADDLE_PUSH'][kind] for side in external['arms'].values() for row in side.values() for kind in KINDS): flags.append('REST_STRADDLE_EXPLAINED')
    if external['unaligned_checkpoint_count']: flags.append('REST_UNALIGNED')
    if model_checks and not model_match: flags.append('ACTUAL_DEEP_MODEL_DISAGREEMENT')
    if error: flags.append('TRIAL_FAILED')
    explained = sum(row['counts']['EXPLAINED_BY_STRADDLE_PUSH'][kind] for side in external['arms'].values() for row in side.values()
                    for kind in ('WS_ONLY', 'REST_ONLY', 'QUANTITY_MISMATCH'))
    all_differences = sum(row['counts'][label][kind] for side in external['arms'].values() for row in side.values()
                          for kind in ('WS_ONLY', 'REST_ONLY', 'QUANTITY_MISMATCH') for label in LABELS)
    return dict(flags=flags, native_continuity_counts=dict(counts), native_gap_count=len(gaps),
                native_max_gap_size=max((row['size'] for row in gaps), default=0), first_gap=gaps[0] if gaps else None,
                clean_contiguous_input=clean_input, clean_interpretable=interpretable, actual_deep_matches_model=model_match,
                inner_correctness_divergence=inner_divergence, deep_structural_error=deep_structural,
                initial_material_outer_deficit=initial_material, outer_opportunity=outer_opportunity,
                positive_touch_driven_recovery=recovery, quantity_closure_pass=closure_pass, deep_fidelity_pass=fidelity_pass,
                deep_fidelity_failure=presence_failure or quantity_failure or repeated_near, repeated_near_touch_failure=repeated_near,
                external=external, explained_difference_fraction=ratio(explained, all_differences))


def round_one_stop(trials, config):
    clean = [trial for trial in trials if trial['metrics']['clean_interpretable']]
    input_clean = [trial for trial in trials if trial['metrics']['clean_contiguous_input']]
    checks = dict(
        all_round_one_attempts_complete=len(trials) == config['round_1_attempts'],
        enough_clean_interpretable=len(clean) >= config['minimum_clean_round_1_trials'],
        enough_outer_opportunities=sum(t['metrics']['outer_opportunity'] for t in clean) >= config['minimum_outer_opportunity_trials'],
        zero_inner_divergence=not any(t['metrics']['inner_correctness_divergence'] for t in input_clean),
        no_deep_cross_or_structure=not any(t['metrics']['deep_structural_error'] for t in input_clean),
        no_gaps_in_clean_subset=not any(t['metrics']['native_gap_count'] for t in clean),
        consistent_quantity_closure=sum(t['metrics']['quantity_closure_pass'] for t in clean) >= config['minimum_closure_passing_round_1_trials'],
        high_deep_fidelity=bool(clean and all(t['metrics']['deep_fidelity_pass'] for t in clean) and
                               not any(t['metrics']['deep_fidelity_failure'] for t in input_clean)))
    return dict(stop_after_round_one=all(checks.values()), checks=checks,
                clean_interpretable_trials=len(clean), outer_opportunity_trials=sum(t['metrics']['outer_opportunity'] for t in clean),
                closure_passing_trials=sum(t['metrics']['quantity_closure_pass'] for t in clean),
                action='STOP_AT_10' if all(checks.values()) else 'EXACTLY_10_ADDITIONAL_ATTEMPTS')


def choose_concurrency(smoke, config):
    thresholds = config['smoke']
    health = smoke['health']
    network_failure = bool(health['failed_trials'] or health['http_429_or_throttler_errors'] or health['ws_failures'])
    checks = dict(two_instances=smoke['attempted_trials'] == thresholds['instances'],
        network_healthy=not network_failure, native_ranges_clean=health['native_anomaly_count'] == 0,
        no_local_drop_or_backlog=health['local_input_drop_count'] == 0 and health['input_queue_backlog_max'] == 0 and health['writer_queue_backlog_max'] == 0,
        loop_p95=health['event_loop_lag_ms']['p95'] is not None and health['event_loop_lag_ms']['p95'] <= thresholds['event_loop_lag_p95_ms_max'],
        loop_max=health['event_loop_lag_ms']['maximum'] is not None and health['event_loop_lag_ms']['maximum'] <= thresholds['event_loop_lag_max_ms_max'],
        callback_p95=health['native_callback_ms']['p95'] is not None and health['native_callback_ms']['p95'] <= thresholds['native_callback_p95_ms_max'],
        callback_max=health['native_callback_ms']['maximum'] is not None and health['native_callback_ms']['maximum'] <= thresholds['native_callback_max_ms_max'],
        cpu=health['process_cpu_one_core_percent'] <= thresholds['process_cpu_one_core_percent_max'])
    selected = thresholds['network_failure_main_concurrency'] if network_failure else thresholds['healthy_main_concurrency'] if all(checks.values()) else thresholds['unhealthy_main_concurrency']
    return dict(healthy=all(checks.values()), checks=checks, selected_concurrency=selected)


def campaign_summary(trials, config):
    metrics = [trial['metrics'] for trial in trials]
    clean = [trial for trial in trials if trial['metrics']['clean_interpretable']]
    input_clean = [trial for trial in trials if trial['metrics']['clean_contiguous_input']]
    native, flags = Counter(), Counter()
    for row in metrics:
        native.update(row['native_continuity_counts']); flags.update(row['flags'])
    external_counts = {}
    for subset, selected in (('all_attempts', trials), ('clean_interpretable', clean)):
        external_counts[subset] = dict(
            independent_checkpoints=sum(t['metrics']['external']['independent_checkpoint_count'] for t in selected),
            aligned_checkpoints=sum(t['metrics']['external']['aligned_checkpoint_count'] for t in selected),
            unaligned_checkpoints=sum(t['metrics']['external']['unaligned_checkpoint_count'] for t in selected),
            arms={arm: {side: dict(
                counts={label: {kind: sum(t['metrics']['external']['arms'][arm][side]['counts'][label][kind] for t in selected)
                                for kind in KINDS} for label in LABELS},
                unexplained_near_touch={kind: sum(t['metrics']['external']['arms'][arm][side]['unexplained_near_touch'][kind] for t in selected) for kind in KINDS},
                near_touch_failure_checkpoints=sum(t['metrics']['external']['arms'][arm][side]['near_touch_failure_checkpoint_count'] for t in selected),
                eligible_union_observations=sum(t['metrics']['external']['arms'][arm][side]['eligible_union_observations'] for t in selected),
                eligible_shared_positive_quantity_observations=sum(t['metrics']['external']['arms'][arm][side]['eligible_shared_positive_quantity_observations'] for t in selected))
                for side in ('bids', 'asks')} for arm in ('shallow', 'deep')},
            outer_closure={side: {key: sum(t['metrics']['external']['outer_closure'][side][key] for t in selected)
                                 for key in ('shallow_rest_only_unexplained_count', 'presence_closed_count', 'quantity_closed_count')}
                           for side in ('bids', 'asks')})
    closure = {side: distribution([trial['metrics']['external']['outer_closure'][side]['quantity_aware_closure_rate'] for trial in clean
        if trial['metrics']['external']['outer_closure'][side]['quantity_aware_closure_rate'] is not None]) for side in ('bids', 'asks')}
    points = {}
    for point in config['sample_times_seconds']:
        observations = [row['coverage'] for trial in trials for row in trial['checkpoints'] if row['requested_seconds'] == point]
        points[str(point)] = {side: {key: distribution([row[f'outer_{side}_{key}'] for row in observations if row[f'outer_{side}_{key}'] is not None])
            for key in ('level_coverage_ratio', 'notional_ratio', 'missing_deep_count')} for side in ('bid', 'ask')}
    thresholds = {side: {str(value): dict(reached=sum(trial['paired_summary']['time_to_level_coverage'][side][str(value)]['seconds'] is not None for trial in trials if trial['paired_summary']),
        censored=sum(trial['paired_summary']['time_to_level_coverage'][side][str(value)]['right_censored'] for trial in trials if trial['paired_summary']),
        reached_seconds=distribution([trial['paired_summary']['time_to_level_coverage'][side][str(value)]['seconds'] for trial in trials if trial['paired_summary'] and
                                     trial['paired_summary']['time_to_level_coverage'][side][str(value)]['seconds'] is not None])) for value in config['coverage_thresholds']} for side in ('bids', 'asks')}
    correctness_trials = [t['trial_index'] for t in input_clean if t['metrics']['deep_fidelity_failure']]
    critical = [t['trial_index'] for t in input_clean if t['metrics']['inner_correctness_divergence'] or t['metrics']['deep_structural_error']]
    coverage = bool(len(clean) >= config['minimum_clean_round_1_trials'] and len(clean) >= math.ceil(config['final_minimum_clean_fraction']*len(trials)) and
        sum(t['metrics']['outer_opportunity'] for t in clean) >= config['minimum_outer_opportunity_trials'] and
        sum(t['metrics']['quantity_closure_pass'] and t['metrics']['deep_fidelity_pass'] for t in clean) >= math.ceil(config['final_minimum_clean_fraction']*len(clean)) and
        sum(t['metrics']['positive_touch_driven_recovery'] for t in clean) >= config['minimum_outer_opportunity_trials'] and not critical and
        len(correctness_trials) < config['minimum_repeated_correctness_trials'])
    shallow_faithful = all(all(side['presence_error_rate'] is not None and side['presence_error_rate'] <= config['deep_presence_error_rate_max'] and
                               side['material_quantity_error_rate'] is not None and side['material_quantity_error_rate'] <= config['deep_material_quantity_error_rate_max']
                               for side in t['metrics']['external']['arms']['shallow'].values()) for t in clean)
    temporal = bool(clean and sum(t['metrics']['initial_material_outer_deficit'] for t in clean) < .2*len(clean) and shallow_faithful and
                    all(t['metrics']['deep_fidelity_pass'] for t in clean) and
                    sum(t['metrics']['explained_difference_fraction'] is not None and t['metrics']['explained_difference_fraction'] >= .95 for t in clean) >= math.ceil(.8*len(clean)))
    verdict = ('RESIDUAL CORRECTNESS ISSUE SUPPORTED' if critical or len(correctness_trials) >= config['minimum_repeated_correctness_trials'] else
               'INITIAL COVERAGE HYPOTHESIS SUPPORTED' if coverage else 'PREVIOUS RESIDUAL PRIMARILY TEMPORAL' if temporal else 'MIXED / INCONCLUSIVE')
    return dict(attempted_trials=len(trials), successful_trials=sum(t['error'] is None for t in trials), failed_trials=sum(t['error'] is not None for t in trials),
                clean_interpretable_trials=len(clean), clean_contiguous_input_trials=len(input_clean), native_continuity_counts=dict(native), flags=dict(flags),
                external_counts=external_counts, external_count_contract='Descriptive counts only; causal decisions use independent trial summaries, never pooled rates',
                outer_quantity_closure_trial_distributions=closure, coverage_at_points=points, time_to_level_coverage=thresholds,
                critical_correctness_trial_ids=critical, repeated_deep_fidelity_error_trial_ids=correctness_trials,
                coverage_hypothesis_criteria_met=coverage, temporal_hypothesis_criteria_met=temporal,
                final_statement='POST-PATCH BOOK COVERAGE A/B v1: '+verdict)
