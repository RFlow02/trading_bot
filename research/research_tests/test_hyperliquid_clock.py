"""Clock contract adversaries and real journal replay. No public acquisition."""
import asyncio,copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

from common.research_encoding import digest
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_plan import validate_plan
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import _replay_window,code_manifest,build_campaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from research.research_tests.hl_v2_fixture import plan_fixture


def sample(ns,wall,span=0):
    return dict(monotonic_before_ns=ns,monotonic_after_ns=ns+span,wall_ns=wall)


class VirtualClock:
    def __init__(self,wall_ms,ppm=0):
        self.base=wall_ms*c.NS;self.elapsed=0;self.ppm=ppm;self.adjustment=0
    def advance(self,ns):self.elapsed+=ns
    def read(self):return sample(10**12+self.elapsed,self.base+self.elapsed-self.elapsed*self.ppm//1000000+self.adjustment)
    async def sleep(self,seconds):self.advance(round(seconds*10**9))


def plan_v2(*,long=False):
    p=plan_fixture();p.update(schema=c.PLAN_V2,clock_contract=c.CONTRACT)
    day=p['created_wall_ms']//86400000*86400000
    offsets=(27300000,28020000,46800000) if long else (27300000,)
    duration=600000 if long else 10000
    p['windows']=[dict(id=str(i),start_wall_ms=day+t,end_wall_ms=day+t+duration,
        regime='UTC_'+str((t//3600000)//8)) for i,t in enumerate(offsets)]
    p['created_wall_ms']=p['windows'][0]['start_wall_ms']-2000
    p['discovery']['metadata_known_at_ms']=p['created_wall_ms']-1
    for v in p['classification_registry'].values():v['checked_wall_ms']=p['created_wall_ms']-1
    return p


def header_for(p,w,sim,owner):
    h=asyncio.run(owner.begin(w))
    return dict(h,plan_sha256=digest(p),window=w,code_manifest=code_manifest(),data_origin=p['purpose'],
        candles={},candles_known_at_wall_ms={i['coin']:p['created_wall_ms'] for i in p['instruments']})


def checkpoint(value,rows=None):
    ns,wall=c.point(value)
    return dict(monotonic_ns=ns,wall_ms=wall,processing_ms=ns//c.NS,processing_wall_ms=wall,
        clock_observation=copy.deepcopy(value),processing_clock_observation=copy.deepcopy(value),rows=rows or [])


def frame(value,coin='@1'):
    ns,wall=c.point(value)
    return dict(channel='bbo',data=dict(coin=coin,time=wall,bbo=[dict(px='99',sz='1',n=1),dict(px='101',sz='1',n=1)]),
        received_ms=ns//c.NS,received_wall_ms=wall,source_received_ms=ns//c.NS,source_received_wall_ms=wall,
        processing_ms=ns//c.NS,processing_wall_ms=wall,
        clock_observation=copy.deepcopy(value),processing_clock_observation=copy.deepcopy(value))


def record_window(root,p,w,h,sim,owner,*,mutate=None):
    guard=c.WindowClock(p,w,h);state=ResearchChannels(p,window_start_wall_ms=w['start_wall_ms'])
    records=[]
    # Original observations, including exact live checkpoint rows, go to the journal.
    while True:
        observed=owner.observe();ns,wall=c.point(observed)
        if ns>h['end_ns'] or wall>w['end_wall_ms']:break
        if not records:
            f=frame(observed,p['instruments'][0]['coin']);guard.accept('frame',f);state.frame(f);records.append(('frame',f))
        row=checkpoint(observed);guard.accept('checkpoint',row)
        row['rows']=state.checkpoint(ns,wall);records.append(('checkpoint',row))
        if ns>=h['end_ns']:break
        sim.advance(min(500*c.NS,h['end_ns']-ns))
    # A fixed monotonic end may slightly precede UTC end under a permitted slew.
    end=asyncio.run(owner.close(w,h['start_ns'],h['end_ns']))
    seal=dict(status='COMPLETE',start_ns=h['start_ns'],end_ns=h['end_ns'],frames=state.frames,
        events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary()),clock_seal=guard.finish(end))
    records.append(('seal',seal))
    if mutate:mutate(h,records)
    cap=HyperliquidRecording(root/w['id'],header=h)
    try:
        for kind,value in records:cap.append(kind,value)
    finally:cap.close()
    return records,state


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.plan=plan_v2();self.window=self.plan['windows'][0]
        self.sim=VirtualClock(self.plan['created_wall_ms'])
        self.owner=c.CampaignClock(self.plan)
        self.patcher=patch.object(c,'sample_clock',side_effect=self.sim.read);self.patcher.start();self.addCleanup(self.patcher.stop)
        self.sleeper=patch.object(c.asyncio,'sleep',side_effect=self.sim.sleep);self.sleeper.start();self.addCleanup(self.sleeper.stop)
        self.h=header_for(self.plan,self.window,self.sim,self.owner)

    def reject_sample(self,value,pattern):
        guard=c.WindowClock(self.plan,self.window,self.h)
        with self.assertRaisesRegex(ValueError,pattern):guard.accept('checkpoint',checkpoint(value))
        with self.assertRaisesRegex(ValueError,'TERMINAL'):guard.accept('checkpoint',checkpoint(self.sim.read()))

    def test_new_plan_version_and_exact_contract_required(self):
        validate_plan(self.plan)
        for schema,contract in ((c.PLAN_V2,'unknown'),('STARK_HL_RESEARCH_V2_PLAN_V1',c.CONTRACT)):
            p=copy.deepcopy(self.plan);p.update(schema=schema,clock_contract=contract)
            with self.subTest(schema=schema),self.assertRaises(ValueError):validate_plan(p)

    def test_old_plan_keeps_its_original_offline_schema(self):
        p=plan_fixture();validate_plan(p)
        with self.assertRaisesRegex(ValueError,'REQUIRES_CLOCK_PLAN_V2'):c.CampaignClock(p)

    def test_legacy_public_acquisition_refused_before_client_or_files(self):
        from research import run_hyperliquid_v2 as r
        p=plan_fixture();p['purpose']='EXPLORATORY'
        with patch.object(r,'load_plan',return_value=p),patch.object(r,'PublicMarketClient') as client:
            with self.assertRaisesRegex(ValueError,'REQUIRES_CLOCK_PLAN_V2'):asyncio.run(r.acquire('x','x','unused'))
            client.assert_not_called()

    def test_frozen_utc_start_cannot_be_reset_to_late_now(self):
        sim=VirtualClock(self.window['start_wall_ms']+1000);owner=c.CampaignClock(self.plan)
        with patch.object(c,'sample_clock',side_effect=sim.read):
            with self.assertRaisesRegex(ValueError,'START_MISSED'):asyncio.run(owner.begin(self.window))
            with self.assertRaisesRegex(ValueError,'TERMINAL'):owner.observe()

    def test_wide_sampling_uncertainty_refused(self):
        v=self.sim.read();v['monotonic_after_ns']+=c.SAMPLE_SPAN+1
        guard=c.WindowClock(self.plan,self.window,self.h);row=checkpoint(self.sim.read());row['clock_observation']=v
        with self.assertRaisesRegex(ValueError,'BRACKET_TOO_WIDE'):guard.accept('checkpoint',row)
        with self.assertRaisesRegex(ValueError,'TERMINAL'):guard.accept('checkpoint',checkpoint(self.sim.read()))

    def test_uncertainty_is_not_added_to_250ms_tolerance(self):
        a=sample(0,0,5*c.NS);b=sample(1000*c.NS,1248*c.NS,5*c.NS)
        with self.assertRaisesRegex(ValueError,'COHERENCE_EXCEEDED'):c.coherent(a,b)

    def test_wall_clock_forward_step_over_250ms(self):
        self.sim.advance(500*c.NS);self.sim.adjustment+=251*c.NS
        self.reject_sample(self.sim.read(),'DISCONTINUITY')

    def test_ntp_backward_step_and_wall_rollback(self):
        self.sim.advance(500*c.NS);self.sim.adjustment-=300*c.NS
        self.reject_sample(self.sim.read(),'DISCONTINUITY')

    def test_suspend_both_clocks_advance_but_live_gap_refused(self):
        self.sim.advance(c.LIVE_GAP+1)
        self.reject_sample(self.sim.read(),'UNOBSERVED_GAP')

    def test_suspend_wall_advances_while_monotonic_stops(self):
        self.sim.adjustment+=5000*c.NS
        self.reject_sample(self.sim.read(),'DISCONTINUITY')

    def test_monotonic_rollback_terminal(self):
        sequence=c.Sequence(self.sim.read())
        self.sim.advance(-1)
        with self.assertRaisesRegex(ValueError,'DISCONTINUITY'):sequence.observe(self.sim.read())
        with self.assertRaisesRegex(ValueError,'TERMINAL'):sequence.observe(self.sim.read())

    def test_gradual_in_window_drift_cannot_be_reanchored(self):
        guard=c.WindowClock(self.plan,self.window,self.h)
        for _ in range(2):
            self.sim.advance(500*c.NS);self.sim.adjustment+=100*c.NS
            guard.accept('checkpoint',checkpoint(self.sim.read()))
        self.sim.advance(500*c.NS);self.sim.adjustment+=100*c.NS
        with self.assertRaisesRegex(ValueError,'ANCHOR_COHERENCE_EXCEEDED'):guard.accept('checkpoint',checkpoint(self.sim.read()))

    def test_malformed_or_substituted_anchor_cannot_pass(self):
        for key in ('clock_domain_id','mono_ns','wall_ms'):
            h=copy.deepcopy(self.h);h['clock_anchor'][key]='other' if key=='clock_domain_id' else h['clock_anchor'][key]+1
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'ANCHOR_SUBSTITUTED'):c.WindowClock(self.plan,self.window,h)

    def test_descriptor_substitution_rehashed_still_binds_frozen_plan(self):
        h=copy.deepcopy(self.h);h['clock_discipline']['plan_sha256']='0'*64
        d=h['clock_discipline'];d['sha256']=digest({k:v for k,v in d.items() if k!='sha256'})
        with self.assertRaisesRegex(ValueError,'CONTRACT_OR_BINDING'):c.WindowClock(self.plan,self.window,h)

    def test_anchor_far_before_window_refused_even_with_matching_mapping(self):
        h=copy.deepcopy(self.h);d=h['clock_discipline'];d['anchor_index']=0
        d['preflight'].insert(0,sample(d['preflight'][0]['monotonic_before_ns']-2000*c.NS,d['preflight'][0]['wall_ns']-2000*c.NS))
        d['sha256']=digest({k:v for k,v in d.items() if k!='sha256'})
        with self.assertRaisesRegex(ValueError,'NOT_NEAR_START'):c.WindowClock(self.plan,self.window,h)

    def test_bus_fields_cannot_replace_original_paired_sample(self):
        value=checkpoint(self.sim.read());value['wall_ms']+=1
        with self.assertRaisesRegex(ValueError,'RECEIPT_SAMPLE_SUBSTITUTED'):c.WindowClock(self.plan,self.window,self.h).accept('checkpoint',value)

    def test_processing_cannot_precede_original_receipt(self):
        value=checkpoint(self.sim.read());value['processing_clock_observation']['monotonic_before_ns']-=1
        value['processing_clock_observation']['monotonic_after_ns']-=1
        with self.assertRaisesRegex(ValueError,'PROCESSING_SAMPLE_SUBSTITUTED'):c.WindowClock(self.plan,self.window,self.h).accept('checkpoint',value)

    def test_first_processing_wall_rollback_cannot_hide_between_sequences(self):
        self.sim.advance(500*c.NS);value=checkpoint(self.sim.read())
        value['processing_clock_observation']['wall_ns']-=c.NS;value['processing_wall_ms']-=1
        with self.assertRaisesRegex(ValueError,'PROCESSING_ORDER_OR_DISCONTINUITY'):
            c.WindowClock(self.plan,self.window,self.h).accept('checkpoint',value)

    def test_end_wall_rollback_cannot_hide_behind_later_monotonic_time(self):
        guard=c.WindowClock(self.plan,self.window,self.h)
        for _ in range(20):
            row=checkpoint(self.sim.read());row['processing_clock_observation']['wall_ns']+=2*c.NS;row['processing_wall_ms']+=2
            guard.accept('checkpoint',row);self.sim.advance(500*c.NS)
        row=checkpoint(self.sim.read());row['processing_clock_observation']['wall_ns']+=2*c.NS;row['processing_wall_ms']+=2
        guard.accept('checkpoint',row)
        end=self.sim.read();end['monotonic_before_ns']+=c.NS;end['monotonic_after_ns']+=c.NS
        with self.assertRaisesRegex(ValueError,'DISCONTINUITY'):guard.finish(end)

    def test_transport_cannot_arrive_after_bus_receipt(self):
        value=frame(self.sim.read());value['source_received_ms']+=1
        with self.assertRaisesRegex(ValueError,'TRANSPORT_AVAILABILITY'):c.WindowClock(self.plan,self.window,self.h).accept('frame',value)

    def test_transport_rollback_cannot_hide_behind_new_bus_timestamp(self):
        guard=c.WindowClock(self.plan,self.window,self.h);self.sim.advance(500*c.NS)
        first=frame(self.sim.read());guard.accept('frame',first);self.sim.advance(100*c.NS)
        second=frame(self.sim.read());second['source_received_ms']=first['source_received_ms']-1
        second['source_received_wall_ms']=first['source_received_wall_ms']-1
        with self.assertRaisesRegex(ValueError,'TRANSPORT_ROLLBACK'):guard.accept('frame',second)

    def test_record_after_frozen_utc_end_refused(self):
        value=self.sim.read();value['wall_ns']=(self.window['end_wall_ms']+1)*c.NS
        self.reject_sample(value,'OUTSIDE_FROZEN_WINDOW')

    def test_checkpoint_missing_at_start_refused_live(self):
        self.sim.advance(1001*c.NS)
        self.reject_sample(self.sim.read(),'ORDER_OR_SCHEDULE')

    def test_checkpoint_gap_cannot_pass_live_then_fail_replay(self):
        guard=c.WindowClock(self.plan,self.window,self.h);guard.accept('checkpoint',checkpoint(self.sim.read()))
        self.sim.advance(1001*c.NS)
        with self.assertRaisesRegex(ValueError,'ORDER_OR_SCHEDULE'):guard.accept('checkpoint',checkpoint(self.sim.read()))

    def test_end_barrier_needs_wall_and_monotonic_end(self):
        value=sample(self.h['end_ns'],(self.window['end_wall_ms']-1)*c.NS)
        with self.assertRaisesRegex(ValueError,'END_MISSED'):c.barrier(value,self.window,self.h['start_ns'],self.h['end_ns'],closing=True)

    def test_start_barrier_needs_wall_and_monotonic_start(self):
        value=sample(self.h['start_ns']-c.NS,self.window['start_wall_ms']*c.NS)
        with self.assertRaisesRegex(ValueError,'START_MISSED'):c.barrier(value,self.window,self.h['start_ns'],self.h['end_ns'])

    def test_header_preflight_discontinuity_cannot_be_rehashed_away(self):
        h=copy.deepcopy(self.h);d=h['clock_discipline'];d['preflight'][0]['wall_ns']-=300*c.NS
        d['sha256']=digest({k:v for k,v in d.items() if k!='sha256'})
        with self.assertRaisesRegex(ValueError,'DISCONTINUITY'):c.WindowClock(self.plan,self.window,h)

    def test_complete_journal_live_and_offline_checkpoint_exact(self):
        with tempfile.TemporaryDirectory() as d:
            records,state=record_window(Path(d),self.plan,self.window,self.h,self.sim,self.owner)
            _,_,rebuilt,_,_,deadlines=_replay_window(Path(d)/self.window['id'],self.plan,self.window,capture_source_manifest=code_manifest())
            self.assertEqual(digest(state.checkpoints.summary()),digest(rebuilt.checkpoints.summary()))
            self.assertEqual(deadlines,[r['monotonic_ns'] for k,r in records if k=='checkpoint'])
            self.assertEqual(rebuilt.events[0].timing.exchange_timestamp_ms,records[0][1]['data']['time'])
            self.assertEqual(rebuilt.clock_evidence['descriptor'],self.h['clock_discipline'])

    def test_new_clock_keeps_original_receipt_order_and_native_causal_quotes(self):
        from research.research_files.research_evidence import replay_symbol
        from research.research_files.hyperliquid_causal_markouts import diagnose_markouts
        state=ResearchChannels(self.plan);guard=c.WindowClock(self.plan,self.window,self.h)
        coin=self.plan['instruments'][0]['coin'];original=[]
        # Exchange quote precedes the trade; the future quote really arrives 1s later.
        for dt,kind in ((0,'bbo'),(10,'trade'),(1010,'bbo')):
            self.sim.advance((dt-(original[-1][0] if original else 0))*c.NS)
            value=frame(self.sim.read(),coin)
            if kind=='trade':
                value.update(channel='trades',data=[dict(coin=coin,time=value['received_wall_ms'],tid=1,side='A',px='99',sz='1')])
            original.append((dt,copy.deepcopy(value)))
            guard.accept('frame',value);state.frame(value)
        native=replay_symbol(state.events,coin,self.h['start_ns'],self.h['end_ns'],[],markout_clock_ns=True)['markouts']
        report=diagnose_markouts(state.events,coin,self.h['start_ns'],self.h['end_ns'],
            clock_anchor=self.h['clock_anchor'],clock_domain=self.plan['clock_domain_id'])
        one=next(r for r in report['rows'] if r['horizon_seconds']==1.)
        self.assertEqual(one['reason'],'VALID');self.assertEqual(one['entry']['source_ms'],original[0][1]['data']['time'])
        self.assertEqual(one['entry']['received_ns'],original[0][1]['received_ms']*c.NS)
        self.assertEqual(native[0]['post_fill_bps'],one['post_fill_bps'])

    def test_corrupted_checkpoint_resealed_journal_still_refused(self):
        def tamper(h,records):records[1][1]['rows'][0]['capabilities']['TICKER_READY']=False
        with tempfile.TemporaryDirectory() as d:
            record_window(Path(d),self.plan,self.window,self.h,self.sim,self.owner,mutate=tamper)
            with self.assertRaisesRegex(ValueError,'CHECKPOINT_DIFFERS'):_replay_window(Path(d)/self.window['id'],self.plan,self.window,capture_source_manifest=code_manifest())

    def test_substituted_clock_trace_resealed_journal_refused(self):
        def tamper(h,records):records[-1][1]['clock_seal']['trace_sha256']='0'*64
        with tempfile.TemporaryDirectory() as d:
            record_window(Path(d),self.plan,self.window,self.h,self.sim,self.owner,mutate=tamper)
            with self.assertRaisesRegex(ValueError,'SEAL_OR_COUNTS'):_replay_window(Path(d)/self.window['id'],self.plan,self.window,capture_source_manifest=code_manifest())

    def test_new_plan_cannot_reinterpret_old_header(self):
        h=copy.deepcopy(self.h);h['schema']='STARK_HL_RESEARCH_WINDOW_V1'
        with tempfile.TemporaryDirectory() as d:
            cap=HyperliquidRecording(Path(d)/'old',header=h);cap.close()
            with self.assertRaisesRegex(ValueError,'PLAN_SOURCE_OR_WINDOW'):_replay_window(Path(d)/'old',self.plan,self.window,capture_source_manifest=code_manifest())

    def test_idle_bridge_gap_rejected(self):
        sequence=c.Sequence(self.sim.read());self.sim.advance(c.IDLE_GAP+1)
        with self.assertRaisesRegex(ValueError,'UNOBSERVED_GAP'):sequence.observe(self.sim.read())

    def test_start_barrier_cannot_be_substituted_with_late_observation(self):
        h=copy.deepcopy(self.h);d=h['clock_discipline']
        d['preflight'][-1]['wall_ns']+=251*c.NS
        d['preflight'][-1]['monotonic_before_ns']+=251*c.NS;d['preflight'][-1]['monotonic_after_ns']+=251*c.NS
        d['sha256']=digest({k:v for k,v in d.items() if k!='sha256'})
        with self.assertRaisesRegex(ValueError,'START_MISSED'):c.WindowClock(self.plan,self.window,h)

    def test_live_fault_does_not_write_complete_recording(self):
        from research import run_hyperliquid_v2 as r
        class Client:
            def closed_candles(self,*args):return []
        class Worker:
            async def call(self,fn,*args,**kw):return fn(*args,**kw)
            def close(self):pass
        sim=VirtualClock(self.plan['created_wall_ms']);owner=c.CampaignClock(self.plan)
        async def feed(*args,**kw):
            sim.adjustment+=300*c.NS
            yield frame(sim.read(),self.plan['instruments'][0]['coin'])
        with tempfile.TemporaryDirectory() as d,patch.object(c,'sample_clock',side_effect=sim.read),patch.object(r,'sample_clock',side_effect=sim.read),patch.object(c.asyncio,'sleep',side_effect=sim.sleep),patch.object(r,'SerialWorker',Worker),patch.object(r,'public_frames',side_effect=feed),patch.object(r.time,'monotonic_ns',side_effect=lambda:sim.read()['monotonic_before_ns']),patch.object(r.time,'time_ns',side_effect=lambda:sim.read()['wall_ns']):
            with self.assertRaises(ExceptionGroup):asyncio.run(r._window(Path(d),self.plan,self.window,owner,Client()))
            path=Path(d)/self.window['id'];_,manifest=recording_info(path,allow_incomplete=True)
            self.assertEqual(manifest['status'],'UNAVAILABLE');self.assertTrue(owner.sequence.failed)
            self.assertFalse(any(k=='seal' for k,_ in iter_recording(path,manifest)))

    def test_live_runner_complete_replays_without_clock_reinterpretation(self):
        from research import run_hyperliquid_v2 as r
        class Client:
            def closed_candles(self,*args):return []
        class Worker:
            async def call(self,fn,*args,**kw):return fn(*args,**kw)
            def close(self):pass
        sim=VirtualClock(self.plan['created_wall_ms']);owner=c.CampaignClock(self.plan)
        async def feed(*args,**kw):yield frame(sim.read(),self.plan['instruments'][0]['coin'])
        with tempfile.TemporaryDirectory() as d,patch.object(c,'sample_clock',side_effect=sim.read),patch.object(r,'sample_clock',side_effect=sim.read),patch.object(c.asyncio,'sleep',side_effect=sim.sleep),patch.object(r,'SerialWorker',Worker),patch.object(r,'public_frames',side_effect=feed),patch.object(r.time,'monotonic_ns',side_effect=lambda:sim.read()['monotonic_before_ns']),patch.object(r.time,'time_ns',side_effect=lambda:sim.read()['wall_ns']):
            result=asyncio.run(r._window(Path(d),self.plan,self.window,owner,Client()))
            self.assertEqual(result['status'],'COMPLETE')
            _,_,state,_,_,_=_replay_window(Path(d)/self.window['id'],self.plan,self.window,capture_source_manifest=code_manifest())
            self.assertEqual(result['frames'],state.frames);self.assertEqual(result['events'],len(state.events))


class MultiWindowTests(unittest.TestCase):
    def test_three_600s_windows_two_utc_regimes_six_hours_slew_and_bridges(self):
        p=plan_v2(long=True);validate_plan(p)
        validation=copy.deepcopy(p);validation['purpose']='VALIDATION';validate_plan(validation)
        sim=VirtualClock(p['created_wall_ms'],ppm=22);owner=c.CampaignClock(p);anchors=[];chain=c.CampaignClockChain(p)
        with tempfile.TemporaryDirectory() as d,patch.object(c,'sample_clock',side_effect=sim.read),patch.object(c.asyncio,'sleep',side_effect=sim.sleep):
            for w in p['windows']:
                h=header_for(p,w,sim,owner);anchors.append(h['clock_anchor'])
                record_window(Path(d),p,w,h,sim,owner)
                _,_,state,_,_,_=_replay_window(Path(d)/w['id'],p,w,capture_source_manifest=code_manifest())
                chain.accept(dict(id=w['id'],clock_evidence=state.clock_evidence))
            result=build_campaign(d,p)
            self.assertEqual(result['failures'],[]);self.assertFalse(result['operational_use'])
            self.assertEqual(len({a['mono_ns']-a['wall_ms']*c.NS for a in anchors}),3)
            self.assertEqual({a['clock_domain_id'] for a in anchors},{p['clock_domain_id']})
            self.assertGreater(sim.elapsed*sim.ppm//1000000,400*c.NS)
            self.assertEqual(chain.index,3)
            # A rehashed, locally coherent independent campaign cannot replace a bridge.
            row=next(iter(result['windows'].values()))[1];bad=copy.deepcopy(row)
            bad['clock_evidence']['descriptor']['preflight'][0]['monotonic_before_ns']+=1
            isolated=c.CampaignClockChain(p);isolated.accept(next(iter(result['windows'].values()))[0])
            with self.assertRaisesRegex(ValueError,'BRIDGE_SUBSTITUTED'):isolated.accept(bad)
            self.assertFalse(any(s['state']=='RESEARCH_CANDIDATE' for s in result['shadow'].values()))

    def test_clock_contract_does_not_change_economics_thresholds_or_paper_profile(self):
        from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
        p=plan_fixture();modern=copy.deepcopy(p);modern.update(schema=c.PLAN_V2,clock_contract=c.CONTRACT)
        self.assertEqual(qualification_profile(p),qualification_profile(modern))
        for key in ('paper_config','economic_policy','research_limits','classification_registry'):
            self.assertEqual(p[key],modern[key])


if __name__=='__main__':unittest.main()
