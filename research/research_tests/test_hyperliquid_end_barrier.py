"""Independent end sampling, real journals, original receipts and fail-closed replay."""
import asyncio,copy,json,tempfile,threading,time,unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common.async_stream import drain_producer
from common.research_encoding import digest,encoded
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_evidence import _replay_window,code_manifest
from research.research_tests.test_hyperliquid_clock import frame,plan_v2
from research.research_tests.test_hyperliquid_checkpoint_startup import StartupCase,InlineWorker,Client,REAL_SLEEP
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from market_data.market_files.hyperliquid_public import SerialWorker
from market_data.market_files import hyperliquid_public as transport

REAL_MONOTONIC_NS=time.monotonic_ns
REAL_TIME_NS=time.time_ns
REAL_PERF=time.perf_counter


class LifecycleCase(StartupCase):
    """Cooperative tail delays let ready tasks run before simulated I/O completes."""
    def __init__(self,*,shutdown=0,writer=0,starvation=0,cpu=0,near_frame=False,real_worker=False):
        super().__init__();self.window['end_wall_ms']=self.window['start_wall_ms']+2000
        self.shutdown=shutdown;self.writer=writer;self.starvation=starvation;self.cpu=cpu
        self.near_frame=near_frame;self.real_worker=real_worker;self.sent=[];self.tail_delayed=False
        self.owner_end=self.owner.observe_end;self.callback_count=0

    async def until(self,target):
        while self.sim.read()['monotonic_before_ns']<target:await REAL_SLEEP(0)

    async def cooperative_tail(self,delay):
        for _ in range(32):await REAL_SLEEP(0)
        self.sim.advance(delay*c.NS)

    def stream(self):
        async def values(*args,**kwargs):
            if self.near_frame:
                await self.until(self.header_clock['end_ns']-500*c.NS)
                value=frame(self.sim.read(),self.plan['instruments'][0]['coin'])
                self.sent.append(copy.deepcopy(value));yield value
                if self.cpu:self.sim.advance(self.cpu*c.NS)
                loop=asyncio.get_running_loop()
                done=loop.create_future()
                def callback():self.callback_count+=1
                for _ in range(300):loop.call_soon(callback)
                loop.call_soon(done.set_result,None);await done
            await self.until(self.header_clock['end_ns'])
            await self.cooperative_tail(self.shutdown)
            if False:yield {}
        return values

    async def observe_end(self,*args):
        if self.starvation:
            await self.until(self.header_clock['end_ns'])
            self.sim.advance(self.starvation*c.NS)
        return await self.owner_end(*args)

    def run(self,root):
        case=self;parent=SerialWorker if self.real_worker else InlineWorker
        class Worker(parent):
            async def call(self,fn,*args):
                if case.writer and getattr(fn,'__name__',None)=='consume' and args[0]=='checkpoint' and args[2]>=case.header_clock['end_ns']-500*c.NS and not case.tail_delayed:
                    case.tail_delayed=True
                    await case.until(case.header_clock['end_ns'])
                    await case.cooperative_tail(case.writer)
                return await super().call(fn,*args)
        with patch.object(self.owner,'observe_end',self.observe_end):
            return super().run(root,worker=Worker)


