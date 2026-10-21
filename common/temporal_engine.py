"""Venue-independent, causal, bounded multi-horizon observations. No I/O or orders."""
from dataclasses import dataclass,asdict
from bisect import bisect_left,bisect_right
from math import isfinite
from collections import deque
import hashlib
from common.research_encoding import digest,encoded
from common.temporal_config import TemporalConfig,integer,MAX_NS
from common.temporal_cadence import CadenceEstimator


@dataclass(frozen=True,slots=True)
class ObservationEvent:
    venue:str
    instrument:str
    channel:str
    identity:str
    kind:str
    received_ns:int
    clock_domain:str
    source_ns:int|None=None
    received_wall_ns:int|None=None
    processing_ns:int|None=None
    bid:float|None=None
    ask:float|None=None
    price:float|None=None
    side:str|None=None
    origin:str='NORMALIZED_OBSERVATION'
    source_clock:str='EXCHANGE_EPOCH'

    def __post_init__(self):
        for name in ('venue','instrument','channel','identity','clock_domain','origin','source_clock'):
            if type(getattr(self,name)) is not str or not 0<len(getattr(self,name))<=256:raise ValueError('explicit bounded identity/provenance required: '+name)
        if self.kind not in ('QUOTE','REFERENCE','GAP','DISCONNECTED','CONNECTED'):raise ValueError('unknown observation kind')
        integer(self.received_ns,'received ns')
        for name in ('source_ns','received_wall_ns','processing_ns'):
            if getattr(self,name) is not None:integer(getattr(self,name),name)
        if self.processing_ns is not None and self.processing_ns<self.received_ns:raise ValueError('processing precedes receipt')
        if self.kind in ('QUOTE','REFERENCE') and self.source_ns is None:raise ValueError('source timestamp required')
        for name in ('bid','ask','price'):
            value=getattr(self,name)
            if value is not None:
                try:valid=type(value) in (float,int) and isfinite(value) and value>0
                except OverflowError:valid=False
                if not valid:raise ValueError('positive finite representable price required')
        if self.kind=='QUOTE' and (self.bid is None or self.ask is None or self.bid>self.ask):raise ValueError('valid two-sided quote required')
        if self.kind=='REFERENCE' and (self.price is None or self.side not in ('BID','ASK')):raise ValueError('reference price/side required')

    @property
    def available_ns(self):return self.received_ns if self.processing_ns is None else self.processing_ns

    @property
    def key(self):return (self.venue,self.instrument,self.channel)

    @property
    def mid(self):return self.bid+(self.ask-self.bid)/2


def _point(event):
    return dict(identity=event.identity,channel=event.channel,source_ns=event.source_ns,
        received_ns=event.received_ns,processing_ns=event.processing_ns,known_at_ns=event.available_ns,
        received_wall_ns=event.received_wall_ns,source_age_at_receipt_ns=(
            None if event.received_wall_ns is None else event.received_wall_ns-event.source_ns),
        source_clock=event.source_clock,clock_domain=event.clock_domain,origin=event.origin,mid=event.mid)


def _bps(price,mid,side):
    value=((mid-price) if side=='BID' else (price-mid))*(10000/price)
    return value if isfinite(value) else None


def build_observation(reference,future,*,horizon,config,config_sha,statistics_sha,end_ns,final_epoch):
    event=reference['event'];entry=reference['entry']
    if event.received_ns>MAX_NS-horizon:raise ValueError('TEMPORAL_TARGET_OVERFLOW')
    target=event.received_ns+horizon;lag=None if future is None else future.received_ns-target
    cap=config.first_observed_max_wait_ns if config.estimand=='FIRST_OBSERVED_AFTER_HORIZON' else reference['lag_limit_ns']
    status='VALID';reason='OBSERVED_WITHIN_DECLARED_CONTRACT'
    if target>end_ns:status='CENSORED';reason='TARGET_AFTER_FIXED_WINDOW_END'
    elif reference['reference_reason'] is not None:status='UNAVAILABLE';reason=reference['reference_reason']
    elif reference['lag_limit_ns'] is None:status='UNAVAILABLE';reason=reference['policy_status']
    elif future is None:
        status='MISSING';reason='GAP_INVALIDATED_JOIN' if final_epoch!=reference['epoch'] else 'NO_FUTURE_OBSERVATION'
    elif lag>cap:status='MISSING';reason='FIRST_FUTURE_AFTER_DECLARED_LAG_BUDGET'
    elif entry is None:status='MISSING';reason='NO_CAUSAL_ENTRY_WITHIN_DECLARED_AGE'
    gross=_bps(event.price,future.mid,event.side) if future is not None and target<=end_ns and cap is not None and lag<=cap else None
    edge=_bps(event.price,entry.mid,event.side) if entry is not None else None
    post=gross-edge if status=='VALID' and gross is not None and edge is not None else None
    if status=='VALID' and (post is None or not isfinite(post)):
        status='UNAVAILABLE';reason='NUMERIC_RANGE_NOT_REPRESENTABLE';post=None
    row=dict(schema='STARK_TEMPORAL_OBSERVATION_V1',configuration_sha256=config_sha,
        estimand=config.estimand,profile_id=config.profile_id,venue=event.venue,instrument=event.instrument,
        channel=event.channel,reference_id=event.identity,side=event.side,reference_source_ns=event.source_ns,
        reference_price=event.price,reference_origin=event.origin,reference_source_clock=event.source_clock,
        reference_received_wall_ns=event.received_wall_ns,
        reference_received_ns=event.received_ns,reference_processing_ns=event.processing_ns,
        reference_known_at_ns=event.available_ns,horizon_ns=horizon,target_ns=target,
        observation=None if future is None or target>end_ns else _point(future),
        entry=None if entry is None else _point(entry),entry_age_ns=reference['entry_age_ns'],
        actual_horizon_ns=None if future is None or target>end_ns else future.received_ns-event.received_ns,
        lag_ns=lag if target<=end_ns else None,known_at_ns=None if status!='VALID' else future.available_ns,
        effective_entry_max_age_ns=reference['entry_limit_ns'],effective_max_lag_ns=cap,
        policy_id=reference['policy_id'],policy_status=reference['policy_status'],epoch=reference['epoch'],
        status=status,reason=reason,gross_bps=gross,entry_edge_bps=edge,post_fill_bps=post,
        statistical_profile_sha256=statistics_sha,operational_use=False)
    return row


