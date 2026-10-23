"""Bounded per-window UTC clock evidence. No clock writes or exchange authority."""
import asyncio,hashlib,time
from copy import deepcopy

from common.research_encoding import digest,encoded
from common.checkpoint_timing import CheckpointTimingError
from common.source_clock import source_contract,RECEIPT_CAUSAL_CAPTURE
from market_data.market_files.mexc_feed_evidence import ReceiveClock,sample_receive_clock,clock_anomalies

PLAN_V2='STARK_HL_RESEARCH_V2_PLAN_V2'
HEADER_V2='STARK_HL_RESEARCH_WINDOW_V2'
HEADER_V3='STARK_HL_RESEARCH_WINDOW_V3'
END_CONTRACT='HL_INDEPENDENT_END_BARRIER_V1'
LIFECYCLE_SCHEMA='STARK_STREAM_END_LIFECYCLE_V1'
CONTRACT='HL_UTC_PER_WINDOW_CLOCK_V1'
NS=1000000
TOLERANCE=250*NS
SAMPLE_SPAN=5*NS
IDLE_GAP=12*1000000000
LIVE_GAP=3000000000
MAX_PREFLIGHT=10000
CHECKPOINT_EDGE_NS=1000000000  # Existing native first/last checkpoint contract.


def modern(plan):return plan.get('schema')==PLAN_V2


def payload(sample):
    return dict(wall_ns=sample.wall_ns,monotonic_before_ns=sample.monotonic_before_ns,monotonic_after_ns=sample.monotonic_after_ns)


def original(value):
    if type(value) is not dict or set(value)!={'wall_ns','monotonic_before_ns','monotonic_after_ns'}:
        raise ValueError('HL_CLOCK_SAMPLE_SHAPE')
    if any(type(v) is not int or v<0 for v in value.values()):raise ValueError('HL_CLOCK_SAMPLE_TYPE')
    sample=ReceiveClock(**value)
    if not 0<=sample.monotonic_after_ns-sample.monotonic_before_ns<=SAMPLE_SPAN:
        raise ValueError('HL_CLOCK_SAMPLE_BRACKET_TOO_WIDE')
    return sample


def sample_clock():
    sample=sample_receive_clock(wall_clock=time.time_ns,monotonic_clock=time.monotonic_ns)
    original(payload(sample))
    return payload(sample)


def point(value):
    s=original(value)
    return s.monotonic_before_ns//NS*NS,s.wall_ns//NS


def coherent(anchor,current):
    a,b=original(anchor),original(current)
    lower=b.wall_ns-a.wall_ns-(b.monotonic_after_ns-a.monotonic_before_ns)
    upper=b.wall_ns-a.wall_ns-(b.monotonic_before_ns-a.monotonic_after_ns)
    if min(lower,upper)<-TOLERANCE or max(lower,upper)>TOLERANCE:
        raise ValueError('HL_CLOCK_ANCHOR_COHERENCE_EXCEEDED')


class Sequence:
    def __init__(self,initial=None):self.previous=deepcopy(initial);self.failed=False

    def observe(self,value,*,gap=IDLE_GAP,anchor=None):
        if self.failed:raise ValueError('HL_CLOCK_DISCIPLINE_TERMINAL')
        try:
            current=original(value)
            if self.previous is not None:
                previous=original(self.previous)
                if clock_anomalies(previous,current,tolerance_ns=TOLERANCE):raise ValueError('HL_CLOCK_DISCONTINUITY_OR_ROLLBACK')
                coherent(self.previous,value)
                if current.monotonic_before_ns-previous.monotonic_after_ns>gap:
                    raise ValueError('HL_CLOCK_UNOBSERVED_GAP')
            if anchor is not None:coherent(anchor,value)
            self.previous=deepcopy(value)
        except (ValueError,TypeError,KeyError):
            self.failed=True;raise


def anchor_point(plan,value):
    ns,wall=point(value)
    return dict(clock_domain_id=plan['clock_domain_id'],mono_ns=ns,wall_ms=wall)