class EndBarrierTests(unittest.TestCase):
    def complete(self,case):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=case.run(root);h,m=recording_info(root/case.window['id'])
            records=list(iter_recording(root/case.window['id'],m));rebuilt=case.replay(root)
            self.assertEqual(result['status'],'COMPLETE');self.assertEqual(h['schema'],c.HEADER_V3)
            seal=records[-1][1];self.assertEqual(seal['clock_seal']['schema'],'STARK_HL_WINDOW_CLOCK_SEAL_V2')
            self.assertEqual(seal['checkpoint_sha256'],digest(rebuilt[2].checkpoints.summary()))
            self.assertEqual(seal['clock_seal']['end_observation'],result['resources']['lifecycle']['end_observation'])
            self.assertLessEqual(result['resources']['lifecycle']['monotonic_lateness_ns'],c.TOLERANCE)
            self.assertLessEqual(len(encoded(result['resources']['lifecycle'])),4096)
            return result,h,records

    def failed(self,case,reason):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(BaseException) as caught:case.run(root)
            self.assertIn(reason,r.failure_detail(caught.exception))
            h,m=recording_info(root/case.window['id'],allow_incomplete=True)
            records=list(iter_recording(root/case.window['id'],m))
            self.assertEqual(m['status'],'UNAVAILABLE');self.assertFalse(any(k=='seal' for k,_ in records))
            self.assertTrue(case.owner.sequence.failed)
            self.assertLessEqual(len(encoded(caught.exception.window_diagnostics)),8192)
            with self.assertRaises(ValueError):case.replay(root)
            return caught.exception.window_diagnostics

    def test_400ms_feed_shutdown_is_separate_from_real_end_observation(self):
        result,h,_=self.complete(LifecycleCase(shutdown=400));l=result['resources']['lifecycle']
        self.assertEqual(l['monotonic_lateness_ns'],0)
        self.assertEqual(l['feed_completed_ns']-l['producer_stop_requested_ns'],400*c.NS)
        self.assertEqual(result['resources']['lifecycle_durations']['feed_shutdown_ns'],400*c.NS)

    def test_400ms_writer_drain_does_not_move_end_sample(self):
        result,h,records=self.complete(LifecycleCase(writer=400));l=result['resources']['lifecycle']
        self.assertEqual(l['monotonic_lateness_ns'],0)
        self.assertGreaterEqual(l['last_event_persisted_ns']-h['end_ns'],400*c.NS)
        self.assertGreater(c.point(records[-1][1]['clock_seal']['finalized_observation'])[0],h['end_ns'])

    def test_real_sqlite_owner_thread_can_drain_after_barrier_and_replay_exactly(self):
        self.complete(LifecycleCase(writer=400,shutdown=400,real_worker=True))

    def test_combined_load_preserves_near_deadline_frame_and_checkpoint_causality(self):
        case=LifecycleCase(shutdown=400,writer=400,cpu=100,near_frame=True)
        result,h,records=self.complete(case)
        frames=[p for k,p in records if k=='frame'];self.assertEqual(len(frames),1)
        self.assertEqual(case.callback_count,300)
        f=frames[0];self.assertEqual(f['source_received_ms'],case.sent[0]['received_ms'])
        self.assertEqual(f['source_received_wall_ms'],case.sent[0]['received_wall_ms'])
        self.assertEqual(f['data'],case.sent[0]['data'])
        self.assertTrue(all(not row['capabilities']['TICKER_READY'] for row in records[0][1]['rows']))
        self.assertLessEqual(f['received_ms']*c.NS,h['end_ns'])
        self.assertEqual(result['resources']['lifecycle']['frames_published'],1)

    def test_genuine_timekeeper_starvation_at_251ms_is_terminal(self):
        diagnostic=self.failed(LifecycleCase(starvation=251),'HL_FIXED_WINDOW_END_MISSED')
        self.assertEqual(diagnostic['lifecycle']['monotonic_lateness_ns'],251*c.NS)
        self.assertEqual(diagnostic['lifecycle']['wall_lateness_ms'],251)

    def test_real_timekeeper_exact_250ms_limit_is_preserved(self):
        result,_,_=self.complete(LifecycleCase(starvation=250))
        self.assertEqual(result['resources']['lifecycle']['monotonic_lateness_ns'],c.TOLERANCE)

    def test_slow_writer_can_still_fail_existing_processing_gap(self):
        self.failed(LifecycleCase(writer=13000),'HL_CLOCK_UNOBSERVED_GAP')

    def test_late_delivery_of_in_window_transport_frame_is_not_admitted(self):
        case=LifecycleCase();saved=case.stream
        async def stream(*a,**kw):
            value=frame(case.sim.read(),case.plan['instruments'][0]['coin'])
            await case.until(case.header_clock['end_ns']);await case.cooperative_tail(1)
            yield value
        with patch.object(case,'stream',return_value=stream):
            self.failed(case,'HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE')

    def test_post_window_frame_remains_excluded_and_measured(self):
        case=LifecycleCase()
        async def stream(*a,**kw):
            await case.until(case.header_clock['end_ns']);await case.cooperative_tail(1)
            yield frame(case.sim.read(),case.plan['instruments'][0]['coin'])
        with patch.object(case,'stream',return_value=stream):result,_,records=self.complete(case)
        self.assertEqual(result['resources']['post_window_frames'],1)
        self.assertFalse(any(k=='frame' for k,_ in records))

    def test_writer_error_after_end_keeps_capture_unavailable(self):
        case=LifecycleCase(shutdown=400)
        original=HyperliquidRecording.append
        def append(recording,kind,payload):
            if kind=='checkpoint' and payload['monotonic_ns']>=case.header_clock['end_ns']-500*c.NS:
                raise OSError('injected durable append failure')
            return original(recording,kind,payload)
        with patch.object(HyperliquidRecording,'append',append):self.failed(case,'injected durable append failure')

    def test_cleanup_failure_cannot_replace_timekeeper_primary_error(self):
        close=HyperliquidRecording.close
        def broken(recording,*args,**kw):close(recording,*args,**kw);raise OSError('injected cleanup error')
        with patch.object(HyperliquidRecording,'close',broken):diagnostic=self.failed(LifecycleCase(starvation=251),'HL_FIXED_WINDOW_END_MISSED')
        self.assertIn('HL_FIXED_WINDOW_END_MISSED',diagnostic['primary_failure'])
        self.assertIn('injected cleanup error',diagnostic['cleanup_error'])

    def test_generator_cleanup_cannot_replace_original_causal_failure(self):
        case=LifecycleCase()
        async def stream(*a,**kw):
            try:
                value=frame(case.sim.read(),case.plan['instruments'][0]['coin'])
                await case.until(case.header_clock['end_ns']);await case.cooperative_tail(1)
                yield value
            finally:raise OSError('injected generator close failure')
        with patch.object(case,'stream',return_value=stream):report=self.failed(case,'HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE')
        self.assertEqual(report['primary_failure'],'ValueError:HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE')
        self.assertIn('injected generator close failure',report['producer_cleanup_errors'][0])

    def test_following_window_refused_without_new_recording(self):
        case=LifecycleCase(starvation=251)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ExceptionGroup):case.run(root)
            other=dict(case.window,id='next',start_wall_ms=case.window['end_wall_ms']+100000,end_wall_ms=case.window['end_wall_ms']+102000)
            with self.assertRaisesRegex(ValueError,'HL_CLOCK_DISCIPLINE_TERMINAL'):
                with ExitStack() as stack:
                    case.patches(stack);asyncio.run(r._window(root,case.plan,other,case.owner,Client()))
            self.assertFalse((root/'next').exists())

    def test_queue_overflow_remains_terminal_without_eviction(self):
        case=LifecycleCase();case.plan['research_limits']['queue_size']=1
        async def flood(*a,**kw):
            for _ in range(10):yield frame(case.sim.read(),case.plan['instruments'][0]['coin'])
        with patch.object(case,'stream',return_value=flood):self.failed(case,'QueueFull')

    def clock_fault(self,adjustment,elapsed=0):
        case=LifecycleCase()
        async def disturbed(*a,**kw):
            await case.until(case.header_clock['end_ns']-500*c.NS)
            case.sim.advance(elapsed*c.NS);case.sim.adjustment+=adjustment*c.NS
            case.owner.observe()
            if False:yield {}
        with patch.object(case,'stream',return_value=disturbed):return self.failed(case,'HL_CLOCK_')

    def test_end_phase_wall_rollback_is_terminal(self):self.clock_fault(-1000)

    def test_end_phase_forward_clock_jump_is_terminal(self):
        report=self.clock_fault(1000)
        self.assertEqual(len(report['failed_clock_samples']),1)
        self.assertNotEqual(report['failed_clock_samples'][0],report['last_clock_observation'])

    def test_end_phase_suspend_resume_both_clocks_is_terminal(self):self.clock_fault(0,4000)

    def test_end_phase_suspend_wall_only_is_terminal(self):self.clock_fault(4000)

    def test_end_phase_monotonic_and_wall_rollback_is_terminal(self):self.clock_fault(0,-1000)

    def test_small_ntp_like_slew_preserves_original_evidence(self):
        case=LifecycleCase()
        async def slewed(*a,**kw):
            await case.until(case.header_clock['end_ns']-500*c.NS)
            case.sim.adjustment+=100*c.NS;case.owner.observe()
            await case.until(case.header_clock['end_ns'])
            if False:yield {}
        with patch.object(case,'stream',return_value=slewed):result,_,_=self.complete(case)
        self.assertEqual(result['resources']['lifecycle']['wall_lateness_ms'],100)

    def test_campaign_bridge_starts_at_actual_finalization_after_drain(self):
        case=LifecycleCase(writer=400)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);case.run(root);state=case.replay(root)[2]
            chain=c.CampaignClockChain(case.plan)
            chain.accept(dict(id=case.window['id'],clock_evidence=state.clock_evidence))
            self.assertEqual(chain.previous_end,state.clock_evidence['finalized_observation'])
            self.assertEqual(case.owner.preflight[0],chain.previous_end)

    def test_end_seal_cannot_be_created_twice(self):
        _,h,records=self.complete(LifecycleCase())
        guard=c.WindowClock(plan:=LifecycleCase().plan,plan['windows'][0],h)
        for kind,value in records[:-1]:guard.accept(kind,value)
        seal=records[-1][1]['clock_seal']
        guard.finish(seal['end_observation'],finalized=seal['finalized_observation'],lifecycle=seal['lifecycle'])
        with self.assertRaisesRegex(ValueError,'TERMINAL'):guard.finish(seal['end_observation'],finalized=seal['finalized_observation'],lifecycle=seal['lifecycle'])
        with self.assertRaisesRegex(ValueError,'TERMINAL'):guard.accept(*records[0])

    def test_secondary_worker_shutdown_error_cannot_erase_primary_end_failure(self):
        case=LifecycleCase(starvation=251)
        def broken(worker):raise OSError('injected owner shutdown failure')
        with patch.object(InlineWorker,'close',broken):report=self.failed(case,'HL_FIXED_WINDOW_END_MISSED')
        self.assertIn('injected owner shutdown failure',report['worker_cleanup_error'])

    def test_failed_clock_diagnostic_collection_is_bounded(self):
        sample=dict(wall_ns=1,monotonic_before_ns=2,monotonic_after_ns=3)
        error=ValueError('clock');error.clock_observation=sample
        values=r.failed_clock_samples(ExceptionGroup('many',[error]*100))
        self.assertEqual(values,[sample]*4)
        grouped=ExceptionGroup('propagation',[ValueError('HL_CLOCK_DISCIPLINE_TERMINAL'),ValueError('original clock fault')])
        self.assertEqual(r.primary_failure(grouped),'ValueError:original clock fault')

    def test_secondary_cleanup_dispatch_error_does_not_replace_original(self):
        async def call(worker,fn,*args):
            result=fn(*args)
            if getattr(fn,'__name__',None)=='cleanup':raise OSError('injected cleanup dispatch failure')
            return result
        with patch.object(InlineWorker,'call',call):report=self.failed(LifecycleCase(starvation=251),'HL_FIXED_WINDOW_END_MISSED')
        self.assertIn('injected cleanup dispatch failure',report['cleanup_dispatch_error'])


