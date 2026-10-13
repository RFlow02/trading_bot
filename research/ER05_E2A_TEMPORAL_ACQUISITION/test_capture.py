"""All I/O synthetic: actual qualified supervisor/recorder and native REST parser."""
import asyncio
import base64
from copy import deepcopy
import json
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from ccxt.async_support.base.exchange import Exchange
from market_data.market_files.book_integrity import BookSupervisor, FaultKind
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from market_data.market_tests.test_mexc_d1_decoder import deal, wrapper
from market_data.market_tests.test_mexc_scoped_recovery import OfflineManagedMexc, eventually
from replay.replay_files.raw_market_recorder import iter_raw_market_records
from research.ER05_E2A_TEMPORAL_ACQUISITION import capture as c

CONFIG = json.loads(Path(__file__).with_name('acquisition_config.json').read_text(encoding='utf-8'))


def short_config(**changes):
    return deepcopy(CONFIG) | dict(duration_seconds=1, startup_timeout_seconds=1) | changes


class OfflineCaptureMexc(OfflineManagedMexc):
    """Reuse the qualified test adapter; no network or execution objects."""
    def __init__(self, owner, sink, config):
        super().__init__(owner)
        self.markets = {s: dict(symbol=s, id=s.replace('/', ''), spot=True, active=True, quote='USDT') for s in config['symbols']}
        self.selected_metadata = dict(venue='MEXC', fixture=True, markets=self.markets)
        self.sink = sink
        sink.exchange = self
        self.wire = {s: wrapper(deal(), symbol=s.replace('/', ''), channel=f"spot@public.aggre.deals.v3.api.pb@100ms@{s.replace('/', '')}") for s in self.markets}

    async def watch_trades(self, symbol, *args, **kwargs):
        result = await super().watch_trades(symbol, *args, **kwargs)
        self.sink.buffer.capture(self.wire[symbol], transport_generation=self.book_supervisor.transport_generation, clock=c.sample_receive_clock())
        return result


@pytest.mark.parametrize('changes', [dict(duration_seconds=0), dict(duration_seconds=True), dict(duration_seconds=86400),
    dict(symbols=['ETH/USDT', 'ETH/USDT']), dict(symbols=['eth/USDT']), dict(symbols=['ETH/BTC']),
    dict(symbols=[f'A{i}/USDT' for i in range(11)]), dict(benchmark='BTC/USDT'),
    dict(record_band_bps=50), dict(record_band_bps=float('nan')), dict(poll_ms=0), dict(apiKey='forbidden')])
def test_invalid_config_is_offline(changes):
    with pytest.raises(ValueError):
        c.validate_config(short_config(**changes))


def test_initial_experiment_and_offline_cli_do_not_construct_adapter(capsys):
    assert CONFIG['symbols'] == ['APR/USDT', 'PAID/USDT', 'SMART/USDT', 'ETH/USDT']
    assert CONFIG['duration_seconds'] == 7200 and CONFIG['benchmark'] == 'ETH/USDT'
    with patch.object(c, 'PublicTemporalMexc', side_effect=AssertionError('network prohibited')):
        assert c.main(['--check', '--config', str(Path(__file__).with_name('acquisition_config.json'))]) == 0
    assert json.loads(capsys.readouterr().out)['subscriptions'] == 12
    assert c.validate_config(short_config(symbols=['BTC/USDT'], benchmark=None))['symbols'] == ['BTC/USDT']


