"""Deterministic preparation delays through the real runner and real journals."""
import asyncio,copy,json,tempfile,threading,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from common.checkpoint_timing import CheckpointTimingError,checkpoint_failures
from common.research_encoding import digest,encoded
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_evidence import _replay_window,code_manifest
from research.research_tests.test_hyperliquid_clock import plan_v2,VirtualClock,checkpoint,header_for,frame
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from market_data.market_files.hyperliquid_public import SerialWorker

REAL_SLEEP=asyncio.sleep


class InlineWorker:
    async def call(self,fn,*args):return fn(*args)
    def close(self):pass


class Client:
    def closed_candles(self,*args):return []


class StartupCase:
    """No network implementation is retained inside the injected stream."""
    def __init__(self,*,sample_ms=500):
        self.plan=plan_v2();self.window=self.plan['windows'][0]
        self.plan['created_wall_ms']=self.window['start_wall_ms']-120000
        self.plan['discovery']['metadata_known_at_ms']=self.plan['created_wall_ms']-1
        for entry in self.plan['classification_registry'].values():entry['checked_wall_ms']=self.plan['created_wall_ms']-1
        self.plan['research_limits']['sample_ms']=sample_ms
        self.sim=VirtualClock(self.plan['created_wall_ms']);self.owner=c.CampaignClock(self.plan)
        self.first_delay_ms=0;self.sqlite_delay_ms=0;self.worker_delay_ms=0;self.bootstrap_delay_ms=0
        self.gap_delay_ms=0;self.source_stall_ms=0;self.prepared=False;self.stages=[]
        self.original_begin=self.owner.begin

    async def sleep(self,seconds):
        extra=0
        if self.owner.active and seconds>=.1 and self.gap_delay_ms:
            extra=self.gap_delay_ms;self.gap_delay_ms=0
        self.sim.advance(round(seconds*1e9)+extra*c.NS)
        await REAL_SLEEP(0)

    async def begin(self,window):
        self.header_clock=await self.original_begin(window)
        self.sim.advance(self.first_delay_ms*c.NS)
        return self.header_clock

    def bootstrap(self):
        self.prepared=True;self.stages.append(('transport',self.sim.read()))
        self.sim.advance(self.bootstrap_delay_ms*c.NS)

    def stream(self):
        async def values(*args,**kwargs):
            if self.source_stall_ms:self.sim.advance(self.source_stall_ms*c.NS)
            if False:yield {}
        values.prepare=self.bootstrap
        return values

    def patches(self,stack,*,worker=None,stream=None):
        case=self
        class DelayedWorker(InlineWorker):
            def __init__(self):
                case.stages.append(('worker',case.sim.read()));case.sim.advance(case.worker_delay_ms*c.NS)
        from replay.replay_files import hyperliquid_recording as storage
        journal=storage.DurableJournal
        def initialize(*a,**kw):
            case.stages.append(('sqlite',case.sim.read()));case.sim.advance(case.sqlite_delay_ms*c.NS)
            return journal(*a,**kw)
        for target,name,value in ((c,'sample_clock',self.sim.read),(r,'sample_clock',self.sim.read),
                (c.asyncio,'sleep',self.sleep),(r.time,'monotonic_ns',lambda:self.sim.read()['monotonic_before_ns']),
                (r.time,'time_ns',lambda:self.sim.read()['wall_ns']),(r,'SerialWorker',worker or DelayedWorker),
                (r,'public_frames',stream or self.stream()),(self.owner,'begin',self.begin),(storage,'DurableJournal',initialize)):
            stack.enter_context(patch.object(target,name,new=value))

    def run(self,root,*,worker=None,stream=None):
        with ExitStack() as stack:
            self.patches(stack,worker=worker,stream=stream)
            return asyncio.run(r._window(root,self.plan,self.window,self.owner,Client()))

    def replay(self,root):
        return _replay_window(root/self.window['id'],self.plan,self.window,capture_source_manifest=code_manifest())