class LifecycleReplayTests(unittest.TestCase):
    def tamper(self,mutate,pattern):
        case=LifecycleCase(writer=400,shutdown=400)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);case.run(root);h,m=recording_info(root/case.window['id'])
            records=list(iter_recording(root/case.window['id'],m));mutate(h,records)
            target=root/'tampered';cap=HyperliquidRecording(target,header=h)
            try:
                for kind,value in records:cap.append(kind,value)
            finally:cap.close()
            with self.assertRaisesRegex((ValueError,TypeError,KeyError),pattern):
                _replay_window(target,case.plan,case.window,capture_source_manifest=code_manifest())

    def test_rehashed_journal_missing_finalization_evidence_is_refused(self):
        self.tamper(lambda h,rows:rows[-1][1]['clock_seal'].pop('finalized_observation'),'SAMPLE_SHAPE')

    def test_rehashed_journal_missing_lifecycle_evidence_is_refused(self):
        self.tamper(lambda h,rows:rows[-1][1]['clock_seal'].pop('lifecycle'),'LIFECYCLE_SHAPE')

    def test_rehashed_journal_changed_published_count_is_refused(self):
        def mutate(h,rows):rows[-1][1]['clock_seal']['lifecycle']['frames_published']+=1
        self.tamper(mutate,'LIFECYCLE_BINDING_OR_COUNTS')

    def test_rehashed_journal_future_processing_cannot_precede_finalization(self):
        def mutate(h,rows):
            v=rows[-1][1]['clock_seal']['finalized_observation']
            for k in v:v[k]-=500*c.NS
        self.tamper(mutate,'PRECEDES')

    def test_new_header_cannot_omit_end_contract(self):
        self.tamper(lambda h,rows:h.pop('end_barrier_contract'),'CONTRACT_OR_BINDING')

    def test_new_seal_cannot_be_downgraded_to_old_header_contract(self):
        def mutate(h,rows):h['schema']=c.HEADER_V2;h.pop('end_barrier_contract')
        self.tamper(mutate,'END_PRECEDES_PROCESSING|SEAL_OR_COUNTS')

    def test_queue_capacity_cannot_be_changed_in_seal(self):
        def mutate(h,rows):rows[-1][1]['clock_seal']['lifecycle']['queue_capacity']=1
        self.tamper(mutate,'LIFECYCLE_ORDER_OR_RESOURCE')

    def test_seal_resource_timing_order_is_independently_checked(self):
        def mutate(h,rows):rows[-1][1]['clock_seal']['lifecycle']['queue_drain_completed_ns']+=1000*c.NS
        self.tamper(mutate,'LIFECYCLE_ORDER_OR_RESOURCE')

    def test_extra_record_after_new_seal_is_refused(self):
        self.tamper(lambda h,rows:rows.append(copy.deepcopy(rows[0])),'RECORD_AFTER_WINDOW_SEAL')

    def test_end_observation_cannot_be_backdated_before_last_receipt(self):
        def mutate(h,rows):
            v=rows[-1][1]['clock_seal']['end_observation']
            for k in v:v[k]-=600*c.NS
        self.tamper(mutate,'ROLLBACK|END_MISSED')


class QueueCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_quiet_producer_completion_wakes_without_polling(self):
        q=asyncio.Queue(1);done=asyncio.Event()
        async def producer():await done.wait()
        task=asyncio.create_task(producer());stream=drain_producer(q,task)
        consumer=asyncio.create_task(anext(stream,None));await REAL_SLEEP(0);done.set()
        self.assertIsNone(await asyncio.wait_for(consumer,.1))

    async def test_simultaneous_completion_drains_every_item_then_error(self):
        q=asyncio.Queue(2)
        async def producer():q.put_nowait(1);q.put_nowait(2);raise OSError('original source failure')
        task=asyncio.create_task(producer());values=[]
        with self.assertRaisesRegex(OSError,'original source failure'):
            async for v in drain_producer(q,task):values.append(v)
        self.assertEqual(values,[1,2])

    async def test_cancelled_consumer_leaves_no_hidden_queue_getter(self):
        q=asyncio.Queue(1);done=asyncio.Event()
        async def producer():await done.wait()
        task=asyncio.create_task(producer());stream=drain_producer(q,task)
        consumer=asyncio.create_task(anext(stream));await REAL_SLEEP(0);await REAL_SLEEP(0)
        consumer.cancel()
        with self.assertRaises(asyncio.CancelledError):await consumer
        q.put_nowait('owned');await REAL_SLEEP(0);self.assertEqual(q.get_nowait(),'owned')
        done.set();await task


