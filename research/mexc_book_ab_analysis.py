"""Predeclared descriptive trial/campaign metrics, not production thresholds."""

from collections import Counter
from pair_selection.selector_files.pair_metrics_updated import percentile
from research.mexc_book_ab_models import analyze_bootstrap


FRAME_COLUMNS = ('index', 'symbol', 'from_version', 'to_version', 'previous_raw_tail',
                 'expected_next_from', 'received_monotonic_ns', 'exchange_timestamp_ms',
                 'phase', 'continuity', 'gap_size')
APPLICATION_COLUMNS = ('frame_index', 'previous_local_version', 'resulting_local_version',
                       'applied', 'applied_monotonic_ns', 'best_bid', 'best_ask', 'crossed')


def distribution(values):
    return dict(count=len(values), minimum=min(values) if values else None,
                p50=percentile(values, .5), p95=percentile(values, .95), maximum=max(values) if values else None)


def compare_levels(ws, rest, sample, initial_snapshot, config):
    lower, upper, reference = sample['common_lower_price'], sample['common_upper_price'], sample['common_reference_price']
    if reference is None or any(sample[key]['diagnostic_error'] for key in ('ws_before', 'rest', 'ws_after')):
        return dict(available=False, counts=None, examples=None, near_touch_ws_only_count=None)
    counts = Counter(WS_ONLY_LEVEL=0, REST_ONLY_LEVEL=0, QUANTITY_MISMATCH=0, MATERIAL_QUANTITY_MISMATCH=0)
    examples = {kind: [] for kind in ('WS_ONLY_LEVEL', 'REST_ONLY_LEVEL', 'QUANTITY_MISMATCH')}
    near_touch = initial_ws_only = 0
    for side in ('bids', 'asks'):
        w = {price: qty for price, qty in getattr(ws, side) if lower <= price <= upper}
        r = {price: qty for price, qty in getattr(rest, side) if lower <= price <= upper}
        initial = dict(initial_snapshot[side]) if initial_snapshot else None
        for price in sorted(w.keys() | r.keys(), reverse=side == 'bids'):
            if w.get(price) == r.get(price):
                continue
            kind = 'WS_ONLY_LEVEL' if price not in r else 'REST_ONLY_LEVEL' if price not in w else 'QUANTITY_MISMATCH'
            counts[kind] += 1
            distance = (price-reference)/reference*10000
            relative = abs(w[price]-r[price])/r[price] if price in w and price in r and r[price] > 0 else None
            material = (relative >= config['diagnostic_quantity_relative_threshold'] if relative is not None
                        else price in w and price in r and r[price] == 0 and w[price] != 0)
            if kind == 'QUANTITY_MISMATCH' and material:
                counts['MATERIAL_QUANTITY_MISMATCH'] += 1
            existed = price in initial if initial is not None else None
            if kind == 'WS_ONLY_LEVEL':
                near_touch += abs(distance) <= config['near_touch_band_bps']
                initial_ws_only += existed is True
            if len(examples[kind]) < config['level_example_limit']:
                examples[kind].append(dict(label=kind, side=side, price=price, ws_quantity=w.get(price),
                    rest_quantity=r.get(price), distance_from_reference_bps=distance,
                    existed_in_initial_snapshot=existed, initial_quantity=initial.get(price) if initial is not None else None,
                    relative_quantity_difference=relative, material_quantity_difference=bool(material)))
    return dict(available=True, counts=dict(counts), examples=examples, near_touch_ws_only_count=near_touch,
                ws_only_from_initial_count=initial_ws_only, example_limit=config['level_example_limit'],
                interpretation='NON_SIMULTANEOUS_LEVEL_DIFFERENCES; WS_ONLY_IS_NOT_PROOF_OF_PHANTOM')


def summarize_versions(frames):
    all_counts = Counter(row['continuity'] for row in frames)
    live = [row for row in frames if row['phase'] == 'LIVE']
    live_counts = Counter(row['continuity'] for row in live)
    discontinuities = [row for row in frames if row['continuity'] in ('GAP', 'OVERLAP', 'BACKWARDS_OR_STALE', 'INVALID_RANGE')]
    return dict(received_push_count=len(frames), live_push_count=len(live),
                all_continuity_counts=dict(all_counts), live_continuity_counts=dict(live_counts),
                gap_count=all_counts['GAP'], midstream_gap_count=live_counts['GAP'],
                overlap_count=all_counts['OVERLAP'], backwards_or_stale_count=all_counts['BACKWARDS_OR_STALE'],
                missing_version_count=all_counts['MISSING_VERSION_FIELDS'],
                invalid_range_count=all_counts['INVALID_RANGE'],
                contiguous_live_push_count=live_counts['CONTIGUOUS'],
                max_gap_size=max((row['gap_size'] for row in frames if row['continuity'] == 'GAP'), default=0),
                first_discontinuity_monotonic_ns=discontinuities[0]['received_monotonic_ns'] if discontinuities else None,
                complete_native_ranges=bool(frames and not all_counts['MISSING_VERSION_FIELDS'] and not all_counts['INVALID_RANGE']),
                otherwise_contiguous=bool(frames and all(row['continuity'] in ('FIRST_OBSERVATION', 'CONTIGUOUS') for row in frames)))


