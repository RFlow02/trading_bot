"""Opt-in deterministic benchmark of native owners; no public/private I/O.

Run as recovery.recovery_benchmarks.benchmark_paper_qualification. Synthetic
Clock/feed use existing test fixtures and never qualify a live trial. Timings
are measured perf_counter observations. Frozen functions, COMMITs and Risk
configuration run unchanged. All journals and shutdown markers are retained.
"""
import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import asdict, replace
from functools import wraps
import hashlib
import json
from pathlib import Path
import sqlite3
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch

from integration.integration_files import paper_closed_loop as closed, paper_decision_cycle as decision, paper_feedback_cycle as feedback, risk_gate
from integration.integration_files.causal_clock import ClockQualification
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from replay.replay_files.raw_market_models import ClockSample
from integration.integration_files.shadow_consumer import percentiles
from integration.integration_tests.test_causal_clock import observation
from integration.integration_tests.test_risk_paper_closed_loop import runtime as legacy_runtime
from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, TopOfBookUpdate
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_tests.health_fixture import FeedFixture, initialize, runtime, POLICY
from recovery.recovery_tests.test_supervised_session import initialize as offline_initialize, private_session, records, market_at
from recovery.recovery_tests.test_timed_session import profile, cycle_samples, timed_market, timed_event
from risk.risk_files.risk_models import ControlInputs, HealthState

LEVELS=(0,10,25,50,100)
PROFILES=('timed_flat','timed_fills','offline_churn','timed_churn')
# D1.4B-1: declared synthetic deadline so the timed churn exercises pending-cancel
# continuity. The native fixture (and D1.4A candidate) keep 100 ms; never adopted live.
SYNTHETIC_CANCEL_DEADLINE_MS=1000


class Trace:
    def __init__(self):
        self.active=False
        self.ns=defaultdict(int)
        self.points={}
        self.event_type=None

    def reset(self):
        self.ns.clear()
        self.points.clear()

    def add(self,key,elapsed):
        if self.active: self.ns[key]+=elapsed

    def wrap(self,function,key):
        @wraps(function)
        def measured(*args,**kwargs):
            if not self.active: return function(*args,**kwargs)
            started=perf_counter_ns()
            try: return function(*args,**kwargs)
            finally: self.add(key,perf_counter_ns()-started)
        return measured

    def install(self,stack,session):
        targets=((session,'_reconciliation_health','reconciliation'),
            (fresh,'begin_recovery_cycle','start_total'),(fresh,'record_state_checkpoint','checkpoint_total'),
            (closed,'run_paper_decision_cycle','decision_inclusive'),
            (decision,'generate_quotes','quote_engine'),(risk_gate,'evaluate_risk','risk'),
            (risk_gate,'run_oms_cycle','oms_prepare'),(decision,'route_prepared_command','routing_paper'),
            (fresh,'stream_health','stream_health'),(fresh,'clock_health','clock_health'),(fresh,'compose_health','health_compose'),
            (closed,'run_paper_feedback_cycle','feedback_inclusive'),
            (PaperExchange,'advance_to','paper_advance'),
            (feedback,'apply_execution_response_with_audit','oms_feedback'),
            (feedback,'apply_execution_result','accounting_apply'))
        for target,name,key in targets:
            stack.enter_context(patch.object(target,name,self.wrap(getattr(target,name),key)))
        for name,key in (('make_journal_before_route','prepared_hook_total'),
                         ('make_journal_before_apply_feedback','feedback_hook_total')):
            original=getattr(fresh,name)
            def factory(*args,_original=original,_key=key,**kwargs):
                return self.wrap(_original(*args,**kwargs),_key)
            stack.enter_context(patch.object(fresh,name,factory))
        original_append=DurableJournal.append
        @wraps(original_append)
        def append(journal,**kwargs):
            previous=self.event_type
            self.event_type=kwargs['event_type']
            started=perf_counter_ns()
            try: return original_append(journal,**kwargs)
            finally:
                self.add('append_'+self.event_type,perf_counter_ns()-started)
                self.event_type=previous
        stack.enter_context(patch.object(DurableJournal,'append',append))


