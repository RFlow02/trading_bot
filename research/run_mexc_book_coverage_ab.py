"""Opt-in public paired coverage campaign: excluded smoke, then 10 or 20 trials."""

import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import inspect
import json
import math
from pathlib import Path
import platform
import time
import uuid

import ccxt
import ccxt.pro
from research.mexc_book_ab_analysis import distribution
from research.mexc_book_coverage_analysis import campaign_summary, choose_concurrency, round_one_stop, summarize_trial
from research.mexc_book_coverage_exchange import DeepCoverageMexc
from research.mexc_book_coverage_fidelity import compare_reference, find_bracket, reconstruct_pre
from research.mexc_book_coverage_models import COVERAGE_COLUMNS, native_relation, structural_state
from research.mexc_book_instrumentation import freeze_snapshot
from research.raw_market_report_provenance import stream_file_fingerprint
from research.run_mexc_book_bootstrap_ab import _save_owned_report, _wait_or_failure

NATIVE_COLUMNS = ('from_version', 'to_version', 'previous_to_version', 'received_monotonic_ns', 'classification', 'gap_size', 'phase')


def load_config():
    return json.loads(Path(__file__).with_name('mexc_book_coverage_v1_config.json').read_text(encoding='utf-8'))


def canonical_sha256(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def validate_config(config, *, verify_sources=True):
    for key in ('shallow_depth', 'deep_rest_limit', 'max_native_pushes_per_trial', 'round_1_attempts', 'round_2_attempts'):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f'{key} must be positive integer')
    if config['watch_max_retries'] != 1 or config['ws_frequency'] != '100ms':
        raise ValueError('single bootstrap attempt and normal 100ms WS required')
    times = config['sample_times_seconds']
    if times != sorted(set(times)) or not times or times[0] != 0 or any(not math.isfinite(value) or value < 0 for value in times):
        raise ValueError('sample times must increase from zero')
    if not 0 < config['depth_band_percent'] < 100 or config['trial_duration_seconds'] <= max(times):
        raise ValueError('invalid band or horizon')
    if config['maximum_attempts'] != config['round_1_attempts']+config['round_2_attempts']:
        raise ValueError('attempt cap must equal two fixed rounds')
    if ccxt.__version__ != config['ccxt_version'] or hashlib.sha256(inspect.getsource(ccxt.pro.mexc).encode()).hexdigest() != config['ccxt_mexc_source_sha256']:
        raise ValueError('installed CCXT version/source differs from frozen pin')
    if platform.python_version() != config['python_version'] or platform.platform() != config['os']:
        raise ValueError('environment differs from frozen pin')
    if verify_sources:
        if not config['implementation_commit'] or not config['implementation_source_sha256']:
            raise ValueError('implementation pins must be frozen after smoke')
        root = Path(__file__).resolve().parents[1]
        for relative, digest in config['implementation_source_sha256'].items():
            source = (root/relative).resolve()
            if not source.is_relative_to(root) or stream_file_fingerprint(source)['source_raw_sha256'] != digest:
                raise ValueError('research source differs from frozen implementation hash')


def create_exchange(config):
    return DeepCoverageMexc(config, {'newUpdates': True, 'enableRateLimit': True, 'timeout': int(config['request_timeout_seconds']*1000),
        'options': {'defaultType': 'spot', 'watchOrderBook': {'frequency': config['ws_frequency'], 'maxRetries': config['watch_max_retries']}}})


def _reference_record(pair, snapshot, fidelity, requested, actual, start_ns, completed_ns, next_push=None):
    return dict(requested_seconds=requested, actual_request_seconds=actual, request_started_monotonic_ns=start_ns,
        request_completed_monotonic_ns=completed_ns, rest_elapsed_ms=(completed_ns-start_ns)/1e6,
        reference_snapshot=snapshot, reference_snapshot_sha256=canonical_sha256(snapshot),
        fidelity=fidelity, next_push=deepcopy(next_push),
        pre_state_sha256={arm: canonical_sha256(freeze_snapshot(getattr(pair, arm))) for arm in ('shallow', 'deep')} if fidelity['aligned'] else None,
        unaligned_observed_state_sha256={arm: canonical_sha256(freeze_snapshot(getattr(pair, arm))) for arm in ('shallow', 'deep')} if not fidelity['aligned'] else None)


