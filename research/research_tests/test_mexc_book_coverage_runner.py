import asyncio
from copy import deepcopy
from pathlib import Path
import platform
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research.mexc_book_coverage_analysis import campaign_summary, choose_concurrency, round_one_stop, summarize_trial
from research.mexc_book_coverage_exchange import DeepCoverageMexc
from research.mexc_book_coverage_fidelity import compare_reference
from research.mexc_book_coverage_models import PairedCoverageBook
from research.research_tests.test_mexc_book_coverage_models import seed, update
from research.run_mexc_book_coverage_ab import canonical_sha256, create_exchange, load_config, main, run_campaign, run_smoke, run_trial, validate_config


def host_environment(config):
    # The frozen file pins the campaign host; behaviour tests run on this host. Enforcement is tested separately.
    return dict(config, python_version=platform.python_version(), os=platform.platform())


def tiny_config():
    config = host_environment(load_config())
    config.update(shallow_depth=2, trial_duration_seconds=.3, sample_times_seconds=[0, .05, .1, .15],
        independent_reference_times_seconds=[.05, .1, .15], selected_concurrency=2,
        start_stagger_seconds=.002, cohort_cooldown_seconds=0)
    config['smoke'].update(duration_seconds=.12, sample_times_seconds=[0, .05], heartbeat_interval_seconds=.005)
    return config


class FakeDeep(DeepCoverageMexc):
    """Only transport is fake; actual inherited tail application and telemetry run."""
    def __init__(self, config, failure=False):
        super().__init__(config, {'options': {'watchOrderBook': {'maxRetries': 1}}})
        self.failure = failure
        self.closed = False
        self.reference_calls = 0

    async def load_markets(self):
        return {}

    def market(self, symbol):
        return dict(symbol=symbol, spot=True)

    async def watch_order_book(self, symbol, limit=None, params=None):
        await asyncio.sleep(.002)
        if self.failure:
            raise RuntimeError('synthetic WS failure, no retry')
        if self.coverage_pair is None:
            delta = update(bids=[(99.9, 7)], asks=[(100.1, 8)])
            self._observe(delta, symbol, receive_ns=time.monotonic_ns(), phase='BUFFERED')
            assert self.get_cache_index(seed(), [delta]) == 0
            self.orderbooks[symbol] = self.order_book(deepcopy(seed()))
            self.handle_delta(self.orderbooks[symbol], delta)
            self.coverage_pair.observe((time.monotonic_ns()-self.coverage_started_ns)/1e9, 'POST_SPLICE')
            self.check_actual_model()
        else:
            tail = self.orderbooks[symbol]['nonce']
            delta = update(tail+1, tail+3, bids=[(99.9, 7)], asks=[(100.1, 8)])
            self._observe(delta, symbol, receive_ns=time.monotonic_ns(), phase='LIVE')
            self.handle_delta(self.orderbooks[symbol], delta)
        self.callback_elapsed_ms.append(.05)
        return self.orderbooks[symbol]

    async def fetch_order_book(self, symbol, limit=None, params=None):
        self.reference_calls += 1
        snapshot = dict(bids=[list(x) for x in self.orderbooks[symbol]['bids']],
                        asks=[list(x) for x in self.orderbooks[symbol]['asks']], nonce=self.orderbooks[symbol]['nonce'])
        self.snapshot_requests.append(dict(phase='REFERENCE', requested_limit=limit))
        await asyncio.sleep(.001)
        return snapshot

    async def close(self):
        self.closed = True


def successful_trials(count=10):
    config = tiny_config()
    return asyncio.run(run_campaign(config, factory=FakeDeep, verify_sources=False))['trials'][:count]


def healthy_smoke():
    return dict(attempted_trials=2, evidence_included=False, health=dict(failed_trials=0,
        http_429_or_throttler_errors=0, ws_failures=0, native_anomaly_count=0, local_input_drop_count=0,
        input_queue_backlog_max=0, writer_queue_backlog_max=0, event_loop_lag_ms=dict(p95=1, maximum=2),
        native_callback_ms=dict(p95=1, maximum=2), process_cpu_one_core_percent=10))


