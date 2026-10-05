import asyncio
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time

import pytest

from research.mexc_book_ab_analysis import compare_levels, trial_metrics, pack_versions, summarize_versions
from research.mexc_book_instrumentation import StockInstrumentedMexc, freeze_snapshot
from research.mexc_book_patch import PatchedInstrumentedMexc
from research.mexc_book_ab_models import replay_bootstrap
from research.run_mexc_book_bootstrap_ab import load_config, run_campaign, validate_config
from research.run_mexc_book_completeness_probe import copy_book, compare_observations


def tiny_config():
    config = load_config()
    config.update(bootstraps=2, sample_times_seconds=[0, 0.001], cooldown_seconds=0)
    return config


class FakeMixin:
    async def load_markets(self):
        self.closed = False
        self.initial = dict(bids=[[99.99, 5], [99.98, 8]], asks=[[100.01, 2]], nonce=1012, timestamp=1000)
        deltas = [dict(fromVersion='1010', toVersion='1016', bids=[dict(price='99.99', quantity='0'),
                          dict(price='99.98', quantity='9'), dict(price='99.97', quantity='2')], asks=[]),
                  dict(fromVersion='1017', toVersion='1021', bids=[dict(price='99.96', quantity='4')], asks=[])]
        for delta in deltas:
            self._observe(delta, 'BTC/USDT', 1000, time.monotonic_ns(), 'BUFFERED')
        index = self.get_cache_index(self.initial, deltas)
        self.maintained = self.order_book(deepcopy(self.initial))
        self.handle_deltas(self.maintained, deltas[index:])
        self.bootstrap_attempts[0]['actual_post_splice'] = freeze_snapshot(self.maintained)
        self.bootstrap_attempts[0]['actual_post_splice_monotonic_ns'] = time.monotonic_ns()
        self.rest = replay_bootstrap(self.initial, deltas, 'patched')['book']
        self.delivered = False
        self.requests = []

    def market(self, symbol):
        return dict(spot=True)

    async def watch_order_book(self, symbol):
        if self.delivered:
            await asyncio.Event().wait()
        self.delivered = True
        return self.maintained

    async def fetch_order_book(self, symbol, limit):
        self.requests.append((symbol, limit))
        return deepcopy(self.rest)

    async def close(self):
        self.closed = True


class FakeStock(FakeMixin, StockInstrumentedMexc):
    pass


class FakePatched(FakeMixin, PatchedInstrumentedMexc):
    pass


def test_campaign_fresh_independent_instances_samples_and_close():
    instances = []
    def factory(arm, config):
        value = FakeStock()
        instances.append(value)
        return value
    result = asyncio.run(run_campaign('stock', tiny_config(), factory=factory))
    assert len(instances) == 2 and instances[0] is not instances[1]
    assert all(value.closed for value in instances)
    assert all(value.requests == [('BTC/USDT', 2000)]*2 for value in instances)
    assert result['summary']['successful_bootstraps'] == 2
    assert result['summary']['attributable_bootstrap_defect_trial_count'] == 2
    assert all(len(trial['samples']) == 2 for trial in result['trials'])


def test_patched_same_campaign_has_opportunities_without_attributable_defects():
    result = asyncio.run(run_campaign('patched', tiny_config(), factory=lambda *_: FakePatched()))
    assert result['summary']['causal_opportunity_trial_count'] == 2
    assert result['summary']['attributable_bootstrap_defect_trial_count'] == 0
    assert result['summary']['successful_bootstraps'] == 2
    assert all(trial['metrics']['all_causal_models_match'] for trial in result['trials'])


def test_failed_bootstrap_recorded_once_and_following_instance_independent():
    class Failure(FakeStock):
        async def load_markets(self):
            raise OSError('offline bootstrap failure')
    instances = []
    def factory(*_):
        value = Failure() if not instances else FakeStock()
        instances.append(value)
        return value
    report = asyncio.run(run_campaign('stock', tiny_config(), factory=factory))
    assert len(instances) == 2 and all(value.closed for value in instances)
    assert report['summary']['failed_bootstraps'] == 1 and report['summary']['successful_bootstraps'] == 1
    assert report['trials'][0]['error'] == 'OSError: offline bootstrap failure'


