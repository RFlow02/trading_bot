"""Finite offline wire/clock fixture through the real supervised runner/owners.

Synthetic clock endpoints exercise native deadlines; independent perf_counter
endpoints measure CPU/storage. Neither is a 30-minute real-time qualification.
All raw CausalFrames and unchanged V2 diagnostics are retained for L1/L2.
"""
import argparse
import asyncio
from collections import Counter
from collections import defaultdict
from dataclasses import asdict, replace
from decimal import Decimal
import json
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from common.instrument import ETH_USDT
from integration.integration_files.causal_clock import ClockQualification
from integration.integration_files.decision_schedule import DecisionSchedule
from integration.integration_files.market_event_adapter import MarketEventAdapter
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from market_data.market_tests.test_mexc_causal_driver import driver, send_depth, drain
from market_data.market_tests.test_mexc_d1_decoder import wrapper, depth, deal
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA_V3
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.supervised_trial import SupervisedTrial, TrialTiming
from recovery.recovery_files.trial_contract import LastTradeTracker, VenueContract
from recovery.recovery_files.trial_evidence import TrialEvidence, read_evidence, verify_trial_evidence
from recovery.recovery_files.state_bridge import restore_owners, _state
from recovery.recovery_tests.test_supervised_session import private_session, market_at, records
from replay.replay_files.raw_market_models import ClockSample
from research import run_mexc_supervised_paper as runner
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import quantiles, memory
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.evidence import manifest
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.journal_report import report
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import PROFILE_V2, canonical_diff
from .offline_plan import configure, initialize, Renewer
from recovery.recovery_files.epoch_trial import (EpochTrialEvidence, EpochSupervisedTrial, SegmentedEpochTrialEvidence,
                                                 read_epoch_evidence, verify_epoch_trial_evidence)
from recovery.recovery_files.evidence_segments import DEFAULT_POLICY, EvidenceSegments, SegmentedFrames
from recovery.recovery_files.streaming_evidence import _Rows, verify_epoch_trial_evidence_streaming

HERE=Path(__file__).resolve().parent
MS=1_000_000


def _thread_cycles():
    """CPU cycles charged to the calling thread (QueryThreadCycleTime): exact, waits excluded."""
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetCurrentThread.restype=wintypes.HANDLE
    kernel.QueryThreadCycleTime.argtypes=[wintypes.HANDLE,ctypes.POINTER(ctypes.c_ulonglong)]
    kernel.QueryThreadCycleTime.restype=wintypes.BOOL
    value=ctypes.c_ulonglong()
    def cycles():
        if not kernel.QueryThreadCycleTime(kernel.GetCurrentThread(),ctypes.byref(value)):raise OSError(ctypes.get_last_error())
        return value.value
    return cycles


# GetThreadTimes (time.thread_time) ticks at 15.6 ms on Windows: too coarse for a cycle.
thread_cycles=_thread_cycles() if __import__('os').name=='nt' else time.thread_time_ns  # elsewhere: thread CPU ns


class _LiveRenewerAdapter:
    def __init__(self,base,owner,trial,loop,plan,clock):
        from integration.integration_files.epoch_renewal import RenewalLimits
        from research.run_mexc_supervised_paper import LiveRenewer
        self.loop,self.clock=loop,clock
        self.live=LiveRenewer(owner,trial,base.endpoint,RenewalLimits(**plan['renewal']),1000,sampler=clock.sample)

    @property
    def results(self):return self.live.results

    def step(self,market):
        self.loop.run_until_complete(self.live.step(lambda:market(self.clock.at)))
        for _ in range(3):  # the event loop of the live runner keeps running between slots
            self.loop.run_until_complete(asyncio.sleep(0))

    def close(self):self.loop.run_until_complete(self.live.close())


def archived_shape():
    value=json.loads((HERE.parent/'ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_results/TIMING_DECLARATION.json').read_bytes())
    return dict(supervised_diagnostics=dict(local_discipline_declaration=value['assumptions']))


class Timeline:
    def __init__(self,q,start):
        self.q,self.at,self.queue,self.points=q,start,[],[]
    def observation(self,at):
        return ReceiveClock(self.q.anchor.wall_ns+at-self.q.anchor.monotonic_before_ns,at,at)
    def sample(self):
        if self.queue:
            value=self.queue.pop(0)
            self.points.append(time.perf_counter_ns())
            return value
        return self.observation(self.at)
    def cycle(self,at,offsets):
        if self.queue: raise AssertionError('unconsumed native clock observations')
        self.at,self.points=at,[]
        self.queue=[self.observation(at+o*MS) for o in (-1,0,*offsets)]