def test_deep_override_requests_2000_once_with_actual_inherited_bootstrap():
    async def scenario():
        config = tiny_config()
        exchange = DeepCoverageMexc(config, {'options': {'watchOrderBook': {'maxRetries': 1}}})
        delta = update(bids=[(99.9, 7)])
        exchange.orderbooks[config['symbol']] = exchange.order_book()
        exchange.orderbooks[config['symbol']].cache.append(delta)
        exchange._observe(delta, config['symbol'], receive_ns=time.monotonic_ns(), phase='BUFFERED')
        calls, resolved, rejected = [], [], []
        async def fetch(symbol, limit=None, params=None):
            calls.append(limit)
            return seed()
        exchange.fetch_order_book = fetch
        client = SimpleNamespace(url='offline', resolve=lambda *x: resolved.append(x), reject=lambda *x: rejected.append(x))
        await exchange.load_order_book(client, 'orderbook:BTC/USDT', config['symbol'], limit=50)
        assert calls == [2000] and len(resolved) == 1 and rejected == []
        assert exchange.check_actual_model() and exchange.coverage_pair.deep['nonce'] == 1016
        await exchange.close()
    asyncio.run(scenario())


def test_inherited_failed_snapshot_has_one_request_and_one_rejection():
    async def scenario():
        config = tiny_config()
        exchange = create_exchange(config)
        exchange.orderbooks[config['symbol']] = exchange.order_book()
        calls, rejected = [], []
        async def fail(symbol, limit=None, params=None):
            calls.append(limit)
            raise RuntimeError('snapshot failure')
        exchange.fetch_order_book = fail
        client = SimpleNamespace(url='offline', resolve=lambda *x: None, reject=lambda *x: rejected.append(x))
        await exchange.load_order_book(client, 'orderbook:BTC/USDT', config['symbol'])
        assert calls == [2000] and len(rejected) == 1 and exchange.coverage_pair is None
        await exchange.close()
    asyncio.run(scenario())


def test_trial_preserves_same_input_references_and_closes_runtime():
    config = tiny_config()
    instances = []
    def factory(plan):
        instances.append(FakeDeep(plan))
        return instances[-1]
    result = asyncio.run(run_trial(config, 7, 'C2', 'I7', factory=factory))
    assert result['error'] is None and result['metrics']['clean_interpretable']
    assert result['trial_index'] == 7 and result['cohort_id'] == 'C2' and result['concurrent_instance_id'] == 'I7'
    assert instances[0].closed and instances[0].reference_calls == 3
    assert all(row['requested_limit'] == 2000 for row in result['snapshot_requests'])
    assert result['references'][0]['fidelity']['bracket']['alignment_kind'] == 'SHARED_SEED_CONSTRUCTION'
    assert all(row['pre_state_sha256'] is not None for row in result['references'])
    assert result['metrics']['inner_correctness_divergence'] is False
    assert result['observed_core_seconds'] >= config['trial_duration_seconds']


def test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop():
    config = tiny_config()
    original = deepcopy(config)
    instances = []
    def factory(plan):
        instances.append(FakeDeep(plan))
        return instances[-1]
    result = asyncio.run(run_campaign(config, factory=factory, verify_sources=False))
    assert config == original and result['status'] == 'COMPLETE'
    assert result['round_one_decision']['stop_after_round_one'] and not result['round_two_required']
    assert [row['trial_index'] for row in result['trials']] == list(range(1, 11))
    assert len(instances) == len(set(map(id, instances))) == 10 and all(x.closed for x in instances)
    assert len({row['concurrent_instance_id'] for row in result['trials']}) == 10
    assert [row['planned_start_stagger_seconds'] for row in result['trials']] == [0, .002]*5
    assert result['configuration_sha256'] == canonical_sha256(config)
    assert result['smoke_evidence_included'] is False
    assert result['summary']['final_statement'].endswith('INITIAL COVERAGE HYPOTHESIS SUPPORTED')