async def run_trial(config, index, cohort_id, instance_id, *, factory=create_exchange, planned_stagger_seconds=0):
    started_ns, started_utc = time.monotonic_ns(), datetime.now(timezone.utc).isoformat()
    exchange, watcher, error, ended_core_ns, ws_error = None, None, None, None, None
    ready = asyncio.Event()
    references, checkpoints = [], []

    async def watch():
        nonlocal ws_error
        try:
            while True:
                await exchange.watch_order_book(config['symbol'])
                if exchange.coverage_pair is not None:
                    ready.set()
        except asyncio.CancelledError:
            raise
        except Exception as exception:
            ws_error = f'{type(exception).__name__}: {exception}'
            raise

    try:
        exchange = factory(config)
        if any(getattr(exchange, name, None) for name in ('apiKey', 'secret', 'password', 'uid')):
            raise ValueError('public research requires an exchange without credentials')
        await asyncio.wait_for(exchange.load_markets(), config['startup_timeout_seconds'])
        if exchange.market(config['symbol']).get('spot') is not True:
            raise ValueError('spot symbol required')
        watcher = asyncio.create_task(watch(), name='coverage-'+instance_id)
        ready_task = asyncio.create_task(ready.wait())
        try:
            remaining = config['startup_timeout_seconds']-(time.monotonic_ns()-started_ns)/1e9
            done, _ = await asyncio.wait((watcher, ready_task), timeout=max(0, remaining), return_when=asyncio.FIRST_COMPLETED)
            if watcher in done: await watcher
            if not ready.is_set(): raise TimeoutError('paired deep bootstrap startup timeout')
        finally:
            ready_task.cancel()
            await asyncio.gather(ready_task, return_exceptions=True)
        pair, origin = exchange.coverage_pair, exchange.coverage_started_ns
        deadline = origin+int(config['trial_duration_seconds']*1e9)
        seed = deepcopy(pair.seed)
        checkpoints.append(dict(requested_seconds=0, actual_seconds=0, coverage=deepcopy(pair.observations[0])))
        seed_bracket = dict(aligned=True, straddles=False, pre_version=seed['nonce'], pre_event_indices=[], next_event_index=None,
                            alignment_kind='SHARED_SEED_CONSTRUCTION', reason=None)
        seed_pair = reconstruct_pre(seed, [], seed_bracket, config, processor=exchange)
        references.append(_reference_record(seed_pair, seed, compare_reference(seed_pair, seed, seed_bracket, [], config), 0, 0, origin, origin))
        for requested in config['sample_times_seconds'][1:]:
            await _wait_or_failure(watcher, requested-(time.monotonic_ns()-origin)/1e9)
            start = time.monotonic_ns()
            actual = (start-origin)/1e9
            checkpoints.append(dict(requested_seconds=requested, actual_seconds=actual, coverage=deepcopy(pair.observe(actual, 'CHECKPOINT'))))
            exchange.check_actual_model()
            remaining = (deadline-start)/1e9
            if remaining <= 0: raise TimeoutError('core horizon expired before reference request')
            raw = await asyncio.wait_for(exchange.fetch_order_book(config['symbol'], limit=config['deep_rest_limit']),
                                         min(config['request_timeout_seconds'], remaining))
            completed = time.monotonic_ns()
            snapshot = freeze_snapshot(raw)
            if not structural_state(snapshot)['valid']:
                raise ValueError('structurally invalid public REST reference')
            bracket = find_bracket(seed['nonce'], exchange.coverage_events, snapshot['nonce'], completed, config['bracketing_timeout_seconds'])
            bracket_deadline = min(deadline, completed+int(config['bracketing_timeout_seconds']*1e9))
            while not bracket['aligned'] and bracket['reason'] == 'NO_NEXT_PUSH_WITHIN_TIMEOUT' and time.monotonic_ns() < bracket_deadline:
                await _wait_or_failure(watcher, min(.02, (bracket_deadline-time.monotonic_ns())/1e9))
                bracket = find_bracket(seed['nonce'], exchange.coverage_events, snapshot['nonce'], completed, config['bracketing_timeout_seconds'])
            pre = reconstruct_pre(seed, exchange.coverage_events, bracket, config, processor=exchange) if bracket['aligned'] else pair
            fidelity = compare_reference(pre, snapshot, bracket, exchange.coverage_events, config)
            next_push = exchange.coverage_events[bracket['next_event_index']]['delta'] if bracket['next_event_index'] is not None else None
            references.append(_reference_record(pre, snapshot, fidelity, requested, actual, start, completed, next_push))
        await _wait_or_failure(watcher, (deadline-time.monotonic_ns())/1e9)
    except asyncio.CancelledError:
        error = 'CancelledError: independent trial interrupted'
    except Exception as exception:
        error = f'{type(exception).__name__}: {exception}'
    finally:
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        ended_core_ns = time.monotonic_ns()
        if exchange is not None:
            if exchange.coverage_pair is not None:
                exchange.coverage_pair.observe((ended_core_ns-exchange.coverage_started_ns)/1e9, 'END')
                exchange.check_actual_model()
            try:
                await asyncio.wait_for(exchange.close(), config['request_timeout_seconds'])
            except Exception as exception:
                error = error or f'{type(exception).__name__}: close failed: {exception}'
    pair = getattr(exchange, 'coverage_pair', None)
    frames = getattr(exchange, 'version_frames', [])
    model_checks = getattr(exchange, 'model_checks', [])
    ended_seconds = (ended_core_ns-exchange.coverage_started_ns)/1e9 if pair else None
    paired = pair.summary(ended_seconds) if pair else None
    metrics = summarize_trial(frames, paired, references, error, model_checks, config)
    native = []
    for row in frames:
        classification, gap = native_relation(row['from_version'], row['to_version'], row['previous_raw_tail'])
        native.append([row['from_version'], row['to_version'], row['previous_raw_tail'], row['received_monotonic_ns'], classification, gap, row['phase']])
    mids = [(row['deep_best_bid']+row['deep_best_ask'])/2 for row in pair.observations if row['deep_structurally_valid']] if pair else []
    moves = [(b-a)/a*10000 for a, b in zip(mids, mids[1:])]
    initial = pair.seed if pair else None
    midpoint = pair.bands['midpoint'] if pair else None
    return dict(trial_index=index, cohort_id=cohort_id, concurrent_instance_id=instance_id, planned_start_stagger_seconds=planned_stagger_seconds,
        started_utc=started_utc, finished_utc=datetime.now(timezone.utc).isoformat(), error=error,
        trial_started_monotonic_ns=started_ns, core_started_monotonic_ns=getattr(exchange, 'coverage_started_ns', None),
        core_ended_monotonic_ns=ended_core_ns, observed_core_seconds=ended_seconds,
        initial_snapshot=initial, initial_snapshot_sha256=canonical_sha256(initial) if initial else None,
        bands=pair.bands if pair else None, checkpoints=checkpoints, references=references,
        paired_summary=paired, native_frames=native, coverage_observations=pair.compact_observations() if pair else [],
        coverage_changes=pair.coverage_changes if pair else [], model_checks=model_checks, snapshot_requests=getattr(exchange, 'snapshot_requests', []),
        decoded_native_pushes_sha256=exchange.decoded_push_digest.hexdigest() if exchange else None,
        runtime_health=dict(native_callback_ms=distribution(getattr(exchange, 'callback_elapsed_ms', [])), ws_error=ws_error, local_input_drop_count=int(bool(getattr(exchange, 'coverage_error', None))),
                            input_queue_backlog_max=0, writer_queue_backlog_max=0),
        market_context=dict(initial_spread_bps=(initial['asks'][0][0]-initial['bids'][0][0])/midpoint*10000 if initial else None,
            observed_mid_range_bps=(max(mids)-min(mids))/midpoint*10000 if mids else None,
            net_observed_mid_move_bps=(mids[-1]-midpoint)/midpoint*10000 if mids else None,
            successive_observed_mid_move_rms_bps=math.sqrt(sum(value*value for value in moves)/len(moves)) if moves else None,
            volatility_proxy_contract='RMS successive valid observed DEEP mid moves; not annualized volatility',
            public_trade_count=None, public_trade_rate=None, trade_metadata_reason='No extra trade subscription added'), metrics=metrics)