@pytest.mark.parametrize('url,method,headers,body', [
    ('https://api.mexc.com/api/v3/order', 'POST', None, None),
    ('https://api.mexc.com/api/v3/account', 'GET', None, None),
    ('https://contract.mexc.com/api/v1/contract/detail', 'GET', None, None),
    ('http://api.mexc.com/api/v3/exchangeInfo', 'GET', None, None),
    ('https://api.mexc.com.evil/api/v3/exchangeInfo', 'GET', None, None),
    ('https://api.mexc.com/api/v3/exchangeInfo?signature=x', 'GET', None, None),
    ('https://api.mexc.com/api/v3/exchangeInfo', 'GET', {'X-MEXC-APIKEY': 'forbidden'}, None),
    ('https://api.mexc.com/api/v3/exchangeInfo', 'GET', None, 'body'),
    ('https://api.mexc.com/api/v3/depth?symbol=ETHUSDT&limit=5000', 'GET', None, None),
    ('https://api.mexc.com/api/v3/depth?symbol=BTCUSDT&limit=2000', 'GET', None, None),
    ('https://api.mexc.com/api/v3/depth?symbol=ETHUSDT&symbol=ETHUSDT&limit=2000', 'GET', None, None),
])
def test_endpoint_boundary_denies_outside_budget(url, method, headers, body):
    with pytest.raises(ValueError):
        c.request_key(url, method, headers, body, CONFIG['symbols'])


def test_native_spot_parser_public_budget_metadata_and_tap_for_all_symbols(tmp_path):
    async def check():
        sink = c.EvidenceSink(tmp_path, short_config())
        client = c.PublicTemporalMexc(BookSupervisor(), sink, short_config())
        requests = []
        async def public_http(self, url, method='GET', headers=None, body=None):
            requests.append(url)
            if '/exchangeInfo' in url:
                result = dict(symbols=[dict(symbol=s.replace('/', ''), baseAsset=s.split('/')[0], quoteAsset='USDT',
                    status='1', isSpotTradingAllowed=True, baseAssetPrecision=5, quoteAssetPrecision=4,
                    baseSizePrecision='0.00001', quoteAmountPrecision='1', makerCommission='0', takerCommission='0.0005',
                    orderTypes=['LIMIT', 'LIMIT_MAKER'], filters=[]) for s in CONFIG['symbols']])
            elif '/defaultSymbols' in url:
                result = dict(data=['ETHUSDT'])  # Other pairs still observable publicly.
            else:
                result = dict(lastUpdateId=100, bids=[['99.9', '2']], asks=[['100.1', '3']])
            self.last_http_response = json.dumps(result)
            self.last_response_headers = {'Content-Type': 'application/json', 'Set-Cookie': 'not recorded'}
            return result
        try:
            with patch.object(Exchange, 'fetch', public_http):
                markets = await client.load_markets()
                assert set(markets) == set(CONFIG['symbols'])
                assert client.selected_metadata['api_enabled'] == dict.fromkeys(CONFIG['symbols'][:3], False) | {'ETH/USDT': True}
                for symbol in CONFIG['symbols']:
                    book = await client.fetch_order_book(symbol, 2000)
                    assert book['nonce'] == 100 and book['bids'][0] == [99.9, 2.0]
                with pytest.raises(ValueError, match='repeated'):
                    await client.fetch_order_book('ETH/USDT', 2000)
                with pytest.raises(ValueError):
                    await client.fetch('https://api.mexc.com/api/v3/order', 'POST')
            assert len(requests) == 6 and client.enableRateLimit and client.maxRetriesOnFailure == 0
            assert client.selected_metadata['markets']['APR/USDT']['info']['makerCommission'] == '0'
            fake = SimpleNamespace(connection=object(), gunzip=False, inflate=False, decompressBinary=False)
            client.book_supervisor.attach_transport(fake)
            with patch.object(ValidatedMexc, 'handle_message') as delegate:
                for symbol in CONFIG['symbols']:
                    raw = wrapper(deal(), symbol=symbol.replace('/', ''))
                    client.handle_message(fake, raw)
                    assert delegate.call_args.args[1] is raw
            assert sink.buffer.total_frames == 4
            await asyncio.to_thread(sink.append, 'frames.ndjson', sink.drain())
            rest = [json.loads(line) for line in (tmp_path / 'public_rest.ndjson').read_text().splitlines()]
            assert len(rest) == 6 and all(r['outcome'] == 'RECEIVED' for r in rest)
            assert all('Set-Cookie' not in r['response_headers'] for r in rest)
        finally:
            await client.close()
            await sink.close()
    asyncio.run(check())