def test_failed_trials_retained_without_replacement_exactly_two_rounds():
    config = tiny_config()
    config.update(round_1_attempts=2, round_2_attempts=2, maximum_attempts=4)
    instances = []
    def factory(plan):
        instances.append(FakeDeep(plan, failure=True))
        return instances[-1]
    result = asyncio.run(run_campaign(config, factory=factory, verify_sources=False))
    assert [row['trial_index'] for row in result['trials']] == [1, 2, 3, 4]
    assert result['round_two_required'] and result['summary']['failed_trials'] == 4
    assert len(instances) == 4 and all(x.closed for x in instances)
    assert all('synthetic WS failure' in row['error'] for row in result['trials'])


def test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator():
    config = tiny_config()
    trials = successful_trials()
    for trial in trials[:3]:
        trial['metrics']['clean_interpretable'] = False
    assert not round_one_stop(trials, config)['checks']['enough_clean_interpretable']
    trials = successful_trials()
    for trial in trials[:3]:
        trial['metrics']['quantity_closure_pass'] = False
    assert not round_one_stop(trials, config)['checks']['consistent_quantity_closure']


def test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial():
    config = tiny_config()
    trials = successful_trials()
    trials[0]['metrics'].update(clean_interpretable=False, inner_correctness_divergence=True)
    assert not round_one_stop(trials, config)['checks']['zero_inner_divergence']
    assert campaign_summary(trials, config)['final_statement'].endswith('RESIDUAL CORRECTNESS ISSUE SUPPORTED')


def test_repeated_deep_error_has_precedence_over_coverage_evidence():
    config = tiny_config()
    trials = successful_trials()
    for trial in trials[:3]:
        trial['metrics'].update(deep_fidelity_failure=True, deep_fidelity_pass=False)
    result = campaign_summary(trials, config)
    assert result['repeated_deep_fidelity_error_trial_ids'] == [1, 2, 3]
    assert result['final_statement'].endswith('RESIDUAL CORRECTNESS ISSUE SUPPORTED')


def test_one_bad_side_not_hidden_by_pooled_closure_on_other_side():
    config = tiny_config()
    pair = PairedCoverageBook(seed(), 2)
    pair.deep['asks'].store(100.2, 10)
    bracket = dict(aligned=True, straddles=False, pre_version=1012, next_event_index=None, reason=None)
    comparison = compare_reference(pair, seed(), bracket, [], config)
    refs = [dict(requested_seconds=x, fidelity=comparison) for x in config['independent_reference_times_seconds']]
    frames = [dict(from_version=1010, to_version=1016, previous_raw_tail=None, received_monotonic_ns=1)]
    result = summarize_trial(frames, pair.summary(35), refs, None, [dict(matches=True)], config)
    assert result['external']['outer_closure']['bids']['quantity_aware_closure_rate'] == 1
    assert result['external']['outer_closure']['asks']['quantity_aware_closure_rate'] == 2/3
    assert not result['quantity_closure_pass'] and not result['deep_fidelity_pass']


def test_t0_construction_excluded_from_external_fidelity_and_stop():
    config = tiny_config()
    pair = PairedCoverageBook(seed(), 2)
    bracket = dict(aligned=True, straddles=False, pre_version=1012, next_event_index=None, reason=None)
    refs = [dict(requested_seconds=0, fidelity=compare_reference(pair, seed(), bracket, [], config))]
    frames = [dict(from_version=1010, to_version=1016, previous_raw_tail=None, received_monotonic_ns=1)]
    result = summarize_trial(frames, pair.summary(35), refs, None, [dict(matches=True)], config)
    assert result['external']['aligned_checkpoint_count'] == 0
    assert not result['clean_interpretable'] and not result['quantity_closure_pass']


def test_two_near_touch_failure_checkpoints_are_repeated_even_if_rate_small():
    config = tiny_config()
    config['deep_material_quantity_error_rate_max'] = 1
    pair = PairedCoverageBook(seed(), 2)
    pair.deep['bids'].store(99.99, 50)
    bracket = dict(aligned=True, straddles=False, pre_version=1012, next_event_index=None, reason=None)
    comparison = compare_reference(pair, seed(), bracket, [], config)
    refs = [dict(requested_seconds=x, fidelity=comparison) for x in config['independent_reference_times_seconds'][:2]]
    frames = [dict(from_version=1010, to_version=1016, previous_raw_tail=None, received_monotonic_ns=1)]
    result = summarize_trial(frames, pair.summary(35), refs, None, [dict(matches=True)], config)
    assert result['repeated_near_touch_failure'] and not result['deep_fidelity_pass']