class AcquisitionStartupTests(unittest.TestCase):
    def complete_case(self,case,*,worker=None,stream=None):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=case.run(root,worker=worker,stream=stream)
            self.assertEqual(result['status'],'COMPLETE')
            h,m=recording_info(root/case.window['id'])
            records=list(iter_recording(root/case.window['id'],m));replayed=case.replay(root)
            rows=[p for k,p in records if k=='checkpoint']
            self.assertEqual(records[0][0],'checkpoint')
            self.assertEqual(replayed[-1],[p['monotonic_ns'] for p in rows])
            self.assertEqual(records[-1][1]['checkpoint_sha256'],digest(replayed[2].checkpoints.summary()))
            self.assertEqual(h['clock_anchor'],case.header_clock['clock_anchor'])
            self.assertTrue(all(p['monotonic_ns']==c.point(p['clock_observation'])[0] for p in rows))
            self.assertEqual(result['resources']['startup']['first_checkpoint']['received_ns'],rows[0]['monotonic_ns'])
            return result,h,records

    def failed_case(self,case,phase):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ExceptionGroup) as caught:case.run(root)
            errors=checkpoint_failures(caught.exception)
            self.assertEqual(errors[0]['phase'],phase)
            h,m=recording_info(root/case.window['id'],allow_incomplete=True)
            records=list(iter_recording(root/case.window['id'],m))
            self.assertEqual(m['status'],'UNAVAILABLE');self.assertTrue(case.owner.sequence.failed)
            self.assertFalse(any(k=='seal' for k,_ in records))
            self.assertEqual(m['failure_diagnostics']['checkpoint_failures'],errors)
            self.assertEqual(m['failure_diagnostics']['records_persisted'],len(records))
            self.assertLessEqual(len(encoded(m['failure_diagnostics'])),8192)
            with self.assertRaises(ValueError):case.replay(root)
            return errors,m,records

    def test_slow_sqlite_initialization_precedes_start_and_first_checkpoint(self):
        case=StartupCase();case.sqlite_delay_ms=1500
        result,h,records=self.complete_case(case)
        stage=next(x for x in result['resources']['startup']['phases'] if x['phase']=='STORAGE_PREPARATION')
        self.assertEqual(stage['finished_ns']-stage['started_ns'],1500*c.NS)
        self.assertLess(stage['finished_ns'],h['start_ns'])
        self.assertEqual(records[0][1]['monotonic_ns']-h['start_ns'],0)

    def test_slow_worker_startup_is_warmed_before_barrier(self):
        case=StartupCase();case.worker_delay_ms=1500
        result,h,_=self.complete_case(case)
        stage=next(x for x in result['resources']['startup']['phases'] if x['phase']=='WORKER_STARTUP')
        self.assertEqual(stage['finished_ns']-stage['started_ns'],1500*c.NS)
        self.assertLess(stage['finished_ns'],h['start_ns'])

    def test_combined_expensive_preparation_does_not_consume_checkpoint_budget(self):
        case=StartupCase();case.sqlite_delay_ms=2000;case.worker_delay_ms=2000;case.bootstrap_delay_ms=2000
        result,h,records=self.complete_case(case)
        self.assertTrue(case.prepared)
        self.assertEqual(records[0][1]['monotonic_ns'],h['start_ns'])
        self.assertEqual([name for name,_ in case.stages],['worker','sqlite','transport'])
        self.assertTrue(all(c.point(value)[0]<h['start_ns'] for _,value in case.stages))

    def test_optional_preparation_hook_is_not_required_by_a_ready_stream(self):
        case=StartupCase()
        async def ready(*a,**kw):
            if False:yield {}
        result,_,_=self.complete_case(case,stream=ready)
        self.assertNotIn('TRANSPORT_PREPARATION',[x['phase'] for x in result['resources']['startup']['phases']])

    def test_asynchronous_local_preparation_hook_precedes_start(self):
        case=StartupCase();stream=case.stream()
        async def prepare():case.bootstrap();await REAL_SLEEP(0)
        stream.prepare=prepare
        _,h,_=self.complete_case(case,stream=stream)
        self.assertTrue(case.prepared);self.assertLess(c.point(case.stages[-1][1])[0],h['start_ns'])

    def test_real_owner_thread_and_sqlite_complete_then_replay_exactly(self):
        case=StartupCase();self.complete_case(case,worker=SerialWorker)

    def test_first_checkpoint_at_999ms_keeps_actual_receipt(self):
        case=StartupCase();case.first_delay_ms=999
        _,h,records=self.complete_case(case)
        self.assertEqual(records[0][1]['monotonic_ns']-h['start_ns'],999*c.NS)

    def test_first_checkpoint_exactly_at_1000ms_remains_admitted(self):
        case=StartupCase();case.first_delay_ms=1000
        _,h,records=self.complete_case(case)
        self.assertEqual(records[0][1]['monotonic_ns']-h['start_ns'],1000*c.NS)

    def test_first_checkpoint_at_1001ms_fails_with_zero_records_and_measured_deviation(self):
        case=StartupCase();case.first_delay_ms=1001
        errors,m,records=self.failed_case(case,'FIRST_CHECKPOINT')
        self.assertEqual(records,[]);self.assertEqual(m['count'],0)
        self.assertEqual(errors[0]['measured_interval_ns'],1001*c.NS)
        self.assertEqual(errors[0]['deviation_ns'],c.NS)
        self.assertIsNone(m['failure_diagnostics']['startup']['first_checkpoint']['persisted_ns'])

    def test_later_checkpoint_gap_has_its_own_diagnostic(self):
        case=StartupCase();case.gap_delay_ms=501
        errors,_,records=self.failed_case(case,'CHECKPOINT_GAP')
        self.assertGreaterEqual(len(records),1)
        self.assertEqual(errors[0]['measured_interval_ns'],1001*c.NS)
        self.assertEqual(errors[0]['deviation_ns'],c.NS)

    def test_checkpoint_gap_limit_is_derived_from_frozen_sample_period(self):
        for interval in (200,500,1000):
            case=StartupCase(sample_ms=interval);case.gap_delay_ms=interval+1
            with self.subTest(period=interval):
                errors,_,_=self.failed_case(case,'CHECKPOINT_GAP')
                self.assertEqual(errors[0]['permitted_interval_ns'],2*interval*c.NS)

    def test_blocking_source_cannot_hide_event_loop_interference(self):
        case=StartupCase();case.source_stall_ms=1001
        errors,_,_=self.failed_case(case,'CHECKPOINT_GAP')
        self.assertGreater(errors[0]['deviation_ns'],0)

    def test_preparation_past_frozen_start_fails_without_final_header(self):
        case=StartupCase();case.sqlite_delay_ms=2000
        case.sim=VirtualClock(case.window['start_wall_ms']-1000)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,'START_MISSED') as caught:case.run(root)
            path=root/case.window['id'];m=json.loads((path/'manifest.json').read_bytes())
            self.assertFalse((path/'header.json').exists());self.assertEqual(m['status'],'UNAVAILABLE')
            self.assertEqual(caught.exception.window_diagnostics['startup']['phase'],'UTC_START_BARRIER')
            self.assertTrue(case.owner.sequence.failed)
            with self.assertRaisesRegex(ValueError,'not finalized'):recording_info(path,allow_incomplete=True)

    def test_terminal_refusal_of_following_windows_before_any_new_storage(self):
        case=StartupCase();case.first_delay_ms=1001
        case.plan['purpose']='EXPLORATORY'
        first=case.window
        case.plan['windows']=[first]+[dict(first,id=str(i),start_wall_ms=first['start_wall_ms']+i*100000,
            end_wall_ms=first['end_wall_ms']+i*100000) for i in (1,2)]
        class PublicClient(Client):
            def metadata(self):return case.plan['discovery']['metadata']
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            case.patches(stack)
            run_window=r._window
            async def frozen_owner(root,plan,window,owner,client):
                case.owner=owner;case.original_begin=owner.begin
                with patch.object(owner,'begin',case.begin):return await run_window(root,plan,window,owner,client)
            stack.enter_context(patch.object(r,'_window',frozen_owner))
            stack.enter_context(patch.object(r,'load_plan',return_value=case.plan))
            stack.enter_context(patch.object(r,'PublicMarketClient',PublicClient))
            stack.enter_context(patch.object(r,'evaluate',return_value={}))
            root=Path(d)/'capture';asyncio.run(r.acquire('unused','unused',root))
            result=json.loads((root/'ACQUISITION_END.json').read_bytes())
            self.assertFalse(result['complete'])
            self.assertIn('HL_CHECKPOINT_ORDER_OR_SCHEDULE',result['windows'][0]['error'])
            self.assertTrue(all(x['error']=='ValueError:HL_CLOCK_DISCIPLINE_TERMINAL' for x in result['windows'][1:]))
            self.assertEqual(result['windows'][0]['diagnostics']['checkpoint_failures'][0]['phase'],'FIRST_CHECKPOINT')
            self.assertTrue(all(not (root/str(i)).exists() for i in (1,2)))

    def test_sqlite_failure_is_reported_before_header_and_terminates_campaign(self):
        from replay.replay_files import hyperliquid_recording as storage
        case=StartupCase()
        with tempfile.TemporaryDirectory() as d,patch.object(storage,'DurableJournal',side_effect=OSError('injected open failure')):
            root=Path(d)
            with self.assertRaises(OSError) as caught:case.run(root)
            diagnostic=caught.exception.window_diagnostics
            self.assertEqual(diagnostic['startup']['phase'],'STORAGE_PREPARATION')
            self.assertEqual(diagnostic['records_persisted'],0);self.assertTrue(case.owner.sequence.failed)
            path=root/case.window['id'];self.assertFalse((path/'header.json').exists())
            self.assertEqual(json.loads((path/'manifest.json').read_bytes())['status'],'UNAVAILABLE')

    def test_transport_prepare_failure_closes_storage_before_any_stream_body(self):
        case=StartupCase();entered=[]
        async def stream(*a,**kw):
            entered.append(True)
            if False:yield {}
        def bootstrap():raise RuntimeError('injected local dependency failure')
        stream.prepare=bootstrap
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(RuntimeError) as caught:case.run(root,stream=stream)
            diagnostic=caught.exception.window_diagnostics
            self.assertEqual(diagnostic['startup']['phase'],'TRANSPORT_PREPARATION')
            self.assertEqual(entered,[]);self.assertTrue(case.owner.sequence.failed)
            self.assertFalse((root/case.window['id']/'header.json').exists())
            self.assertEqual(json.loads((root/case.window['id']/'manifest.json').read_bytes())['status'],'UNAVAILABLE')

    def test_header_failure_retains_real_first_observation_without_persisting_a_checkpoint(self):
        case=StartupCase()
        with tempfile.TemporaryDirectory() as d,patch.object(HyperliquidRecording,'activate',side_effect=OSError('injected header failure')):
            root=Path(d)
            with self.assertRaises(ExceptionGroup) as caught:case.run(root)
            diagnostic=caught.exception.window_diagnostics;first=diagnostic['startup']['first_checkpoint']
            self.assertIsNotNone(first);self.assertIsNone(first['processing_ns']);self.assertIsNone(first['persisted_ns'])
            self.assertEqual(first['received_ns'],c.point(first['clock_observation'])[0])
            self.assertEqual(diagnostic['records_persisted'],0)
            manifest=json.loads((root/case.window['id']/'manifest.json').read_bytes())
            self.assertEqual(manifest['status'],'UNAVAILABLE')
            self.assertFalse((root/case.window['id']/'header.json').exists())

    def test_cleanup_error_does_not_hide_original_schedule_violation(self):
        case=StartupCase();case.first_delay_ms=1001;close=HyperliquidRecording.close
        def failing_close(capture,*args,**kw):
            close(capture,*args,**kw)
            raise OSError('injected close diagnostic failure')
        with tempfile.TemporaryDirectory() as d,patch.object(HyperliquidRecording,'close',failing_close):
            root=Path(d)
            with self.assertRaises(ExceptionGroup) as caught:case.run(root)
            self.assertEqual(checkpoint_failures(caught.exception)[0]['phase'],'FIRST_CHECKPOINT')
            self.assertIn('injected close diagnostic failure',caught.exception.window_diagnostics['cleanup_error'])
            self.assertEqual(json.loads((root/case.window['id']/'manifest.json').read_bytes())['status'],'UNAVAILABLE')

    def test_first_checkpoint_does_not_invent_future_stream_capabilities(self):
        case=StartupCase();sent=[]
        async def stream(*a,**kw):
            value=frame(case.sim.read(),case.plan['instruments'][0]['coin']);sent.append(copy.deepcopy(value));yield value
        result,_,records=self.complete_case(case,stream=stream)
        self.assertTrue(all(not row['capabilities']['TICKER_READY'] for row in records[0][1]['rows']))
        value=next(p for k,p in records if k=='frame')
        self.assertEqual(value['source_received_ms'],sent[0]['received_ms'])
        self.assertEqual(value['source_received_wall_ms'],sent[0]['received_wall_ms'])
        self.assertEqual(value['data'],sent[0]['data']);self.assertEqual(result['frames'],1)

    def test_slow_header_finalization_does_not_block_producer_on_real_owner_thread(self):
        case=StartupCase();case.window['end_wall_ms']=case.window['start_wall_ms']+2000
        entered=threading.Event();release=threading.Event();original=HyperliquidRecording.activate
        ticks=[0]
        def activate(capture,header):
            entered.set()
            if not release.wait(5):raise RuntimeError('test activation was not released')
            return original(capture,header)
        async def paced(seconds):
            if case.owner.active and seconds>=.1:
                for _ in range(10000):
                    if entered.is_set():break
                    await REAL_SLEEP(0)
                self.assertTrue(entered.is_set());ticks[0]+=1
            case.sim.advance(round(seconds*1e9))
            if ticks[0]>=3:release.set()
            await REAL_SLEEP(0)
        case.sleep=paced
        try:
            with patch.object(HyperliquidRecording,'activate',activate):
                result,h,_=self.complete_case(case,worker=SerialWorker)
            first=result['resources']['startup']['first_checkpoint']
            self.assertEqual(first['received_ns'],h['start_ns'])
            self.assertGreaterEqual(first['processing_ns']-first['received_ns'],1500*c.NS)
            self.assertGreaterEqual(first['persisted_ns'],first['processing_ns'])
        finally:release.set()


