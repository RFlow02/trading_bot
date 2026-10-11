"""D1.4B-4: original evidence, native arithmetic and execution-disabled gates."""
import asyncio
from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from integration.integration_files.public_clock import (acquire_clock, select_clock, closure_check,
    renewal_check, falsify_event_clock, check_live_clock, ClockAcquisitionError)
from integration.integration_files.timing_envelope import timing_envelope, trial_risk_config
from integration.integration_files.venue_preflight import check_candidate
from integration.integration_tests.test_causal_clock import observation, qualification, BASE, MS
from replay.replay_files.raw_market_models import ClockSample
from recovery.recovery_tests.health_fixture import runtime
from research.public_rest import compare_trades, PublicRESTRecorder


class PublicClockTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.assumptions=dict(quantization_ms=1,server_event_skew_ms=5,drift_ppm=100,
            wall_monotonic_tolerance_ns=0,qualification_ref='ORIGINAL_TEST_OBSERVATIONS_ONLY')

    def row(self,index,sample): return dict(index=index,status='VALID',sample=asdict(sample))

    def test_selection_uses_common_native_interval_and_preserves_chosen_sample(self):
        first=ClockSample(999980,10*MS,1000,1000000,30*MS)
        narrow=ClockSample(999982,12*MS,984,999984,14*MS)
        rows=[self.row(0,first),self.row(1,narrow),dict(index=2,status='REJECTED',reason='transport')]
        q,index=select_clock(rows,observation(40),expires_monotonic_ns=1000*MS,**self.assumptions)
        self.assertEqual(index,1)
        self.assertEqual(q.sample,narrow)
        self.assertLess(rows[1]['interval_at_selection_ms'][1]-rows[1]['interval_at_selection_ms'][0],
                        rows[0]['interval_at_selection_ms'][1]-rows[0]['interval_at_selection_ms'][0])

    def test_disjoint_campaign_has_no_selected_qualification(self):
        rows=[self.row(0,qualification().sample),self.row(1,replace(qualification().sample,server_timestamp_ms=2000))]
        with self.assertRaisesRegex(ClockAcquisitionError,'INTERVALS_DISAGREE'):
            select_clock(rows,observation(40),expires_monotonic_ns=1000*MS,**self.assumptions)

    def test_warmup_then_fixed_window_retains_invalid_attempt_without_replacement(self):
        ticks=iter(range(30,100))
        clock=lambda:observation(next(ticks))
        calls=[]
        async def fetch():
            calls.append(len(calls))
            return None if len(calls)==4 else 1000+2*(len(calls)-1)
        q,result=asyncio.run(acquire_clock(fetch,samples=20,timeout_seconds=1,campaign_seconds=2,
            expires_monotonic_ns=1000*MS,assumptions=self.assumptions,output=self.root/'clock.ndjson',clock_sampler=clock))
        self.assertEqual(len(calls),21)
        self.assertEqual((result['valid'],result['rejected']),(19,1))
        self.assertEqual(len((self.root/'clock.ndjson').read_text().splitlines()),22)
        self.assertEqual(result['selected_sample'],asdict(q.sample))
        self.assertFalse(result['operational_bound_proven'])

    def test_warmup_failure_does_not_start_campaign(self):
        fetch=AsyncMock(side_effect=OSError('network'))
        ticks=iter((30,31))
        with self.assertRaisesRegex(ClockAcquisitionError,'WARMUP_FAILED'):
            asyncio.run(acquire_clock(fetch,samples=20,timeout_seconds=1,campaign_seconds=2,
                expires_monotonic_ns=1000*MS,assumptions=self.assumptions,output=self.root/'bad.ndjson',
                clock_sampler=lambda:observation(next(ticks))))
        self.assertEqual(fetch.await_count,1)
        self.assertEqual(json.loads((self.root/'bad.ndjson').read_text())['status'],'REJECTED')

    def test_regressed_clock_is_terminal_and_preserved(self):
        ticks=iter((30,31,29,32))
        with self.assertRaisesRegex(ClockAcquisitionError,'CONTINUITY_FAILED'):
            asyncio.run(acquire_clock(AsyncMock(return_value=1000),samples=20,timeout_seconds=1,campaign_seconds=2,
                expires_monotonic_ns=1000*MS,assumptions=self.assumptions,output=self.root/'regress.ndjson',
                clock_sampler=lambda:observation(next(ticks))))
        self.assertEqual(len((self.root/'regress.ndjson').read_text().splitlines()),2)

    def test_future_event_falsification_and_expiry_fail_closed(self):
        q=qualification()
        upper=q.exchange_interval(100*MS)[1]
        self.assertEqual(falsify_event_clock(upper,observation(100),q),upper)
        with self.assertRaisesRegex(ClockAcquisitionError,'AFTER_RECEIPT'):
            falsify_event_clock(upper+1,observation(100),q)
        with self.assertRaisesRegex(ValueError,'expired'): falsify_event_clock(upper,observation(301),q)
        with self.assertRaisesRegex(ValueError,'expired'): check_live_clock(q,observation(301))
        with self.assertRaisesRegex(ClockAcquisitionError,'CONTINUITY'):
            check_live_clock(q,replace(observation(100),wall_ns=observation(100).wall_ns+MS))

    def test_independent_closure_is_observation_not_retroactive_repair(self):
        q=qualification()
        result=closure_check(q,observation(100),observation(102),1070)
        self.assertFalse(result['retroactive_validation'])
        with self.assertRaisesRegex(ClockAcquisitionError,'OUTSIDE_PREVIOUS'): closure_check(q,observation(100),observation(102),2000)
        with self.assertRaisesRegex(ValueError,'expired'): closure_check(q,observation(301),observation(302),1270)

    def test_renewal_candidate_is_checked_without_replacing_owned_profile_or_history(self):
        old=qualification()
        newer=qualification(sample=ClockSample(1000069,99*MS,1070,1000070,100*MS),anchor=observation(101))
        result=renewal_check(old,newer,observation(102))
        self.assertFalse(result['installed_in_owned_session'])
        self.assertFalse(result['frontier_changed'])
        with self.assertRaises(ValueError): newer.exchange_interval(80*MS)  # pending historical receipt
        with self.assertRaisesRegex(ClockAcquisitionError,'DISJOINT'):
            renewal_check(old,replace(newer,sample=replace(newer.sample,server_timestamp_ms=2000)),observation(102))


