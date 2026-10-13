"""Finite public CCXT request plan, using the existing history fetch helper."""
import asyncio
from copy import deepcopy
from dataclasses import asdict
import hashlib
import inspect
import json
from pathlib import Path
import platform
import time
from urllib.parse import parse_qsl, urlsplit

import ccxt.async_support
from market_data.market_files.validated_mexc import ValidatedMexc, CCXT_VERSION, SOURCE_PINS
from market_data.market_files.mexc_feed_evidence import sample_receive_clock
from research.research_files.discovery_input_export import fetch_market_history_candles
from research.run_pair_selection import git_head
from .protocol import REPO, canonical, file_hash, new_directory, plan_requests, save, seal, utc_us, validate_config


def request_key(url, method, headers=None, body=None):
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    if (method != 'GET' or parts.scheme != 'https' or parts.netloc != 'api.mexc.com' or parts.fragment
            or body is not None or len(dict(query)) != len(query)
            or any(k.lower() in ('authorization', 'x-mexc-apikey') for k in (headers or {}))
            or parts.path not in ('/api/v3/klines', '/api/v3/exchangeInfo')):
        raise ValueError('only planned public MEXC Spot GET requests are allowed')
    return parts.path, tuple(sorted(query))


class PublicOHLCVMexc(ValidatedMexc):
    """Qualified CCXT owner; use only finite REST, never its stream methods."""
    def __init__(self, config, universe, plan, output):
        frozen = json.loads(Path(__file__).with_name('INPUT_FREEZE.json').read_text(encoding='utf-8'))
        actual = hashlib.sha256(inspect.getsource(ccxt.async_support.mexc).encode()).hexdigest()
        if actual != frozen['ccxt_async_mexc_source_sha256']:
            raise ValueError('installed CCXT async MEXC OHLCV source differs from reviewed pin')
        super().__init__(dict(newUpdates=True, enableRateLimit=True, timeout=config['request_timeout_ms'],
                             options=dict(defaultType='spot', adjustForTimeDifference=False, maxRetriesOnFailure=0)))
        self.maxRetriesOnFailure = 0
        self.capture_config, self.output = config, output
        self.requested = []
        self.http_attempts_started = 0
        self.failure = None
        self.last_request_started = None
        self.last_page_response = None
        self.allowed = set()
        for page in plan:
            query = dict(symbol=page['symbol'].replace('/', ''), interval=page['timeframe'],
                         startTime=str(page['request_since_ms']), endTime=str(page['request_end_time_ms']),
                         limit=str(page['request_limit']))
            self.allowed.add(('/api/v3/klines', tuple(sorted(query.items()))))
        if len(universe['markets']) != len(universe['symbols']):
            self.allowed.add(('/api/v3/exchangeInfo', ()))

    async def fetch_markets(self, params=None):
        return await self.fetch_spot_markets(params or {})

    async def pause(self):
        if self.last_request_started is not None:
            await asyncio.sleep(max(0, self.capture_config['min_request_interval_ms'] / 1000 - (time.monotonic() - self.last_request_started)))
        self.last_request_started = time.monotonic()

    async def fetch(self, url, method='GET', headers=None, body=None):
        key = request_key(url, method, headers, body)
        if (self.failure is not None or key not in self.allowed or key in self.requested
                or len(self.requested) >= self.capture_config['max_requests']):
            raise ValueError('REST halted, repeated, outside frozen plan or over request budget')
        self.requested.append(key)
        await self.pause()
        self.http_attempts_started += 1
        row = dict(url=url, method=method, started=asdict(sample_receive_clock()), request_number=len(self.requested))
        try:
            response = await super().fetch(url, method, headers, body)
            row.update(outcome='RECEIVED', original_response=deepcopy(response), response_text=self.last_http_response)
            self.last_page_response = deepcopy(response) if key[0] == '/api/v3/klines' else None
            return response
        except BaseException as error:
            self.failure = f'{type(error).__name__}: {error}'
            row.update(outcome=type(error).__name__, error=str(error))
            raise
        finally:
            row['finished'] = asdict(sample_receive_clock())
            row['headers_attributable_to_response'] = row['outcome'] == 'RECEIVED'
            row['response_headers_observed'] = {k: v for k, v in (self.last_response_headers or {}).items()
                if k.lower() in ('retry-after', 'date', 'content-type') or k.lower().startswith('x-ratelimit')}
            with (self.output / 'public_rest.ndjson').open('a', encoding='utf-8', newline='\n') as output:
                output.write(canonical(row))