def test_native_429_is_retained_without_retry_or_fallback(tmp_path):
    async def check():
        sink = c.EvidenceSink(tmp_path, short_config())
        client = c.PublicTemporalMexc(BookSupervisor(), sink, short_config())
        calls = []
        async def limited(self, *args, **kwargs):
            calls.append(args)
            self.last_response_headers = {'Retry-After': '60'}
            raise RuntimeError('offline 429')
        try:
            with patch.object(Exchange, 'fetch', limited):
                with pytest.raises(RuntimeError, match='429'):
                    await client.load_markets()
                with pytest.raises(ValueError, match='halted'):
                    await client.load_markets()
            assert len(calls) == 1
            row = json.loads((tmp_path / 'public_rest.ndjson').read_text())
            assert row['outcome'] == 'RuntimeError' and row['response_headers']['Retry-After'] == '60'
            assert 'response' not in row and row['headers_attributable_to_response'] is False
        finally:
            await client.close()
            await sink.close()
    asyncio.run(check())


def test_complete_four_pair_capture_seals_exact_bytes_and_actual_intervals(tmp_path):
    result = asyncio.run(c.run(short_config(), tmp_path / 'run', exchange_factory=OfflineCaptureMexc))
    assert result['status'] == 'COMPLETED_RECEIVE_WINDOW' and not result['errors']
    assert result['capture']['bootstrap_requests'] == 4
    assert result['capture']['book_policy'] == result['capture']['transport_policy'] == 'FAIL_STOP'
    assert set(result['observed_intervals']) == set(CONFIG['symbols'])
    for symbol in CONFIG['symbols']:
        assert set(result['observed_intervals'][symbol]) == {'MARKET_TICKER', 'MARKET_BOOK', 'MARKET_TRADE'}
    assert result['fifo'] == 'NOT_VALIDATED' and result['trade_completeness'] == 'NOT_QUALIFIED'
    assert result['duplicate_frame_payloads_in_recent_window'] > 0
    directory = tmp_path / 'run'
    c.verify_bundle(directory)
    frames = [json.loads(line) for line in (directory / 'frames.ndjson').read_text().splitlines()]
    assert len(frames) == result['raw_frame_total_received'] == result['raw_frame_rows_drained']
    assert [r['receipt']['sequence'] for r in frames] == list(range(1, len(frames) + 1))
    for row in frames:
        wire = base64.b64decode(row['frame_base64'])
        assert c.hashlib.sha256(wire).hexdigest() == row['payload_sha256']
        originals = {wrapper(deal(), symbol=s.replace('/', ''), channel=f"spot@public.aggre.deals.v3.api.pb@100ms@{s.replace('/', '')}") for s in CONFIG['symbols']}
        assert row['receipt']['provenance'] == 'CCXT_SHARED_CLIENT' and wire in originals
    records = list(iter_raw_market_records(directory / 'market.raw.jsonl'))
    assert records[-1].payload.complete and all(r.schema_version == 2 for r in records)
    assert c.main(['--verify', '--output', str(directory)]) == 0