class FixtureSamples:
    """Existing synthetic observations plus independent measured CPU endpoints."""
    def __init__(self,trace):
        self.trace=trace
        self.items=[('initialize',observation(90))]

    def cycle(self,index):
        assert not self.items
        self.items=list(zip(('reconciled','D','route_ready','route_end','feedback','completion'),cycle_samples(100+200*index)))

    def __call__(self):
        name,value=self.items.pop(0)
        if self.trace.active: self.trace.points[name]=perf_counter_ns()
        return value


def measured_connections(stack,trace):
    """Subclass calls real sqlite execute/COMMIT unchanged; no proxy or retry."""
    original=sqlite3.connect
    class MeasuredConnection(sqlite3.Connection):
        def execute(self,sql,parameters=(),/):
            if not trace.active or sql.strip().upper()!='COMMIT':
                return super().execute(sql,parameters)
            started=perf_counter_ns()
            try: return super().execute(sql,parameters)
            finally: trace.add('commit_'+str(trace.event_type),perf_counter_ns()-started)
    def connect(*args,**kwargs):
        if 'factory' in kwargs: raise ValueError('benchmark refuses another SQLite factory')
        return original(*args,**dict(kwargs,factory=MeasuredConnection))
    stack.enter_context(patch.object(sqlite3,'connect',connect))


def synthetic_events(index,target,timed):
    if index==0: return ()
    events=(TopOfBookUpdate('ETH/USDT',99.95,100.05,target-45),
        AggressiveTradeEvent('ETH/USDT','SELL',99.,.1,target-35,f'sell-{index}'),
        AggressiveTradeEvent('ETH/USDT','BUY',101.,.1,target-34,f'buy-{index}'))
    return tuple(timed_event(e,100+200*index-20,100+200*index-15) for e in events) if timed else events


def update_fixture(feed,index,churn=False):
    source=feed.driver
    at=100+200*index
    source.clock_sampler=lambda:observation(at-10)
    old=source.health_book().top
    shift=.02 if churn and index%4>=2 else 0.
    bid,ask=round(99.95+shift,2),round(100.05+shift,2)
    nonce=source.orderbooks['ETH/USDT']['nonce']
    send_depth(source,feed.client,nonce+1,nonce+3,
        bids=(((str(old[0]),'0'),) if old[0]!=bid else ())+((str(bid),str(10+index%2)),),
        asks=(((str(old[1]),'0'),) if old[1]!=ask else ())+((str(ask),'10'),))
    drain(source)
    return replace(timed_market(at),best_bid=bid,best_ask=ask,bid_quantity=float(10+index%2))


def loaded_inputs(timed,cancel_deadline_ms=None):
    values=runtime() if timed else legacy_runtime('4','600','100')
    values['accounting_state']=replace(legacy_runtime('4','600','100')['accounting_state'],symbol='ETH/USDT')
    # Baselines are created through the normal initialization path; retain the
    # native fixture config unchanged. No thresholds tuned for the workload.
    from integration.integration_files.risk_session_state import start_risk_session
    config=values['risk_session'].risk_config
    if cancel_deadline_ms is not None:
        config=replace(config,cancel_pending_timeout=replace(config.cancel_pending_timeout,limit=cancel_deadline_ms))
    values['risk_session']=start_risk_session(values['accounting_state'],replace(values['market_state'],symbol='ETH/USDT'),
        config,values['risk_session'].latch)
    return values