class PublicTransportClosureTests(unittest.IsolatedAsyncioTestCase):
    def fake(self,*,delay=0):
        closed=[]
        class WS:
            async def __aenter__(self):return self
            async def __aexit__(self,*a):await REAL_SLEEP(delay);closed.append(True)
            async def send_json(self,*a):pass
            async def receive(self,timeout):await REAL_SLEEP(timeout);raise asyncio.TimeoutError
        class Session:
            def __init__(self,**kw):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*a):pass
            def ws_connect(self,*a,**kw):return WS()
        return SimpleNamespace(ClientSession=Session,ClientTimeout=lambda **kw:None,ClientError=RuntimeError),closed

    async def test_actual_public_feed_quiet_completion_has_no_250ms_poll_tail(self):
        fake,closed=self.fake()
        async def collect():return [v async for v in transport.public_frames(['@1'],.01)]
        with patch.object(transport,'prepare_public_frames',return_value=fake):self.assertEqual(await asyncio.wait_for(collect(),.15),[])
        self.assertEqual(closed,[True])

    async def test_actual_public_feed_measures_async_websocket_context_cleanup(self):
        fake,closed=self.fake(delay=.04)
        async def collect():return [v async for v in transport.public_frames(['@1'],.01)]
        started=REAL_PERF()
        with patch.object(transport,'prepare_public_frames',return_value=fake):self.assertEqual(await asyncio.wait_for(collect(),.15),[])
        self.assertGreaterEqual(REAL_PERF()-started,.04);self.assertEqual(closed,[True])

    async def test_public_adapter_honors_stop_without_opening_websocket(self):
        fake,closed=self.fake();stop=asyncio.Event();stop.set()
        async def collect():return [v async for v in transport.public_frames(['@1'],10,stop_event=stop)]
        with patch.object(transport,'prepare_public_frames',return_value=fake):self.assertEqual(await asyncio.wait_for(collect(),.15),[])
        self.assertEqual(closed,[])


