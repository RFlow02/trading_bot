"""Offline, evidence-checked comparison of the frozen public A/B campaigns."""

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from research.mexc_book_ab_analysis import (
    APPLICATION_COLUMNS, FRAME_COLUMNS, aggregate_campaign, trial_metrics,
)
from research.mexc_book_instrumentation import range_relation
from research.run_mexc_book_bootstrap_ab import load_config, validate_config


def _checked_trials(report, arm):
    config = report['configuration']
    validate_config(config, arm)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if report['arm'] != arm or report['configuration_sha256'] != digest:
        raise ValueError('campaign arm or configuration hash mismatch')
    if tuple(report['version_frame_columns']) != FRAME_COLUMNS or tuple(report['version_application_columns']) != APPLICATION_COLUMNS:
        raise ValueError('unknown native evidence columns')
    trials = deepcopy(report['trials'])
    for index, trial in enumerate(trials, 1):
        if trial['trial_index'] != index or trial['arm'] != arm:
            raise ValueError('trial index/arm mismatch')
        frames, previous_tail = [], None
        for number, values in enumerate(trial['version_frames']):
            if len(values) != len(FRAME_COLUMNS):
                raise ValueError('invalid native frame row')
            row = dict(zip(FRAME_COLUMNS, values), applications=[])
            expected = previous_tail+1 if previous_tail is not None else None
            relation, gap = range_relation(row['from_version'], row['to_version'], previous_tail)
            if (row['index'], row['symbol'], row['previous_raw_tail'], row['expected_next_from'], row['continuity'], row['gap_size']) != (
                    number, config['symbol'], previous_tail, expected, relation, gap):
                raise ValueError('native version evidence mismatch')
            previous_tail = row['to_version']
            frames.append(row)
        for values in trial['version_applications']:
            if len(values) != len(APPLICATION_COLUMNS):
                raise ValueError('invalid native application row')
            application = dict(zip(APPLICATION_COLUMNS, values))
            number = application.pop('frame_index')
            if type(number) is not int or not 0 <= number < len(frames):
                raise ValueError('application refers to unknown frame')
            native = frames[number]
            expected = native['from_version' if arm == 'stock' else 'to_version'] if application['applied'] else application['previous_local_version']
            if application['resulting_local_version'] != expected:
                raise ValueError('local nonce does not match arm semantics')
            native['applications'].append(application)
        if any(row['requested_rest_limit'] != config['rest_limit'] for row in trial['samples']):
            raise ValueError('sample REST limit differs from configuration')
        if trial['error'] is None and [row['requested_offset_seconds'] for row in trial['samples']] != config['sample_times_seconds']:
            raise ValueError('successful trial has missing/changed samples')
        metrics = trial_metrics(arm, frames, trial['bootstrap_attempts'], trial['samples'], trial['error'],
                                trial['trial_ended_monotonic_ns'], config)
        if metrics != trial['metrics']:
            raise ValueError('stored trial metrics disagree with native/bootstrap evidence')
    if aggregate_campaign(trials) != report['summary']:
        raise ValueError('stored campaign summary disagrees with trial evidence')
    return trials


def _arm_result(report, trials):
    spans = [row for trial in trials for row in trial['metrics']['crossing_spans']['intervals']]
    live = Counter()
    for trial in trials:
        live.update(trial['metrics']['version_continuity']['live_continuity_counts'])
    count = sum(trial['metrics']['near_touch_ws_only_count'] > 0 for trial in trials)
    samples = sum(len(trial['samples']) for trial in trials)
    elapsed = [sample['rest_request_elapsed_ms'] for trial in trials for sample in trial['samples']]
    return dict(**deepcopy(report['summary']), live_version_continuity_counts=dict(live),
                near_touch_ws_only_trial_count=count, near_touch_ws_only_trial_rate=count/len(trials) if trials else None,
                near_touch_ws_only_observations_per_bracket=report['summary']['total_near_touch_ws_only']/(2*samples) if samples else None,
                sample_count=samples, rest_elapsed_ms_range=[min(elapsed), max(elapsed)] if elapsed else None,
                crossing_interval_count=len(spans), right_censored_crossing_interval_count=sum(row['right_censored'] for row in spans),
                longest_crossing_interval_seconds=max((row['seconds'] for row in spans), default=0),
                crossed_trials_without_attributed_initial_defect=[trial['trial_index'] for trial in trials
                    if trial['metrics']['crossed_at_any_observed_time'] and not trial['metrics']['attributable_bootstrap_defect']],
                time_to_clean_book_seconds=None,
                time_to_clean_book_reason='NOT_MEASURABLE: an uncrossed touch does not prove removal of hidden stale levels or complete depth coverage')


def _causal_examples(trials, limit):
    examples = []
    for trial in trials:
        if not trial['metrics']['attributable_bootstrap_defect']:
            continue
        for attempt in trial['bootstrap_attempts']:
            analysis = attempt['same_input_analysis']
            if not analysis['causal_opportunity'] or not analysis['actual_matches_own_arm']:
                continue
            omitted = attempt['buffered_deltas'][analysis['patched_selected_index']:analysis['stock_selected_index']]
            for difference in analysis['stock_vs_patched_differences']:
                if difference['initial_quantity'] != difference['left_quantity'] or difference['left_quantity'] is None or difference['right_quantity'] is not None:
                    continue
                cancellations = [delta for delta in omitted if any(
                    float(level.get('price', level.get('p'))) == difference['price'] and float(level.get('quantity', level.get('v'))) == 0
                    for level in delta.get(difference['side'], []) if isinstance(level, dict))]
                if cancellations:
                    examples.append(dict(label='BOOTSTRAP_RETAINED_CANCELLED_LEVEL', trial_index=trial['trial_index'],
                        snapshot_nonce=attempt['snapshot']['nonce'], **difference,
                        omitted_range=dict(from_version=cancellations[-1].get('fromVersion'), to_version=cancellations[-1].get('toVersion')),
                        stock_selected_index=analysis['stock_selected_index'], patched_selected_index=analysis['patched_selected_index'],
                        quote_notional=difference['price']*difference['left_quantity'],
                        evidence='SAME_INPUT_REPLAY + OMITTED_ZERO_QUANTITY_UPDATE + ACTUAL_STOCK_MATCH + CONTIGUOUS_NATIVE_RANGES'))
    return sorted(examples, key=lambda row: row['quote_notional'], reverse=True)[:limit]