def trajectory(directory,kind,*,max_checkpoint=100,reconciliation_repeats=7,instrumented=True,churn_timed=False,trace_all=False,
        memory=False):
    if kind not in PROFILES: raise ValueError('unknown deterministic workload')
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=False)
    trace=Trace()
    sampler=FixtureSamples(trace)
    timed=kind!='offline_churn'
    churn_timed=churn_timed or kind=='timed_churn'
    feed=FeedFixture() if timed else None
    owner=RecoveryCoordinator()
    counters=Counter()
    risk_reasons=Counter()
    measured=[]
    all_cycles=[]
    result=dict(profile=kind,synthetic_clock_feed=True,instrumented=instrumented,private_or_public_IO=False,
                requested_max_checkpoint=max_checkpoint,samples=measured,memory_traced=memory)
    if memory:
        # Separate run: tracemalloc slows Python allocation, so its timings are never reported.
        tracemalloc.start()
    try:
        with ExitStack() as stack:
            if instrumented: measured_connections(stack,trace)
            if feed:
                assert not feed.driver.apiKey and not feed.driver.secret
                stack.enter_context(patch.object(feed.driver,'fetch2',side_effect=AssertionError('benchmark forbids network')))
                if kind=='timed_flat': inputs=runtime()
                else: inputs=loaded_inputs(True,SYNTHETIC_CANCEL_DEADLINE_MS if kind=='timed_churn' else None)
                initial=initialize(owner,directory/'domain',empty=kind=='timed_flat',
                    timed_profile=profile(clock_sampler=sampler),market_data_source=feed.driver,health_policy=POLICY,
                    accounting_state=inputs['accounting_state'],risk_session=inputs['risk_session'])
            else:
                inputs=loaded_inputs(False)
                initial=offline_initialize(owner,directory/'domain',
                    market_state=replace(inputs['market_state'],symbol='ETH/USDT'),
                    accounting_state=inputs['accounting_state'],risk_session=inputs['risk_session'])
            session=private_session(owner)
            if instrumented: trace.install(stack,session)
            async def run():
                for index in range(max_checkpoint+1):
                    if owner.state is RecoveryState.HALTED:
                        result['stopped_by_safety']=session.quarantine_reason
                        break
                    trace.active=False
                    trace.reset()
                    checkpoint=session.completed_cycles
                    assert checkpoint==index
                    sample=dict(checkpoints_before=checkpoint,journal_records_before=1+4*checkpoint)
                    measure=index in LEVELS or trace_all
                    if measure:
                        recon=[]
                        for _ in range(reconciliation_repeats):
                            started=perf_counter_ns()
                            signal=session._reconciliation_health()
                            recon.append((perf_counter_ns()-started)/1e6)
                            # Fill-driven replacement also creates native verified pending CANCELs.
                            # This harness observation never authorizes the owner's next cycle.
                            assert signal.state is HealthState.OK or (kind in ('timed_fills','timed_churn')
                                and signal.state is HealthState.UNAVAILABLE
                                and signal.cause=='RECONCILIATION_CANCEL_PENDING'),signal.cause
                        sample['reconciliation_repeated_ms']=recon
                        sample['reconciliation_cause']=signal.cause
                    if timed:
                        market=update_fixture(feed,index,churn=churn_timed)
                        sampler.cycle(index)
                        target=profile().qualification.exchange_interval(observation(100+200*index).monotonic_before_ns)[0]-50
                        events=() if kind=='timed_flat' else synthetic_events(index,target,True)
                        call=lambda:owner.run_timed_cycle(market_state=market,risk_control=ControlInputs(False),market_events=events)
                    else:
                        now=session.paper.current_time_ms
                        shift=.02 if index%4>=2 else 0.
                        market=replace(market_at(now),symbol='ETH/USDT',best_bid=round(99.95+shift,2),best_ask=round(100.05+shift,2))
                        target=now+200
                        events=synthetic_events(index,target,False)
                        call=lambda:owner.run_cycle(market_state=market,risk_control=ControlInputs(False),
                            decision_processed_at_ms=now,feedback_processed_at_ms=target,target_exchange_ms=target,market_events=events)
                    trace.active=instrumented and measure
                    lag=[]
                    queued=perf_counter_ns()
                    asyncio.get_running_loop().call_soon(lambda:lag.append((perf_counter_ns()-queued)/1e6))
                    started=perf_counter_ns()
                    try: step=call()
                    except BaseException as error:
                        result.update(aborted_at_checkpoint=index,error_type=type(error).__name__,error=str(error))
                        if getattr(error,'risk_inputs',None): result['fault_health']=asdict(error.risk_inputs.health)
                        if getattr(error,'risk_decision',None): result['fault_risk_reasons']=error.risk_decision.reason_codes
                        break
                    elapsed=(perf_counter_ns()-started)/1e6
                    await asyncio.sleep(0)
                    trace.active=False
                    step=step.step if timed else step
                    counts=Counter(p.command.command_type.value for p in step.decision_result.oms_result.prepared_commands)
                    counts.update(r.response_type.value for r in step.feedback_result.remapped_responses)
                    counts['quote_cycles']=step.decision_result.quote_decision is not None
                    counts['partial_fill_responses']=sum(r.response_type.value=='FILL_RECEIVED' and
                        session.store.get_by_client_id(r.client_order_id).filled_quantity<session.store.get_by_client_id(r.client_order_id).original_quantity
                        for r in step.feedback_result.remapped_responses)
                    counters.update(counts)
                    risk=step.decision_result.risk_result.risk_decision
                    counts['restricted_cycles']=timed and 'RECONCILIATION_UNAVAILABLE' in risk.reason_codes
                    counters['restricted_cycles']+=counts['restricted_cycles']
                    counters['RISK_'+risk.action.name]+=1
                    risk_reasons.update(risk.reason_codes)
                    all_cycles.append(dict(checkpoint_before=index,end_to_end_ms=elapsed,event_loop_blocking_ms=lag[0],counts=dict(counts)))
                    if measure:
                        durations={key:value/1e6 for key,value in trace.ns.items()}
                        # G2: an exclusive stage is derived only from a measured inclusive stage;
                        # uninstrumented runs (e.g. FWD-01 long_2000) previously reported a fabricated 0.
                        if 'decision_inclusive' in durations:
                            durations['decision_quote_risk_oms_exclusive']=max(0,durations['decision_inclusive']-durations.get('routing_paper',0)-durations.get('prepared_hook_total',0))
                        if 'feedback_inclusive' in durations:
                            durations['feedback_accounting_exclusive']=max(0,durations['feedback_inclusive']-durations.get('feedback_hook_total',0))
                        durations.update(end_to_end=elapsed,event_loop_blocking=lag[0])
                        for endpoint in ('route_ready','route_end','feedback','completion'):
                            if endpoint in trace.points:
                                durations['D_to_'+endpoint]=(trace.points[endpoint]-trace.points['D'])/1e6
                        if memory:
                            sample['traced_peak_bytes']=tracemalloc.get_traced_memory()[1]
                        sample.update(durations_ms=durations,counts=dict(counts),audit_entries=len(session.audit.entries()),
                            orders_retained=len(session.paper.orders_snapshot()),fills_retained=len(session.fills),
                            journal_records_after=1+4*session.completed_cycles,
                            sqlite_bytes=Path(initial.journal_path).stat().st_size)
                        measured.append(sample)
            asyncio.run(run())
            state=owner.session_snapshot
            result.update(completed_cycles=state.completed_cycles,journal_path=state.journal_path,
                journal_records=len(records(state.journal_path)),counts=dict(counters),risk_reasons=dict(risk_reasons),
                accounting=asdict(session.accounting),orders_retained=len(state.paper_orders),audit_entries=len(session.audit.entries()),
                processed_fill_ids=len(session.fills),all_cycles=all_cycles,
                normalized_final_state_sha256=hashlib.sha256(state.state_json.replace(state.session_id,'SESSION').encode()).hexdigest())
            assert result['journal_records']==1+4*state.completed_cycles
    finally:
        trace.active=False
        if owner.state is RecoveryState.RUNNING:
            started=perf_counter_ns()
            try: owner.halt()
            except fresh.FreshSessionError as error: result['halt_denied']=str(error)
            result['halt_ms']=(perf_counter_ns()-started)/1e6
        if private_session(owner):
            state=owner.session_snapshot
            result.update(quarantine_reason=state.quarantine_reason,paper_failed=state.paper_failed,
                clean_halt=(Path(state.journal_path).parent/'clean_halt.json').exists(),
                quarantine=(Path(state.journal_path).parent/'quarantine.json').exists())
            private_session(owner)._close()
        if feed: feed.close()
        if memory:
            result['traced_peak_bytes']=tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
        if result.get('journal_path') or private_session(owner):
            # Logical equivalence witnesses: only the random session UUID is normalized.
            path=Path(result.get('journal_path') or owner.session_snapshot.journal_path)
            session_id=path.parent.name.removeprefix('session-')
            rows=[(r.sequence,r.record_id,r.event_type,r.correlation_id,r.payload_json) for r in records(path)]
            result['normalized_journal_sha256']=hashlib.sha256(json.dumps(rows).replace(session_id,'SESSION').encode()).hexdigest()
            marker=path.parent/'quarantine.json'
            if marker.exists():
                result['normalized_quarantine_sha256']=hashlib.sha256(marker.read_text().replace(session_id,'SESSION').encode()).hexdigest()
        def scalar(value):
            if hasattr(value,'name'): return value.name
            return str(value)
        (directory/'result.json').write_text(json.dumps(result,indent=2,default=scalar,allow_nan=False))
    return result