class PreparedRecordingTests(unittest.TestCase):
    def test_real_storage_is_empty_and_unreadable_as_evidence_until_activation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'capture';capture=HyperliquidRecording.prepare(path)
            try:
                self.assertEqual(capture.sequence,0);self.assertFalse((path/'header.json').exists())
                self.assertEqual(json.loads((path/'manifest.json').read_bytes())['status'],'PREPARING')
                with self.assertRaisesRegex(ValueError,'not finalized'):recording_info(path,allow_incomplete=True)
                with self.assertRaisesRegex(RuntimeError,'not finalized'):capture.append('checkpoint',{})
                with self.assertRaisesRegex(RuntimeError,'not finalized'):capture.close()
            finally:capture.close(False,'not activated')
            self.assertEqual(json.loads((path/'manifest.json').read_bytes())['status'],'UNAVAILABLE')

    def test_final_header_written_once_and_never_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'capture';capture=HyperliquidRecording.prepare(path)
            try:
                h={'clock':'original'};capture.activate(h);raw=(path/'header.json').read_bytes();h['clock']='caller mutation'
                self.assertEqual(capture.header,{'clock':'original'})
                with self.assertRaisesRegex(RuntimeError,'already finalized'):capture.activate({'clock':'changed'})
                self.assertEqual((path/'header.json').read_bytes(),raw)
                capture.append('checkpoint',{'original_ns':123})
            finally:capture.close()
            _,m=recording_info(path);self.assertEqual(list(iter_recording(path,m)),[('checkpoint',{'original_ns':123})])

    def test_failed_storage_initialization_never_marks_complete(self):
        from replay.replay_files import hyperliquid_recording as storage
        with tempfile.TemporaryDirectory() as d,patch.object(storage,'DurableJournal',side_effect=OSError('injected storage failure')):
            path=Path(d)/'capture'
            with self.assertRaises(OSError):HyperliquidRecording.prepare(path)
            m=json.loads((path/'manifest.json').read_bytes())
            self.assertEqual(m['status'],'UNAVAILABLE');self.assertFalse((path/'header.json').exists())

    def test_unexpected_preexisting_header_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'capture';capture=HyperliquidRecording.prepare(path)
            try:
                (path/'header.json').write_bytes(b'preserved collision')
                with self.assertRaises(FileExistsError):capture.activate({})
                self.assertEqual((path/'header.json').read_bytes(),b'preserved collision')
            finally:capture.close(False)


