"""Both frozen end domains, real acquisition/journals, no deadline relaxation."""
import asyncio,copy,json,tempfile,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from common.research_encoding import digest,encoded
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_tests.test_hyperliquid_clock import frame,header_for,VirtualClock,plan_v2,sample
from research.research_tests.test_hyperliquid_end_barrier import LifecycleCase
from research.research_tests.test_hyperliquid_checkpoint_startup import REAL_SLEEP,Client,StartupCase
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from market_data.market_files.hyperliquid_public import SerialWorker


class EndTimer:
    """Advance simulated time when the real event-loop timer would expire."""
    def patches(self,stack,**options):
        super().patches(stack,**options)
        async def wait(awaitable,seconds):
            task=asyncio.ensure_future(awaitable)
            try:
                for _ in range(32):
                    await REAL_SLEEP(0)
                    if task.done():return task.result()
                self.sim.advance(round(seconds*1e9));raise asyncio.TimeoutError()
            finally:
                if not task.done():task.cancel()
                await asyncio.gather(task,return_exceptions=True)
        stack.enter_context(patch.object(c.asyncio,'wait_for',wait))


class BoundaryStartupCase(EndTimer,StartupCase):pass


class BoundaryCase(EndTimer,LifecycleCase):
    """Original incident deltas modeled on a new synthetic, fixed 2-second window."""
    def __init__(self,*,lead_ns=20713300,late=False,worker=False,mono_delta_ns=-1486800):
        super().__init__();self.lead_ns=lead_ns;self.late=late;self.real_owner=worker;self.sent=[];self.mono_delta_ns=mono_delta_ns

    def stream(self):
        async def values(*a,**kw):
            await self.until(self.header_clock['end_ns']-500*c.NS)
            self.sim.adjustment+=self.lead_ns
            good=frame(self.sim.read(),self.plan['instruments'][0]['coin']);self.sent.append(copy.deepcopy(good))
            if not self.late:yield good
            # This is the historical available sample's precise monotonic lead.
            target=self.header_clock['end_ns']+self.mono_delta_ns
            if self.sim.read()['monotonic_before_ns']<target:self.sim.advance(target-self.sim.read()['monotonic_before_ns'])
            value=good if self.late else frame(self.sim.read(),self.plan['instruments'][0]['coin'])
            self.outside=copy.deepcopy(value);yield value
            # Drive only the modeled clock; real production time advances itself.
            for _ in range(32):await REAL_SLEEP(0)
            n,w=c.point(self.sim.read())
            self.sim.advance(max(0,self.header_clock['end_ns']-n,(self.window['end_wall_ms']-w)*c.NS))
        return values

    def run(self,root):return StartupCase.run(self,root,worker=SerialWorker if self.real_owner else None)


