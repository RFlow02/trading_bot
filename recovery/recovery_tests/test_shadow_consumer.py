"""Real owned Recovery/Paper and pinned driver; deterministic public wire only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from io import BytesIO
import json
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from integration.integration_files import shadow_consumer as consumer
from integration.integration_tests.test_causal_clock import observation, qualification
from market_data.market_files.mexc_client import create_raw_state, trade_loop
from market_data.market_files.mexc_feed_evidence import FeedEvidenceError
from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
from recovery.recovery_files.fresh_session import FreshSessionError, ShadowObservation, TimedCycleSkipped
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState, RecoveryGateError
from recovery.recovery_tests.health_fixture import FeedFixture, initialize, POLICY, runtime
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import profile, cycle_samples, timed_market
from research import run_mexc_recovery_shadow as runner
from research.run_mexc_recovery_shadow import risk_config
from recovery.recovery_files.state_codec import config_payload
from risk.risk_files.risk_models import ControlInputs, HealthState, LatchPhase


class ShadowConsumerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='stark-d14a-')
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'domain'
        self.feed=FeedFixture()
        self.addCleanup(self.feed.close)
        self.owner=RecoveryCoordinator()
        self.addCleanup(lambda: private_session(self.owner) is not None and private_session(self.owner)._close())

    def boot(self, **changes):
        return initialize(self.owner,self.root,timed_profile=profile(*cycle_samples(100)),
                          market_data_source=self.feed.driver,health_policy=POLICY,**changes)

    def test_shared_preflight_stops_structurally_before_all_execution_even_with_quote_budgets(self):
        snapshot=self.boot()
        session=private_session(self.owner)
        before=session.snapshot()
        with patch.object(session,'_cycle',side_effect=AssertionError('execution forbidden')) as execute, \
             patch.object(session,'_cycle_ids',side_effect=AssertionError('ID mutation forbidden')) as ids:
            result=self.owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(False))
        self.assertIs(type(result),ShadowObservation)
        self.assertEqual(result.status,'OBSERVED')
        self.assertIs(result.health.stream_health.state,HealthState.OK)
        self.assertIs(result.health.reconciliation.state,HealthState.OK)
        self.assertEqual(result.decision,observation(100))
        self.assertEqual(result.reconciled_at,observation(99))
        self.assertLessEqual(result.reconciled_at.monotonic_after_ns,result.decision.monotonic_before_ns)
        self.assertEqual(json.loads(result.market_json)['local_timestamp_ms'],1_000_070)
        self.assertEqual(session.snapshot(),before)
        self.assertEqual(len(records(snapshot.journal_path)),1)
        execute.assert_not_called(); ids.assert_not_called()
        self.owner.halt()

    def test_shadow_manual_control_with_healthy_clock_is_terminal_native_hard_stop(self):
        self.boot()
        with self.assertRaises(FreshSessionError) as caught:
            self.owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(True))
        self.assertEqual(caught.exception.risk_decision.action.name,'HARD_STOP')
        self.assertIs(private_session(self.owner).risk.latch.phase,LatchPhase.HARD_STOP_CANCELLING)
        self.assertIs(self.owner.state,RecoveryState.HALTED)
        self.assertEqual(private_session(self.owner).paper.orders_snapshot(),())
        with self.assertRaises(RecoveryGateError):
            self.owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(False))

    def test_shadow_binding_mismatch_is_terminal_with_original_native_health(self):
        self.boot()
        with self.assertRaises(FreshSessionError) as caught:
            self.owner.observe_timed_shadow(market_state=replace(timed_market(),bid_quantity=11.),risk_control=ControlInputs(False))
        self.assertEqual(caught.exception.risk_inputs.health.stream_health.cause,'MARKET_BOOK_OBSERVATION_DIFFERS')
        self.assertIs(self.owner.state,RecoveryState.HALTED)

    def test_shadow_future_health_is_skip_with_cause_and_no_mutation(self):
        self.boot(empty=True)
        source=self.feed.driver
        source._health_book=replace(source._health_book,frame=replace(source._health_book.frame,available_at=observation(101)))
        before=private_session(self.owner).snapshot()
        result=self.owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(False))
        self.assertEqual(result.status,'HEALTH_VETO')
        self.assertEqual(result.health.stream_health.cause,'FEED_NOT_AVAILABLE_AT_CUTOFF')
        self.assertEqual(private_session(self.owner).snapshot(),before)

    def test_shadow_refuses_an_owner_that_already_executed_even_when_flat(self):
        self.boot(empty=True)
        self.owner.run_timed_cycle(market_state=timed_market(),risk_control=ControlInputs(False))
        with self.assertRaisesRegex(FreshSessionError,'effect-free genesis'):
            self.owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(False))
        self.assertIs(self.owner.state,RecoveryState.HALTED)

    def test_builder_uses_current_native_book_without_modifying_ticker_or_missing_features(self):
        q=qualification()
        q=replace(q,sample=replace(q.sample,server_timestamp_ms=2000))
        raw=asdict(timed_market(80))
        raw['bid_quantity']=999.
        raw['volatility_bps']=None
        raw['volatility_updated_ms']=None
        before=dict(raw)
        proof=self.feed.driver.health_book()
        with patch.object(consumer,'sample_receive_clock',return_value=observation(90)):
            market,available,missing=consumer.build_shadow_market(self.feed.driver,raw,q)
        self.assertEqual(raw,before)
        self.assertEqual((market.best_bid,market.best_ask,market.bid_quantity,market.ask_quantity),proof.top)
        self.assertIsNone(market.volatility_bps)
        self.assertIn('volatility_bps',missing)
        self.assertEqual(available,observation(90))
        self.assertEqual(market.ticker_timestamp_ms,proof.frame.envelope.send_time_ms)
        self.assertEqual(market.ticker_received_ms,q.local_ms(proof.frame.receipt.clock))

    def test_builder_refuses_worker_native_book_read(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(consumer.build_shadow_market,self.feed.driver,asdict(timed_market()),qualification())
            with self.assertRaisesRegex(FeedEvidenceError,'SHADOW_REQUIRES_FEED_THREAD'): future.result(timeout=5)

    def test_frame_transfer_retains_original_prefix_and_checks_capacity_before_pop(self):
        source=self.feed.driver
        initial=source.metrics['consumed']
        send_depth(source,self.feed.client,106,108,bids=(('99.95','11'),))
        send_depth(source,self.feed.client,109,111,bids=(('99.95','12'),))
        output=BytesIO()
        metrics={key:[] for key in ('receipt_to_consumer_ms','receive_to_available_ms','publication_minus_receive_wall_ms')}
        progress={}
        with self.assertRaisesRegex(FeedEvidenceError,'SHADOW_EVIDENCE_CAPACITY_EXCEEDED'):
            consumer.drain_frames(source,output,count=initial,written_bytes=0,max_frames=initial+1,max_bytes=1_000_000,metrics=metrics,progress=progress)
        self.assertEqual(source.metrics['consumed'],initial+1)
        self.assertEqual(len(source._output),1)
        row=json.loads(output.getvalue())
        self.assertEqual(row['receipt']['sequence'],initial+1)
        self.assertEqual(source._output[0].receipt.sequence,initial+2)
        self.assertEqual(len(metrics['receipt_to_consumer_ms']),1)
        self.assertEqual(progress,dict(frames=initial+1,bytes=len(output.getvalue())))

    def test_flush_failure_retains_original_frame_in_driver(self):
        source=self.feed.driver
        initial=source.metrics['consumed']
        send_depth(source,self.feed.client,106,108,bids=(('99.95','11'),))
        class Failure(BytesIO):
            def flush(self): raise OSError('flush failed')
        with self.assertRaisesRegex(OSError,'flush failed'):
            consumer.drain_frames(source,Failure(),count=initial,written_bytes=0,max_frames=100,max_bytes=1_000_000,metrics={})
        self.assertEqual(source.metrics['consumed'],initial)
        self.assertEqual(len(source._output),1)

    def test_shadow_method_refuses_worker_even_with_coherent_snapshot(self):
        def worker():
            owner=RecoveryCoordinator()
            initialize(owner,self.root,timed_profile=profile(*cycle_samples(100)),
                       market_data_source=self.feed.driver,health_policy=POLICY,empty=True)
            try:
                with self.assertRaisesRegex(FreshSessionError,'feed publisher thread'):
                    owner.observe_timed_shadow(market_state=timed_market(),risk_control=ControlInputs(False))
                return owner.state
            finally:
                private_session(owner)._close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertIs(pool.submit(worker).result(timeout=5),RecoveryState.HALTED)

    def test_shadow_future_snapshot_is_refused_before_a_clock_skip(self):
        self.boot(empty=True)
        session=private_session(self.owner)
        session.timed_profile=replace(session.timed_profile,publication_delay_ms=2000)
        with self.assertRaisesRegex(FreshSessionError,'Shadow snapshot is after D'):
            self.owner.observe_timed_shadow(market_state=timed_market(101),risk_control=ControlInputs(False))
        self.assertIs(self.owner.state,RecoveryState.HALTED)

    def test_builder_rejects_features_timestamped_after_actual_copy(self):
        q=qualification()
        q=replace(q,sample=replace(q.sample,server_timestamp_ms=2000))
        with patch.object(consumer,'sample_receive_clock',return_value=observation(90)):
            with self.assertRaisesRegex(FeedEvidenceError,'SHADOW_FEATURE_TIMESTAMP_AFTER_COPY'):
                consumer.build_shadow_market(self.feed.driver,asdict(timed_market(101)),q)

    def test_frame_storage_failure_preserves_driver_ownership(self):
        source=self.feed.driver
        initial=source.metrics['consumed']
        send_depth(source,self.feed.client,106,108,bids=(('99.95','11'),))
        class Failure:
            def write(self,row): raise OSError('storage failed')
        with self.assertRaisesRegex(OSError,'storage failed'):
            consumer.drain_frames(source,Failure(),count=initial,written_bytes=0,max_frames=100,max_bytes=1_000_000,metrics={})
        self.assertEqual(source.metrics['consumed'],initial)
        self.assertEqual(len(source._output),1)

    def test_normalized_trade_retention_fault_occurs_before_either_overflow_append(self):
        from collections import deque
        class Exchange:
            async def watch_trades(self,symbol):
                return [dict(timestamp=1000,side='buy',amount=1.,price=100.)]*2
        raw=create_raw_state()
        raw['trade_retention_limit']=1
        window,events=deque(),deque()
        with self.assertRaisesRegex(ValueError,'TRADE_RETENTION_CAPACITY_EXCEEDED'):
            asyncio.run(trade_loop(Exchange(),'ETH/USDT',raw,window,events))
        self.assertEqual(len(window),1)
        self.assertEqual(len(events),1)

    def test_native_risk_config_round_trip_preserves_all_thresholds_and_policies(self):
        native=runtime()['risk_session'].risk_config
        self.assertEqual(risk_config(config_payload(native)),native)

    def test_percentiles_are_nearest_rank_observations_and_empty_is_unavailable(self):
        result=consumer.percentiles([3,1,2])
        self.assertEqual(result,dict(n=3,p50=2,p95=3,p99=3,max=3))
        self.assertIsNone(consumer.percentiles([])['p99'])

    def plan(self):
        data=runtime()
        return dict(duration_seconds=1,poll_ms=100,startup_seconds=1,http_timeout_ms=1000,max_frames=100,max_bytes=1_000_000,
            trade_retention_limit=100,max_loop_block_ms=100,quantization_ms=1,server_event_skew_ms=50,
            drift_ppm=100,wall_tolerance_ns=5_000_000,timed_profile=dict(publication_delay_ms=1000,
            routing_budget_ms=20,feedback_budget_ms=100,max_step_ms=200,expiry_margin_ms=10,completeness_ref='TEST_ONLY'),
            health_policy=asdict(POLICY),risk_config=config_payload(data['risk_session'].risk_config),
            owner_inputs=dict(quote_quantity='1000',fee_schedule={k:str(v) for k,v in asdict(data['fee_schedule']).items()},
            quote_config=asdict(replace(data['quote_config'],bid_target_notional=0,ask_target_notional=0)),
            instrument_constraints=asdict(data['instrument_constraints']),
            execution_constraints={k:v for k,v in asdict(data['execution_constraints']).items() if k!='quote_constraints'},
            inventory_config=asdict(data['inventory_config']),latency_config=asdict(data['latency_config'])))

    def test_entrypoint_source_pin_failure_closes_resources_and_records_unqualified(self):
        output=self.root/'pin-failure'
        with patch.object(runner,'MexcCausalDriver',side_effect=FeedEvidenceError('UPSTREAM_SOURCE_MISMATCH')) as factory:
            result=asyncio.run(runner.run_shadow(output,self.plan()))
        factory.assert_called_once()
        self.assertEqual(result['stop_reason'],'FAULT')
        self.assertEqual(result['decision'],'UNQUALIFIED')
        self.assertTrue(result['supervisor_closed'])
        self.assertEqual(result['recovery_state'],'BOOT_SAFE')
        self.assertEqual(result['frames_transferred'],0)
        self.assertTrue(output.joinpath('summary.json').exists())
        self.assertFalse(output.joinpath('recovery').exists())

    def test_entrypoint_composes_real_Recovery_without_execution_and_closes_cleanly(self):
        self.composed_entrypoint(fault=False)

    def test_consumer_fault_stops_owned_session_via_native_manual_deny_and_quarantines(self):
        self.composed_entrypoint(fault=True)

    def composed_entrypoint(self, *, fault):
        from collections import deque
        source=self.feed.driver
        raw=asdict(timed_market(30))
        ticks=iter(range(30,1000,10))
        def clock(): return observation(next(ticks))
        class Supervisor:
            def __init__(self,*args,**kwargs):
                self.book_supervisor=source.book_supervisor
                self.contexts=[source]
                self.errors=[]
                self._closed=False
                self.streams={'ETH/USDT':dict(raw_state=raw,trade_events=deque(),trade_window=deque())}
            async def start(self): return self.streams
            async def close(self):
                await source.close()
                self._closed=True
        q=qualification()
        q=replace(q,sample=replace(q.sample,server_timestamp_ms=2000))
        async def probe(method): return dict(sample=asdict(q.sample),clock_anomalies=[])
        calls=0
        def build(*args):
            nonlocal calls
            calls+=1
            if fault and calls==2: raise FeedEvidenceError('consumer fault')
            return consumer.build_shadow_market(*args)
        with patch.object(runner,'MexcCausalDriver',return_value=source), \
             patch.object(runner,'MexcStreamSupervisor',Supervisor), \
             patch.object(runner,'_clock_probe',probe), \
             patch.object(runner,'build_shadow_market',build), \
             patch.object(runner,'sample_receive_clock',clock), \
             patch.object(consumer,'sample_receive_clock',clock):
            result=asyncio.run(runner.run_shadow(self.root/'complete',self.plan()))
        self.assertEqual(result['stop_reason'],'FAULT' if fault else 'DURATION_LIMIT',result.get('error'))
        self.assertGreater(result['counts']['OBSERVED'],0)
        self.assertEqual(result['owner_snapshot']['paper_orders'],())
        self.assertEqual(result['owner_snapshot']['execution_responses'],())
        self.assertEqual(result['owner_snapshot']['completed_cycles'],0)
        self.assertEqual(result['recovery_state'],'HALTED')
        journal=Path(result['owner_snapshot']['journal_path'])
        self.assertEqual(len(records(journal)),1)
        if fault:
            self.assertFalse(journal.parent.joinpath('clean_halt.json').exists())
            self.assertTrue(journal.parent.joinpath('quarantine.json').exists())
            self.assertEqual(result['shutdown_risk_decision']['action'],'HARD_STOP')
        else:
            self.assertTrue(journal.parent.joinpath('clean_halt.json').exists())
        self.assertEqual(result['decision'],'UNQUALIFIED')
        self.assertFalse(result['paper_qualified'])
        self.assertTrue(result['supervisor_closed'])


observations=[]

class PreflightRaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='stark-d14a-baseline-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/'domain'
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)

    def test_worker_publication_before_D_is_terminal_binding_mismatch(self):
        self.worker_race(99, 95, 'MARKET_BOOK_OBSERVATION_DIFFERS', terminal=True)

    def test_worker_publication_after_D_is_future_unavailable_skip(self):
        self.worker_race(100, 101, 'FEED_NOT_AVAILABLE_AT_CUTOFF', terminal=False)

    def worker_race(self, blocked, publication, expected, terminal):
        source = self.feed.driver
        waiting, published = Event(), Event()
        samples = iter((observation(90), *cycle_samples(100)))
        def sample():
            value = next(samples)
            if value == observation(blocked):
                waiting.set()
                if not published.wait(10):
                    raise AssertionError('publisher missing')
            return value
        def worker():
            owner = RecoveryCoordinator()
            try:
                snapshot = initialize(owner, self.root, timed_profile=profile(clock_sampler=sample),
                                      market_data_source=source, health_policy=POLICY, empty=True)
                session = private_session(owner)
                if terminal:
                    with self.assertRaises(FreshSessionError) as caught:
                        owner.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(False))
                    actual = caught.exception.risk_inputs.health.stream_health.cause
                    self.assertIs(owner.state, RecoveryState.HALTED)
                else:
                    result = owner.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(False))
                    self.assertIs(type(result), TimedCycleSkipped)
                    self.assertEqual(result.reason, 'HEALTH_VETO')
                    self.assertIs(owner.state, RecoveryState.RUNNING)
                    # Reuse the unchanged native adapter to identify the exact cause.
                    from recovery.recovery_files.health_evidence import stream_health
                    actual = stream_health(source, timed_market(), profile().qualification, observation(100), POLICY).cause
                    owner.halt()
                self.assertEqual(actual, expected)
                self.assertEqual(session.paper.orders_snapshot(), ())
                self.assertEqual(session.paper.execution_responses_snapshot(), ())
                self.assertEqual(len(records(snapshot.journal_path)), 1)
                observations.append(dict(case='worker_'+str(blocked), cause=actual, terminal=terminal))
            finally:
                if private_session(owner) is not None:
                    private_session(owner)._close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker)
            try:
                self.assertTrue(waiting.wait(10))
                source.clock_sampler = lambda: observation(publication)
                send_depth(source, self.feed.client, 106, 108, bids=(('99.95','11'),))
                drain(source)
            finally:
                published.set()
            future.result(timeout=30)

    def test_sync_no_yield_keeps_native_proof_until_Recovery_returns(self):
        owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(owner)._close())
        initialize(owner, self.root, timed_profile=profile(*cycle_samples(100)),
                   market_data_source=self.feed.driver, health_policy=POLICY, empty=True)
        async def run():
            source = self.feed.driver
            original = source.health_book()
            published = []
            def publish():
                source.clock_sampler = lambda: observation(150)
                send_depth(source, self.feed.client, 106, 108, bids=(('99.95','11'),))
                drain(source)
                published.append(True)
            asyncio.get_running_loop().call_soon(publish)
            started = time.perf_counter_ns()
            market = timed_market()
            result = owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False))
            elapsed = (time.perf_counter_ns()-started)/1e6
            self.assertEqual(published, [])
            self.assertIs(source.health_book(), original)
            self.assertIs(result.step.decision_result.risk_result.risk_inputs.health.stream_health.state, HealthState.OK)
            self.assertEqual(result.step.decision_result.oms_result.prepared_commands, ())
            await asyncio.sleep(0)
            self.assertEqual(published, [True])
            observations.append(dict(case='sync', recovery_ms=elapsed, cause='CURRENT_SHARED_FEED_BOOK_VERIFIED'))
        asyncio.run(run())
        owner.halt()

    def test_same_thread_different_channel_top_still_fails_closed(self):
        owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(owner)._close())
        initialize(owner, self.root, timed_profile=profile(*cycle_samples(100)),
                   market_data_source=self.feed.driver, health_policy=POLICY, empty=True)
        with self.assertRaises(FreshSessionError) as caught:
            owner.run_timed_cycle(market_state=replace(timed_market(), bid_quantity=11.),
                                 risk_control=ControlInputs(False))
        self.assertEqual(caught.exception.risk_inputs.health.stream_health.cause, 'MARKET_BOOK_OBSERVATION_DIFFERS')