async def _cohort(config, indices, cohort_id, factory, concurrency):
    if len(indices) > concurrency:
        raise ValueError('cohort exceeds frozen concurrency')
    async def started(index, slot):
        delay = slot*config['start_stagger_seconds']
        await asyncio.sleep(delay)
        return await run_trial(config, index, cohort_id, uuid.uuid4().hex, factory=factory, planned_stagger_seconds=delay)
    return await asyncio.gather(*(started(index, slot) for slot, index in enumerate(indices)))


async def run_smoke(config, *, factory=create_exchange):
    smoke_config = deepcopy(config)
    smoke_config.update(trial_duration_seconds=config['smoke']['duration_seconds'], sample_times_seconds=config['smoke']['sample_times_seconds'])
    validate_config(smoke_config, verify_sources=False)
    lag, stop = [], asyncio.Event()
    async def heartbeat():
        while not stop.is_set():
            start = time.monotonic()
            await asyncio.sleep(config['smoke']['heartbeat_interval_seconds'])
            lag.append(max(0, time.monotonic()-start-config['smoke']['heartbeat_interval_seconds'])*1000)
    monitor = asyncio.create_task(heartbeat())
    wall, cpu = time.monotonic(), time.process_time()
    try:
        trials = await _cohort(smoke_config, range(1, config['smoke']['instances']+1), 'EXCLUDED_SMOKE', factory, config['smoke']['instances'])
    finally:
        cpu_elapsed, wall_elapsed = time.process_time()-cpu, time.monotonic()-wall
        stop.set(); monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
    messages = [trial['error'] or '' for trial in trials]
    callbacks = [trial['runtime_health']['native_callback_ms'] for trial in trials]
    # Callback distributions are conservatively combined: max per-instance p95,
    # rather than averaging percentiles or fabricating a pooled distribution.
    callback_p95 = max((row['p95'] for row in callbacks if row['p95'] is not None), default=None)
    callback_max = max((row['maximum'] for row in callbacks if row['maximum'] is not None), default=None)
    report = dict(format_id='MEXC_COVERAGE_CONCURRENCY_SMOKE_V1', evidence_included=False, attempted_trials=len(trials),
        plan_configuration_sha256=canonical_sha256(config), smoke_configuration=smoke_config, trials=trials,
        native_frame_columns=NATIVE_COLUMNS, coverage_columns=COVERAGE_COLUMNS,
        health=dict(failed_trials=sum(trial['error'] is not None for trial in trials),
            http_429_or_throttler_errors=sum(any(token in message.lower() for token in ('429', 'ratelimit', 'throttl', 'ddos')) for message in messages),
            ws_failures=sum(bool(trial['runtime_health']['ws_error']) for trial in trials),
            native_anomaly_count=sum(sum(value for key, value in trial['metrics']['native_continuity_counts'].items()
                                         if key not in ('FIRST_OBSERVATION', 'CONTIGUOUS')) for trial in trials),
            local_input_drop_count=sum(trial['runtime_health']['local_input_drop_count'] for trial in trials), input_queue_backlog_max=0, writer_queue_backlog_max=0,
            event_loop_lag_ms=distribution(lag), native_callback_ms=dict(p95=callback_p95, maximum=callback_max),
            process_cpu_one_core_percent=cpu_elapsed/wall_elapsed*100 if wall_elapsed else 0,
            actual_wall_seconds=wall_elapsed, architecture='Inline native processing; no live writer/input queue; writes after close'))
    report['concurrency_decision'] = choose_concurrency(report, config)
    return report