class FrameEndClassificationTests(unittest.TestCase):
    def classify(self,sn,sw,n,w):
        return r.frame_for_window(dict(received_ms=sn,received_wall_ms=sw,data={'unchanged':True}),n*c.NS,w,1000*c.NS,end_wall_ms=10000)

    def test_post_utc_transport_is_excluded_while_monotonic_is_inside(self):self.assertIsNone(self.classify(998,10001,999,10002))
    def test_post_monotonic_transport_is_excluded_while_utc_is_inside(self):self.assertIsNone(self.classify(1001,9998,1002,9999))
    def test_transport_after_both_ends_is_excluded(self):self.assertIsNone(self.classify(1001,10001,1002,10002))

    def test_utc_outside_transport_does_not_become_inside_by_its_monotonic_value(self):
        self.assertIsNone(self.classify(999,10001,1001,10002))

    def test_monotonic_outside_transport_does_not_become_inside_by_its_utc_value(self):
        self.assertIsNone(self.classify(1001,9999,1002,10001))

    def test_inside_transport_delivered_after_utc_end_is_not_silently_dropped(self):
        with self.assertRaisesRegex(ValueError,'IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE'):self.classify(998,9999,999,10001)

    def test_inside_transport_delivered_after_monotonic_end_is_refused(self):
        with self.assertRaisesRegex(ValueError,'IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE'):self.classify(999,9998,1001,9999)

    def test_inside_transport_delivered_after_both_ends_is_refused(self):
        with self.assertRaisesRegex(ValueError,'IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE'):self.classify(999,9999,1001,10001)

    def test_future_transport_monotonic_value_cannot_hide_behind_post_window_exclusion(self):
        with self.assertRaisesRegex(ValueError,'TRANSPORT_AVAILABILITY_DIFFERS'):self.classify(1002,9999,1001,10001)

    def test_future_transport_wall_value_cannot_hide_behind_post_window_exclusion(self):
        with self.assertRaisesRegex(ValueError,'TRANSPORT_AVAILABILITY_DIFFERS'):self.classify(999,10002,1001,10001)

    def test_exact_endpoints_remain_inclusive_without_rewriting_receipts(self):
        row=self.classify(1000,10000,1000,10000)
        self.assertEqual((row['received_ms'],row['source_received_ms'],row['received_wall_ms'],row['source_received_wall_ms']),
            (1000,1000,10000,10000));self.assertEqual(row['data'],{'unchanged':True})

    def test_one_equal_endpoint_with_other_inside_is_still_admitted(self):
        self.assertIsNotNone(self.classify(999,10000,1000,10000))
        self.assertIsNotNone(self.classify(1000,9999,1000,10000))

    def test_transport_scalar_types_remain_exact_and_nonnegative(self):
        for n,w in ((True,9999),(999,False),(999.,9999),(-1,9999),(999,-1)):
            with self.subTest(n=n,w=w),self.assertRaises(ValueError):self.classify(n,w,1001,10001)


class EndWaitTests(unittest.TestCase):
    def observations(self,points):
        plan=plan_v2();w=plan['windows'][0];w['end_wall_ms']=w['start_wall_ms']+2000
        sim=VirtualClock(plan['created_wall_ms']);owner=c.CampaignClock(plan)
        with patch.object(c,'sample_clock',sim.read),patch.object(c.asyncio,'sleep',sim.sleep):h=header_for(plan,w,sim,owner)
        values=[sample(h['end_ns']+n*c.NS,(w['end_wall_ms']+wall)*c.NS) for n,wall in points]
        waits=[]
        async def timeout(awaitable,seconds):
            waits.append(seconds);awaitable.close();raise asyncio.TimeoutError()
        lifecycle={};stop=asyncio.Event()
        with patch.object(c,'sample_clock',side_effect=values),patch.object(c.asyncio,'wait_for',timeout):
            result=asyncio.run(owner.observe_end(w,h['start_ns'],h['end_ns'],asyncio.Event(),lifecycle,stop))
        self.assertEqual(result,values[-1]);self.assertTrue(stop.is_set())
        return waits,lifecycle

    def test_utc_first_waits_for_remaining_monotonic_time_without_busy_polling(self):
        waits,_=self.observations([(-20,0),(0,20)]);self.assertEqual(waits,[.02])

    def test_monotonic_first_waits_for_remaining_utc_time(self):
        waits,l=self.observations([(0,-20),(20,0)]);self.assertEqual(waits,[.02]);self.assertEqual(l['wall_lateness_ms'],0)

    def test_first_wait_uses_earlier_boundary_then_waits_for_the_other(self):
        waits,_=self.observations([(-100,-200),(0,-100),(100,0)]);self.assertEqual(waits,[.1,.1])

    def test_one_domain_reaching_end_never_substitutes_for_both(self):
        waits,l=self.observations([(-120,0),(0,120)]);self.assertEqual(waits,[.12]);self.assertEqual(l['wall_lateness_ms'],120)

    def test_existing_250ms_limit_is_unchanged(self):
        _,l=self.observations([(0,250)]);self.assertEqual(l['wall_lateness_ms'],250)
        with self.assertRaises(ValueError):self.observations([(0,251)])

    def test_both_domains_late_251ms_still_fail(self):
        with self.assertRaisesRegex(ValueError,'END_MISSED'):self.observations([(251,251)])