def confirmation_horizon(*,rtt_ms,quantization_ms,server_event_skew_ms,drift_ppm,publication_delay_ms,
        routing_budget_ms,max_step_ms,cadence_ms,latency,route_cycle=5,cycles=40):
    """Native Clock/frontier arithmetic only: when can a routed effect become observable?

    Zero-width decision observations at a fixed cadence from the first cutoff; each
    cycle uses the native target min(L(D)-P, F+max_step). A batch routed at the
    steady-state route_cycle gets the once-only CycleClock compensation. Returns the
    first later cycle whose advanced frontier contains each scheduled Paper effect.
    A lower bound on waiting under the declared assumptions, never a budget.
    """
    ns=1_000_000
    response=int(rtt_ms*ns)
    sample=ClockSample(10_000,0,1_000_000,10_000+int(rtt_ms)+1,response)
    qualification=ClockQualification(sample,ReceiveClock((10_000+int(rtt_ms)+1)*ns,response,response),
        response+2*(cycles+5)*cadence_ms*ns,quantization_ms,server_event_skew_ms,drift_ppm,0,'D1_4B_2_ARITHMETIC_ONLY')
    frontier=qualification.exchange_interval(response+cadence_ms*ns)[0]-publication_delay_ms-1
    offsets=dict(place_arrival=latency.place_arrival_ms,place_ack=latency.place_ack_ms,
                 cancel_arrival=latency.cancel_arrival_ms,cancel_effective=latency.cancel_effective_ms)
    effects,observable,width,compensation={},{},None,None
    for index in range(cycles):
        at=response+(index+1)*cadence_ms*ns
        lower,upper=qualification.exchange_interval(at)
        if index==route_cycle:
            width=upper-lower
            compensation=max(0,qualification.exchange_interval(at+routing_budget_ms*ns)[1]-frontier)
            effects={name:frontier+compensation+value for name,value in offsets.items()}
        frontier=min(lower-publication_delay_ms,frontier+max_step_ms)
        for name,value in effects.items():
            if name not in observable and value<=frontier:
                observable[name]=dict(cycles_after_route=index-route_cycle,local_ms_after_route=(index-route_cycle)*cadence_ms)
    return dict(interval_width_at_route_ms=width,compensation_ms=compensation,
        effect_after_route_frontier_ms={name:compensation+value for name,value in offsets.items()},
        observable=observable,unobserved_within_cycles=sorted(set(effects)-set(observable)))


