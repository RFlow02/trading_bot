"""Offline contracts, independent metric oracles and native CCXT with fake HTTP."""
import asyncio
from copy import deepcopy
from decimal import Decimal
import json
import math
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import pytest
from ccxt.async_support.base.exchange import Exchange
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from market_data.market_tests.test_mexc_scoped_recovery import eventually
from . import analyze as a, collector as c, protocol as p
from .cli import main

PACKAGE = Path(__file__).parent
CONFIG = json.loads((PACKAGE / 'ohlcv_config.json').read_text(encoding='utf-8'))
FROZEN = PACKAGE / 'frozen_universe.json'


def config(**changes):
    return deepcopy(CONFIG) | changes


def universe(conf=None):
    return p.load_universe(FROZEN, conf or CONFIG, explicit=True)


def candle(t, close=100, volume=3):
    return [t, 100, max(100, close) + 1, min(100, close) - 1, close, volume]


def small_page(closes, *, raw=None):
    interval, start = 60000, 1800000000000
    span = dict(interval_ms=interval, first_open_ms=start, closed_boundary_ms=start + len(closes) * interval,
                requested_start_us=start * 1000, cutoff_us=(start + len(closes) * interval) * 1000, expected_candles=len(closes))
    rows = [candle(start + i * interval, price) for i, price in enumerate(closes)]
    page = dict(outcome='RECEIVED', candles=rows, original_candles=raw if raw is not None else rows,
                plan=dict(request_id=1, request_since_ms=start, request_end_time_ms=span['closed_boundary_ms']))
    return page, span


class NativeFixture(c.PublicOHLCVMexc):
    synthetic_fixture = True
    async def pause(self):
        await asyncio.sleep(0)  # Only test I/O seam; CLI cannot disable spacing.