async def run_campaign(config, *, factory=create_exchange, output=None, progress=None, verify_sources=True):
    config = deepcopy(config)
    validate_config(config, verify_sources=verify_sources)
    concurrency = config['selected_concurrency']
    if concurrency not in (1, 2, 4):
        raise ValueError('main concurrency must be selected and frozen after smoke')
    report = dict(format_id='POST_PATCH_MEXC_BOOK_COVERAGE_AB_V1', configuration=config, configuration_sha256=canonical_sha256(config),
        environment=dict(ccxt_version=ccxt.__version__, python_version=platform.python_version(), os=platform.platform()),
        started_utc=datetime.now(timezone.utc).isoformat(), finished_utc=None, status='RUNNING', smoke_evidence_included=False,
        native_frame_columns=NATIVE_COLUMNS, coverage_columns=COVERAGE_COLUMNS, trials=[], round_one_decision=None, round_two_required=None)
    if output: _save_owned_report(output, report, create=True)
    for round_number in (1, 2):
        first = 1 if round_number == 1 else config['round_1_attempts']+1
        size = config['round_1_attempts'] if round_number == 1 else config['round_2_attempts']
        for cohort_number, start in enumerate(range(first, first+size, concurrency), 1):
            if report['trials']: await asyncio.sleep(config['cohort_cooldown_seconds'])
            indices = range(start, min(start+concurrency, first+size))
            trials = await _cohort(config, indices, f'ROUND_{round_number}_COHORT_{cohort_number}', factory, concurrency)
            report['trials'].extend(trials)
            report['summary'] = campaign_summary(report['trials'], config)
            if output: _save_owned_report(output, report)
            if progress: progress(report)
            if any(trial['error'] and any(token in trial['error'].lower() for token in ('429', 'ratelimit', 'throttl', 'ddos', 'cancelled')) for trial in trials):
                report['status'] = 'INTERRUPTED'; break
        if report['status'] == 'INTERRUPTED': break
        if round_number == 1:
            report['round_one_decision'] = round_one_stop(report['trials'], config)
            report['round_two_required'] = not report['round_one_decision']['stop_after_round_one']
            if progress: progress(report)
            if not report['round_two_required']: break
    if report['status'] != 'INTERRUPTED': report['status'] = 'COMPLETE'
    report['summary'] = campaign_summary(report['trials'], config)
    if report['status'] != 'COMPLETE': report['summary']['final_statement'] = 'POST-PATCH BOOK COVERAGE A/B v1: MIXED / INCONCLUSIVE'
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    if output: _save_owned_report(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('smoke', 'campaign'), required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    if Path(args.output).exists():
        raise FileExistsError('output must be a new owned report, before any public request')
    config = load_config()
    if args.mode == 'smoke':
        result = asyncio.run(run_smoke(config))
        _save_owned_report(args.output, result, create=True)
        print(json.dumps(dict(health=result['health'], concurrency_decision=result['concurrency_decision']), indent=2))
    else:
        def progress(report):
            summary = report['summary']
            print(json.dumps(dict(attempted=summary['attempted_trials'], successful=summary['successful_trials'], failed=summary['failed_trials'],
                clean=summary['clean_interpretable_trials'], native=summary['native_continuity_counts'], flags=summary['flags'],
                round_one_decision=report['round_one_decision'])), flush=True)
        result = asyncio.run(run_campaign(config, output=args.output, progress=progress))
        print(json.dumps(dict(status=result['status'], final_statement=result['summary']['final_statement'],
                             attempted=result['summary']['attempted_trials'], round_two_required=result['round_two_required']), indent=2))


if __name__ == '__main__':
    main()