def benchmark(output,*,repeats=7,max_checkpoint=100,reconciliation_repeats=7,trace_all=False,profiles=PROFILES,memory=False):
    if type(repeats) is not int or not 1<=repeats<=12: raise ValueError('repeats must be 1..12')
    if max_checkpoint not in LEVELS: raise ValueError('checkpoint limit must be an explicit comparison level')
    if type(reconciliation_repeats) is not int or not 1<=reconciliation_repeats<=20: raise ValueError('reconciliation repeats must be 1..20')
    output=Path(output).resolve()
    repo=Path(fresh.__file__).resolve().parents[2]
    if repo==output or repo in output.parents: raise ValueError('benchmark evidence must stay outside repository')
    output.mkdir(parents=True,exist_ok=False)
    runs=[]
    started=perf_counter_ns()
    for repeat in range(repeats):
        order=profiles[repeat%len(profiles):]+profiles[:repeat%len(profiles)]
        for kind in order:
            result=trajectory(output/f'{repeat+1:02d}_{kind}',kind,max_checkpoint=max_checkpoint,
                reconciliation_repeats=reconciliation_repeats,trace_all=trace_all,memory=memory)
            runs.append(dict(repeat=repeat+1,profile=kind,result=result))
            print(json.dumps(dict(repeat=repeat+1,profile=kind,completed_cycles=result.get('completed_cycles'),
                error=result.get('error'),counts=result.get('counts'))),flush=True)
    groups=[]
    for kind in profiles:
        for level in (range(max_checkpoint+1) if trace_all else LEVELS):
            if level>max_checkpoint: continue
            samples=[sample for run in runs if run['profile']==kind for sample in run['result']['samples'] if sample['checkpoints_before']==level]
            keys=set().union(*(s['durations_ms'] for s in samples))|{'routing_paper','quote_engine','risk','oms_prepare',
                'paper_advance','oms_feedback','accounting_apply','start_total','checkpoint_total',
                'prepared_hook_total','feedback_hook_total','decision_quote_risk_oms_exclusive','feedback_accounting_exclusive',
                'commit_RECOVERY_CYCLE_STARTED','commit_OMS_PREPARED_BATCH','commit_PAPER_FEEDBACK_OBSERVED','commit_RECOVERY_STATE_CHECKPOINT'}
            groups.append(dict(profile=kind,checkpoints=level,observations=len(samples),
                metrics_ms={key:percentiles([s['durations_ms'].get(key,0) for s in samples]) for key in sorted(keys)},
                repeated_reconciliation_ms=percentiles([v for s in samples for v in s['reconciliation_repeated_ms']]),
                restricted_samples=sum(bool(s['counts'].get('restricted_cycles')) for s in samples),
                samples=samples))
    summary=dict(decision='UNQUALIFIED',no_live_execution=True,synthetic_only=True,repeats=repeats,
        max_checkpoint=max_checkpoint,reconciliation_repeats=reconciliation_repeats,trace_all=trace_all,
        profiles=list(profiles),memory_traced=memory,
        synthetic_cancel_deadline_ms=SYNTHETIC_CANCEL_DEADLINE_MS,
        elapsed_seconds=(perf_counter_ns()-started)/1e9,groups=groups,
        runs=[{k:v for k,v in r.items() if k!='result'}|{'result_path':str(output/f"{r['repeat']:02d}_{r['profile']}"/'result.json'),
            'completed_cycles':r['result'].get('completed_cycles'),'aborted':r['result'].get('aborted_at_checkpoint')} for r in runs],
        limitations=['Observed costs are not timing guarantees','Fixture Clock samples do not track CPU elapsed time or qualify budgets',
            'Instrumentation is inclusive; documented exclusive stages remove nested journal/routing hooks',
            'Offline churn has no live Clock/Health authorization','No economic inference from deliberately constructed trades'])
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    parser.add_argument('--repeats',type=int,default=7)
    parser.add_argument('--max-checkpoint',type=int,choices=LEVELS,default=100)
    parser.add_argument('--reconciliation-repeats',type=int,default=7)
    parser.add_argument('--trace-all',action='store_true',help='measure every cycle up to max-checkpoint (candidate horizon)')
    parser.add_argument('--profiles',nargs='+',choices=PROFILES,default=list(PROFILES))
    parser.add_argument('--memory',action='store_true',help='separate tracemalloc run; its timings are not comparable')
    args=parser.parse_args()
    benchmark(args.output,repeats=args.repeats,max_checkpoint=args.max_checkpoint,reconciliation_repeats=args.reconciliation_repeats,
        trace_all=args.trace_all,profiles=tuple(args.profiles),memory=args.memory)
