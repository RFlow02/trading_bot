"""Bounded fresh-instance PUBLIC BTC stock/patched campaign; opt-in network."""

import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import platform
import tempfile
import time
import uuid

import ccxt
import ccxt.pro
from research.mexc_book_ab_analysis import (FRAME_COLUMNS, APPLICATION_COLUMNS, aggregate_campaign,
                                            compare_levels, pack_versions, trial_metrics)
from research.mexc_book_instrumentation import StockInstrumentedMexc
from research.mexc_book_patch import PatchedInstrumentedMexc
from research.run_mexc_book_completeness_probe import copy_book, compare_observations


def load_config():
    return json.loads(Path(__file__).with_name('mexc_book_bootstrap_ab_v1_config.json').read_text(encoding='utf-8'))


def validate_config(config, arm):
    if arm not in ('stock', 'patched'):
        raise ValueError('arm must be stock or patched')
    for key in ('bootstraps', 'rest_limit', 'level_example_limit'):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f'{key} must be positive integer')
    times = config['sample_times_seconds']
    if not times or any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in times):
        raise ValueError('sample times must be finite nonnegative')
    if times != sorted(set(times)):
        raise ValueError('sample times must be strictly increasing')
    for key in ('depth_band_percent', 'startup_timeout_seconds', 'request_timeout_seconds',
                'diagnostic_depth_relative_threshold', 'diagnostic_quantity_relative_threshold'):
        if type(config[key]) not in (int, float) or not math.isfinite(config[key]) or config[key] <= 0:
            raise ValueError(f'{key} must be finite positive')
    if config['depth_band_percent'] >= 100:
        raise ValueError('depth band must be below 100 percent')
    cooldown = config['cooldown_seconds']
    if type(cooldown) not in (int, float) or not math.isfinite(cooldown) or cooldown < 0:
        raise ValueError('cooldown must be finite nonnegative')
    if ccxt.__version__ != config['ccxt_version'] or hashlib.sha256(inspect.getsource(ccxt.pro.mexc).encode()).hexdigest() != config['ccxt_mexc_source_sha256']:
        raise ValueError('installed CCXT version/source differs from frozen experiment pin')


def create_exchange(arm, config):
    cls = StockInstrumentedMexc if arm == 'stock' else PatchedInstrumentedMexc
    return cls({'newUpdates': True, 'enableRateLimit': True, 'timeout': int(config['request_timeout_seconds']*1000),
                'options': {'defaultType': 'spot'}})


async def _wait_or_failure(watcher, delay):
    done, _ = await asyncio.wait((watcher,), timeout=max(0, delay))
    if watcher in done:
        await watcher
        raise RuntimeError('WS watcher exited unexpectedly')


async def run_trial(arm, config, index, factory=create_exchange):
    exchange, watcher, latest, first_received_ns = None, None, None, None
    ready = asyncio.Event()
    started_ns = time.monotonic_ns()
    samples, error = [], None

    async def watch():
        nonlocal latest, first_received_ns
        while True:
            raw = await exchange.watch_order_book(config['symbol'])
            received = time.monotonic_ns()
            latest = copy_book(raw, received)
            if first_received_ns is None:
                first_received_ns = received
            ready.set()

    try:
        exchange = factory(arm, config)  # always fresh per trial
        if any(getattr(exchange, name, None) for name in ('apiKey', 'secret', 'password', 'uid')):
            raise ValueError('public research exchange must have no credentials')
        await asyncio.wait_for(exchange.load_markets(), config['startup_timeout_seconds'])
        if exchange.market(config['symbol']).get('spot') is not True:
            raise ValueError('spot symbol required')
        watcher = asyncio.create_task(watch(), name=f'book-ab-{arm}-{index}')
        ready_task = asyncio.create_task(ready.wait())
        try:
            remaining = config['startup_timeout_seconds']-(time.monotonic_ns()-started_ns)/1e9
            done, _ = await asyncio.wait((watcher, ready_task), timeout=max(0, remaining), return_when=asyncio.FIRST_COMPLETED)
            if watcher in done:
                await watcher
            if not ready.is_set():
                raise TimeoutError('bootstrap startup timeout')
        finally:
            ready_task.cancel()
            await asyncio.gather(ready_task, return_exceptions=True)
        for target_seconds in config['sample_times_seconds']:
            await _wait_or_failure(watcher, target_seconds-(time.monotonic_ns()-first_received_ns)/1e9)
            before, before_ns = latest, time.monotonic_ns()
            request_started = time.monotonic_ns()
            raw_rest = await asyncio.wait_for(exchange.fetch_order_book(config['symbol'], limit=config['rest_limit']),
                                               config['request_timeout_seconds'])
            completed = time.monotonic_ns()
            rest = copy_book(raw_rest, completed)
            after, after_ns = latest, time.monotonic_ns()
            if watcher.done():
                await watcher
            sample = compare_observations(before, rest, after, request_started_ns=request_started,
                        request_completed_ns=completed, before_snapshot_ns=before_ns, after_snapshot_ns=after_ns,
                        rest_limit=config['rest_limit'], depth_band_percent=config['depth_band_percent'])
            sample['requested_offset_seconds'] = target_seconds
            sample['actual_before_offset_seconds'] = (before_ns-first_received_ns)/1e9
            initial = next((attempt['snapshot'] for attempt in exchange.bootstrap_attempts if attempt['selected_index'] >= 0), None)
            sample['level_comparisons'] = [compare_levels(ws, rest, sample, initial, config) for ws in (before, after)]
            samples.append(sample)
    except asyncio.CancelledError:
        error = 'CancelledError: trial interrupted'
    except Exception as exception:
        error = f'{type(exception).__name__}: {exception}'
    finally:
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        if exchange is not None:
            try:
                await exchange.close()
            except Exception as exception:
                error = error or f'{type(exception).__name__}: close failed: {exception}'
    ended_ns = time.monotonic_ns()
    frames = getattr(exchange, 'version_frames', [])
    attempts = getattr(exchange, 'bootstrap_attempts', [])
    metrics = trial_metrics(arm, frames, attempts, samples, error, ended_ns, config)
    packed_frames, applications = pack_versions(frames)
    return dict(trial_index=index, trial_id=uuid.uuid4().hex, arm=arm,
                trial_started_monotonic_ns=started_ns, trial_ended_monotonic_ns=ended_ns,
                first_maintained_delivery_monotonic_ns=first_received_ns,
                startup_elapsed_seconds=(first_received_ns-started_ns)/1e9 if first_received_ns else None,
                error=error, samples=samples, bootstrap_attempts=attempts,
                version_frames=packed_frames, version_applications=applications, metrics=metrics)