def test_compact_persisted_report_has_version_columns_and_exclusive_output():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'campaign.json'
        report = asyncio.run(run_campaign('stock', tiny_config(), output=path, factory=lambda *_: FakeStock()))
        saved = json.loads(path.read_text())
        assert saved['status'] == 'COMPLETE' and saved['configuration_sha256'] == report['configuration_sha256']
        assert len(saved['version_frame_columns']) == len(saved['trials'][0]['version_frames'][0])
        with pytest.raises(FileExistsError):
            asyncio.run(run_campaign('stock', tiny_config(), output=path, factory=lambda *_: pytest.fail('must not connect')))


def test_config_is_frozen_against_external_progress_mutation():
    config = tiny_config()
    def progress(*_):
        config['rest_limit'] = 999
        config['sample_times_seconds'].append(999)
    report = asyncio.run(run_campaign('stock', config, factory=lambda *_: FakeStock(), progress=progress))
    assert report['configuration']['rest_limit'] == 2000
    assert report['configuration']['sample_times_seconds'] == [0, 0.001]
    assert len(report['trials'][1]['samples']) == 2


def test_bad_config_or_changed_source_pin_rejected_before_factory():
    for key, value in [('sample_times_seconds', [1, 1]), ('rest_limit', 0), ('ccxt_version', 'different')]:
        config = tiny_config()
        config[key] = value
        with pytest.raises(ValueError):
            asyncio.run(run_campaign('stock', config, factory=lambda *_: pytest.fail('must not connect')))


def test_credentials_rejected_and_instance_closed():
    value = FakeStock({'apiKey': 'fake-only-test'})
    config = tiny_config()
    config['bootstraps'] = 1
    report = asyncio.run(run_campaign('stock', config, factory=lambda *_: value))
    assert 'no credentials' in report['trials'][0]['error'] and value.closed


def test_startup_timeout_is_visible_and_does_not_leak_tasks():
    class NoBook(FakeStock):
        async def watch_order_book(self, symbol):
            await asyncio.Event().wait()
    async def exercise():
        before = asyncio.all_tasks()
        config = tiny_config()
        config.update(bootstraps=1, startup_timeout_seconds=0.01)
        result = await run_campaign('stock', config, factory=lambda *_: NoBook())
        assert 'TimeoutError' in result['trials'][0]['error']
        assert asyncio.all_tasks() == before
    asyncio.run(exercise())


def test_level_differences_labels_totals_examples_and_initial_presence():
    config = load_config()
    config['level_example_limit'] = 1
    ws = copy_book(dict(bids=[[99.99, 5], [99.98, 3]], asks=[[100.01, 2]], nonce=1), 1)
    rest = copy_book(dict(bids=[[99.99, 4], [99.97, 2]], asks=[[100.01, 2]], nonce=2), 2)
    sample = compare_observations(ws, rest, ws, request_started_ns=1, request_completed_ns=2,
                    before_snapshot_ns=1, after_snapshot_ns=2, rest_limit=2000)
    result = compare_levels(ws, rest, sample, dict(bids=[[99.98, 3]], asks=[]), config)
    assert result['counts'] == dict(WS_ONLY_LEVEL=1, REST_ONLY_LEVEL=1, QUANTITY_MISMATCH=1, MATERIAL_QUANTITY_MISMATCH=1)
    assert result['examples']['WS_ONLY_LEVEL'][0]['existed_in_initial_snapshot'] is True
    assert result['near_touch_ws_only_count'] == 1
    assert result['interpretation'].startswith('NON_SIMULTANEOUS')


def test_midstream_gap_summary_retains_actual_raw_ranges():
    exchange = StockInstrumentedMexc()
    exchange._observe(dict(fromVersion='10', toVersion='16'), 'BTC/USDT', receive_ns=1, phase='BUFFERED')
    exchange._observe(dict(fromVersion='20', toVersion='25'), 'BTC/USDT', receive_ns=2)
    summary = summarize_versions(exchange.version_frames)
    assert summary['midstream_gap_count'] == 1 and summary['max_gap_size'] == 3
    assert summary['first_discontinuity_monotonic_ns'] == 2
    packed, _ = pack_versions(exchange.version_frames)
    assert packed[1][2:4] == [20, 25]


def test_rate_limit_stops_campaign_without_repeated_requests():
    class Limited(FakeStock):
        async def load_markets(self):
            raise OSError('429 public rate limit')
    report = asyncio.run(run_campaign('stock', tiny_config(), factory=lambda *_: Limited()))
    assert report['status'] == 'INTERRUPTED' and len(report['trials']) == 1