def test_smoke_healthy_selects_four_before_evidence():
    assert choose_concurrency(healthy_smoke(), load_config())['selected_concurrency'] == 4


def test_smoke_resource_issue_selects_two_and_writer_backlog_is_checked():
    smoke = healthy_smoke()
    smoke['health']['writer_queue_backlog_max'] = 1
    result = choose_concurrency(smoke, load_config())
    assert result['selected_concurrency'] == 2 and not result['checks']['no_local_drop_or_backlog']


def test_smoke_network_failure_selects_one():
    smoke = healthy_smoke()
    smoke['health']['http_429_or_throttler_errors'] = 1
    assert choose_concurrency(smoke, load_config())['selected_concurrency'] == 1


def test_smoke_runs_exactly_two_fresh_instances_not_evidence():
    result = asyncio.run(run_smoke(tiny_config(), factory=FakeDeep))
    assert result['attempted_trials'] == 2 and result['evidence_included'] is False
    assert all(t['cohort_id'] == 'EXCLUDED_SMOKE' for t in result['trials'])
    assert result['health']['failed_trials'] == result['health']['ws_failures'] == 0


def test_source_pins_checked_before_exchange_factory():
    config = tiny_config()
    config.update(implementation_commit='frozen', implementation_source_sha256={'research/mexc_book_coverage_models.py': 'wrong'})
    calls = []
    with pytest.raises(ValueError, match='implementation hash'):
        asyncio.run(run_campaign(config, factory=lambda x: calls.append(x)))
    assert calls == []


def test_frozen_environment_pin_is_enforced():
    frozen = load_config()
    assert frozen['os'] and frozen['python_version']
    for key, value in (('os', 'OTHER-HOST-' + platform.platform()), ('python_version', '0.' + platform.python_version())):
        config = tiny_config()
        config[key] = value
        with pytest.raises(ValueError, match='environment differs from frozen pin'):
            validate_config(config, verify_sources=False)
        with pytest.raises(ValueError, match='environment differs from frozen pin'):
            asyncio.run(run_smoke(config, factory=FakeDeep))


def test_config_rejects_hidden_retries_or_changed_installed_source():
    config = tiny_config()
    config['watch_max_retries'] = 2
    with pytest.raises(ValueError, match='single bootstrap'):
        validate_config(config, verify_sources=False)
    config['watch_max_retries'] = 1
    config['ccxt_mexc_source_sha256'] = 'wrong'
    with pytest.raises(ValueError, match='installed CCXT'):
        validate_config(config, verify_sources=False)


def test_existing_smoke_output_refused_before_any_network():
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)/'owned.json'
        output.write_text('{}', encoding='utf-8')
        with patch('research.run_mexc_book_coverage_ab.run_smoke', side_effect=AssertionError('must not connect')):
            with pytest.raises(FileExistsError):
                main(['--mode', 'smoke', '--output', str(output)])


def test_unaligned_checkpoint_is_not_saved_as_pre_state():
    from research.run_mexc_book_coverage_ab import _reference_record
    record = _reference_record(PairedCoverageBook(seed(), 2), seed(), dict(aligned=False), 5, 5, 10, 20)
    assert record['pre_state_sha256'] is None and record['unaligned_observed_state_sha256'] is not None


def test_source_has_no_auth_order_global_patch_or_production_imports():
    import ast
    root = Path(__file__).resolve().parents[1]
    forbidden = {'market_data', 'execution', 'accounting', 'simulation', 'main'}
    for name in ('mexc_book_coverage_models.py', 'mexc_book_coverage_exchange.py', 'mexc_book_coverage_fidelity.py',
                 'mexc_book_coverage_analysis.py', 'run_mexc_book_coverage_ab.py'):
        tree = ast.parse((root/name).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.module.split('.')[0] not in forbidden
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ('create_order', 'create_orders', 'sign_in', 'set_api_key')
