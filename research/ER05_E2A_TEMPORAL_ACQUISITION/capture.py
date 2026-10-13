"""Thin evidence wrapper around the qualified multi-symbol validated collector.

No second socket, book reducer, causal driver, strategy, ledger or paper runtime.
Only an explicit --live CLI invocation can construct the public adapter.
"""
import argparse
import asyncio
import base64
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import subprocess
import time
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from market_data.market_files.book_integrity import FaultKind
from market_data.market_files.mexc_client import fetch_mexc_api_symbols
from market_data.market_files.mexc_feed_evidence import MexcFrameBuffer, sample_receive_clock
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
from replay.replay_files.validated_market_models import BookRecordSettings
from research.run_mexc_validated_capture import capture_validated_market

REPO = Path(__file__).resolve().parents[2]
SOURCE_FILES = (
    'research/run_mexc_validated_capture.py',
    'research/ER05_E2A_TEMPORAL_ACQUISITION/capture.py',
    'market_data/market_files/mexc_client.py',
    'market_data/market_files/mexc_stream_supervisor.py',
    'market_data/market_files/validated_mexc.py',
    'market_data/market_files/book_integrity.py',
    'market_data/market_files/mexc_frame_tap.py',
    'market_data/market_files/mexc_feed_evidence.py',
    'replay/replay_files/raw_market_recorder.py',
    'replay/replay_files/raw_market_models.py',
    'replay/replay_files/validated_market_recorder.py',
    'replay/replay_files/validated_market_models.py',
    'common/mexc_book_protocol.py',
    'market_data/market_files/mexc_schema/descriptor.pb',
    'market_data/market_files/mexc_schema/manifest.json',
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')) + '\n'


def save(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as output:
        output.write(canonical(value))


def sha256_file(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def validate_config(config):
    expected = {'format', 'symbols', 'benchmark', 'duration_seconds', 'startup_timeout_seconds',
                'request_timeout_ms', 'record_band_bps', 'record_max_levels_per_side', 'poll_ms',
                'health_interval_ms', 'stale_after_ms', 'max_raw_bytes'}
    if type(config) is not dict or set(config) != expected or config['format'] != 'ER05_E2A_PUBLIC_TEMPORAL_V1':
        raise ValueError('complete explicit ER05-E2A configuration required')
    symbols = config['symbols']
    if (type(symbols) is not list or not 1 <= len(symbols) <= 10
            or any(type(s) is not str or re.fullmatch(r'[A-Z0-9]+/USDT', s) is None for s in symbols)
            or len(set(symbols)) != len(symbols)):
        raise ValueError('1..10 distinct uppercase USDT spot pairs required (three streams each)')
    if config['benchmark'] is not None and (type(config['benchmark']) is not str or config['benchmark'] not in symbols):
        raise ValueError('benchmark must be a selected pair or null')
    ranges = {'duration_seconds': (1, 82800), 'startup_timeout_seconds': (1, 180),
              'request_timeout_ms': (1000, 20000), 'record_max_levels_per_side': (1, 50000),
              'poll_ms': (10, 100), 'health_interval_ms': (100, 60000),
              'stale_after_ms': (1, 3600000), 'max_raw_bytes': (1024, 64 * 1024**3)}
    for key, (low, high) in ranges.items():
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError('invalid technical acquisition limit: ' + key)
    BookRecordSettings(config['record_band_bps'], config['record_max_levels_per_side'])
    return config


def request_key(url, method, headers, body, symbols):
    """Allow only the fixed spot GET budget, including exact depth parameters."""
    parsed = urlsplit(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if (method != 'GET' or parsed.scheme != 'https' or parsed.netloc != 'api.mexc.com'
            or parsed.fragment or body is not None
            or any(k.lower() in ('authorization', 'x-mexc-apikey') for k in (headers or {}))):
        raise ValueError('public MEXC Spot GET endpoint required')
    if parsed.path in ('/api/v3/exchangeInfo', '/api/v3/defaultSymbols') and not query:
        return parsed.path
    if (parsed.path == '/api/v3/depth' and len(query) == 2 and dict(query).get('limit') == '2000'
            and set(dict(query)) == {'symbol', 'limit'}
            and dict(query)['symbol'] in {s.replace('/', '') for s in symbols}):
        return parsed.path + ':' + dict(query)['symbol']
    raise ValueError('request is outside the explicit acquisition budget')


def channel_health(raw, now_ms, threshold):
    """Receipt-age diagnostics only; silence is not a native version gap."""
    result = {}
    for channel, key in (('ticker', 'ticker_received_ms'), ('depth', 'depth_received_ms'), ('trades', 'trade_received_ms')):
        received = raw.get(key)
        age = now_ms - received if type(received) is int else None
        result[channel] = dict(last_received_wall_ms=received, receipt_age_ms=age,
                               status='UNOBSERVED' if age is None else 'CLOCK_REGRESSION' if age < 0
                               else 'STALE' if age > threshold else 'RECENT')
    return result


class EvidenceSink:
    """Sidecars for the existing tap; bounded volatile queue, off-loop writes."""
    def __init__(self, directory, config):
        self.directory, self.config = directory, config
        self.buffer = MexcFrameBuffer(uuid4().hex, provenance='CCXT_SHARED_CLIENT')
        self.exchange = None
        self.failure = None
        self.frame_rows = self.frame_bytes = self.duplicate_frames = 0
        self.recent_hashes = deque(maxlen=1024)
        self.stop = False
        self.files = {name: (directory / name).open('xb') for name in ('frames.ndjson', 'public_rest.ndjson', 'health.ndjson')}

    def append(self, filename, rows):
        output = self.files[filename]
        for row in rows:
            data = canonical(row).encode('utf-8')
            if filename == 'frames.ndjson':
                if self.frame_bytes + len(data) > self.config['max_raw_bytes']:
                    raise OSError('RAW_SIDECAR_BYTES_EXCEEDED')
                self.frame_bytes += len(data)
            output.write(data)
        output.flush()

    async def write(self, filename, rows):
        # Cancellation cannot leave a worker writing after files were closed or
        # hashed. Finish this bounded batch before propagating the first Ctrl+C.
        worker = asyncio.create_task(asyncio.to_thread(self.append, filename, rows))
        try:
            await asyncio.shield(worker)
        except asyncio.CancelledError:
            await worker
            raise

    def drain(self):
        rows = []
        while len(self.buffer):
            receipt = self.buffer.pop()
            digest = hashlib.sha256(receipt.frame).hexdigest()
            duplicate = digest in self.recent_hashes
            self.recent_hashes.append(digest)
            self.duplicate_frames += int(duplicate)
            self.frame_rows += 1
            rows.append(dict(receipt=asdict(receipt) | {'frame': None}, frame_base64=base64.b64encode(receipt.frame).decode('ascii'),
                             payload_sha256=digest, duplicate_payload_within_last_1024=duplicate))
        return rows

    def fail(self, error):
        self.failure = self.failure or f'{type(error).__name__}: {error}'
        if self.exchange is not None:
            self.exchange.book_supervisor.invalidate(None, FaultKind.TRANSPORT, 'E2A_EVIDENCE_FAILURE: ' + self.failure)

    async def monitor(self):
        next_health = 0
        try:
            while not self.stop:
                rows = self.drain()
                if rows:
                    await self.write('frames.ndjson', rows)
                now = sample_receive_clock()
                if now.monotonic_before_ns >= next_health and self.exchange is not None:
                    owner = self.exchange.book_supervisor
                    rows = [dict(symbol=s, observed=asdict(now), book_validity=owner.register(s).state.value,
                                 channels=channel_health(owner.raw_states.get(s, {}), now.wall_ms, self.config['stale_after_ms']))
                            for s in self.config['symbols']]
                    await self.write('health.ndjson', rows)
                    next_health = now.monotonic_before_ns + self.config['health_interval_ms'] * 1000000
                if self.buffer.failure:
                    raise ValueError(self.buffer.failure)
                await asyncio.sleep(self.config['poll_ms'] / 1000)
        except Exception as error:
            self.fail(error)

    async def close(self):
        try:
            rows = self.drain()
            if rows and self.failure is None:
                await self.write('frames.ndjson', rows)
        except Exception as error:
            self.fail(error)
        finally:
            for output in self.files.values():
                output.close()


class PublicTemporalMexc(FrameTapMexc):
    """Evidence-only subclass; inherited decode/reducer/transport stay qualified."""
    def __init__(self, supervisor, sink, config):
        super().__init__(dict(newUpdates=True, enableRateLimit=True, timeout=config['request_timeout_ms'],
                              options=dict(defaultType='spot', adjustForTimeDifference=False)),
                         supervisor=supervisor, frame_buffer=sink.buffer)
        self.sink, self.capture_config = sink, config
        self.maxRetriesOnFailure = 0
        self.requested = set()
        self.request_lock = asyncio.Lock()
        self.last_request_started = None
        self.selected_metadata = None
        self.rest_failure = None
        sink.exchange = self

    async def fetch_markets(self, params=None):
        # Native generic fetch_markets queries swaps too. Reuse its spot parser.
        return await self.fetch_spot_markets(params or {})

    async def fetch(self, url, method='GET', headers=None, body=None):
        if self.rest_failure is not None:
            raise ValueError('REST halted after failed request: ' + self.rest_failure)
        key = request_key(url, method, headers, body, self.capture_config['symbols'])
        if key in self.requested:
            raise ValueError('repeated REST attempt prohibited: ' + key)
        self.requested.add(key)  # Before any await: no parallel duplicate can pass.
        async with self.request_lock:
            if self.rest_failure is not None:
                raise ValueError('REST halted after failed request: ' + self.rest_failure)
            if self.last_request_started is not None:
                await asyncio.sleep(max(0, 1 - (time.monotonic() - self.last_request_started)))
            self.last_request_started = time.monotonic()
            row = dict(url=url, method=method, started=asdict(sample_receive_clock()))
            try:
                result = await super().fetch(url, method, headers, body)
                row.update(outcome='RECEIVED', response=result, response_text=self.last_http_response)
                return result
            except BaseException as error:
                self.rest_failure = f'{type(error).__name__}: {error}'
                row.update(outcome=type(error).__name__, error=str(error))
                raise
            finally:
                row['finished'] = asdict(sample_receive_clock())
                row['response_headers'] = {k: v for k, v in (self.last_response_headers or {}).items()
                                           if k.lower() in ('retry-after', 'content-type', 'date') or k.lower().startswith('x-ratelimit')}
                # Headers are shared CCXT observations; failed requests need not
                # have a response. Never label them as a response to that failure.
                row['headers_attributable_to_response'] = row['outcome'] == 'RECEIVED'
                try:
                    await self.sink.write('public_rest.ndjson', [row])
                except Exception as error:
                    self.sink.fail(error)
                    raise

    async def load_markets(self, *args, **kwargs):
        markets = await super().load_markets(*args, **kwargs)
        if self.selected_metadata is None:
            enabled = await fetch_mexc_api_symbols(self)
            selected = {s: markets.get(s) for s in self.capture_config['symbols']}
            # Retain metadata even when validation fails. API-trading eligibility
            # is recorded, never required for this read-only observation.
            self.selected_metadata = dict(venue='MEXC', market_type='spot', precision_mode=self.precisionMode,
                                          markets=selected, api_enabled={s: bool(m and m.get('id') in enabled) for s, m in selected.items()})
            for symbol, market in selected.items():
                if (not market or market.get('spot') is not True or market.get('quote') != 'USDT'
                        or market.get('id') != symbol.replace('/', '') or market.get('active') is not True):
                    raise ValueError('requested active spot market unavailable; no substitution: ' + symbol)
        return markets


def coverage(path):
    """Read schema-2 observations, without reconstructing any state or fills."""
    symbols = {}
    if not path.exists():
        return symbols
    with path.open(encoding='utf-8') as source:
        for line in source:
            row = json.loads(line)
            if row['record_type'] not in ('MARKET_TICKER', 'MARKET_BOOK', 'MARKET_TRADE'):
                continue
            stats = symbols.setdefault(row['symbol'], {}).setdefault(row['record_type'], dict(count=0, missing_exchange_timestamps=0))
            timing = row['timing']
            stats['count'] += 1
            stats['missing_exchange_timestamps'] += int(timing['exchange_timestamp_ms'] is None)
            for key in ('exchange_timestamp_ms', 'local_received_wall_clock_ms', 'local_received_monotonic_ns'):
                value = timing[key]
                if value is not None:
                    stats[key + '_min'] = min(stats.get(key + '_min', value), value)
                    stats[key + '_max'] = max(stats.get(key + '_max', value), value)
    return symbols


def seal(directory):
    names = sorted(p.name for p in directory.iterdir() if p.is_file() and p.name not in ('manifest.json', 'manifest.sha256'))
    manifest = dict(format='ER05_E2A_MANIFEST_V1', files={name: dict(bytes=(directory / name).stat().st_size, sha256=sha256_file(directory / name)) for name in names})
    save(directory / 'manifest.json', manifest)
    with (directory / 'manifest.sha256').open('x', encoding='ascii') as output:
        output.write(sha256_file(directory / 'manifest.json') + '\n')
    return manifest


def verify_bundle(directory):
    directory = Path(directory).resolve()
    if sha256_file(directory / 'manifest.json') != (directory / 'manifest.sha256').read_text(encoding='ascii').strip():
        raise ValueError('manifest hash mismatch')
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if set(manifest) != {'format', 'files'} or manifest['format'] != 'ER05_E2A_MANIFEST_V1' or not manifest['files']:
        raise ValueError('invalid acquisition manifest')
    actual = {p.name for p in directory.iterdir() if p.is_file()} - {'manifest.json', 'manifest.sha256'}
    if actual != set(manifest['files']):
        raise ValueError('bundle file set differs from manifest')
    for name, expected in manifest['files'].items():
        path = directory / name
        if Path(name).name != name or not path.resolve().is_relative_to(directory):
            raise ValueError('unsafe manifest path')
        if expected != dict(bytes=path.stat().st_size, sha256=sha256_file(path)):
            raise ValueError('evidence hash mismatch: ' + name)
    return manifest


def count_lines(path):
    with path.open('rb') as source:
        return sum(1 for line in source if line.endswith(b'\n'))


async def run(config, output, *, exchange_factory=None):
    """The factory seam is for offline tests; CLI always uses PublicTemporalMexc."""
    config = json.loads(canonical(validate_config(config)))
    directory = Path(output).resolve()
    if directory == REPO or directory.is_relative_to(REPO):
        raise ValueError('acquisition output must be outside the repository')
    directory.mkdir(parents=True, exist_ok=False)
    save(directory / 'config.json', config)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
    save(directory / 'intent.json', dict(started_utc=datetime.now(timezone.utc).isoformat(), git_head=head,
        source_sha256={name: sha256_file(REPO / name) for name in SOURCE_FILES},
        python_version=platform.python_version(), required_ccxt_version=CCXT_VERSION,
        installed_versions={name: importlib.metadata.version(name) for name in ('ccxt', 'aiohttp', 'protobuf')},
        required_installed_source_pins=SOURCE_PINS,
        feed_completeness='NOT_QUALIFIED', fifo='NOT_VALIDATED', clock_projection='NOT_QUALIFIED'))
    for source_name, name in (('descriptor.pb', 'reference_descriptor.pb'), ('manifest.json', 'reference_schema_manifest.json')):
        with (directory / name).open('xb') as destination:
            destination.write((REPO / 'market_data/market_files/mexc_schema' / source_name).read_bytes())
    sink = EvidenceSink(directory, config)
    monitor = asyncio.create_task(sink.monitor(), name='e2a-evidence-sidecars')
    result = None
    error = None
    try:
        result = await capture_validated_market(symbols=config['symbols'], duration_seconds=config['duration_seconds'],
            output=directory / 'market.raw.jsonl', startup_timeout_seconds=config['startup_timeout_seconds'],
            settings=BookRecordSettings(config['record_band_bps'], config['record_max_levels_per_side']),
            exchange_factory=lambda owner: (exchange_factory or PublicTemporalMexc)(owner, sink, config))
    except asyncio.CancelledError:
        error = 'INTERRUPTED_BEFORE_CAPTURE_CLEANUP_COMPLETED'
    except Exception as exception:
        error = f'{type(exception).__name__}: {exception}'
    finally:
        sink.stop = True
        await monitor
        await sink.close()
    exchange = sink.exchange
    save(directory / 'market_metadata.json', getattr(exchange, 'selected_metadata', None))
    try:
        observed = coverage(directory / 'market.raw.jsonl')
    except Exception as exception:
        observed = None
        error = error or f'Unreadable normalized prefix: {type(exception).__name__}: {exception}'
    interrupted = error == 'INTERRUPTED_BEFORE_CAPTURE_CLEANUP_COMPLETED' or (result and result['close_reason'] == 'INTERRUPTED')
    errors = [s for s in (error, sink.failure, sink.buffer.failure, result.get('error') if result else 'NO_CAPTURE_SUMMARY') if s]
    if sink.frame_rows != sink.buffer.total_frames:
        errors.append('RAW_RECEIVED_DRAINED_COUNT_MISMATCH')
    persisted = count_lines(directory / 'frames.ndjson')
    if persisted != sink.buffer.total_frames:
        errors.append('RAW_RECEIVED_PERSISTED_COUNT_MISMATCH')
    if persisted == 0:
        errors.append('NO_NATIVE_FRAMES_PERSISTED')
    completed = bool(result and result['status'] == 'COMPLETE' and not errors)
    summary = dict(format='ER05_E2A_RUN_V1', status='INTERRUPTED' if interrupted else 'COMPLETED_RECEIVE_WINDOW' if completed else 'FAILED',
        finished_utc=datetime.now(timezone.utc).isoformat(), errors=errors, capture=result, observed_intervals=observed,
        raw_frame_rows_drained=sink.frame_rows, raw_frame_total_received=sink.buffer.total_frames,
        raw_frame_rows_persisted=persisted, raw_sidecar_bytes=(directory / 'frames.ndjson').stat().st_size,
        duplicate_frame_payloads_in_recent_window=sink.duplicate_frames,
        feed_completeness='NOT_QUALIFIED', trade_completeness='NOT_QUALIFIED', fifo='NOT_VALIDATED',
        clock_projection='NOT_QUALIFIED', execution_enabled=False)
    save(directory / 'SUMMARY.json', summary)
    seal(directory)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='offline config validation only')
    mode.add_argument('--verify', action='store_true', help='offline bundle hash verification only')
    mode.add_argument('--live', action='store_true', help='manual public temporal acquisition; never trading')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.verify:
            if args.output is None:
                parser.error('--verify requires --output')
            manifest = verify_bundle(args.output)
            print(canonical(dict(status='HASHES_VERIFIED', files=len(manifest['files']), feed_completeness='NOT_QUALIFIED')), end='')
            return 0
        if args.config is None:
            parser.error('--check and --live require --config')
        config = validate_config(json.loads(args.config.read_text(encoding='utf-8')))
        if args.check:
            print(canonical(dict(status='CONFIG_VALID_OFFLINE', config_sha256=hashlib.sha256(canonical(config).encode()).hexdigest(),
                                 subscriptions=3 * len(config['symbols']), config=config)), end='')
            return 0
        if args.output is None:
            parser.error('--live requires a new --output directory outside the repository')
        print(canonical(dict(status='MANUAL_PUBLIC_CAPTURE_STARTING', symbols=config['symbols'],
                             requested_duration_seconds=config['duration_seconds'], output=str(args.output.resolve()),
                             stop='Press Ctrl+C once and wait for cleanup')), end='', flush=True)
        result = asyncio.run(run(config, args.output))
        print(canonical(dict(status=result['status'], output=str(args.output.resolve()), errors=result['errors'])), end='')
        return 130 if result['status'] == 'INTERRUPTED' else 0 if result['status'] == 'COMPLETED_RECEIVE_WINDOW' else 2
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'ER05-E2A failed: {error}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