class TimingEnvelopeTests(unittest.TestCase):
    def envelope(self,cycles=24,**changes):
        q=qualification(sample=ClockSample(999700,10*MS,10000,1000000,310*MS),anchor=observation(310),
            expires_monotonic_ns=100_000*MS,server_event_skew_ms=50)
        params=dict(start=observation(310),publication_delay_ms=1000,routing_budget_ms=20,
            feedback_budget_ms=100,max_step_ms=200,cadence_ms=200,cycles=cycles,latency=BASE,margin_ms=300)
        return timing_envelope(q,**(params|changes))

    def test_24_cycles_cover_lifecycle_10_do_not_and_tail_is_reported(self):
        self.assertTrue(self.envelope()['lifecycle_complete_within_forecast'])
        self.assertFalse(self.envelope(10)['lifecycle_complete_within_forecast'])
        self.assertGreater(self.envelope()['unobserved_tail_routes'],0)
        self.assertTrue(self.envelope()['horizon_is_not_a_runtime_bound'])

    def test_compensation_is_native_and_added_once_to_base_latency(self):
        result=self.envelope()
        for row in result['rows']:
            self.assertEqual(row['effective_place_ack_ms'],BASE.place_ack_ms+row['compensation_ms'])
            self.assertEqual(row['effective_cancel_ms'],BASE.cancel_effective_ms+row['compensation_ms'])
        self.assertEqual(result['pending_new_deadline_candidate_ms'],
            max(row['ack']['decision_age_ms'] for row in result['rows'] if row['ack'])+300)

    def test_trial_risk_changes_two_deadlines_only_and_keeps_hard_stop_separate(self):
        original=runtime()['risk_session'].risk_config
        candidate=trial_risk_config(original,pending_new_ms=1900,cancel_pending_ms=2100)
        self.assertEqual(candidate,replace(original,pending_new_timeout=replace(original.pending_new_timeout,limit=1900),
            cancel_pending_timeout=replace(original.cancel_pending_timeout,limit=2100)))
        self.assertEqual(candidate.hard_stop_unresolved_after_ms,original.hard_stop_unresolved_after_ms)
        with self.assertRaises(ValueError): trial_risk_config(original,pending_new_ms=True,cancel_pending_ms=2100)

    def test_candidate_risk_deadlines_keep_authentic_expiry_and_latch_semantics(self):
        from risk.risk_files.risk_engine import evaluate_risk
        from risk.risk_files.risk_models import AgeReading, RiskAction
        from risk.risk_tests.helpers import config, changed, result, latched
        candidate=trial_risk_config(config(),pending_new_ms=2575,cancel_pending_ms=2575)
        for field,code in (('oldest_pending_new_age_ms','PENDING_NEW_TIMEOUT'),
                           ('oldest_cancel_pending_age_ms','CANCEL_PENDING_TIMEOUT')):
            for age,expired in ((2575,False),(2576,True)):
                value=changed('orders',**{field:AgeReading.available(age)})
                decision=evaluate_risk(value,candidate)
                self.assertEqual(code in decision.reason_codes,expired)
                if expired: self.assertIs(decision.action,RiskAction.VETO_NEW_ORDERS)
        # The distinct HARD_STOP unresolved protocol remains native, not reset
        # by adopting ordinary pending deadlines.
        value=changed('control',manual_kill_switch=True)
        self.assertIs(evaluate_risk(value,candidate).action,RiskAction.HARD_STOP)