def _save_owned_report(path, report, *, create=False):
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if create:
        with target.open('x', encoding='utf-8', newline='\n') as output:
            json.dump(report, output, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            output.write('\n')
        return
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=target.parent, delete=False) as output:
        temporary = Path(output.name).resolve()
        if not temporary.is_relative_to(target.parent):
            raise ValueError('temporary report path escaped output directory')
        json.dump(report, output, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        output.write('\n')
    os.replace(temporary, target)  # only replaces file exclusively created by this campaign


async def run_campaign(arm, config, *, output=None, factory=create_exchange, progress=None):
    config = deepcopy(config)
    validate_config(config, arm)  # offline pin/argument checks before any network
    config_bytes = json.dumps(config, sort_keys=True, separators=(',', ':')).encode()
    report = dict(format_id='MEXC_BOOK_BOOTSTRAP_AB_V1', arm=arm, status='RUNNING',
                  configuration=config.copy(), configuration_sha256=hashlib.sha256(config_bytes).hexdigest(),
                  environment=dict(ccxt_version=ccxt.__version__, python_version=platform.python_version(), os=platform.platform()),
                  started_utc=datetime.now(timezone.utc).isoformat(), finished_utc=None,
                  version_frame_columns=FRAME_COLUMNS, version_application_columns=APPLICATION_COLUMNS,
                  trials=[], summary=aggregate_campaign([]))
    if output is not None:
        _save_owned_report(output, report, create=True)
    for index in range(1, config['bootstraps']+1):
        if index > 1:
            await asyncio.sleep(config['cooldown_seconds'])
        trial = await run_trial(arm, config, index, factory)
        report['trials'].append(trial)
        report['summary'] = aggregate_campaign(report['trials'])
        if output is not None:
            _save_owned_report(output, report)
        if progress:
            progress(trial, report['summary'])
        if trial['error'] and ('429' in trial['error'] or 'RateLimitExceeded' in trial['error'] or 'CancelledError' in trial['error']):
            report['status'] = 'INTERRUPTED'
            break
    else:
        report['status'] = 'COMPLETE'
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    if output is not None:
        _save_owned_report(output, report)
    return report


def main():
    config = load_config()
    parser = argparse.ArgumentParser(description='Public read-only MEXC bootstrap stock/patched research campaign')
    parser.add_argument('--arm', choices=('stock', 'patched'), required=True)
    parser.add_argument('--symbol', default=config['symbol'])
    parser.add_argument('--bootstraps', type=int, default=config['bootstraps'])
    parser.add_argument('--sample-times-seconds', type=float, nargs='+', default=config['sample_times_seconds'])
    parser.add_argument('--rest-limit', type=int, default=config['rest_limit'])
    parser.add_argument('--depth-band-percent', type=float, default=config['depth_band_percent'])
    parser.add_argument('--startup-timeout-seconds', type=float, default=config['startup_timeout_seconds'])
    parser.add_argument('--cooldown-seconds', type=float, default=config['cooldown_seconds'])
    parser.add_argument('--output', required=True, help='new compact JSON; never overwrites an existing campaign')
    args = parser.parse_args()
    for field in ('symbol', 'bootstraps', 'sample_times_seconds', 'rest_limit', 'depth_band_percent', 'startup_timeout_seconds', 'cooldown_seconds'):
        config[field] = getattr(args, field)
    def progress(trial, summary):
        print(json.dumps(dict(trial=trial['trial_index'], arm=args.arm, error=trial['error'],
                              flags=trial['metrics']['flags'], summary=summary), allow_nan=False), flush=True)
    report = asyncio.run(run_campaign(args.arm, config, output=args.output, progress=progress))
    print(json.dumps(dict(status=report['status'], arm=args.arm, configuration_sha256=report['configuration_sha256'],
                          summary=report['summary']), indent=2), flush=True)
    return 0 if report['status'] == 'COMPLETE' else 2


if __name__ == '__main__':
    raise SystemExit(main())