def bounds(window,anchor):
    start=anchor['mono_ns']+(window['start_wall_ms']-anchor['wall_ms'])*NS
    return start,start+(window['end_wall_ms']-window['start_wall_ms'])*NS


def barrier(value,window,start,end,*,closing=False):
    ns,wall=point(value);target_ns=end if closing else start
    target_wall=window['end_wall_ms'] if closing else window['start_wall_ms']
    if not 0<=wall-target_wall<=250 or not 0<=ns-target_ns<=TOLERANCE:
        raise ValueError('HL_FIXED_WINDOW_END_MISSED' if closing else 'FIXED_WINDOW_START_MISSED')


def verify_header(plan,window,header):
    contract=source_contract(plan)
    if ((contract==RECEIPT_CAUSAL_CAPTURE and header.get('source_time_contract')!=contract)
            or (contract!=RECEIPT_CAUSAL_CAPTURE and 'source_time_contract' in header)):
        raise ValueError('HL_SOURCE_TIME_HEADER_CONTRACT_DIFFERS')
    d=header.get('clock_discipline')
    if (not modern(plan) or plan.get('clock_contract')!=CONTRACT or header.get('schema') not in (HEADER_V2,HEADER_V3)
            or (header.get('schema')==HEADER_V3 and header.get('end_barrier_contract')!=END_CONTRACT)
            or (header.get('schema')==HEADER_V2 and 'end_barrier_contract' in header)
            or type(d) is not dict or set(d)!={'schema','contract','clock_domain_id','plan_sha256','window_sha256','preflight','anchor_index','sha256'}
            or d.get('schema')!='STARK_HL_WINDOW_CLOCK_EVIDENCE_V1' or d.get('contract')!=CONTRACT
            or d.get('clock_domain_id')!=plan['clock_domain_id'] or d.get('plan_sha256')!=digest(plan)
            or d.get('window_sha256')!=digest(window) or d.get('sha256')!=digest({k:v for k,v in d.items() if k!='sha256'})):
        raise ValueError('HL_WINDOW_CLOCK_CONTRACT_OR_BINDING')
    probes=d['preflight'];index=d['anchor_index']
    if type(probes) is not list or not 2<=len(probes)<=MAX_PREFLIGHT or type(index) is not int or not 0<=index<len(probes)-1:
        raise ValueError('HL_WINDOW_CLOCK_PREFLIGHT_ENVELOPE')
    sequence=Sequence()
    for value in probes:sequence.observe(value)
    anchor=probes[index]
    if not 0<window['start_wall_ms']*NS-original(anchor).wall_ns<=1000*NS:
        raise ValueError('HL_WINDOW_CLOCK_ANCHOR_NOT_NEAR_START')
    start,end=bounds(window,anchor_point(plan,anchor))
    if any(point(v)[0]>=start and point(v)[1]>=window['start_wall_ms'] for v in probes[:-1]):
        raise ValueError('HL_WINDOW_CLOCK_START_ALREADY_CROSSED')
    if original(probes[0]).wall_ns<plan['created_wall_ms']*NS:raise ValueError('HL_CLOCK_PREFLIGHT_PRECEDES_PLAN')
    if header.get('clock_anchor')!=anchor_point(plan,anchor):raise ValueError('HL_WINDOW_CLOCK_ANCHOR_SUBSTITUTED')
    start,end=bounds(window,header['clock_anchor'])
    if header.get('start_ns')!=start or header.get('end_ns')!=end:raise ValueError('HL_WINDOW_CLOCK_BOUNDARIES_SUBSTITUTED')
    barrier(probes[-1],window,start,end)
    coherent(anchor,probes[-1])
    return deepcopy(d)