class VenuePreflightTests(unittest.TestCase):
    def setUp(self):
        self.market=dict(symbol='ETH/USDT',active=True,spot=True,precision=dict(price=.01,amount=.00001),
            limits=dict(amount=dict(min=.0001),cost=dict(min=1,max=4000000)),
            info=dict(tradeSideType=1,isSpotTradingAllowed=True,orderTypes=['LIMIT'],
                filters=[dict(filterType='PERCENT_PRICE_BY_SIDE',bidMultiplierUp='.005',askMultiplierDown='.005')]))

    def check(self,p='100',q='.01',**args): return check_candidate('ETH/USDT','BID',p,q,self.market,**args)

    def test_exact_grid_quantity_notional_and_percent_boundary(self):
        self.assertTrue(self.check(last_price='100')['allowed'])
        self.assertTrue(self.check(p='100.50',last_price='100')['allowed'])
        for p,q,reason in (('100.001','.01','PRICE_OFF_GRID'),('100','.010001','QUANTITY_OFF_GRID'),
            ('100','.00001','MINIMUM_QUANTITY'),('100','.001','MINIMUM_NOTIONAL'),('100','40001','MAXIMUM_NOTIONAL'),
            ('100.51','.01','BID_PERCENT_PRICE')):
            with self.subTest(reason=reason): self.assertTrue(any(reason in r for r in self.check(p,q,last_price='100')['reasons']))

    def test_missing_live_last_price_or_unknown_filter_blocks_without_modifying_candidate(self):
        self.assertIn('VENUE_LAST_PRICE_UNAVAILABLE',self.check()['reasons'])
        self.market['info']['filters'].append(dict(filterType='UNKNOWN'))
        result=self.check(last_price='100')
        self.assertFalse(result['allowed'])
        self.assertFalse(result['routed'])
        self.assertFalse(result['modified_price'])
        self.assertFalse(result['modified_quantity'])

    def test_missing_metadata_invalid_side_and_nonfinite_input_fail_closed(self):
        del self.market['limits']['cost']['max']
        self.assertFalse(self.check(last_price='100')['allowed'])
        self.assertFalse(self.check(p='NaN',last_price='100')['allowed'])
        self.assertFalse(check_candidate('ETH/USDT','BUY','100','.01',self.market,last_price='100')['allowed'])


class PublicRESTTests(unittest.TestCase):
    def row(self,**changes): return dict(id='a',time=100,price='100.00',qty='.1',isBuyerMaker=True)|changes

    def test_trade_identity_comparison_no_insertion_or_gap_inference(self):
        result=compare_trades([self.row(),self.row(id='b'),self.row(id=None)], [self.row(price='100')])
        self.assertEqual((result['verified'],result['potentially_missing'],result['not_comparable']),(1,1,1))
        self.assertFalse(result['retention_coverage_proven'])
        self.assertEqual(result['inserted_events'],0)
        self.assertEqual(compare_trades([self.row()],[self.row(qty='.2')])['identity_conflicts'],1)
        self.assertEqual(compare_trades([self.row()],[dict(a='a',p='100',q='.1')])['not_comparable'],1)

    def test_rest_guard_refuses_private_symbol_retries_and_capacity_before_io(self):
        with tempfile.TemporaryDirectory() as temp:
            original=AsyncMock(return_value={'serverTime':100})
            source=SimpleNamespace(fetch2=original,options={},open=lambda:None,
                session=SimpleNamespace(trace_configs=[]))
            recorder=PublicRESTRecorder(source,Path(temp)/'rest.ndjson',max_requests=1,max_bytes=2048)
            for path,api,method,params in [('order',['spot','private'],'POST',{}),
                ('trades',['spot','public'],'GET',{'symbol':'BTCUSDT'}),
                ('time',['spot','public'],'GET',{'maxRetriesOnFailure':1})]:
                with self.assertRaises(ValueError): asyncio.run(source.fetch2(path,api,method,params))
            self.assertEqual(original.await_count,0)
            asyncio.run(source.fetch2('time',['spot','public']))
            with self.assertRaisesRegex(ValueError,'CAPACITY'): asyncio.run(source.fetch2('time',['spot','public']))
            self.assertEqual(original.await_count,1)
            self.assertEqual(recorder.summary()['requests'],1)


