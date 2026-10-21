"""Incremental temporal processing with externally supplied indexed history.

Only per-stream bounded cadence/state is retained here. The caller owns storage
and an incremental sink; collecting the sink into a list forfeits bounded RAM.
"""
from dataclasses import asdict
import hashlib
from common.temporal_config import TemporalConfig,integer,MAX_NS
from common.temporal_cadence import CadenceEstimator
from common.temporal_engine import ObservationEvent,build_observation
from common.research_encoding import encoded,digest


def process_observations(events,*,config,index,emit,start_ns,end_ns):
    if not isinstance(config,TemporalConfig):raise ValueError('typed frozen temporal config required')
    integer(start_ns,'window start');integer(end_ns,'window end',start_ns+1)
    states={};counts={};last_receive=-1;last_available=-1;domain=None;event_count=0;references=0;results=0
    config_sha=config.sha256;statistics_sha=digest(asdict(config.statistics));input_hash=hashlib.sha256()
    def count(name):counts[name]=counts.get(name,0)+1
    def output(reference,future,horizon,final_epoch):
        nonlocal results
        row=build_observation(reference,future,horizon=horizon,config=config,config_sha=config_sha,
            statistics_sha=statistics_sha,end_ns=end_ns,final_epoch=final_epoch)
        emit(dict(type='OBSERVATION',value=row));results+=1
    for event in events:
        if not isinstance(event,ObservationEvent):raise ValueError('normalized immutable event required')
        event_count+=1
        if event_count>config.max_events:raise ValueError('TEMPORAL_EVENT_BUDGET')
        payload=asdict(event);input_hash.update(encoded(payload))
        if event.received_ns<last_receive or event.available_ns<last_available:raise ValueError('TEMPORAL_RECEIVE_OR_PROCESSING_ROLLBACK')
        last_receive,last_available=event.received_ns,event.available_ns
        if domain is None:domain=event.clock_domain
        if event.clock_domain!=domain:raise ValueError('TEMPORAL_CLOCK_DOMAIN_MISMATCH')
        if event.received_ns>end_ns or event.available_ns>end_ns:count('AFTER_WINDOW');continue
        key=event.key
        if key not in states:
            if len(states)>=config.max_streams:raise ValueError('TEMPORAL_STREAM_BUDGET')
            states[key]=dict(epoch=0,connected=True,cadence=CadenceEstimator(config.cadence),cursor=0,
                source_clock=event.source_clock,last_source=-1,terms=None)
        state=states[key]
        if event.source_clock!=state['source_clock']:raise ValueError('TEMPORAL_SOURCE_CLOCK_MISMATCH')
        for seq,q in index.cadence(key,state['epoch'],state['cursor'],event.received_ns):
            state['cadence'].observe(q.received_ns,known_at_ns=q.available_ns,
                source_delay_ns=None if q.received_wall_ns is None else q.received_wall_ns-q.source_ns)
            state['cursor']=seq
        signature=dict(payload)
        for name in ('received_ns','received_wall_ns','processing_ns'):signature.pop(name)
        identity=index.identity((*key,event.kind,event.identity),digest(signature))
        if identity=='CONFLICT':raise ValueError('TEMPORAL_CONFLICTING_EVENT_IDENTITY')
        if identity=='DUPLICATE':count('DUPLICATE');continue
        if event.kind in ('GAP','DISCONNECTED','CONNECTED'):
            old_epoch=state['epoch'];state['epoch']+=1
            for seq,reference,horizon in index.jobs(key,old_epoch):
                output(reference,None,horizon,state['epoch']);index.done(seq)
            state.update(connected=event.kind!='DISCONNECTED',last_source=-1,terms=None,cursor=0)
            state['cadence'].reset();count(event.kind);continue
        reason=None if state['connected'] else 'STREAM_DISCONNECTED'
        if event.received_wall_ns is not None:
            age=event.received_wall_ns-event.source_ns
            if age < -config.clock_tolerance_ns or age>config.source_freshness_ns:reason='SOURCE_NOT_FRESH'
        if event.kind=='QUOTE':
            if reason is not None:count(reason);continue
            if event.source_ns<state['last_source']:count('SOURCE_QUOTE_ROLLBACK');continue
            if event.source_ns==state['last_source'] and state['terms'] is not None:
                if state['terms']!=(event.bid,event.ask):raise ValueError('TEMPORAL_SAME_SOURCE_QUOTE_CONFLICT')
                count('DUPLICATE_SOURCE_QUOTE');continue
            state.update(last_source=event.source_ns,terms=(event.bid,event.ask));index.quote(key,state['epoch'],event);count('QUOTES')
            for seq,reference,horizon in index.jobs(key,state['epoch'],event.received_ns):
                output(reference,event,horizon,state['epoch']);index.done(seq)
            continue
        if event.received_ns<start_ns:count('PRE_WINDOW_REFERENCE');continue
        if references>=config.max_references or (references+1)*len(config.horizons_ns)>config.max_results:
            raise ValueError('TEMPORAL_REFERENCE_OR_RESULT_BUDGET')
        references+=1;entry_limit=config.entry_max_age_ns;lag_limit=config.future_max_lag_ns;policy_status='FIXED_PREREGISTERED';policy_id=None
        if config.estimand=='ADAPTIVE_TOLERANCE':
            snapshot=state['cadence'].snapshot(event.received_ns);snapshot['estimator_parameters']=asdict(config.cadence)
            policy_id=digest(snapshot)
            if index.policy(policy_id):emit(dict(type='POLICY',id=policy_id,value=snapshot))
            entry_limit=snapshot['entry_max_age_ns'];lag_limit=snapshot['future_max_lag_ns'];policy_status=snapshot['status']
        entry=index.entry(key,state['epoch'],event,config);entry_age=None
        if entry is not None:
            age=event.source_ns-entry.source_ns if config.entry_age_clock=='SOURCE' else event.received_ns-entry.received_ns
            if (age<0 or entry.available_ns>event.received_ns or entry_limit is None or age>entry_limit
                    or (config.strict_source_before and entry.source_ns>=event.source_ns)):entry=None
            else:entry_age=age
        reference=dict(event=event,epoch=state['epoch'],entry=entry,entry_age_ns=entry_age,entry_limit_ns=entry_limit,
            lag_limit_ns=lag_limit,policy_id=policy_id,policy_status=policy_status,reference_reason=reason)
        for horizon in config.horizons_ns:
            if event.received_ns>MAX_NS-horizon:raise ValueError('TEMPORAL_TARGET_OVERFLOW')
            if event.received_ns+horizon>end_ns:output(reference,None,horizon,state['epoch'])
            else:index.pending(reference,horizon)
        count('REFERENCES')
    for seq,reference,horizon in index.jobs():
        output(reference,None,horizon,states[reference['event'].key]['epoch']);index.done(seq)
    return dict(clock_domain=domain,input_event_count=event_count,normalized_input_sha256=input_hash.hexdigest(),
        counts=counts,results=results,operational_use=False,economic_edge='NOT_DEMONSTRATED')
