from dataclasses import replace
import unittest
from integration.integration_files.clock_discipline import ClockDiscipline,local_anomalies
from integration.integration_tests.test_causal_clock import qualification,observation,MS
from integration.integration_files.causal_clock import CycleClock
from integration.integration_files.public_clock import renewal_check,check_live_clock

class ClockDisciplineTests(unittest.TestCase):
    def q(self):
        original=qualification()
        return replace(original,sample=replace(original.sample,server_timestamp_ms=1000000),
            wall_monotonic_tolerance_ns=5*MS,expires_monotonic_ns=1000000*MS,local_drift_ppm=100)
    def original(self,q,seconds,ppm=0,jump=0):
        ns=seconds*1000000000
        return replace(q.anchor,wall_ns=q.anchor.wall_ns+ns+ns*ppm//1000000+jump,
            monotonic_before_ns=q.anchor.monotonic_before_ns+ns,monotonic_after_ns=q.anchor.monotonic_after_ns+ns)
    def test_positive_negative_and_boundary_drift_with_original_anchor(self):
        for ppm in (-100,-62,0,62,100):
            q=self.q();monitor=ClockDiscipline(q)
            for sec in (1,50,80,180,600):monitor.observe(self.original(q,sec,ppm))
            self.assertIs(monitor.qualification.anchor,q.anchor);self.assertEqual(monitor.count,5)
    def test_beyond_bound_acceleration_inversion_and_regime_are_detected(self):
        for times,rates in (((50,180),(100,150)),((100,600),(-100,150)),((100,180),(100,-150))):
            q=self.q();m=ClockDiscipline(q);m.observe(self.original(q,times[0],rates[0]))
            with self.assertRaises(ValueError):m.observe(self.original(q,times[1],rates[1]))
            with self.assertRaisesRegex(ValueError,'ALREADY_FAILED'):m.observe(self.original(q,190))
    def test_wall_jump_and_monotonic_regression_keep_fail_closed(self):
        for kind in ('positive','negative','monotonic'):
            q=self.q();m=ClockDiscipline(q);at=self.original(q,80,62);m.observe(at)
            next=self.original(q,81,62,jump=10*MS if kind=='positive' else -10*MS if kind=='negative' else 0)
            if kind=='monotonic':next=replace(next,monotonic_before_ns=at.monotonic_before_ns-1,monotonic_after_ns=at.monotonic_before_ns-1)
            with self.assertRaises(ValueError):m.observe(next)
    def test_jitter_outward_rounding_and_local_exchange_bounds_are_separate(self):
        q=self.q();at=self.original(q,180,100,jump=5*MS)
        self.assertFalse(q.local_anomalies(q.anchor,at))
        self.assertTrue(q.local_anomalies(q.anchor,replace(at,wall_ns=at.wall_ns+1)))
        self.assertEqual(q.exchange_interval(at.monotonic_after_ns),replace(q,local_drift_ppm=None).exchange_interval(at.monotonic_after_ns))
        self.assertTrue(replace(q,local_drift_ppm=None).local_anomalies(q.anchor,at))
        fractional=replace(q.anchor,wall_ns=q.anchor.wall_ns+5*MS+2,
            monotonic_before_ns=q.anchor.monotonic_before_ns+1,monotonic_after_ns=q.anchor.monotonic_after_ns+1)
        self.assertFalse(q.local_anomalies(q.anchor,fractional))
    def test_expiry_has_no_estimator_fallback(self):
        q=self.q();m=ClockDiscipline(q)
        at=self.original(q,1001,62)
        with self.assertRaisesRegex(ValueError,'expired'):m.observe(at)
        with self.assertRaises(ValueError):check_live_clock(q,at)
    def test_proactive_trigger_derives_from_expiry_procedure_guard_and_jitter(self):
        q=replace(self.q(),expires_monotonic_ns=self.q().anchor.monotonic_after_ns+180000*MS)
        m=ClockDiscipline(q);at=self.original(q,100,62);m.observe(at)
        bounds=dict(procedure_ns=30*1000000000,guard_ns=30*1000000000,exchange_width_limit_ms=2000)
        self.assertEqual(m.renewal_status(at,**bounds)['action'],'CONTINUE')
        near=self.original(q,120,62);m.observe(near)
        with self.assertRaisesRegex(ValueError,'INSUFFICIENT'):m.renewal_status(near,**bounds)
        m=ClockDiscipline(q);at=self.original(q,119,62);m.observe(at)
        out=m.renewal_status(at,**{**bounds,'procedure_ns':30995000000})
        self.assertEqual(out['action'],'ACQUIRE_CANDIDATE');self.assertFalse(out['authority_changed'])
    def test_renewal_candidate_cannot_reinterpret_old_receipts(self):
        from replay.replay_files.raw_market_models import ClockSample
        q=self.q();at=self.original(q,180,-62)
        server=sum(q.exchange_interval(at.monotonic_after_ns))//2
        candidate=replace(q,sample=ClockSample(at.wall_ms,at.monotonic_before_ns,server,at.wall_ms,at.monotonic_after_ns),anchor=at)
        result=renewal_check(q,candidate,at)
        self.assertFalse(result['installed_in_owned_session']);self.assertFalse(result['frontier_changed'])
        with self.assertRaises(ValueError):candidate.exchange_interval(q.anchor.monotonic_after_ns)
        incompatible=replace(candidate,sample=replace(candidate.sample,server_timestamp_ms=server+10000))
        with self.assertRaisesRegex(ValueError,'DISJOINT'):renewal_check(q,incompatible,at)
    def test_monitor_is_bounded_and_refuses_missing_assumptions(self):
        q=self.q();m=ClockDiscipline(q)
        for sec in range(1,900):m.observe(self.original(q,sec,62))
        self.assertLessEqual(len(m.regimes),128)
        with self.assertRaises(ValueError):ClockDiscipline(replace(q,local_drift_ppm=None))
    def test_expiry_during_cycle_invalidates_original_context(self):
        from integration.integration_tests.test_causal_clock import timing
        q=replace(qualification(),wall_monotonic_tolerance_ns=5*MS,local_drift_ppm=100)
        c=timing(observation(110),observation(115),observation(130),observation(301),qualification=q)
        c.pre_route();c.pre_advance(980,1010);c.observe_feedback()
        with self.assertRaisesRegex(ValueError,'expired'):c.check_completion()
        with self.assertRaisesRegex(ValueError,'invalidated'):c.check_completion()
    def test_proactive_candidate_failure_is_terminal_without_authority_change(self):
        import asyncio,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from types import SimpleNamespace
        from research.run_mexc_supervised_shadow import SupervisedDiagnostics
        from recovery.recovery_tests.test_shadow_consumer import ShadowConsumerTests
        plan=dict(shadow=ShadowConsumerTests.plan(self),clock_samples=20,clock_timeout_seconds=5,
            clock_campaign_seconds=30,closure_seconds=30,max_rest_requests=50,max_rest_bytes=1024,max_pending_events=10,
            clock_discipline={'local_drift_ppm':100})
        for incompatible in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                observer=SupervisedDiagnostics(plan);self.addCleanup(observer.close)
                q=self.q();q=replace(q,expires_monotonic_ns=q.anchor.monotonic_after_ns+180000*MS)
                observer.discipline=ClockDiscipline(q);observer.directory=Path(directory);observer.assumptions={}
                observer.discipline_file=(observer.directory/'observations.ndjson').open('x')
                at=self.original(q,119,62)
                at=replace(at,wall_ns=at.wall_ns+880*MS,monotonic_before_ns=at.monotonic_before_ns+880*MS,monotonic_after_ns=at.monotonic_after_ns+880*MS)
                async def acquire(*args,**kwargs):
                    if not incompatible:raise TimeoutError('fixture bounded HTTP timeout')
                    from replay.replay_files.raw_market_models import ClockSample
                    return replace(q,sample=ClockSample(at.wall_ms,at.monotonic_before_ns,10000000,at.wall_ms,at.monotonic_after_ns),anchor=at),{}
                with patch('market_data.market_files.mexc_feed_evidence.sample_receive_clock',return_value=at),patch('research.run_mexc_supervised_shadow.acquire_clock',side_effect=acquire):
                    with self.assertRaises((TimeoutError,ValueError)):
                        asyncio.run(observer.before_iteration(SimpleNamespace(fetch_time=None),q))
                self.assertTrue(observer.discipline.failed);self.assertIsNone(observer.preventive_candidate)
                self.assertIs(observer.discipline.qualification,q);self.assertEqual(q.anchor,self.q().anchor)
                observer.close()
    def test_successful_preventive_candidate_preserves_authority_and_original_history(self):
        import asyncio,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from types import SimpleNamespace
        from replay.replay_files.raw_market_models import ClockSample
        from research.run_mexc_supervised_shadow import SupervisedDiagnostics
        from recovery.recovery_tests.test_shadow_consumer import ShadowConsumerTests
        plan=dict(shadow=ShadowConsumerTests.plan(self),clock_samples=20,clock_timeout_seconds=5,
            clock_campaign_seconds=30,closure_seconds=30,max_rest_requests=50,max_rest_bytes=1024,max_pending_events=10,
            clock_discipline={'local_drift_ppm':100})
        with tempfile.TemporaryDirectory() as directory:
            observer=SupervisedDiagnostics(plan);self.addCleanup(observer.close)
            q=self.q();q=replace(q,expires_monotonic_ns=q.anchor.monotonic_after_ns+180000*MS)
            observer.discipline=ClockDiscipline(q);observer.directory=Path(directory);observer.assumptions={}
            observer.discipline_file=(observer.directory/'observations.ndjson').open('x')
            at=self.original(q,120,-62);at=replace(at,wall_ns=at.wall_ns-120*MS,
                monotonic_before_ns=at.monotonic_before_ns-120*MS,monotonic_after_ns=at.monotonic_after_ns-120*MS)
            server=sum(q.exchange_interval(at.monotonic_after_ns))//2
            candidate=replace(q,sample=ClockSample(at.wall_ms,at.monotonic_before_ns,server,at.wall_ms,at.monotonic_after_ns),anchor=at)
            async def acquire(*args,**kwargs):return candidate,{}
            with patch('market_data.market_files.mexc_feed_evidence.sample_receive_clock',return_value=at),patch('research.run_mexc_supervised_shadow.acquire_clock',side_effect=acquire):
                asyncio.run(observer.before_iteration(SimpleNamespace(fetch_time=None),q))
            self.assertIs(observer.discipline.qualification,q);self.assertEqual(observer.preventive_candidate,candidate)
            self.assertFalse(observer.result['preventive_renewal']['authority_changed'])
            self.assertFalse(observer.result['preventive_renewal']['continuity']['installed_in_owned_session'])
            observer.close()

if __name__=='__main__':unittest.main()