@pytest.mark.parametrize('kind', ['book_gap', 'transport', 'interrupted'])
def test_fault_and_manual_cancel_keep_sealed_incomplete_prefix_no_reconnect(tmp_path, kind):
    async def check():
        contexts = []
        def factory(owner, sink, config):
            instance = OfflineCaptureMexc(owner, sink, config)
            contexts.append(instance)
            return instance
        task = asyncio.create_task(c.run(short_config(duration_seconds=7200), tmp_path / kind, exchange_factory=factory))
        await eventually(lambda: bool(contexts) and all(contexts[0].book_supervisor.consumable(s) for s in CONFIG['symbols']))
        await asyncio.sleep(.03)
        if kind == 'interrupted':
            task.cancel()
        else:
            contexts[0].book_supervisor.invalidate(None if kind == 'transport' else 'APR/USDT',
                                                 FaultKind.TRANSPORT if kind == 'transport' else FaultKind.BOOK_GAP, 'offline fault')
        result = await task
        assert result['status'] == ('INTERRUPTED' if kind == 'interrupted' else 'FAILED')
        assert len(contexts) == 1 and contexts[0].fake_client.closed() and len(contexts[0].fetches) == 4
        assert result['capture']['bootstrap_requests'] == 4 and not result['capture']['recorder_health']['complete']
        assert all(n == 0 for n in result['capture']['recovery_attempts'].values())
        c.verify_bundle(tmp_path / kind)
        return result
    asyncio.run(check())


def test_sidecar_cap_failure_is_visible_and_stops_qualified_capture(tmp_path):
    result = asyncio.run(c.run(short_config(max_raw_bytes=1024), tmp_path / 'cap', exchange_factory=OfflineCaptureMexc))
    assert result['status'] == 'FAILED' and any('RAW_SIDECAR_BYTES_EXCEEDED' in s for s in result['errors'])
    assert result['raw_frame_total_received'] >= result['raw_frame_rows_drained']
    c.verify_bundle(tmp_path / 'cap')  # A sealed failed prefix is not a complete feed.


def test_output_collision_invalid_config_and_repo_output_refused_before_factory(tmp_path):
    def forbidden(*args):
        raise AssertionError('adapter must not be constructed')
    for output, config, error in [(tmp_path, short_config(), FileExistsError),
                                  (tmp_path / 'bad', short_config(duration_seconds=0), ValueError),
                                  (c.REPO / 'prohibited', short_config(), ValueError)]:
        with pytest.raises(error):
            asyncio.run(c.run(config, output, exchange_factory=forbidden))
    assert not (tmp_path / 'bad').exists() and not (c.REPO / 'prohibited').exists()


def test_stale_age_never_changes_into_a_version_gap_or_synthetic_observation():
    raw = dict(ticker_received_ms=1000, depth_received_ms=1000, trade_received_ms=None)
    before = raw.copy()
    health = c.channel_health(raw, 7000, 5000)
    assert health['ticker']['status'] == health['depth']['status'] == 'STALE'
    assert health['trades']['status'] == 'UNOBSERVED' and raw == before
    assert c.channel_health(raw, 900, 5000)['ticker']['status'] == 'CLOCK_REGRESSION'
    assert c.channel_health(raw, 6000, 5000)['ticker']['status'] == 'RECENT'


@pytest.mark.parametrize('mutation', ['edit', 'delete', 'extra'])
def test_hash_verifier_detects_mutated_or_unlisted_files(tmp_path, mutation):
    c.save(tmp_path / 'payload.json', dict(original=True))
    c.seal(tmp_path)
    c.verify_bundle(tmp_path)
    if mutation == 'delete':
        (tmp_path / 'payload.json').unlink()
    elif mutation == 'edit':
        (tmp_path / 'payload.json').write_text('changed')
    else:
        (tmp_path / 'extra.json').write_text('unlisted')
    with pytest.raises(ValueError):
        c.verify_bundle(tmp_path)


def test_clock_fault_buffer_failure_is_not_discarded_by_sidecar_drain(tmp_path):
    sink = c.EvidenceSink(tmp_path, short_config())
    sink.buffer.capture(b'original', transport_generation=1, clock=ReceiveClock(1000, 10, 11))
    with pytest.raises(ValueError):
        sink.buffer.capture(b'bad', transport_generation=1, clock=ReceiveClock(900, 12, 13))
    assert sink.buffer.failure and sink.drain()[0]['frame_base64'] == base64.b64encode(b'original').decode()
    assert sink.buffer.failure and sink.buffer.total_frames == 1
    asyncio.run(sink.close())