class TemporalObservationEngine:
    def __init__(self,config=TemporalConfig()):
        if not isinstance(config,TemporalConfig):raise ValueError('typed frozen configuration required')
        self.config=config

    def run(self,events,*,start_ns,end_ns):
        """Input must preserve receive/application order; ties preserve iterable order.

        Reference and quote use the same declared logical observation channel.
        An adapter may merge actual sources into that channel, keeping origin.
        Each decision is frozen during this forward scan, before future lookup.
        """
        integer(start_ns,'window start');integer(end_ns,'window end',start_ns+1)
        config=self.config;config_sha=config.sha256;statistics_sha=digest(asdict(config.statistics))
        seen={};states={};quote_groups={};references=[];policy_table={};counts={}
        last_receive=-1;last_available=-1;domain=None;event_count=0;input_hash=hashlib.sha256()
        def count(name):counts[name]=counts.get(name,0)+1
        for event in events:
            if not isinstance(event,ObservationEvent):raise ValueError('normalized immutable observation event required')
            event_count+=1
            input_hash.update(encoded(asdict(event)))
            if event_count>config.max_events:raise ValueError('TEMPORAL_EVENT_BUDGET')
            if event.received_ns<last_receive or event.available_ns<last_available:raise ValueError('TEMPORAL_RECEIVE_OR_PROCESSING_ROLLBACK')
            last_receive,last_available=event.received_ns,event.available_ns
            if domain is None:domain=event.clock_domain
            if domain!=event.clock_domain:raise ValueError('TEMPORAL_CLOCK_DOMAIN_MISMATCH')
            # Strict validation also covers an out-of-window suffix; it never adapts earlier decisions.
            if event.received_ns>end_ns or event.available_ns>end_ns:count('AFTER_WINDOW');continue
            key=event.key
            if key not in states:
                if len(states)>=config.max_streams:raise ValueError('TEMPORAL_STREAM_BUDGET')
                states[key]=dict(epoch=0,connected=True,cadence=CadenceEstimator(config.cadence),
                    quotes=[],sources=[],availability=[],pending=deque(),source_clock=event.source_clock,last_source=-1,gaps=[])
            state=states[key]
            if state['source_clock']!=event.source_clock:raise ValueError('TEMPORAL_SOURCE_CLOCK_MISMATCH')
            while state['pending'] and state['pending'][0].available_ns<=event.received_ns:
                observed=state['pending'].popleft()
                state['cadence'].observe(observed.received_ns,known_at_ns=observed.available_ns,
                    source_delay_ns=None if observed.received_wall_ns is None else observed.received_wall_ns-observed.source_ns)
            identity=(*key,event.kind,event.identity)
            signature=asdict(event);signature.pop('received_ns');signature.pop('received_wall_ns');signature.pop('processing_ns')
            fingerprint=digest(signature)
            if identity in seen:
                if seen[identity]!=fingerprint:raise ValueError('TEMPORAL_CONFLICTING_EVENT_IDENTITY')
                count('DUPLICATE');continue
            seen[identity]=fingerprint
            if event.kind in ('GAP','DISCONNECTED','CONNECTED'):
                state['gaps'].append(event.received_ns);state['epoch']+=1
                state['connected']=event.kind!='DISCONNECTED';state['quotes']=[];state['sources']=[];state['last_source']=-1
                state['availability']=[];state['pending'].clear()
                state['cadence'].reset();count(event.kind);continue
            reference_reason=None if state['connected'] else 'STREAM_DISCONNECTED'
            if event.received_wall_ns is not None:
                age=event.received_wall_ns-event.source_ns
                if age < -config.clock_tolerance_ns or age>config.source_freshness_ns:reference_reason='SOURCE_NOT_FRESH'
            group=(*key,state['epoch'])
            if event.kind=='QUOTE':
                if reference_reason is not None:count(reference_reason);continue
                if event.source_ns<state['last_source']:count('SOURCE_QUOTE_ROLLBACK');continue
                if event.source_ns==state['last_source'] and state['quotes']:
                    prior=state['quotes'][-1]
                    if (prior.bid,prior.ask)!=(event.bid,event.ask):raise ValueError('TEMPORAL_SAME_SOURCE_QUOTE_CONFLICT')
                    count('DUPLICATE_SOURCE_QUOTE');continue
                state['last_source']=event.source_ns;state['quotes'].append(event);state['sources'].append(event.source_ns)
                state['availability'].append(event.available_ns);state['pending'].append(event)
                quote_groups.setdefault(group,[]).append(event);count('QUOTES');continue
            if event.received_ns<start_ns:count('PRE_WINDOW_REFERENCE');continue
            if len(references)>=config.max_references or (len(references)+1)*len(config.horizons_ns)>config.max_results:
                raise ValueError('TEMPORAL_REFERENCE_OR_RESULT_BUDGET')
            entry_limit=config.entry_max_age_ns;lag_limit=config.future_max_lag_ns;policy_status='FIXED_PREREGISTERED'
            if config.estimand=='ADAPTIVE_TOLERANCE':
                snapshot=state['cadence'].snapshot(event.received_ns)
                snapshot['estimator_parameters']=asdict(config.cadence)
                policy_id=digest(snapshot);policy_table.setdefault(policy_id,snapshot)
                entry_limit=snapshot['entry_max_age_ns'];lag_limit=snapshot['future_max_lag_ns'];policy_status=snapshot['status']
            else:policy_id=None
            quotes=state['quotes'];entry=None;entry_age=None
            if quotes:
                if config.entry_age_clock=='SOURCE':
                    i=(bisect_left(state['sources'],event.source_ns) if config.strict_source_before else bisect_right(state['sources'],event.source_ns))-1
                else:i=len(quotes)-1
                i=min(i,bisect_right(state['availability'],event.received_ns)-1)
                if i>=0:
                    candidate=quotes[i]
                    age=event.source_ns-candidate.source_ns if config.entry_age_clock=='SOURCE' else event.received_ns-candidate.received_ns
                    if (0<=age and candidate.available_ns<=event.received_ns and entry_limit is not None and age<=entry_limit
                            and (not config.strict_source_before or candidate.source_ns<event.source_ns)):
                        entry=candidate;entry_age=age
            references.append(dict(event=event,epoch=state['epoch'],group=group,entry=entry,entry_age_ns=entry_age,
                entry_limit_ns=entry_limit,lag_limit_ns=lag_limit,policy_id=policy_id,policy_status=policy_status))
            references[-1]['reference_reason']=reference_reason
            count('REFERENCES')
        # One immutable time index per stream/epoch; no future observation affects a frozen policy.
        times={group:[q.received_ns for q in quotes] for group,quotes in quote_groups.items()}
        results=[];output_bytes=0
        for reference in references:
            event=reference['event'];entry=reference['entry'];quotes=quote_groups.get(reference['group'],[]);ticks=times.get(reference['group'],[])
            for horizon in config.horizons_ns:
                if event.received_ns>MAX_NS-horizon:raise ValueError('TEMPORAL_TARGET_OVERFLOW')
                target=event.received_ns+horizon;i=bisect_left(ticks,target)
                future=quotes[i] if i<len(quotes) else None;lag=None if future is None else future.received_ns-target
                row=build_observation(reference,future,horizon=horizon,config=config,config_sha=config_sha,
                    statistics_sha=statistics_sha,end_ns=end_ns,final_epoch=states[event.key]['epoch'])
                output_bytes+=len(encoded(row))
                if output_bytes>config.max_output_bytes:raise ValueError('TEMPORAL_OUTPUT_BYTE_BUDGET')
                results.append(row)
        report=dict(schema='STARK_TEMPORAL_REPORT_V1',configuration=config.payload(),configuration_sha256=config_sha,
            start_ns=start_ns,end_ns=end_ns,clock_domain=domain,input_event_count=event_count,
            normalized_input_sha256=input_hash.hexdigest(),counts=counts,policies=policy_table,results=results,
            operational_use=False,economic_edge='NOT_DEMONSTRATED',transport_continuity='ONLY_EXPLICIT_NORMALIZED_HEALTH_EVENTS')
        if len(encoded(report))>config.max_output_bytes:raise ValueError('TEMPORAL_REPORT_BYTE_BUDGET')
        return report