def compare_campaigns(stock, patched):
    if stock['configuration'] != patched['configuration'] or stock['environment'] != patched['environment']:
        raise ValueError('arms used different configuration/environment')
    config = stock['configuration']
    trials = {arm: _checked_trials(report, arm) for arm, report in (('stock', stock), ('patched', patched))}
    arms = {arm: _arm_result(report, trials[arm]) for arm, report in (('stock', stock), ('patched', patched))}
    minimum = config['minimum_repeated_causal_trials']
    stock_count = arms['stock']['attributable_bootstrap_defect_trial_count']
    patched_count = arms['patched']['attributable_bootstrap_defect_trial_count']
    stock_rate = stock_count/len(trials['stock']) if trials['stock'] else None
    patched_rate = patched_count/len(trials['patched']) if trials['patched'] else None
    reduction = 1-patched_rate/stock_rate if stock_rate else None
    complete = all(report['status'] == 'COMPLETE' and len(report['trials']) == config['bootstraps'] for report in (stock, patched))
    quality = all(trial['error'] is None and not set(trial['metrics']['flags']) & {'VERSION_EVIDENCE_NOT_CLEAN', 'OTHER_DIVERGENCE'}
                  for arm_trials in trials.values() for trial in arm_trials)
    checks = dict(campaigns_complete=complete, evidence_quality_available=quality,
                  repeated_contiguous_stock_defects=stock_count >= minimum,
                  analogous_contiguous_patched_opportunities=arms['patched']['contiguous_causal_opportunity_trial_count'] >= minimum,
                  predeclared_relative_reduction_met=reduction is not None and reduction >= config['minimum_relative_reduction'])
    supported = all(checks.values())
    gaps = sum(row['total_midstream_gaps'] for row in arms.values())
    residual = any(row['persistent_divergence_trial_count'] for row in arms.values())
    return dict(format_id='MEXC_BOOK_BOOTSTRAP_AB_V1_COMPARISON', configuration=deepcopy(config),
                configuration_sha256=stock['configuration_sha256'], environment=deepcopy(stock['environment']), arms=arms,
                final_statement='MEXC BOOK BOOTSTRAP A/B VALIDATION v1: '+('HYPOTHESIS SUPPORTED' if supported else 'INCONCLUSIVE'),
                causal_assessment=dict(bootstrap_splice='BOOTSTRAP SPLICE HYPOTHESIS SUPPORTED' if supported else 'CAUSE REMAINS UNRESOLVED',
                    frozen_checks=checks, stock_attributed_defect_rate=stock_rate, patched_attributed_defect_rate=patched_rate,
                    relative_attributed_defect_reduction=reduction,
                    midstream_gap='MIDSTREAM GAP OBSERVED' if gaps else 'NO MIDSTREAM GAP OBSERVED IN RECEIVED DECODED FRAMES',
                    residual_depth_cause='CAUSE REMAINS UNRESOLVED' if residual else 'NO PERSISTENT DEPTH FLAG OBSERVED',
                    question_a='Initial straddle defects reduced on otherwise contiguous versions' if supported else 'Insufficient evidence for initial splice reduction',
                    question_b='Raw native gap events: '+str(gaps),
                    question_c='Descriptive residual WS/REST depth divergence remains' if residual else 'No persistent depth flag observed',
                    scope='Initial same-input splice behavior in this pinned environment; no global bug proof or production integrity claim'),
                strongest_retained_cancellation_examples=_causal_examples(trials['stock'], config['level_example_limit']),
                limitations=['Sequential campaigns have different market conditions; improvement is descriptive, not statistical significance.',
                             'WS/REST samples are not simultaneous; generic WS-only levels are not proof of phantom levels.',
                             'Native bootstrap has 100 levels per side; deeper unchanged levels can be absent independently of splice.',
                             'Contiguous received ranges do not prove completeness before the first observed range or long-term integrity.',
                             'No production changes; the installed CCXT package is unchanged.'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock', required=True)
    parser.add_argument('--patched', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    reports, sources = [], {}
    for arm in ('stock', 'patched'):
        path = Path(getattr(args, arm)).resolve()
        payload = path.read_bytes()
        report = json.loads(payload)
        if report['configuration'] != load_config():
            raise ValueError('report differs from frozen experiment configuration')
        reports.append(report)
        sources[arm] = dict(path=path.name, sha256=hashlib.sha256(payload).hexdigest(), size_bytes=len(payload),
                            started_utc=report['started_utc'], finished_utc=report['finished_utc'])
    result = compare_campaigns(*reports)
    result['input_reports'] = sources
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8', newline='\n') as output:
        json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write('\n')
    print(json.dumps(dict(final_statement=result['final_statement'], causal_assessment=result['causal_assessment']), indent=2))


if __name__ == '__main__':
    main()