def test_startup_timeout_keeps_error_metadata_and_seals_failed_run(tmp_path):
    class NeverActive(OfflineCaptureMexc):
        async def watch_order_book(self, *args, **kwargs):
            await asyncio.Event().wait()
    result = asyncio.run(c.run(short_config(), tmp_path / 'timeout', exchange_factory=NeverActive))
    assert result['status'] == 'FAILED' and any('timed out' in s for s in result['errors'])
    assert result['capture']['receive_window_seconds'] == 0
    assert result['capture']['bootstrap_requests'] == 0
    assert json.loads((tmp_path / 'timeout/market_metadata.json').read_text())['fixture']
    c.verify_bundle(tmp_path / 'timeout')


def test_raw_writer_disk_error_is_not_hidden_as_a_completed_window(tmp_path):
    original = c.EvidenceSink.append
    def failure(self, filename, rows):
        if filename == 'frames.ndjson':
            raise OSError('offline disk full')
        return original(self, filename, rows)
    with patch.object(c.EvidenceSink, 'append', failure):
        result = asyncio.run(c.run(short_config(), tmp_path / 'disk', exchange_factory=OfflineCaptureMexc))
    assert result['status'] == 'FAILED' and any('offline disk full' in s for s in result['errors'])
    c.verify_bundle(tmp_path / 'disk')


def test_missing_exchange_timestamp_stays_null_in_coverage(tmp_path):
    path = tmp_path / 'market.raw.jsonl'
    row = dict(record_type='MARKET_TICKER', symbol='APR/USDT', timing=dict(exchange_timestamp_ms=None,
               local_received_wall_clock_ms=1500, local_received_monotonic_ns=6000))
    path.write_text(c.canonical(row), encoding='utf-8')
    stats = c.coverage(path)['APR/USDT']['MARKET_TICKER']
    assert stats['missing_exchange_timestamps'] == 1 and 'exchange_timestamp_ms_min' not in stats
    assert stats['local_received_monotonic_ns_min'] == 6000


def test_http_failure_halts_already_queued_requests_before_network(tmp_path):
    async def check():
        sink = c.EvidenceSink(tmp_path, short_config())
        client = c.PublicTemporalMexc(BookSupervisor(), sink, short_config())
        calls = []
        async def limited(self, url, *args, **kwargs):
            calls.append(url)
            await asyncio.sleep(.01)  # Second request waits on the same lock.
            raise RuntimeError('offline 429')
        try:
            with patch.object(Exchange, 'fetch', limited):
                results = await asyncio.gather(client.fetch('https://api.mexc.com/api/v3/exchangeInfo'),
                                               client.fetch('https://api.mexc.com/api/v3/defaultSymbols'), return_exceptions=True)
            assert len(calls) == 1 and isinstance(results[0], RuntimeError)
            assert isinstance(results[1], ValueError) and 'halted' in str(results[1])
            assert len((tmp_path / 'public_rest.ndjson').read_text().splitlines()) == 1
        finally:
            await client.close()
            await sink.close()
    asyncio.run(check())


def test_cancel_waits_for_running_disk_batch_before_closing_or_hashing(tmp_path):
    async def check():
        sink = c.EvidenceSink(tmp_path, short_config())
        started, release = threading.Event(), threading.Event()
        original = sink.append
        def blocked(filename, rows):
            started.set()
            assert release.wait(2), 'offline test batch not released'
            original(filename, rows)
        sink.append = blocked
        task = asyncio.create_task(sink.write('health.ndjson', [dict(observed=True)]))
        try:
            await eventually(started.is_set)
            task.cancel()
            await asyncio.sleep(.01)
            assert not task.done()  # The worker is still writing the bounded batch.
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            release.set()
            await sink.close()
        assert (tmp_path / 'health.ndjson').read_text() == c.canonical(dict(observed=True))
    asyncio.run(check())