async def fake_http(self, url, *args, **kwargs):
    query = parse_qs(urlsplit(url).query)
    if urlsplit(url).path == '/api/v3/exchangeInfo':
        result = dict(symbols=[dict(symbol=s.replace('/', ''), baseAsset=s.split('/')[0], quoteAsset='USDT',
            status='1', isSpotTradingAllowed=True, baseAssetPrecision=5, quoteAssetPrecision=4,
            baseSizePrecision='0.00001', quoteAmountPrecision='1') for s in universe()['symbols']])
    else:
        start, end = int(query['startTime'][0]), int(query['endTime'][0])
        step = p.TIMEFRAMES[query['interval'][0]]
        result = [[t, '100', '104', '98', '102' if (t // step) % 2 else '100',
                   '0' if (t // step) % 7 == 0 else '3', t + step, '300'] for t in range(start, end, step)]
    self.last_http_response = json.dumps(result)
    self.last_response_headers = {'content-type': 'application/json'}
    return deepcopy(result)


def acquire_fixture(path, conf=None):
    conf = conf or config(lookback_hours=1)
    with patch.object(Exchange, 'fetch', fake_http):
        return asyncio.run(c.collect(conf, universe(conf), path, factory=NativeFixture))


@pytest.mark.parametrize('change', [dict(venue='other'), dict(market_type='swap'), dict(timeframes=['1m']),
    dict(cutoff_utc='2026-10-13T19:45:14'), dict(cutoff_utc='2026-10-13T20:45:14+01:00'),
    dict(lookback_hours=0), dict(lookback_hours=True), dict(page_limit=501), dict(page_limit=0),
    dict(max_requests=0), dict(min_request_interval_ms=0), dict(secret='forbidden'), dict(cohort_sha256='bad')])
def test_invalid_config_no_network(change):
    with pytest.raises(ValueError): p.validate_config(config(**change))


def test_microsecond_cutoff_and_fixed_grid_expected_counts():
    assert p.utc_us(CONFIG['cutoff_utc']) % 1000000 == 877770
    one, five = p.window(CONFIG, '1m'), p.window(CONFIG, '5m')
    assert one['expected_candles'] == 1439 and five['expected_candles'] == 287
    assert p.utc_ms(one['first_open_ms']) == '2026-10-12T19:46:00.000+00:00'
    assert p.utc_ms(one['closed_boundary_ms']) == '2026-10-13T19:45:00.000+00:00'
    plan = p.plan_requests(universe(), CONFIG)
    assert len(plan) == 84
    assert [r['request_limit'] for r in plan[:4]] == [500, 500, 439, 287]
    assert plan[1]['request_since_ms'] == plan[0]['request_end_time_ms']
    assert plan[-1]['symbol'] == 'ETH/USDT'


def test_explicit_and_complete_screening_keep_the_same_twenty_in_original_order(tmp_path):
    saved = json.loads(FROZEN.read_text())
    source = tmp_path / 'screening.json'
    source.write_text(p.canonical(dict(schema='ER05_E1_SCREENING_V1', status='COMPLETE', processing_mode='manual_public_once',
        observed_at_utc=saved['observed_at_utc'], provenance=dict(declaration='synthetic source format test'),
        shortlist=[dict(symbol=s) for s in saved['symbols']])))
    loaded = p.load_universe(source, CONFIG)
    assert loaded['screened_symbols'] == saved['symbols'] and loaded['symbols'][-1] == 'ETH/USDT'
    assert loaded['source_files'][0]['sha256'] == p.file_hash(source)
    for replacement in (saved['symbols'][::-1], saved['symbols'][:-1], ['ETH/USDT'] * 20):
        data = json.loads(source.read_text()); data['shortlist'] = [dict(symbol=s) for s in replacement]
        source.write_text(p.canonical(data))
        with pytest.raises(ValueError): p.load_universe(source, CONFIG)


def test_input_without_declared_provenance_or_with_changed_cutoff_is_rejected(tmp_path):
    saved = json.loads(FROZEN.read_text())
    for changes in (dict(provenance={}), dict(observed_at_utc='2026-10-14T00:00:00Z')):
        path = tmp_path / 'explicit.json'; path.write_text(p.canonical(saved | changes))
        with pytest.raises(ValueError): p.load_universe(path, CONFIG, explicit=True)


def test_closed_boundary_future_candles_cannot_change_past_metrics():
    page, span = small_page([100, 102, 100])
    baseline = a.qualify([page], span)
    for future_close in (-1, 10000, float('nan')):
        revised = deepcopy(page)
        revised['original_candles'].append(candle(span['closed_boundary_ms'], future_close))
        result = a.qualify([revised], span)
        assert result['metrics'] == baseline['metrics'] and result['quality'] == baseline['quality']
        assert result['exclusions']['incomplete_or_after_cutoff'] == 1
    span['cutoff_us'] -= 1
    result = a.qualify([page], span)
    assert result['accepted_unique_candles'] == 2  # Last bar closes 1 microsecond too late.


def test_metric_oracles_for_closed_path_volatility_er_net_drawdown_and_volumes():
    page, span = small_page([100, 110, 100, 110, 100])
    page['original_candles'][0][5] = 0
    result = a.qualify([page], span)
    m = result['metrics']
    assert result['quality'] == 'FULL_WINDOW_VALID' and result['coverage_ratio'] == 1
    expected = 100 * math.sqrt(4 * math.log(1.1) ** 2)
    assert m['realized_volatility_pct'] == pytest.approx(expected)
    assert m['efficiency_ratio'] == 0 and m['net_close_move_pct'] == 0
    assert m['max_close_drawdown_pct'] == pytest.approx(float(Decimal(100) * (1 - Decimal(100) / Decimal(110))))
    assert m['zero_volume_candles_pct'] == 20 and m['total_observed_base_volume'] == 12
    assert m['volume_base']['p50'] == 3
    assert m['oscillations']['close_direction_reversals'] == 3
    assert m['oscillations']['uncensored_leg_amplitudes_pct']['count'] == 2
    assert m['oscillations']['left_or_right_censored_legs'] == 2


def test_trend_flat_plateaus_and_single_candle_are_distinct():
    for closes, er, turns in (([100, 110, 120], 1, 0), ([100, 100, 100], None, 0), ([100, 110, 110, 100], 0, 1)):
        page, span = small_page(closes); m = a.qualify([page], span)['metrics']
        assert m['efficiency_ratio'] == er and m['oscillations']['close_direction_reversals'] == turns
    page, span = small_page([100])
    m = a.qualify([page], span)['metrics']
    assert m['realized_volatility_pct'] is None and m['efficiency_ratio'] is None


def test_gap_never_creates_a_return_or_turn_between_unobserved_bars():
    page, span = small_page([100, 110, 1000, 900, 950])
    del page['original_candles'][2]
    result = a.qualify([page], span)
    assert result['quality'] == 'PARTIAL_COVERAGE' and result['missing_candles'] == 1
    assert len(result['gap_ranges']) == 1 and result['metrics']['return_count'] == 2
    assert result['metrics']['efficiency_ratio'] is None and result['metrics']['net_close_move_pct'] is None
    assert result['metrics']['max_close_drawdown_pct'] is None
    assert result['metrics']['oscillations']['close_direction_reversals'] == 0


def test_duplicates_identical_are_audited_conflicting_and_raw_unsorted_withhold_metrics():
    page, span = small_page([100, 110, 100])
    repeated = deepcopy(page); repeated['original_candles'].insert(1, deepcopy(page['original_candles'][0]))
    result = a.qualify([repeated], span)
    assert result['duplicates_identical_removed_explicitly'] == 1 and result['accepted_unique_candles'] == 3
    conflict = deepcopy(repeated); conflict['original_candles'][1][5] += 1
    result = a.qualify([conflict], span)
    assert result['duplicates_conflicting'] == 1 and result['metrics'] is None
    unsorted = deepcopy(page); unsorted['original_candles'].reverse()
    result = a.qualify([unsorted], span)
    assert result['original_order_regressions'] == 2 and result['metrics'] is None


@pytest.mark.parametrize('index,value', [(1, 0), (2, -1), (3, 120), (4, True), (5, -1), (5, 'NaN'), (0, True), (0, '1800000000000')])
def test_invalid_original_prices_volumes_timestamps_remain_visible(index, value):
    page, span = small_page([100, 110, 100])
    page['original_candles'][1][index] = value
    result = a.qualify([page], span)
    assert result['invalid_rows'] >= 1 and result['quality'] == 'INVALID_DATA' and result['metrics'] is None


def test_no_original_raw_order_is_not_asserted_valid():
    page, span = small_page([100, 110, 100]); page['original_candles'] = None
    result = a.qualify([page], span)
    assert result['quality'] == 'RAW_ORDER_UNVERIFIED' and result['metrics'] is None


def test_tokenized_classification_requires_reliable_metadata_never_name_suffix():
    evidence = dict(exchange='mexc', market_type='spot', public_only=True, endpoints=['/api/v3/exchangeInfo'])
    market = dict(symbol='NAMEON/USDT', info=dict(conceptPlates=['Tokenized Stocks']))
    assert a.instrument_structure(market, evidence)['status'] == 'POTENTIALLY_TOKENIZED'
    assert a.instrument_structure(market, {})['status'] == 'UNKNOWN'
    assert a.instrument_structure(dict(symbol='NAMEON/USDT', info={}), evidence)['status'] == 'UNKNOWN'
    assert a.instrument_structure(dict(info=dict(conceptPlates=['Innovation'])), evidence)['status'] == 'UNKNOWN'


@pytest.mark.parametrize('url,method,headers,body', [
    ('https://api.mexc.com/api/v3/order', 'POST', None, None),
    ('https://api.mexc.com/api/v3/account', 'GET', None, None),
    ('https://contract.mexc.com/api/v1/contract/kline/ETH_USDT', 'GET', None, None),
    ('https://api.mexc.com.evil/api/v3/klines', 'GET', None, None),
    ('http://api.mexc.com/api/v3/klines', 'GET', None, None),
    ('https://api.mexc.com/api/v3/klines', 'GET', {'X-MEXC-APIKEY': 'forbidden'}, None),
    ('https://api.mexc.com/api/v3/klines', 'GET', None, 'body'),
    ('https://api.mexc.com/api/v3/klines?a=1&a=2', 'GET', None, None)])
def test_endpoint_boundary_no_private_or_credentials(url, method, headers, body):
    with pytest.raises(ValueError): c.request_key(url, method, headers, body)


def test_native_21_symbol_acquisition_original_vs_ccxt_analysis_and_hashes(tmp_path):
    source, output = tmp_path / 'capture', tmp_path / 'analysis'
    summary = acquire_fixture(source)
    assert summary['status'] == 'ACQUIRED' and summary['actual_http_attempts'] == 42 and summary['synthetic_fixture']
    p.verify(source)
    pages = [json.loads(line) for line in (source / 'pages.ndjson').read_text().splitlines()]
    assert all(len(row['original_candles'][0]) == 8 and len(row['candles'][0]) == 6 for row in pages)
    rest = [json.loads(line) for line in (source / 'public_rest.ndjson').read_text().splitlines()]
    assert len(rest) == 42 and all(urlsplit(row['url']).path == '/api/v3/klines' for row in rest)
    assert all('paginate' not in row['url'] for row in rest)
    result = a.analyze_bundle(source, output)
    assert len(result['rows']) == 42 and result['screened_symbols'] == universe()['screened_symbols']
    assert result['winner'] is None and result['score'] is None and result['ranking_unchanged']
    assert all(row['point_in_time_availability'] == 'NOT_PROVEN' and row['quality'] == 'FULL_WINDOW_VALID' for row in result['rows'])
    assert result['rows'][-1]['symbol'] == 'ETH/USDT' and result['rows'][-1]['screening_rank'] is None
    assert 'SYNTHETIC_FIXTURE' in (output / 'REPORT.md').read_text()
    p.verify(output)
    assert main(['--analyze', '--input', str(source), '--output', str(tmp_path / 'analysis2')]) == 0
    assert (output / 'METRICS.json').read_bytes() == (tmp_path / 'analysis2/METRICS.json').read_bytes()


def test_native_ccxt_sorting_cannot_hide_original_unsorted_page(tmp_path):
    async def unsorted(self, url, *args, **kwargs):
        result = await fake_http(self, url, *args, **kwargs)
        if isinstance(result, list):
            result.reverse()
            self.last_http_response = json.dumps(result)
        return result
    conf = config(lookback_hours=1)
    with patch.object(Exchange, 'fetch', unsorted):
        asyncio.run(c.collect(conf, universe(conf), tmp_path / 'raw', factory=NativeFixture))
    result = a.analyze_bundle(tmp_path / 'raw', tmp_path / 'derived')
    assert all(row['quality'] == 'INVALID_DATA' and row['metrics'] is None for row in result['rows'])


def test_failed_http_429_stops_without_retry_keeps_prefix_and_no_fake_metrics(tmp_path):
    calls = []
    async def limited(self, url, *args, **kwargs):
        calls.append(url)
        self.last_response_headers = {'Retry-After': '60'}
        raise RuntimeError('synthetic 429')
    with patch.object(Exchange, 'fetch', limited):
        summary = asyncio.run(c.collect(config(lookback_hours=1), universe(), tmp_path / 'limited', factory=NativeFixture))
    assert len(calls) == 1 and summary['status'] == 'INCOMPLETE' and summary['actual_http_attempts'] == 1
    p.verify(tmp_path / 'limited')
    result = a.analyze_bundle(tmp_path / 'limited', tmp_path / 'metrics')
    assert all(row['metrics'] is None and row['coverage_ratio'] == 0 for row in result['rows'])


def test_budget_existing_directory_and_future_cutoff_refused_before_factory(tmp_path):
    def forbidden(*args): raise AssertionError('network construction prohibited')
    for conf, target, exception in ((config(max_requests=1), tmp_path / 'budget', ValueError),
                                   (config(), tmp_path, FileExistsError),
                                   (config(cutoff_utc='2099-01-01T00:00:00Z'), tmp_path / 'future', ValueError)):
        with pytest.raises(exception): asyncio.run(c.collect(conf, universe(conf), target, factory=forbidden))


def test_check_mode_no_factory_and_output_does_not_exist(tmp_path, capsys):
    with patch('research.ER05_E2B_OHLCV_PREQUALIFICATION.cli.collect', side_effect=AssertionError('network forbidden')):
        assert main(['--check', '--config', str(PACKAGE / 'ohlcv_config.json'), '--universe', str(FROZEN)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output['planned_requests'] == 84 and output['budget_sufficient'] and len(output['symbols']) == 21


def test_missing_metadata_uses_one_public_spot_metadata_request_no_quote_refresh(tmp_path):
    conf = config(lookback_hours=1)
    u = universe(conf); u['markets'] = {}
    with patch.object(Exchange, 'fetch', fake_http):
        result = asyncio.run(c.collect(conf, u, tmp_path / 'freshmeta', factory=NativeFixture))
    assert result['actual_http_attempts'] == 43
    raw = [json.loads(line) for line in (tmp_path / 'freshmeta/public_rest.ndjson').read_text().splitlines()]
    assert urlsplit(raw[0]['url']).path == '/api/v3/exchangeInfo'
    assert all(urlsplit(row['url']).path in ('/api/v3/exchangeInfo', '/api/v3/klines') for row in raw)


@pytest.mark.parametrize('mutation', ['edit', 'delete', 'extra'])
def test_bundle_hash_verifier_rejects_changes(tmp_path, mutation):
    p.save(tmp_path / 'payload.json', dict(original=True)); p.seal(tmp_path); p.verify(tmp_path)
    if mutation == 'delete': (tmp_path / 'payload.json').unlink()
    elif mutation == 'edit': (tmp_path / 'payload.json').write_text('changed')
    else: (tmp_path / 'extra.json').write_text('extra')
    with pytest.raises(ValueError): p.verify(tmp_path)


def test_cancellation_retains_sealed_incomplete_prefix_closes_client(tmp_path):
    async def check():
        entered = asyncio.Event()
        async def waiting(self, url, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
        contexts = []
        def factory(*args):
            client = NativeFixture(*args)
            contexts.append(client)
            return client
        with patch.object(Exchange, 'fetch', waiting):
            task = asyncio.create_task(c.collect(config(lookback_hours=1), universe(), tmp_path / 'interrupt', factory=factory))
            await entered.wait()
            task.cancel()
            result = await task
        assert result['status'] == 'INTERRUPTED' and result['actual_http_attempts'] == 1
        assert contexts[0]._intentional_close and not contexts[0].clients
        p.verify(tmp_path / 'interrupt')
    asyncio.run(check())


def test_precise_original_duplicate_conflict_not_hidden_by_float_rounding():
    page, span = small_page([100, 100])
    page['original_candles'][0][5] = '3.000000000000000000001'
    repeat = deepcopy(page['original_candles'][0]); repeat[5] = '3.000000000000000000002'
    page['original_candles'].insert(1, repeat)
    result = a.qualify([page], span)
    assert float(repeat[5]) == float(page['original_candles'][0][5])
    assert result['duplicates_conflicting'] == 1 and result['metrics'] is None


def test_native_request_plan_repetition_and_unplanned_queries_stop_before_http(tmp_path):
    async def check():
        conf, u = config(lookback_hours=1), universe()
        plan = p.plan_requests(u, conf)
        (tmp_path / 'public_rest.ndjson').touch()
        client = NativeFixture(conf, u, plan, tmp_path)
        client.set_markets(u['markets'])
        try:
            with patch.object(Exchange, 'fetch', fake_http):
                await c.fetch_market_history_candles(client, plan[0]['symbol'], plan[0])
                with pytest.raises(ValueError): await c.fetch_market_history_candles(client, plan[0]['symbol'], plan[0])
                with pytest.raises(ValueError): await client.fetch('https://api.mexc.com/api/v3/klines?signature=forbidden')
            assert client.http_attempts_started == 1 and client.enableRateLimit and client.maxRetriesOnFailure == 0
        finally: await client.close()
    asyncio.run(check())


def test_partial_download_does_not_silently_select_an_available_winner(tmp_path):
    calls = []
    async def failed_after_first(self, url, *args, **kwargs):
        calls.append(url)
        if len(calls) == 2: raise RuntimeError('synthetic request failure')
        return await fake_http(self, url, *args, **kwargs)
    with patch.object(Exchange, 'fetch', failed_after_first):
        result = asyncio.run(c.collect(config(lookback_hours=1), universe(), tmp_path / 'source', factory=NativeFixture))
    assert result['status'] == 'INCOMPLETE' and len(calls) == 2
    analysis = a.analyze_bundle(tmp_path / 'source', tmp_path / 'derived')
    assert len(analysis['rows']) == 42 and analysis['winner'] is None and analysis['score'] is None
    assert analysis['rows'][0]['quality'] == 'FULL_WINDOW_VALID'
    assert all(row['metrics'] is None for row in analysis['rows'][1:])


def test_duplicate_acquisition_page_cannot_overwrite_prior_evidence(tmp_path):
    acquire_fixture(tmp_path / 'source')
    source = tmp_path / 'source'
    first = (source / 'pages.ndjson').read_text().splitlines()[0]
    with (source / 'pages.ndjson').open('a') as output: output.write(first + '\n')
    # Synthetic altered bundle explicitly resealed to exercise semantic binding.
    (source / 'manifest.json').unlink(); (source / 'manifest.sha256').unlink(); p.seal(source)
    with pytest.raises(ValueError, match='duplicate or unbound'): a.analyze_bundle(source, tmp_path / 'derived')
    assert not (tmp_path / 'derived').exists()


def test_volume_zero_and_flat_conditions_are_descriptive_without_score():
    page, span = small_page([100, 100, 100])
    for row in page['original_candles']: row[5] = 0
    result = a.qualify([page], span)
    assert set(result['descriptive_conditions']) == {'ALL_OBSERVED_VOLUME_ZERO', 'NO_OBSERVED_CLOSE_VARIATION'}
    assert result['metrics']['realized_volatility_pct'] == 0 and result['metrics']['efficiency_ratio'] is None
    assert 'score' not in result and result['requested_time_coverage_ratio'] == 1