def observed_crossing_spans(frames, attempts, ended_ns):
    events = []
    for attempt in attempts:
        actual = attempt.get('actual_post_splice')
        if actual and actual['bids'] and actual['asks']:
            stamp = attempt.get('actual_post_splice_monotonic_ns', attempt['selected_monotonic_ns'])
            events.append((stamp, actual['bids'][0][0] >= actual['asks'][0][0]))
    for frame in frames:
        if frame['phase'] == 'LIVE':  # exclude unpublished intermediate buffered replay states
            events.extend((application['applied_monotonic_ns'], application['crossed'])
                          for application in frame['applications'] if application['crossed'] is not None)
    first, intervals = None, []
    for stamp, crossed in sorted(events):
        if crossed and first is None:
            first = stamp
        elif not crossed and first is not None:
            intervals.append(dict(start_monotonic_ns=first, end_monotonic_ns=stamp,
                                  seconds=(stamp-first)/1e9, right_censored=False))
            first = None
    if first is not None:
        intervals.append(dict(start_monotonic_ns=first, end_monotonic_ns=ended_ns,
                              seconds=max(0, ended_ns-first)/1e9, right_censored=True))
    return dict(intervals=intervals, observed_span_seconds=sum(row['seconds'] for row in intervals),
                interpretation='RECONSTRUCTED_MAINTAINED_CLIENT_STATE_SPANS; NOT_VENUE_CROSSED_DURATION')


def trial_metrics(arm, frames, attempts, samples, error, ended_ns, config):
    continuity = summarize_versions(frames)
    analyses = [analyze_bootstrap(attempt, arm) for attempt in attempts]
    for attempt, analysis in zip(attempts, analyses):
        attempt['same_input_analysis'] = analysis
    opportunities = [analysis for analysis in analyses if analysis['causal_opportunity']]
    attributable = bool(continuity['otherwise_contiguous'] and any(
        analysis['actual_matches_own_arm'] and analysis['actual_differs_from_patched'] for analysis in opportunities))
    flags, distortion_hits = [], Counter()
    crossed_samples = 0
    for sample in samples:
        if not sample['rest']['crossed'] and any(sample[key]['crossed'] for key in ('ws_before', 'ws_after')):
            crossed_samples += 1
        for side in ('bid', 'ask'):
            ratios = [row['ws_to_rest_depth_ratio'][side] for row in sample['comparisons']]
            if all(value is not None for value in ratios) and not sample['rest']['crossed']:
                threshold = config['diagnostic_depth_relative_threshold']
                if all(value <= 1-threshold for value in ratios):
                    distortion_hits[f'{side}_LOWER'] += 1
                elif all(value >= 1+threshold for value in ratios):
                    distortion_hits[f'{side}_HIGHER'] += 1
        temporal = (sample['rest_request_elapsed_ms'] > config['temporal_elapsed_warning_ms'] or
                    any(row['ws_minus_rest_best_bid'] != 0 or row['ws_minus_rest_best_ask'] != 0 for row in sample['comparisons']) or
                    any(sample[key]['nonce'] != sample['rest']['nonce'] for key in ('ws_before', 'ws_after')))
        sample['temporal_ambiguity'] = temporal
    spans = observed_crossing_spans(frames, attempts, ended_ns)
    if crossed_samples:
        flags.append('CROSSED_MAINTAINED_BOOK')
    if continuity['midstream_gap_count']:
        flags.append('MIDSTREAM_VERSION_GAP')
    if any(count >= 2 for count in distortion_hits.values()):
        flags.append('PERSISTENT_WS_REST_DIVERGENCE')
    if attributable:
        flags.append('BOOTSTRAP_STRADDLE_DIVERGENCE')
    if any(sample['temporal_ambiguity'] for sample in samples):
        flags.append('TEMPORAL_AMBIGUITY')
    if error:
        flags.append('TRIAL_FAILED')
    if continuity['overlap_count'] or continuity['backwards_or_stale_count'] or not continuity['complete_native_ranges']:
        flags.append('VERSION_EVIDENCE_NOT_CLEAN')
    if not analyses or any(not analysis['model_available'] or analysis['actual_matches_own_arm'] is not True for analysis in analyses if analysis['stock_selected_index'] >= 0):
        flags.append('OTHER_DIVERGENCE')
    if 'OTHER_DIVERGENCE' not in flags and any(sample['classification'] in ('INVALID_REFERENCE_OR_LEVELS', 'EMPTY_BOOK_SIDE') for sample in samples):
        flags.append('OTHER_DIVERGENCE')
    ratios = [value for sample in samples for row in sample['comparisons'] for value in row['ws_to_rest_depth_ratio'].values() if value is not None]
    counts = Counter()
    near_touch = 0
    for sample in samples:
        for result in sample.get('level_comparisons', []):
            if result['available']:
                counts.update(result['counts'])
                near_touch += result['near_touch_ws_only_count']
    return dict(flags=flags or ['CLEAN'], classification=' + '.join(flags) if flags else 'CLEAN',
                version_continuity=continuity, crossed_sample_count=crossed_samples,
                crossed_at_any_observed_time=bool(crossed_samples or spans['intervals']), crossing_spans=spans,
                straddling_push_count=sum(sum(row['snapshot_relation'] == 'STRADDLES_SNAPSHOT' for row in attempt['buffered_ranges']) for attempt in attempts),
                bootstrap_straddle_opportunity=bool(opportunities), attributable_bootstrap_defect=attributable,
                all_causal_models_match=bool(opportunities and all(row['actual_matches_own_arm'] for row in opportunities)),
                persistent_directions=dict(distortion_hits), level_difference_counts=dict(counts),
                near_touch_ws_only_count=near_touch, depth_ratio_distribution=distribution(ratios),
                largest_depth_relative_distortion=max((abs(value-1) for value in ratios), default=None))