class TimingDiagnosticTests(unittest.TestCase):
    def test_preparation_monitor_accepts_a_future_without_venue_assumptions(self):
        plan=plan_v2();sim=VirtualClock(plan['created_wall_ms']);owner=c.CampaignClock(plan)
        async def operation():
            future=asyncio.get_running_loop().create_future();future.set_result('ready')
            return await owner.checked_await(future)
        with patch.object(c,'sample_clock',sim.read):self.assertEqual(asyncio.run(operation()),'ready')

    def test_clock_gap_during_preparation_is_still_terminal(self):
        plan=plan_v2();sim=VirtualClock(plan['created_wall_ms']);owner=c.CampaignClock(plan)
        async def resource():sim.advance(c.IDLE_GAP+1)
        with patch.object(c,'sample_clock',sim.read):
            with self.assertRaisesRegex(ValueError,'UNOBSERVED_GAP'):asyncio.run(owner.checked_await(resource()))
        self.assertTrue(owner.sequence.failed)

    def test_diagnostic_collection_is_bounded_and_leaves_existing_reason_string(self):
        error=CheckpointTimingError('HL_CHECKPOINT_ORDER_OR_SCHEDULE',phase='FIRST_CHECKPOINT',start_ns=0,
            observed_ns=1000000001,previous_ns=None,limit_ns=1000000000)
        self.assertEqual(str(error),'HL_CHECKPOINT_ORDER_OR_SCHEDULE')
        rows=checkpoint_failures(ExceptionGroup('many',[error]*100))
        self.assertEqual(len(rows),8);self.assertEqual(rows[0]['deviation_ns'],1)

    def test_rollback_diagnostic_is_distinct_and_terminal(self):
        plan=plan_v2();w=plan['windows'][0];sim=VirtualClock(plan['created_wall_ms']);owner=c.CampaignClock(plan)
        with patch.object(c,'sample_clock',sim.read),patch.object(c.asyncio,'sleep',sim.sleep):h=header_for(plan,w,sim,owner)
        guard=c.WindowClock(plan,w,h);value=checkpoint(sim.read());guard.accept('checkpoint',value)
        with self.assertRaises(CheckpointTimingError) as caught:guard.accept('checkpoint',value)
        self.assertEqual(caught.exception.diagnostic['phase'],'CHECKPOINT_ORDER')
        self.assertTrue(caught.exception.diagnostic['strict_order_violation'])
        with self.assertRaisesRegex(ValueError,'TERMINAL'):guard.accept('checkpoint',value)


if __name__=='__main__':unittest.main()