def run(output,metadata,*,duration=1800,scenario='churn',limit=None,variant=None,verifier=None,fault_after_renewal=False,
        heap_marks=(),progressive=False,trade_id_store=False,q0_only=False,pace_ms=0,segments=None,segment_budget=None,
        provisional=False,live_renewer=False,journal_dictionary=None,disabled=False,instrument=ETH_USDT,
        session_root=None,initial_accounting=None,succession_contract=None):
    """variant(plan) may return a declared storage variant of the validated plan;
    verifier(**context) replaces the L2 check (long-run v4). None keeps G3 behavior.
    fault_after_renewal moves the route/feedback/completion/late fault from cycle 5 to the
    first cycle of Q1 (the START that carries the barrier completion proof).
    segments (D-LR-10): a segment policy; frames and evidence are written as sealed segments
    and the evidence is verified by the bounded streaming verifier over the segment files.
    disabled: the live runner's execution-disabled path (native shadow observations only, no cycle,
    renewal or seal), stopped by its DISABLED_Q0_WINDOW_COMPLETE predicate.
    instrument / session_root / initial_accounting (orchestrator): the synthetic feed of another
    instrument (its own market row in `metadata`), a persistent Recovery domain instead of
    out/recovery, and the verified predecessor's Accounting. Defaults are the ETH fixture, byte for byte."""
    out=Path(output).resolve()
    if out.is_relative_to(HERE.parents[1]): raise ValueError('external evidence required')
    out.mkdir(parents=True,exist_ok=False)
    # Integration: the parent is the qualified FWD_L_SAFETY_V2 profile (checkpoint 4 + diagnostics V3),
    # validated by its own frozen validator; the Clock plan only adds the multi-epoch layer on top.
    plan,declaration=build_plan(archived_shape(),metadata,duration_s=1800,profile=PROFILE_V2)
    parent=dict(profile=plan['owner_inputs']['safety_profile'],checkpoint_version=plan['owner_inputs']['checkpoint_version'],
                execution_diagnostics=plan['owner_inputs']['execution_diagnostics'])
    if parent!=dict(profile=PROFILE_V2,checkpoint_version=4,execution_diagnostics='V3'):
        raise ValueError('integration parent must be FWD_L_SAFETY_V2')
    plan=configure(plan, duration)
    if variant is not None: plan=variant(plan)
    t=TrialTiming(**plan['trial']); d=declaration['timing']['assumptions']
    anchor=ReceiveClock(**d['anchor'])
    # q0_only: the paired baseline of protocol 6 (p99 increment <= 10%): the same plan and session, with a Q0
    # valid for the whole declared session and no renewal at all.
    lifetime_ms=(plan['clock_policy_limits']['max_session_duration_ms']-(plan['bootstrap_seconds']-5)*1000-1000
                 if q0_only else plan['renewal']['epoch_lifetime_ms'])
    q=ClockQualification(ClockSample(**d['sample']),anchor,
        anchor.monotonic_after_ns+((plan['bootstrap_seconds']-5)*1000+lifetime_ms)*MS,
        d['quantization_ms'],d['server_event_skew_ms'],d['drift_ppm'],d['wall_monotonic_tolerance_ns'],
        'OFFLINE_ARCHIVED_Q0_SHAPE_FINITE_FIXTURE',d['local_drift_ppm'])
    # Bootstrap completes five seconds before its bound; expiry is unchanged.
    start=anchor.monotonic_after_ns+(plan['bootstrap_seconds']-5)*1000*MS
    clock=Timeline(q,start-40*MS)
    loop=asyncio.new_event_loop()
    async def create():
        ledger=dict(plan.get('fixture_driver_capacity',{}))
        if trade_id_store:
            # A4 (opt-in): the driver's dedup ledger on disk, bounded in RAM; same caps as the declared capacity.
            from market_data.market_files.trade_id_store import TradeIdStore
            capacity=dict(max_trade_ids=max(ledger.get('max_trade_ids',0),2*(duration+21)),
                          max_trade_id_bytes=max(ledger.get('max_trade_id_bytes',0),2*(duration+21)*2048))
            store=TradeIdStore.create(out/'trade_ids.sqlite',max_rows=capacity['max_trade_ids'],
                max_bytes=max(1<<20,capacity['max_trade_ids']*512),cache_kib=4096,
                binding=dict(source_id='offline',provenance='CCXT_SHARED_CLIENT',transport_generation=1))
            ledger=dict(capacity,trade_id_store=store)
        source,client=driver(clock_sampler=clock.sample,instrument=instrument,**ledger)
        if instrument!=ETH_USDT:
            source.set_markets([dict(id=instrument.market_id,symbol=instrument.symbol,base=instrument.base,
                quote=instrument.quote,spot=True,type='spot',contract=False,
                precision=dict(amount=metadata['precision']['amount'],price=metadata['precision']['price']))])
            client.subscriptions={f'orderbook:{instrument.symbol}':{}}
        client.connection=SimpleNamespace(closed=False)
        source.fetch_order_book=AsyncMock(return_value=dict(symbol=instrument.symbol,bids=[[99.95,10.]],asks=[[100.05,10.]],
            timestamp=q.exchange_interval(clock.at)[0]-1100,datetime=None,nonce=100))
        for head,tail in ((99,102),(103,105)):
            source.handle_message(client,wrapper(depth(head=str(head),tail=str(tail),asks=(),bids=(('99.95','10'),)),'depth',
                symbol=instrument.market_id,channel=instrument.channels()['publicAggreDepths']))
        await source.load_order_book(client,f'orderbook:{instrument.symbol}',instrument.symbol)
        return source,client,drain(source)
    source,client,prefix=loop.run_until_complete(create())
    # The offline transport stub records every resolved message key; the harness keeps only their count.
    client.resolved_count=0
    def resolve(value,key):client.resolved_count+=1
    client.resolve=resolve
    owner=RecoveryCoordinator(); tracker=LastTradeTracker()
    venue=VenueContract(json.dumps(metadata),plan['venue_last_trade_max_age_ms'],tracker,instrument)
    # Per-cycle measurements in typed columns (not GC-tracked); dict rows are built after the session ends,
    # so the harness itself does not grow the heap the soak measures.
    from array import array
    COLUMNS=('index','supervised_call_ms','loop_ms','physical_D_to_route_ms','physical_D_to_feedback_ms',
             'physical_D_to_completion_ms','synthetic_D_to_route_ms','synthetic_D_to_feedback_ms',
             'synthetic_D_to_completion_ms','lateness_ms','rss_mib','supervised_cpu_mcycles')
    columns={name:array('d') for name in COLUMNS}; outcomes=[]
    def record(**values):
        for name in COLUMNS:
            value=values[name]
            columns[name].append(float('nan') if value is None else value)
        outcomes.append(values['outcome'] if type(values['outcome']) is str else json.dumps(values['outcome'],default=str))
    end=None; preflight_ms=None; wall=time.perf_counter(); cpu=time.process_time()
    try:
        def market(at):
            view=owner.clock_view or q
            local=view.local_ms(clock.observation(at)); timestamp=view.exchange_interval(at)[0]-1100
            top=source.health_book().top
            return replace(market_at(local),symbol=instrument.symbol,best_bid=top[0],best_ask=top[1],bid_quantity=top[2],ask_quantity=top[3],
                ticker_timestamp_ms=timestamp,depth_timestamp_ms=timestamp,trade_timestamp_ms=timestamp)
        clock.at=start
        with patch.object(runner,'sample_receive_clock',clock.sample):
            snapshot,constraints=initialize(owner,out/'recovery' if session_root is None else Path(session_root),
                                            market(start),source,q,plan,t,venue,clock.observation(start),clock.sample,
                                            evidence_segments=segments,journal_dictionary=journal_dictionary,
                                            initial_accounting=initial_accounting,succession_contract=succession_contract)
        if getattr(clock,'physical',False):
            # Real time passed during initialization: the first slot starts now, never in the past.
            start=clock.at
        adapter=MarketEventAdapter(source,execution_constraints=constraints,start_frontier_ms=snapshot.paper_time_ms,
            session_start=clock.observation(start),max_pending_events=plan['max_pending_events'],last_trades=tracker)
        evidence=(EpochTrialEvidence(out/'trial_evidence.ndjson',max_bytes=plan['evidence_max_bytes'],owner=owner) if segments is None
                  else SegmentedEpochTrialEvidence(out,owner=owner,policy=segments))
        trial=EpochSupervisedTrial(owner=owner,adapter=adapter,tracker=tracker,venue=venue,timing=t,qualification=owner.clock_view,
            evidence=evidence,clock=lambda:clock.observation(clock.at+35*MS),
            execution_enabled=False if disabled else dict(consent_sha256='OFFLINE_TEST_ONLY',execution='PAPER_SIMULATED_ONLY'),
            header=dict(offline_fixture=True,checkpoint_version=plan['owner_inputs']['checkpoint_version'],
                        safety_profile=plan['owner_inputs']['safety_profile']),
            latency=PaperLatencyConfig(**plan['owner_inputs']['latency_config']),
            **(dict(diagnostics=DIAGNOSTICS_SCHEMA_V3) if plan['owner_inputs'].get('execution_diagnostics')=='V3' else {}))
        renewer=Renewer(owner,trial,clock,loop,plan)
        if live_renewer:
            # The live runner's renewer (research.run_mexc_supervised_paper.LiveRenewer) on this fixture's event
            # loop and public-time endpoint; physical cadence only (it samples the real clock continuously).
            renewer=_LiveRenewerAdapter(renewer,owner,trial,loop,plan,clock)
        def binary(v):
            if type(v) is bytes:return dict(hex=v.hex())
            if type(v) is Decimal:return dict(decimal=str(v))
            raise TypeError(type(v).__name__)
        seal_ms=[];drain_requested_at=None;provisional_verifier=None;markers=[];disabled_stop=None
        floor_ms=runner.multi_epoch_q0_floor_ms(dict(renewal=plan['renewal']),t) if disabled else None
        with ((out/'frames.ndjson').open('wb') if segments is None else SegmentedFrames(out,segments)) as frames:
            segmenter=None if segments is None else EvidenceSegments(out,segments,frames,evidence)
            for frame in prefix:frames.write((json.dumps(asdict(frame),default=binary,separators=(',',':'))+'\n').encode())
            count=source.metrics['consumed']; written=frames.tell()
            schedule=DecisionSchedule(origin_ns=start,cadence_ms=1000,mode='ABSOLUTE',min_spacing_ms=t.min_spacing_ms)
            fault_index=None if fault_after_renewal else 5
            verification=array('d')  # typed: the harness retains no float objects per cycle (heap profiles)
            heap=[]
            if heap_marks:
                # Separate profiling run: tracemalloc slows every cycle, its timings are not comparable.
                import gc,tracemalloc
                tracemalloc.start(1)
            for index in range((limit or t.max_trial_cycles)+1):
                iteration_started=time.perf_counter_ns()
                at=start+35*MS if index==0 else schedule.due_ns
                if scenario=='expiry' and index==5: at=q.expires_monotonic_ns-5*MS
                if scenario=='late' and index==fault_index: at+=1500*MS
                clock.at=at-10*MS
                shift=.2 if scenario=='churn' and index%4>=2 else 0.
                bid,ask=99.95+shift,100.05+shift
                old=source.health_book().top; nonce=source.orderbooks[instrument.symbol]['nonce']
                event_time=owner.clock_view.exchange_interval(at)[0]-1010
                raw=wrapper(depth(head=str(nonce+1),tail=str(nonce+1),
                    bids=(((str(old[0]),'0'),) if old[0]!=bid else ())+((str(bid),str(10+index%2)),),
                    asks=(((str(old[1]),'0'),) if old[1]!=ask else ())+((str(ask),'10'),)), 'depth',send=event_time,
                    symbol=instrument.market_id,channel=instrument.channels()['publicAggreDepths'])
                source.handle_message(client,raw)
                prints=deal(price='100.00',quantity='0.1',side=1,time=event_time+2,trade_id=f't{index}')
                if scenario=='fills' and index>=5:
                    prints=deal(price='99.00',quantity='0.1',side=2,time=event_time+1,trade_id=f'f{index}')+prints
                source.handle_message(client,wrapper(prints,send=event_time+3,symbol=instrument.market_id,
                                                     channel=instrument.channels()['publicAggreDeals']))
                # Segmented: capacity is per segment (the writer fails closed); the plan's single-file caps do not apply.
                _,count,written=adapter.drain(frames,count=count,written_bytes=written,
                    max_frames=plan['max_frames'] if segments is None else 2**62,
                    max_bytes=plan['max_bytes'] if segments is None else 2**62,metrics=defaultdict(list))
                frames.flush()
                slot=dict(phase='ARMING') if index==0 else schedule.start(at)
                offsets=(10,66,80,90) if scenario=='route_fault' and index==fault_index else (
                    (10,15,121,130) if scenario=='feedback_fault' and index==fault_index else (
                    (10,15,20,121) if scenario=='completion_fault' and index==fault_index else (10,15,20,30)))
                clock.cycle(at,offsets)
                started=time.perf_counter_ns(); cpu_started=thread_cycles()
                if index==0:
                    clock.queue=clock.queue[:2]
                    trial.preflight(market(at),backlog_frames=0,schedule=slot)
                    preflight_ms=(time.perf_counter_ns()-iteration_started)/1e6
                    schedule=DecisionSchedule(origin_ns=at,cadence_ms=1000,mode='ABSOLUTE',min_spacing_ms=t.min_spacing_ms)
                    if trial.stop_reason:break
                    continue
                if disabled:
                    clock.queue=clock.queue[:2]
                    outcome=trial.observe(market(at),schedule=slot)
                    clock.queue=[]
                    record(**dict(index=index,supervised_call_ms=(time.perf_counter_ns()-started)/1e6,
                        loop_ms=(time.perf_counter_ns()-iteration_started)/1e6,physical_D_to_route_ms=None,
                        physical_D_to_feedback_ms=None,physical_D_to_completion_ms=None,synthetic_D_to_route_ms=None,
                        synthetic_D_to_feedback_ms=None,synthetic_D_to_completion_ms=None,outcome=outcome,
                        lateness_ms=slot['lateness_ns']/1e6,rss_mib=memory()[0]/2**20,
                        supervised_cpu_mcycles=(thread_cycles()-cpu_started)/1e6))
                    clock.at=at+40*MS
                    if runner.disabled_q0_window_complete(q,clock.at,floor_ms):
                        disabled_stop='DISABLED_Q0_WINDOW_COMPLETE';break
                    schedule.next_due(clock.at)
                    continue
                outcome=trial.cycle(market(at),schedule=slot)
                elapsed=(time.perf_counter_ns()-started)/1e6
                # Storage-independent: CPU cycles of the owning thread only (journal fsync waits excluded).
                cpu_elapsed=(thread_cycles()-cpu_started)/1e6
                points=clock.points
                record(**dict(index=index,supervised_call_ms=elapsed,
                    loop_ms=(time.perf_counter_ns()-iteration_started)/1e6,
                    physical_D_to_route_ms=(points[3]-points[1])/1e6 if len(points)>3 else None,
                    physical_D_to_feedback_ms=(points[4]-points[1])/1e6 if len(points)>4 else None,
                    physical_D_to_completion_ms=(points[5]-points[1])/1e6 if len(points)>5 else None,
                    synthetic_D_to_route_ms=offsets[1] if len(points)>3 else None,
                    synthetic_D_to_feedback_ms=offsets[2] if len(points)>4 else None,outcome=outcome,
                    synthetic_D_to_completion_ms=offsets[3] if len(points)>5 else None,
                    lateness_ms=slot['lateness_ns']/1e6,rss_mib=memory()[0]/2**20,supervised_cpu_mcycles=cpu_elapsed))
                clock.at=at+40*MS
                if not trial.stop_reason and not q0_only:
                    renewals=len(renewer.results)
                    renewer.step(market)
                    if fault_after_renewal and fault_index is None and len(renewer.results)>renewals:
                        fault_index=index+1
                if segmenter is not None and not trial.stop_reason:
                    # D-LR-10 between cycles, after any barrier (a seal never shares a boundary with one).
                    local=owner.clock_view.local_ms(clock.observation(clock.at))
                    if segmenter.due(local):
                        sealing=time.perf_counter_ns()
                        if segmenter.seal(owner,local) is not None:
                            seal_ms.append((time.perf_counter_ns()-sealing)/1e6)
                            if provisional:
                                # D-LR-10 §3.3 on the live journal (here in-process between cycles; outside every timed span).
                                if provisional_verifier is None:
                                    from recovery.recovery_files.segment_verifier import ProvisionalSegmentVerifier
                                    session=private_session(owner)
                                    provisional_verifier=ProvisionalSegmentVerifier(out,session.path,
                                        verified_config=session.risk.risk_config,verified_genesis=session.genesis)
                                markers+=[dict(index=m['index'],status=m['status'],problems=m['problems'][:3])
                                          for m in provisional_verifier.advance()]
                    # S7: the projected evidence of the declared duration must fit the budget, else close and drain.
                    if (segment_budget is not None and drain_requested_at is None and segmenter.budget_exceeded(local,
                            declared_end_ms=segmenter.started_ms+t.max_trial_cycles*1000,budget_bytes=segment_budget)):
                        owner.request_clock_drain();drain_requested_at=index
                if progressive and not trial.stop_reason:
                    # D-LR-9 between cycles (and after any barrier): outside loop_ms, measured separately.
                    verification.append(owner.advance_verification()['elapsed_ms'])
                schedule.next_due(clock.at)
                if heap_marks and index in heap_marks:
                    gc.collect()
                    heap.append((index,tracemalloc.take_snapshot().filter_traces((tracemalloc.Filter(False,tracemalloc.__file__),)),
                                 tracemalloc.get_traced_memory()[0],len(renewer.results)))
                if trial.stop_reason:break
                if pace_ms:
                    # Measurement pacing only (outside every timed span): keeps the accelerated fixture's
                    # fsync rate below the rate that switches this host's SSD into its slow flush mode.
                    time.sleep(max(0.,pace_ms/1e3-(time.perf_counter_ns()-iteration_started)/1e9))
        heap_report=None
        if heap_marks:
            tracemalloc.stop()
            if len(heap)>=2:
                (first,s0,b0,r0),(last,s1,b1,r1)=heap[0],heap[-1]
                stats=s1.compare_to(s0,'filename')
                heap_report=dict(marks=[dict(cycle=i,traced_mib=b/2**20,renewals=r) for i,_,b,r in heap],
                    growth_mib=(b1-b0)/2**20,cycles=last-first,
                    top_growth=[dict(file=str(x.traceback[0].filename),size_diff_kib=x.size_diff/1024,count_diff=x.count_diff)
                                for x in stats[:20]])
            heap.clear()
        if provisional_verifier is not None:
            provisional_verifier.close()
        finish_started=time.perf_counter_ns()
        renewer.close()
        end=trial.finish(disabled_stop or ('FIXTURE_LIMIT' if not trial.stop_reason else None))
        native_finish_ms=(time.perf_counter_ns()-finish_started)/1e6
        rows=[{name:(int(columns[name][i]) if name=='index' else None if columns[name][i]!=columns[name][i]
                     else columns[name][i]) for name in COLUMNS}|dict(outcome=outcomes[i]) for i in range(len(outcomes))]
        columns.clear()
        (out/'summary.json').write_text(json.dumps(dict(trial=end,closure=dict(status='OFFLINE_NOT_REAL_CLOSURE'),
            evidence_final_sha256=evidence.previous),indent=1))
        (out/'plan.json').write_text(json.dumps(plan,indent=1))
        (out/'market_metadata.json').write_text(json.dumps(metadata,indent=1))
        # Open the closed WAL journal before enumerating archive files: SQLite
        # may create its read-only WAL/SHM sidecars on the first reader.
        journal=records(snapshot.journal_path)
        expected=manifest(out)
        (out.parent/(out.name+'_MANIFEST.json')).write_text(json.dumps(expected,indent=1))
        if segments is None:
            verified=verify_epoch_trial_evidence(out/'trial_evidence.ndjson',snapshot.journal_path,
                verified_config=private_session(owner).risk.risk_config, verified_genesis=private_session(owner).genesis, frames_path=out/'frames.ndjson',
                expected_final_sha256=evidence.previous)
        else:
            verified=verify_epoch_trial_evidence_streaming(sorted(out.glob('evidence-*.ndjson')),snapshot.journal_path,
                verified_config=private_session(owner).risk.risk_config, verified_genesis=private_session(owner).genesis,
                frames_paths=sorted(out.glob('frames-*.ndjson')),expected_final_sha256=evidence.previous)
        if verifier is not None:
            economic=verifier(out=out,owner=owner,snapshot=snapshot,plan=plan,expected=expected,verified=verified,end=end)
        elif False:
            economic=report(out,expected)
        elif disabled:
            # No cycle, hence no checkpoint to replay: the journal holds the session's GENESIS only.
            economic=dict(L1=verified,L2=dict(status='NOT_APPLICABLE_EXECUTION_DISABLED',
                journal_record_types=sorted({r.event_type for r in journal})),L3='NOT_EXECUTED',L4='NOT_EXECUTED',
                valid_for_economics=False)
        else:
            # Full final replay is independent. Per-checkpoint report's O(n^2)
            # cost is offline and separately exercised on the short v3 cases.
            session=private_session(owner)
            from recovery.recovery_files.streaming_replay import replay_journal
            from recovery.recovery_files.state_bridge import RecoveryIncompleteError
            tail=None
            try:
                replay = replay_journal(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)
            except RecoveryIncompleteError:
                # Only a quarantined fail-stop may leave an unresolved cycle; it is reported, never resumed.
                if end.get('quarantine') is None:raise
                replay = replay_journal(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis,
                                        allow_incomplete=True)
                tail=[r.event_type for r in replay.tail_records]
            equal = replay.witness_sha256 == session.journal._verified_prefix.state.witness_sha256
            status=('FINAL_REPLAY_VERIFIED' if tail is None else 'EXPECTED_FAIL_STOP_TAIL_CHECKPOINT_VERIFIED') if equal else 'DIFFERENT'
            economic=dict(L1=verified,L2=dict(status=status,unresolved_tail=tail,
                last_checkpoint_matches=replay.checkpoint_record==session.last_checkpoint,
                current_owner_differences=[] if equal else ['WITNESS_DIFFERS'], clock=replay.clock),
                L3='NOT_EXECUTED',L4='NOT_EXECUTED',valid_for_economics=False)
        metrics={key:quantiles([r[key] for r in rows if r[key] is not None]) for key in
            ('physical_D_to_route_ms','physical_D_to_feedback_ms','physical_D_to_completion_ms','lateness_ms')
            if any(r[key] is not None for r in rows)}
        cycle_rows=([r['payload'] for r in read_epoch_evidence(out/'trial_evidence.ndjson') if r['kind']=='CYCLE'] if segments is None
                    else list(_Rows(sorted(out.glob('evidence-*.ndjson'))).payloads('CYCLE')))
        placements,cancels,acks,confirms={},{},{},{}
        for row in cycle_rows:
            for kind,cid,*_ in row['intents']:
                (placements if kind=='PLACE' else cancels).setdefault(cid,row['decision_local_ms'])
            for response in row['responses']:
                if response['type'] in ('ORDER_ACCEPTED','CANCEL_CONFIRMED'):
                    (acks if response['type']=='ORDER_ACCEPTED' else confirms).setdefault(response['client_order_id'],row['decision_local_ms'])
        restricted=[c for c in cycle_rows if 'RECONCILIATION_UNAVAILABLE' in c['risk']['reasons']]
        result=dict(segments=None if segments is None else dict(policy=segments,sealed=segmenter.sealed,
                budget_bytes=segment_budget,drain_requested_at=drain_requested_at,written_bytes=segmenter.written_bytes(),
                provisional=markers if provisional else None,
                seal_ms=quantiles(seal_ms) if seal_ms else None),q0_only=q0_only,trade_id_store=None if not trade_id_store else dict(rows=source._trade_id_store.rows,
                file_bytes=(out/'trade_ids.sqlite').stat().st_size,stored=source.metrics.get('trade_ids_stored'),
                in_ram_ids=len(source._trade_ids)),parent_profile=parent,progressive=progressive,
            verification_ms=quantiles(verification) if verification else None,heap=heap_report,fault_index=fault_index,feed_trade_identity=dict(ids=len(source._trade_ids),accounted_bytes=source._trade_id_bytes,
                capacity=dict(ids=source.max_trade_ids,bytes=source.max_trade_id_bytes)),renewals=renewer.results,clock_status=owner.clock_status,scenario=scenario,duration=duration,requested_opening=t.opening_cycles,summary=end,preflight_blocking_ms=preflight_ms,
            native_finish_ms=native_finish_ms,
            native_response_counts=dict(Counter(p['type'] for c in cycle_rows for p in c['responses'])),
            restricted_cycles=len(restricted),restricted_place_intents=sum(i[0]=='PLACE' for c in restricted for i in c['intents']),
            opening_cycles_observed=sum(bool(r['opening']['allowed']) for r in cycle_rows),
            ack_age_ms=[acks[c]-placements[c] for c in acks if c in placements],
            cancel_age_ms=[confirms[c]-cancels[c] for c in confirms if c in cancels],
            evidence=verified,journal_report=economic,rows=rows,skipped_slots=schedule.skipped_slots,
            genesis_checkpoint_version=json.loads(journal[0].payload_json)['configuration'].get('checkpoint_version'),
            checkpoint_versions=sorted({json.loads(r.payload_json)['version'] for r in journal if r.event_type=='RECOVERY_STATE_CHECKPOINT'}),
            loop_ms=quantiles([r['loop_ms'] for r in rows]) if rows else None,
            wall_s=time.perf_counter()-wall,cpu_s=time.process_time()-cpu,peak_rss_mib=memory()[1]/2**20,
            qualification='ACCELERATED_OFFLINE_FIXTURE_NOT_REAL_TIME',q0_expiry_ns=q.expires_monotonic_ns,
            deadlines=dict(route_ms=65,feedback_ms=120,loop_ms=250),declaration=declaration,metrics=metrics,
            violations={key:[r['index'] for r in rows if r[key] is not None and r[key]>budget] for key,budget in (
                ('physical_D_to_route_ms',65),('physical_D_to_feedback_ms',120),('loop_ms',250),
                ('physical_D_to_completion_ms',120),
                ('lateness_ms',250),
                ('synthetic_D_to_route_ms',65),('synthetic_D_to_feedback_ms',120),
                ('synthetic_D_to_completion_ms',120))})
        (out.parent/(out.name+'_RESULT.json')).write_text(json.dumps(result,indent=1,default=str))
        return result
    finally:
        if private_session(owner):private_session(owner)._close()
        loop.run_until_complete(source.close()); loop.close()
        if trade_id_store and source.failure=='TRADE_ID_STORE_COUNT_MISMATCH':
            raise RuntimeError('A4 store row count differs from the IDs the driver accepted')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True);p.add_argument('--metadata',required=True)
    p.add_argument('--duration',type=int,default=1800);p.add_argument('--limit',type=int)
    p.add_argument('--fault-after-renewal',action='store_true')
    p.add_argument('--heap-marks',type=int,nargs='*',default=())
    p.add_argument('--progressive',action='store_true')
    p.add_argument('--trade-id-store',action='store_true')
    p.add_argument('--q0-only',action='store_true')
    p.add_argument('--disabled',action='store_true',help="the live runner's execution-disabled path")
    p.add_argument('--pace-ms',type=int,default=0)
    p.add_argument('--segments',action='store_true',help='D-LR-10 sealed segments with the default policy')
    p.add_argument('--segment-frames',type=int);p.add_argument('--segment-bytes',type=int);p.add_argument('--segment-seconds',type=int)
    p.add_argument('--segment-budget-bytes',type=int)
    p.add_argument('--journal-dictionary',help='PROTOTYPE: container 7 with the shipped dictionary of this SHA-256')
    p.add_argument('--scenario',choices=('flat','churn','fills','route_fault','feedback_fault','completion_fault','late','expiry'),default='churn')
    a=p.parse_args();meta=json.loads(Path(a.metadata).read_bytes());meta=meta.get('markets',meta).get('ETH/USDT',meta)
    segments=None
    if a.segments or a.segment_frames or a.segment_bytes or a.segment_seconds:
        segments=dict(DEFAULT_POLICY)
        segments.update({k:v for k,v in (('max_frames',a.segment_frames),('max_bytes',a.segment_bytes),
                                         ('max_seconds',a.segment_seconds)) if v is not None})
    with offline_only():r=run(a.output,meta,duration=a.duration,scenario=a.scenario,limit=a.limit,
                              fault_after_renewal=a.fault_after_renewal,heap_marks=tuple(a.heap_marks),
                              progressive=a.progressive,trade_id_store=a.trade_id_store,q0_only=a.q0_only,pace_ms=a.pace_ms,
                              segments=segments,segment_budget=a.segment_budget_bytes,journal_dictionary=a.journal_dictionary,
                              disabled=a.disabled)
    print(json.dumps({k:r[k] for k in ('scenario','summary','loop_ms','checkpoint_versions','genesis_checkpoint_version')}))


if __name__=='__main__':main()