class DualEndAcquisitionTests(unittest.TestCase):
    def complete(self,case):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=case.run(root);h,m=recording_info(root/case.window['id'])
            records=list(iter_recording(root/case.window['id'],m));replayed=case.replay(root)
            self.assertEqual(result['status'],'COMPLETE');self.assertFalse(case.owner.sequence.failed)
            self.assertEqual(records[-1][1]['checkpoint_sha256'],digest(replayed[2].checkpoints.summary()))
            self.assertEqual(replayed[-1],[p['monotonic_ns'] for k,p in records if k=='checkpoint'])
            for kind,value in records:
                if kind not in ('frame','checkpoint'):continue
                n,w=c.point(value['clock_observation'])
                self.assertLessEqual(n,h['end_ns']);self.assertLessEqual(w,case.window['end_wall_ms'])
            self.assertLessEqual(len(encoded(result['resources']['end_boundary'])),2048)
            return result,h,records

    def test_historical_straddle_now_excludes_only_outside_frame_and_replays(self):
        case=BoundaryCase();result,h,records=self.complete(case)
        self.assertEqual(result['frames'],1);self.assertEqual(result['resources']['post_window_frames'],1)
        raw=next(p for k,p in records if k=='frame')
        self.assertEqual(raw['data'],case.sent[0]['data']);self.assertEqual(raw['source_received_ms'],case.sent[0]['received_ms'])
        b=result['resources']['end_boundary'];self.assertEqual(b['first_outside_kind'],'frame')
        self.assertEqual(b['first_outside']['monotonic_delta_ns'],-1486800)
        self.assertEqual(b['first_outside']['wall_delta_ns'],19226500)
        self.assertEqual(b['first_outside']['domain_discrepancy_ns'],20713300)

    def test_real_serial_owner_and_sqlite_preserve_valid_near_end_frame(self):self.complete(BoundaryCase(worker=True))

    def test_tiny_permitted_utc_lead_does_not_terminate_campaign_clock(self):
        self.complete(BoundaryCase(lead_ns=3*c.NS))

    def test_large_permitted_utc_lead_still_excludes_outside_frames(self):
        result,_,_=self.complete(BoundaryCase(lead_ns=249*c.NS));self.assertEqual(result['resources']['post_window_frames'],1)

    def test_monotonic_first_boundary_does_not_admit_late_frames(self):
        result,_,_=self.complete(BoundaryCase(lead_ns=-20*c.NS))
        self.assertEqual(result['frames'],2)
        self.assertEqual(result['resources']['lifecycle']['wall_lateness_ms'],0)

    def test_live_monotonic_outside_utc_inside_frame_is_excluded(self):
        result,_,_=self.complete(BoundaryCase(lead_ns=-20*c.NS,mono_delta_ns=2*c.NS))
        self.assertEqual(result['frames'],1);self.assertEqual(result['resources']['post_window_frames'],1)
        point=result['resources']['end_boundary']['first_outside']
        self.assertEqual(point['monotonic_delta_ns'],2*c.NS);self.assertEqual(point['wall_delta_ns'],-18*c.NS)

    def test_live_monotonic_late_delivery_while_utc_inside_still_fails(self):
        case=BoundaryCase(lead_ns=-20*c.NS,mono_delta_ns=2*c.NS,late=True)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ExceptionGroup) as caught:case.run(Path(d))
            self.assertIn('IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE',r.failure_detail(caught.exception))
            self.assertTrue(case.owner.sequence.failed)

    def test_genuine_utc_late_delivery_remains_terminal_with_precise_evidence(self):
        case=BoundaryCase(late=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ExceptionGroup) as caught:case.run(root)
            self.assertIn('IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE',r.failure_detail(caught.exception))
            report=caught.exception.window_diagnostics;self.assertEqual(report['end_boundary']['late_frames'],1)
            self.assertEqual(report['end_boundary']['first_outside']['monotonic_delta_ns'],-1486800)
            self.assertEqual(recording_info(root/case.window['id'],allow_incomplete=True)[1]['status'],'UNAVAILABLE')
            self.assertTrue(case.owner.sequence.failed)
            with self.assertRaises(ValueError):case.replay(root)

    def test_clock_faults_are_not_reclassified_as_end_exclusions(self):
        case=BoundaryCase(lead_ns=251*c.NS)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ExceptionGroup):case.run(Path(d))
            self.assertTrue(case.owner.sequence.failed)

    def test_regular_cadence_adds_no_terminal_checkpoint_when_already_safe(self):
        case=BoundaryStartupCase();_,h,records=self.complete(case)
        times=[p['monotonic_ns'] for k,p in records if k=='checkpoint']
        self.assertEqual(times,list(range(h['start_ns'],h['end_ns'],500*c.NS)))

    def test_successful_closing_does_not_poison_following_window_clock_bridges(self):
        case=BoundaryCase();first=case.window
        case.plan['windows']=[first]+[dict(first,id=str(i),start_wall_ms=first['start_wall_ms']+i*100000,
            end_wall_ms=first['end_wall_ms']+i*100000) for i in (1,2)]
        chain=c.CampaignClockChain(case.plan)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for w in case.plan['windows']:
                case.window=w;self.assertEqual(case.run(root)['status'],'COMPLETE')
                state=case.replay(root)[2];chain.accept(dict(id=w['id'],clock_evidence=state.clock_evidence))
                self.assertFalse(case.owner.sequence.failed)
            self.assertEqual(chain.index,3)

    def test_real_delivery_failure_still_terminally_refuses_the_following_window(self):
        case=BoundaryCase(late=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ExceptionGroup):case.run(root)
            other=dict(case.window,id='next',start_wall_ms=case.window['end_wall_ms']+100000,end_wall_ms=case.window['end_wall_ms']+102000)
            with ExitStack() as stack:
                case.patches(stack)
                with self.assertRaisesRegex(ValueError,'HL_CLOCK_DISCIPLINE_TERMINAL'):
                    asyncio.run(r._window(root,case.plan,other,case.owner,Client()))
            self.assertFalse((root/'next').exists())

    def test_reader_still_rejects_records_outside_either_frozen_end(self):
        case=BoundaryCase()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);case.run(root);h,m=recording_info(root/case.window['id'])
            row=next(v for k,v in iter_recording(root/case.window['id'],m) if k=='frame')
            for domain in ('wall','monotonic'):
                changed=copy.deepcopy(row)
                if domain=='wall':
                    changed['clock_observation']['wall_ns']=(case.window['end_wall_ms']+1)*c.NS
                    changed['received_wall_ms']=case.window['end_wall_ms']+1
                else:
                    changed['clock_observation']['monotonic_before_ns']=h['end_ns']+c.NS
                    changed['clock_observation']['monotonic_after_ns']=h['end_ns']+c.NS
                    changed['received_ms']=h['end_ns']//c.NS+1
                with self.subTest(domain=domain),self.assertRaisesRegex(ValueError,'OUTSIDE_FROZEN_WINDOW'):
                    c.WindowClock(case.plan,case.window,h).accept('frame',changed)

    def test_terminal_checkpoint_survives_all_supported_periods_and_initial_phases(self):
        for period in (200,500,1000,2000):
            for delay in (0,800,999):
                with self.subTest(period=period,delay=delay):
                    case=BoundaryStartupCase(sample_ms=period);case.first_delay_ms=delay
                    async def shifted(*a,**kw):
                        # A small permitted lead observed well before the end.
                        case.sim.adjustment=249*c.NS
                        if False:yield {}
                    result,_,records=self.complete_with_stream(case,shifted)
                    self.assertEqual(result['status'],'COMPLETE')
                    checkpoints=[p['monotonic_ns'] for k,p in records if k=='checkpoint']
                    self.assertLessEqual(case.header_clock['end_ns']-checkpoints[-1],c.CHECKPOINT_EDGE_NS)
                    self.assertTrue(all(0<b-a<=2*period*c.NS for a,b in zip(checkpoints,checkpoints[1:])))

    def complete_with_stream(self,case,stream):
        case.stream=lambda:stream
        return self.complete(case)


if __name__=='__main__':unittest.main()