class SupervisedRunnerTests(unittest.TestCase):
    def run_callbacks(self,fault):
        from recovery.recovery_tests.test_shadow_consumer import ShadowConsumerTests
        from research import run_mexc_recovery_shadow as runner
        from integration.integration_files.causal_clock import ClockQualification
        fixture=ShadowConsumerTests()
        fixture.setUp()
        calls=[]
        class Observer:
            async def qualify(self,source,deadline,plan,directory):
                calls.append('qualify')
                original=await runner._clock_probe(source.fetch_time)
                return ClockQualification(ClockSample(**original['sample']),runner.sample_receive_clock(),deadline,
                    plan['quantization_ms'],plan['server_event_skew_ms'],plan['drift_ppm'],plan['wall_tolerance_ns'],'TEST_ONLY')
            def frames(self,*args): calls.append('frames')
            def started(self,source,q,owner,session_start,plan):
                calls.append('started')
                self.initial=owner.session_snapshot.paper_time_ms
                if owner.session_snapshot.completed_cycles: raise AssertionError('execution occurred')
            async def finish(self,source,*args):
                calls.append('finish')
                def late_receiver():
                    from market_data.market_tests.test_mexc_causal_driver import send_depth
                    count=source.frame_buffer.total_frames
                    send_depth(source,fixture.feed.client,106,108,bids=(('99.95','10'),))
                    if source.frame_buffer.total_frames!=count+1: raise AssertionError('expected original receipt during native teardown')
                    calls.append('late_receiver')
                asyncio.get_running_loop().call_soon(late_receiver)
                return dict(execution_enabled=False)
            def close(self): calls.append('close'); return dict(execution_enabled=False)
        original=runner.run_shadow
        async def observed(directory,plan):
            parent=runner.MexcStreamSupervisor
            class YieldingSupervisor(parent):
                async def close(self):
                    await asyncio.sleep(0)  # Native maintenance/task teardown yields.
                    await super().close()
            with patch.object(runner,'MexcStreamSupervisor',YieldingSupervisor):
                return await original(directory,plan,observer=Observer())
        retained=[]
        try:
            with patch.object(runner,'run_shadow',observed): fixture.composed_entrypoint(fault=fault)
            if not fault: retained=(fixture.root/'complete/retained_at_stop.ndjson').read_text().splitlines()
        finally: fixture.doCleanups()
        self.assertEqual(calls[0],'qualify')
        self.assertEqual(calls.count('started'),1)
        self.assertEqual(calls.count('close'),1)
        self.assertEqual(calls[-1],'close' if fault else 'late_receiver')
        self.assertEqual('finish' in calls,not fault)
        self.assertEqual('late_receiver' in calls,not fault)
        if not fault:
            self.assertEqual(len(retained),1)

    def test_callbacks_complete_with_native_recovery_genesis_and_zero_effects(self): self.run_callbacks(False)
    def test_callback_resources_close_on_native_terminal_fault_and_quarantine(self): self.run_callbacks(True)

    def test_plan_rejects_execution_escape_and_insufficient_resampling_capacity(self):
        from research.run_mexc_supervised_shadow import validate_supervised_plan
        from recovery.recovery_tests.test_shadow_consumer import ShadowConsumerTests
        plan=dict(shadow=ShadowConsumerTests.plan(self),clock_samples=20,clock_timeout_seconds=5,
            clock_campaign_seconds=30,closure_seconds=30,max_rest_requests=50,max_rest_bytes=1024,max_pending_events=10)
        self.assertEqual(validate_supervised_plan(plan),plan)
        with self.assertRaises(ValueError): validate_supervised_plan(plan|dict(execution_enabled=True))
        with self.assertRaises(ValueError): validate_supervised_plan(plan|dict(max_rest_requests=25))

    def test_retained_startup_prefix_is_drained_in_bounded_identity_order(self):
        from research.run_mexc_supervised_shadow import SupervisedDiagnostics
        from recovery.recovery_tests.test_shadow_consumer import ShadowConsumerTests
        plan=dict(shadow=ShadowConsumerTests.plan(self),clock_samples=20,clock_timeout_seconds=5,
            clock_campaign_seconds=30,closure_seconds=30,max_rest_requests=50,max_rest_bytes=1024,max_pending_events=10)
        plan['shadow']['max_frames']=200
        observer=SupervisedDiagnostics(plan)
        objects=[object() for _ in range(130)]
        observer.buffer.extend(objects)
        received=[]
        observer.adapter=SimpleNamespace(admit_frames=lambda chunk:received.extend(chunk))
        with patch('research.run_mexc_supervised_shadow.check_live_clock',return_value=(0,0)):
            for size in (64,128,130):
                observer.frames(None,None,())
                self.assertEqual(len(received),size)
        self.assertTrue(all(a is b for a,b in zip(received,objects)))
        self.assertFalse(observer.buffer)


if __name__=='__main__': unittest.main()