async def collect(config, universe, output, *, factory=PublicOHLCVMexc):
    validate_config(config)
    config, universe = json.loads(canonical(config)), json.loads(canonical(universe))
    plan = plan_requests(universe, config)
    needed = len(plan) + int(len(universe['markets']) != len(universe['symbols']))
    if needed > config['max_requests']:
        raise ValueError(f'planned {needed} requests exceed configured maximum; no acquisition started')
    started = sample_receive_clock()
    if utc_us(config['cutoff_utc']) > started.wall_ns // 1000:
        raise ValueError('cutoff is later than acquisition start; future study window prohibited')
    output = new_directory(output)
    save(output / 'config.json', config)
    save(output / 'universe.json', universe)
    save(output / 'request_plan.json', plan)
    source_names = ('collector.py', 'protocol.py', 'analyze.py', 'cli.py')
    save(output / 'intent.json', dict(started=asdict(started), git_head=git_head(), ccxt_version=CCXT_VERSION,
        python_version=platform.python_version(), installed_source_pins=SOURCE_PINS,
        repository_sources_sha256={n: file_hash(Path(__file__).with_name(n)) for n in source_names},
        history_fetch_helper_sha256=file_hash(REPO / 'research/research_files/discovery_input_export.py'),
        point_in_time_availability='NOT_PROVEN', original_cutoff=config['cutoff_utc'], retrospective_download=True))
    (output / 'public_rest.ndjson').open('x').close()
    pages = (output / 'pages.ndjson').open('x', encoding='utf-8', newline='\n')
    client = None
    metadata = None
    errors, acquired = [], 0
    interrupted = False
    metadata_origin = 'SAVED_SCREENING_SNAPSHOT'
    try:
        client = factory(config, universe, plan, output)
        if any(getattr(client, n, None) for n in ('apiKey', 'secret', 'password', 'uid')) or client.enableRateLimit is not True:
            raise ValueError('public credential-free rate-limited CCXT required')
        async with asyncio.timeout(config['total_timeout_seconds']):
            if len(universe['markets']) == len(universe['symbols']):
                client.set_markets(deepcopy(universe['markets']))
            else:
                metadata_origin = 'PUBLIC_METADATA_DOWNLOADED_AFTER_SCREENING'
                await client.load_markets()
            metadata = {s: client.markets.get(s) for s in universe['symbols']}
            for page in plan:
                market = metadata[page['symbol']]
                row = dict(plan=page, requested=asdict(sample_receive_clock()))
                if (not market or market.get('spot') is not True or market.get('quote') != 'USDT'
                        or market.get('id') != page['symbol'].replace('/', '')):
                    row.update(outcome='METADATA_UNAVAILABLE', candles=None, original_candles=None)
                    errors.append('spot identity unavailable: ' + page['symbol'])
                else:
                    client.last_page_response = None
                    try:
                        candles = await fetch_market_history_candles(client, page['symbol'], page)
                        row.update(outcome='RECEIVED', candles=candles, original_candles=client.last_page_response)
                        acquired += 1
                    except BaseException as error:
                        row.update(outcome=type(error).__name__, error=str(error), candles=None, original_candles=None)
                        raise
                    finally:
                        row['received'] = asdict(sample_receive_clock())
                        pages.write(canonical(row))
                        pages.flush()
                    continue
                row['received'] = asdict(sample_receive_clock())
                pages.write(canonical(row))
                pages.flush()
    except asyncio.CancelledError:
        interrupted = True
        errors.append('INTERRUPTED: partial prefix retained')
    except Exception as error:
        errors.append(f'{type(error).__name__}: {error}')
    finally:
        pages.close()
        if client is not None:
            try:
                await asyncio.wait_for(client.close(), config['request_timeout_ms'] / 1000)
            except Exception as error:
                errors.append(f'cleanup failed: {type(error).__name__}: {error}')
    provenance = universe['metadata_provenance'] if metadata_origin == 'SAVED_SCREENING_SNAPSHOT' else dict(
        exchange='mexc', market_type='spot', public_only=True, endpoints=['/api/v3/exchangeInfo'])
    save(output / 'market_metadata.json', dict(markets=metadata, source=metadata_origin, provenance=provenance))
    summary = dict(format='ER05_E2B_ACQUISITION_V1', status='INTERRUPTED' if interrupted else 'ACQUIRED' if not errors else 'INCOMPLETE',
        errors=errors, planned_ohlcv_requests=len(plan), acquired_pages=acquired,
        actual_http_attempts=client.http_attempts_started if client is not None else 0, ended=asdict(sample_receive_clock()),
        point_in_time_availability='NOT_PROVEN', synthetic_fixture=bool(getattr(client, 'synthetic_fixture', False)),
        no_orders=True, no_economic_replay=True)
    save(output / 'SUMMARY.json', summary)
    seal(output)
    return summary