class WindowClock:
    """Same original-sample checks in recording and replay, no in-window reanchor."""
    def __init__(self,plan,window,header):
        self.descriptor=verify_header(plan,window,header);self.window=window
        self.anchor=self.descriptor['preflight'][self.descriptor['anchor_index']]
        self.start,self.end=header['start_ns'],header['end_ns']
        self.bus=Sequence(self.descriptor['preflight'][-1]);self.processing=Sequence()
        self.hash=hashlib.sha256(encoded(self.descriptor));self.count=0;self.failed=False;self.transport=None
        self.last_checkpoint=None;self.checkpoint_gap=2*plan['research_limits']['sample_ms']*NS
        self.independent_end=header['schema']==HEADER_V3
        self.counts=dict(frame=0,checkpoint=0)
        self.queue_capacity=plan['research_limits']['queue_size']
        self.finished=False

    def accept(self,kind,value):
        if self.failed or self.finished:raise ValueError('HL_CLOCK_DISCIPLINE_TERMINAL')
        try:self._accept(kind,value)
        except BaseException:
            self.failed=True;raise

    def _accept(self,kind,value):
        if kind not in ('frame','checkpoint'):raise ValueError('HL_CLOCK_UNDECLARED_RECORD')
        observed=value['clock_observation'];ns,wall=point(observed)
        actual=(value['received_ms']*NS,value['received_wall_ms']) if kind=='frame' else (value['monotonic_ns'],value['wall_ms'])
        if actual!=(ns,wall):raise ValueError('HL_CLOCK_RECEIPT_SAMPLE_SUBSTITUTED')
        if not self.start<=ns<=self.end or not self.window['start_wall_ms']<=wall<=self.window['end_wall_ms']:
            raise ValueError('HL_CLOCK_RECORD_OUTSIDE_FROZEN_WINDOW')
        self.bus.observe(observed,gap=LIVE_GAP,anchor=self.anchor)
        if kind=='checkpoint':
            if self.last_checkpoint is None and ns-self.start>CHECKPOINT_EDGE_NS:
                raise CheckpointTimingError('HL_CHECKPOINT_ORDER_OR_SCHEDULE',phase='FIRST_CHECKPOINT',
                    start_ns=self.start,observed_ns=ns,previous_ns=None,limit_ns=CHECKPOINT_EDGE_NS)
            if self.last_checkpoint is not None and not 0<ns-self.last_checkpoint<=self.checkpoint_gap:
                raise CheckpointTimingError('HL_CHECKPOINT_ORDER_OR_SCHEDULE',
                    phase='CHECKPOINT_ORDER' if ns<=self.last_checkpoint else 'CHECKPOINT_GAP',
                    start_ns=self.start,observed_ns=ns,previous_ns=self.last_checkpoint,limit_ns=self.checkpoint_gap)
            self.last_checkpoint=ns
        processed=value['processing_clock_observation'];pn,pw=point(processed)
        if (pn//NS,pw)!=(value['processing_ms'],value['processing_wall_ms']) or original(processed).monotonic_before_ns<original(observed).monotonic_after_ns:
            raise ValueError('HL_CLOCK_PROCESSING_SAMPLE_SUBSTITUTED')
        if clock_anomalies(original(observed),original(processed),tolerance_ns=TOLERANCE):
            raise ValueError('HL_CLOCK_PROCESSING_ORDER_OR_DISCONTINUITY')
        coherent(observed,processed)
        self.processing.observe(processed,gap=IDLE_GAP,anchor=self.anchor)
        if kind=='frame':
            if any(type(value[k]) is not int for k in ('source_received_ms','source_received_wall_ms')):
                raise ValueError('HL_CLOCK_TRANSPORT_SAMPLE_TYPE')
            sn,sw=value['source_received_ms']*NS,value['source_received_wall_ms']
            if sn>ns or sw>wall or sn<self.start or sw<self.window['start_wall_ms']:
                raise ValueError('HL_CLOCK_TRANSPORT_AVAILABILITY_DIFFERS')
            projected=point(self.anchor)[1]+(sn-point(self.anchor)[0])//NS
            if abs(sw-projected)>250:raise ValueError('HL_CLOCK_TRANSPORT_DOMAINS_DIVERGED')
            if self.transport is not None and (sn<self.transport[0] or sw<self.transport[1]):
                raise ValueError('HL_CLOCK_TRANSPORT_ROLLBACK')
            self.transport=(sn,sw)
        self.hash.update(encoded(dict(kind=kind,clock_observation=observed,processing_clock_observation=processed)))
        self.count+=1
        self.counts[kind]+=1

    def finish(self,value,*,finalized=None,lifecycle=None):
        if self.failed or self.finished:raise ValueError('HL_CLOCK_DISCIPLINE_TERMINAL')
        try:
            result=self._finish(value,finalized=finalized,lifecycle=lifecycle)
            self.finished=True
            return result
        except BaseException:
            self.failed=True;raise

    def _finish(self,value,*,finalized=None,lifecycle=None):
        if self.last_checkpoint is None or self.end-self.last_checkpoint>CHECKPOINT_EDGE_NS:
            raise CheckpointTimingError('HL_CHECKPOINT_SCHEDULE_INCOMPLETE',
                phase='MISSING_CHECKPOINT' if self.last_checkpoint is None else 'FINAL_CHECKPOINT',
                start_ns=self.start,observed_ns=self.end,previous_ns=self.last_checkpoint,limit_ns=CHECKPOINT_EDGE_NS)
        self.bus.observe(value,gap=LIVE_GAP,anchor=self.anchor)
        if self.independent_end:
            barrier(value,self.window,self.start,self.end,closing=True)
            return self._finish_independent(value,finalized,lifecycle)
        if finalized is not None or lifecycle is not None:raise ValueError('HL_LEGACY_CLOCK_SEAL_CONTRACT')
        if self.processing.previous is not None and original(value).monotonic_before_ns<original(self.processing.previous).monotonic_after_ns:
            raise ValueError('HL_CLOCK_END_PRECEDES_PROCESSING')
        self.processing.observe(value,gap=IDLE_GAP,anchor=self.anchor)
        barrier(value,self.window,self.start,self.end,closing=True)
        return dict(schema='STARK_HL_WINDOW_CLOCK_SEAL_V1',end_observation=deepcopy(value),
            observations=self.count,trace_sha256=self.hash.hexdigest())

    def _finish_independent(self,value,finalized,lifecycle):
        """Receipt sequence ends at the barrier; processing may finish afterward."""
        end_sample=original(value);final=original(finalized)
        if final.monotonic_before_ns<end_sample.monotonic_after_ns:raise ValueError('HL_FINALIZATION_PRECEDES_END')
        if self.processing.previous is not None and final.monotonic_before_ns<original(self.processing.previous).monotonic_after_ns:
            raise ValueError('HL_CLOCK_END_PRECEDES_PROCESSING')
        Sequence(value).observe(finalized,gap=IDLE_GAP,anchor=self.anchor)
        last_processing=deepcopy(self.processing.previous)
        self.processing.observe(finalized,gap=IDLE_GAP,anchor=self.anchor)
        keys={'schema','deadline_ns','deadline_wall_ms','end_observation','monotonic_lateness_ns','wall_lateness_ms',
            'timekeeper_scheduling_delay_ns','producer_stop_requested_ns','feed_completed_ns','checkpoints_completed_ns',
            'producers_completed_ns','queue_drain_completed_ns','last_event_persisted_ns','finalization_started_ns',
            'queue_depth_at_end','max_queue_depth','queue_capacity','frames_published','checkpoints_published','records_persisted'}
        if type(lifecycle) is not dict or set(lifecycle)!=keys or lifecycle['schema']!=LIFECYCLE_SCHEMA:
            raise ValueError('HL_END_LIFECYCLE_SHAPE')
        numeric=keys-{'schema','end_observation'}
        if any(type(lifecycle[k]) is not int or lifecycle[k]<0 for k in numeric):raise ValueError('HL_END_LIFECYCLE_TYPE')
        n,w=point(value)
        expected=dict(deadline_ns=self.end,deadline_wall_ms=self.window['end_wall_ms'],end_observation=value,
            monotonic_lateness_ns=n-self.end,wall_lateness_ms=w-self.window['end_wall_ms'],
            timekeeper_scheduling_delay_ns=end_sample.monotonic_before_ns-self.end,
            frames_published=self.counts['frame'],checkpoints_published=self.counts['checkpoint'],records_persisted=self.count)
        if any(lifecycle[k]!=v for k,v in expected.items()):raise ValueError('HL_END_LIFECYCLE_BINDING_OR_COUNTS')
        l=lifecycle
        if (l['queue_capacity']!=self.queue_capacity or not 0<=l['queue_depth_at_end']<=l['max_queue_depth']<=l['queue_capacity']
                or l['producer_stop_requested_ns']<end_sample.monotonic_after_ns
                or max(l['feed_completed_ns'],l['checkpoints_completed_ns'])>l['producers_completed_ns']
                or max(l['producers_completed_ns'],l['last_event_persisted_ns'])>l['queue_drain_completed_ns']
                or l['queue_drain_completed_ns']>l['finalization_started_ns']
                or l['finalization_started_ns']>final.monotonic_before_ns
                or l['producer_stop_requested_ns']>final.monotonic_before_ns
                or (last_processing is not None and l['last_event_persisted_ns']<original(last_processing).monotonic_after_ns)):
            raise ValueError('HL_END_LIFECYCLE_ORDER_OR_RESOURCE')
        return dict(schema='STARK_HL_WINDOW_CLOCK_SEAL_V2',end_observation=deepcopy(value),
            finalized_observation=deepcopy(finalized),lifecycle=deepcopy(lifecycle),observations=self.count,trace_sha256=self.hash.hexdigest())


class CampaignClock:
    """One campaign identity, continuously checked idle bridges and local windows."""
    def __init__(self,plan):
        if not modern(plan) or plan.get('clock_contract')!=CONTRACT:raise ValueError('HL_ACQUISITION_REQUIRES_CLOCK_PLAN_V2')
        self.plan=plan;self.sequence=Sequence();self.preflight=[];self.active=None

    def observe(self):
        if self.sequence.failed:raise ValueError('HL_CLOCK_DISCIPLINE_TERMINAL')
        try:
            value=sample_clock()
            self.sequence.observe(value,gap=LIVE_GAP if self.active else IDLE_GAP,anchor=self.active)
            if self.active is None:
                if len(self.preflight)>=MAX_PREFLIGHT:raise ValueError('HL_CLOCK_PREFLIGHT_BUDGET')
                self.preflight.append(value)
            return value
        except BaseException as error:
            if 'value' in locals():error.clock_observation=deepcopy(value)
            self.sequence.failed=True;raise

    async def checked_call(self,fn,*args):
        """Observe idle continuity even while a public REST worker is blocked."""
        return await self.checked_await(asyncio.to_thread(fn,*args))

    async def checked_await(self,operation):
        """Monitor any asynchronous preparation, including an owner-thread job."""
        task=asyncio.ensure_future(operation)
        try:
            self.observe()
            while not task.done():
                await asyncio.wait({task},timeout=10)
                self.observe()
            return task.result()
        finally:
            if not task.done():task.cancel()

    async def wait_wall(self,target):
        while True:
            value=self.observe();remaining=target-original(value).wall_ns
            if remaining<=0:return value
            await asyncio.sleep(min(10,remaining/1000000000))

    async def begin(self,window):
        try:return await self._begin(window)
        except BaseException:
            self.sequence.failed=True;raise

    async def _begin(self,window):
        await self.wait_wall(window['start_wall_ms']*NS-500*NS)
        anchor=self.preflight[-1];index=len(self.preflight)-1
        if not 0<window['start_wall_ms']*NS-original(anchor).wall_ns<=1000*NS:raise ValueError('FIXED_WINDOW_START_MISSED')
        start,end=bounds(window,anchor_point(self.plan,anchor))
        while True:
            value=self.observe();ns,wall=point(value)
            if wall>=window['start_wall_ms'] and ns>=start:break
            await asyncio.sleep(min(.01,max(.001,(window['start_wall_ms']-wall)/1000)))
        d=dict(schema='STARK_HL_WINDOW_CLOCK_EVIDENCE_V1',contract=CONTRACT,clock_domain_id=self.plan['clock_domain_id'],
            plan_sha256=digest(self.plan),window_sha256=digest(window),preflight=deepcopy(self.preflight),anchor_index=index)
        d['sha256']=digest(d)
        header=dict(schema=HEADER_V2,clock_discipline=d,clock_anchor=anchor_point(self.plan,anchor),start_ns=start,end_ns=end)
        if source_contract(self.plan)==RECEIPT_CAUSAL_CAPTURE:header['source_time_contract']=RECEIPT_CAUSAL_CAPTURE
        verify_header(self.plan,window,header)
        self.active=anchor
        return header

    async def close(self,window,start,end):
        try:return await self._close(window,start,end)
        except BaseException:
            self.sequence.failed=True;raise

    async def _close(self,window,start,end):
        while True:
            value=self.observe();ns,wall=point(value)
            if ns>=end and wall>=window['end_wall_ms']:break
            await asyncio.sleep(.001)
        barrier(value,window,start,end,closing=True)
        self.active=None;self.preflight=[deepcopy(value)]
        return value

    async def observe_end(self,window,start,end,wakeup,lifecycle,stop):
        """Independent asyncio authority. The timeout does not await any producer/writer.

        Pulses allow prompt clock checks; the real deadline timeout also works on
        a quiet feed. Blocking this event loop still causes a genuine refusal.
        """
        while True:
            wakeup.clear()
            value=self.observe();ns,wall=point(value)
            if ns>=end and wall>=window['end_wall_ms']:
                lifecycle.update(end_observation=deepcopy(value),monotonic_lateness_ns=ns-end,
                    wall_lateness_ms=wall-window['end_wall_ms'],
                    timekeeper_scheduling_delay_ns=original(value).monotonic_before_ns-end,
                    producer_stop_requested_ns=time.monotonic_ns())
                stop.set()
                barrier(value,window,start,end,closing=True)
                return value
            mono_remaining=end-ns;wall_remaining=(window['end_wall_ms']-wall)*NS
            # Wake at the first boundary, then wait for the still-positive one.
            # A completed domain must not force a 1ms loop during permitted slew.
            remaining_ns=min(mono_remaining,wall_remaining) if min(mono_remaining,wall_remaining)>0 else max(mono_remaining,wall_remaining)
            remaining=max(.001,remaining_ns/1e9)
            try:await asyncio.wait_for(wakeup.wait(),min(LIVE_GAP/2e9,remaining))
            except asyncio.TimeoutError:pass

    def release(self,finalized):
        """Continue the next idle bridge from the actual post-drain observation."""
        # Already accepted by observe(): replaying a nonzero sampling bracket as
        # a second observation would falsely report overlapping/rolled-back time.
        if self.sequence.failed or self.sequence.previous!=finalized:
            raise ValueError('HL_CLOCK_FINALIZATION_SAMPLE_SUBSTITUTED')
        self.active=None;self.preflight=[deepcopy(finalized)]


class CampaignClockChain:
    def __init__(self,plan):self.plan=plan;self.index=0;self.previous_end=None

    def accept(self,row):
        if not modern(self.plan):return
        expected=self.plan['windows'][self.index]
        if row['id']!=expected['id']:raise ValueError('HL_CAMPAIGN_CLOCK_CHAIN_INCOMPLETE')
        clock=row['clock_evidence'];d=clock['descriptor']
        if self.previous_end is not None and d['preflight'][0]!=self.previous_end:
            raise ValueError('HL_CAMPAIGN_CLOCK_BRIDGE_SUBSTITUTED')
        self.previous_end=deepcopy(clock.get('finalized_observation',clock['end_observation']));self.index+=1