def pack_versions(frames):
    packed_frames = [[row[key] for key in FRAME_COLUMNS] for row in frames]
    applications = []
    for row in frames:
        for application in row['applications']:
            full = dict(frame_index=row['index'], **application)
            applications.append([full[key] for key in APPLICATION_COLUMNS])
    return packed_frames, applications


def aggregate_campaign(trials):
    metrics = [trial['metrics'] for trial in trials]
    successes = sum(trial['error'] is None for trial in trials)
    flags = Counter(flag for row in metrics for flag in row['flags'])
    ratios = [value for trial in trials for sample in trial['samples'] for row in sample['comparisons']
              for value in row['ws_to_rest_depth_ratio'].values() if value is not None]
    levels, continuity = Counter(), Counter()
    for row in metrics:
        levels.update(row['level_difference_counts'])
        continuity.update(row['version_continuity']['all_continuity_counts'])
    size = len(trials)
    ratio = lambda count: count/size if size else None
    return dict(attempted_bootstraps=size, successful_bootstraps=successes, failed_bootstraps=size-successes,
                trial_flag_counts=dict(flags), crossed_trial_count=sum(row['crossed_at_any_observed_time'] for row in metrics),
                crossed_trial_rate=ratio(sum(row['crossed_at_any_observed_time'] for row in metrics)),
                sampled_crossed_trial_count=flags['CROSSED_MAINTAINED_BOOK'],
                straddling_trial_count=sum(row['straddling_push_count'] > 0 for row in metrics),
                straddling_trial_rate=ratio(sum(row['straddling_push_count'] > 0 for row in metrics)),
                causal_opportunity_trial_count=sum(row['bootstrap_straddle_opportunity'] for row in metrics),
                attributable_bootstrap_defect_trial_count=sum(row['attributable_bootstrap_defect'] for row in metrics),
                contiguous_causal_opportunity_trial_count=sum(row['bootstrap_straddle_opportunity'] and row['version_continuity']['otherwise_contiguous'] and row['all_causal_models_match'] for row in metrics),
                midstream_gap_trial_count=flags['MIDSTREAM_VERSION_GAP'], midstream_gap_trial_rate=ratio(flags['MIDSTREAM_VERSION_GAP']),
                total_midstream_gaps=sum(row['version_continuity']['midstream_gap_count'] for row in metrics),
                max_gap_size=max((row['version_continuity']['max_gap_size'] for row in metrics), default=0),
                persistent_divergence_trial_count=flags['PERSISTENT_WS_REST_DIVERGENCE'],
                persistent_divergence_trial_rate=ratio(flags['PERSISTENT_WS_REST_DIVERGENCE']),
                observed_crossing_span_seconds=sum(row['crossing_spans']['observed_span_seconds'] for row in metrics),
                depth_ratio_distribution=distribution(ratios),
                largest_depth_relative_distortion=max((abs(value-1) for value in ratios), default=None),
                level_difference_counts=dict(levels), total_near_touch_ws_only=sum(row['near_touch_ws_only_count'] for row in metrics),
                native_version_continuity_counts=dict(continuity))