class RealEventLoopTests(unittest.TestCase):
    def test_real_slow_durable_owner_and_feed_shutdown_preserve_end_and_replay(self):
        plan=plan_v2();now=REAL_TIME_NS()//c.NS;w=plan['windows'][0]
        w.update(start_wall_ms=now+1000,end_wall_ms=now+2500)
        plan['created_wall_ms']=now-120000;plan['research_limits']['sample_ms']=200
        owner=c.CampaignClock(plan);ready=threading.Event();threads=[];delayed=[];sent=[]
        observe=owner.observe_end;append=HyperliquidRecording.append
        async def observe_end(*a):
            result=await observe(*a);ready.set();return result
        async def local_stream(*a,**kw):
            await REAL_SLEEP(max(0,(w['end_wall_ms']-50-REAL_TIME_NS()//c.NS)/1000))
            value=frame(c.sample_clock(),plan['instruments'][0]['coin']);sent.append(copy.deepcopy(value));yield value
            await REAL_SLEEP(.5)
        def slow_append(recording,kind,payload):
            threads.append(threading.get_ident())
            if kind=='checkpoint' and payload['wall_ms']>=w['end_wall_ms']-400 and not delayed:
                delayed.append(True)
                if not ready.wait(5):raise RuntimeError('independent end observer never ran')
                time.sleep(.4)
            return append(recording,kind,payload)
        with tempfile.TemporaryDirectory() as d,patch.object(r,'public_frames',local_stream),patch.object(owner,'observe_end',observe_end),patch.object(HyperliquidRecording,'append',slow_append):
            root=Path(d);result=asyncio.run(r._window(root,plan,w,owner,Client()))
            self.assertEqual(result['status'],'COMPLETE');self.assertTrue(delayed)
            self.assertEqual(len(set(threads)),1);self.assertNotEqual(threads[0],threading.get_ident())
            l=result['resources']['lifecycle'];self.assertLessEqual(l['monotonic_lateness_ns'],c.TOLERANCE)
            self.assertGreaterEqual(l['last_event_persisted_ns']-l['deadline_ns'],300*c.NS)
            self.assertGreaterEqual(result['resources']['max_persistence_ns'],400*c.NS)
            rebuilt=_replay_window(root/w['id'],plan,w,capture_source_manifest=code_manifest())
            _,m=recording_info(root/w['id']);records=list(iter_recording(root/w['id'],m))
            frames=[p for k,p in records if k=='frame'];self.assertEqual(len(frames),1)
            self.assertEqual(frames[0]['source_received_ms'],sent[0]['received_ms'])
            self.assertEqual(records[-1][1]['checkpoint_sha256'],digest(rebuilt[2].checkpoints.summary()))

    def test_cpu_blocking_across_deadline_really_fails_with_actual_clocks(self):
        plan=plan_v2();now=REAL_TIME_NS()//c.NS;w=plan['windows'][0]
        w.update(start_wall_ms=now+1000,end_wall_ms=now+2000)
        plan['created_wall_ms']=now-120000;plan['research_limits']['sample_ms']=200
        owner=c.CampaignClock(plan)
        async def blocking_stream(*a,**kw):
            await REAL_SLEEP(max(0,(w['end_wall_ms']-50-REAL_TIME_NS()//c.NS)/1000))
            until=REAL_PERF()+.55
            while REAL_PERF()<until:pass
            if False:yield {}
        with tempfile.TemporaryDirectory() as d,patch.object(r,'public_frames',blocking_stream):
            with self.assertRaises(ExceptionGroup) as caught:asyncio.run(r._window(Path(d),plan,w,owner,Client()))
            self.assertIn('HL_FIXED_WINDOW_END_MISSED',r.failure_detail(caught.exception))
            diagnostic=caught.exception.window_diagnostics
            self.assertGreater(diagnostic['lifecycle']['timekeeper_scheduling_delay_ns'],c.TOLERANCE)
            self.assertEqual(json.loads((Path(d)/w['id']/'manifest.json').read_bytes())['status'],'UNAVAILABLE')


if __name__=='__main__':unittest.main()
