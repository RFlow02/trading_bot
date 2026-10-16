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
from .plan import build_plan
from .safety import PROFILE
from .safety import canonical_diff

HERE=Path(__file__).resolve().parent
MS=1_000_000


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


def run(output,metadata,*,duration=1800,scenario='churn',limit=None,variant=None,verifier=None,profile=PROFILE,
        progressive=False):
    """variant(plan) may return a declared storage variant of the validated plan;
    verifier(**context) replaces the L2 check (long-run v4). None keeps G3 behavior."""
    out=Path(output).resolve()
    if out.is_relative_to(HERE.parents[1]): raise ValueError('external evidence required')
    out.mkdir(parents=True,exist_ok=False)
    plan,declaration=build_plan(archived_shape(),metadata,duration_s=duration,profile=profile)
    if variant is not None: plan=variant(plan)
    t=TrialTiming(**plan['trial']); d=declaration['timing']['assumptions']
    anchor=ReceiveClock(**d['anchor'])
    q=ClockQualification(ClockSample(**d['sample']),anchor,
        anchor.monotonic_after_ns+(plan['bootstrap_seconds']*1000+t.required_q0_ms())*MS,
        d['quantization_ms'],d['server_event_skew_ms'],d['drift_ppm'],d['wall_monotonic_tolerance_ns'],
        'OFFLINE_ARCHIVED_Q0_SHAPE_FINITE_FIXTURE',d['local_drift_ppm'])
    # Bootstrap completes five seconds before its bound; expiry is unchanged.
    start=anchor.monotonic_after_ns+(plan['bootstrap_seconds']-5)*1000*MS
    clock=Timeline(q,start-40*MS)
    loop=asyncio.new_event_loop()
    async def create():
        source,client=driver(clock_sampler=clock.sample)
        client.connection=SimpleNamespace(closed=False)
        source.fetch_order_book=AsyncMock(return_value=dict(symbol='ETH/USDT',bids=[[99.95,10.]],asks=[[100.05,10.]],
            timestamp=q.exchange_interval(clock.at)[0]-1100,datetime=None,nonce=100))
        send_depth(source,client,bids=(('99.95','10'),))
        send_depth(source,client,103,105,bids=(('99.95','10'),))
        await source.load_order_book(client,'orderbook:ETH/USDT','ETH/USDT')
        return source,client,drain(source)
    source,client,prefix=loop.run_until_complete(create())
    owner=RecoveryCoordinator(); tracker=LastTradeTracker()
    venue=VenueContract(json.dumps(metadata),plan['venue_last_trade_max_age_ms'],tracker)
    rows=[]; end=None; preflight_ms=None; wall=time.perf_counter(); cpu=time.process_time()
    try:
        def market(at):
            local=q.local_ms(clock.observation(at)); timestamp=q.exchange_interval(at)[0]-1100
            top=source.health_book().top
            return replace(market_at(local),symbol='ETH/USDT',best_bid=top[0],best_ask=top[1],bid_quantity=top[2],ask_quantity=top[3],
                ticker_timestamp_ms=timestamp,depth_timestamp_ms=timestamp,trade_timestamp_ms=timestamp)
        clock.at=start
        with patch.object(runner,'sample_receive_clock',clock.sample):
            snapshot,constraints=runner.initialize_paper_owner(owner,out/'recovery',market(start),source,q,plan,t,venue,clock.observation(start))
        adapter=MarketEventAdapter(source,execution_constraints=constraints,start_frontier_ms=snapshot.paper_time_ms,
            session_start=clock.observation(start),max_pending_events=plan['max_pending_events'],last_trades=tracker)
        evidence=TrialEvidence(out/'trial_evidence.ndjson',max_bytes=plan['evidence_max_bytes'])
        trial=SupervisedTrial(owner=owner,adapter=adapter,tracker=tracker,venue=venue,timing=t,qualification=q,
            evidence=evidence,clock=lambda:clock.observation(clock.at+35*MS),
            execution_enabled=dict(consent_sha256='OFFLINE_TEST_ONLY',execution='PAPER_SIMULATED_ONLY'),
            header=dict(offline_fixture=True,checkpoint_version=plan['owner_inputs']['checkpoint_version'],
                        safety_profile=plan['owner_inputs']['safety_profile']),
            latency=PaperLatencyConfig(**plan['owner_inputs']['latency_config']),
            **(dict(diagnostics=DIAGNOSTICS_SCHEMA_V3) if plan['owner_inputs'].get('execution_diagnostics')=='V3' else {}))
        def binary(v):
            if type(v) is bytes:return dict(hex=v.hex())
            if type(v) is Decimal:return dict(decimal=str(v))
            raise TypeError(type(v).__name__)
        with (out/'frames.ndjson').open('wb') as frames:
            for frame in prefix:frames.write((json.dumps(asdict(frame),default=binary,separators=(',',':'))+'\n').encode())
            count=source.metrics['consumed']; written=frames.tell()
            schedule=DecisionSchedule(origin_ns=start,cadence_ms=1000,mode='ABSOLUTE',min_spacing_ms=t.min_spacing_ms)
            for index in range((limit or t.max_trial_cycles)+1):
                iteration_started=time.perf_counter_ns()
                at=start+35*MS if index==0 else schedule.due_ns
                if scenario=='expiry' and index==5: at=q.expires_monotonic_ns-5*MS
                if scenario=='late' and index==5: at+=1500*MS
                clock.at=at-10*MS
                shift=.2 if scenario=='churn' and index%4>=2 else 0.
                bid,ask=99.95+shift,100.05+shift
                old=source.health_book().top; nonce=source.orderbooks['ETH/USDT']['nonce']
                event_time=q.exchange_interval(min(at,q.expires_monotonic_ns-20*MS))[0]-1010
                raw=wrapper(depth(head=str(nonce+1),tail=str(nonce+1),
                    bids=(((str(old[0]),'0'),) if old[0]!=bid else ())+((str(bid),str(10+index%2)),),
                    asks=(((str(old[1]),'0'),) if old[1]!=ask else ())+((str(ask),'10'),)), 'depth',send=event_time)
                source.handle_message(client,raw)
                prints=deal(price='100.00',quantity='0.1',side=1,time=event_time+2,trade_id=f't{index}')
                if scenario=='fills' and index>=5:
                    prints=deal(price='99.00',quantity='0.1',side=2,time=event_time+1,trade_id=f'f{index}')+prints
                source.handle_message(client,wrapper(prints,send=event_time+3))
                _,count,written=adapter.drain(frames,count=count,written_bytes=written,max_frames=plan['max_frames'],
                    max_bytes=plan['max_bytes'],metrics=defaultdict(list))
                frames.flush()
                slot=dict(phase='ARMING') if index==0 else schedule.start(at)
                offsets=(10,66,80,90) if scenario=='route_fault' and index==5 else (
                    (10,15,121,130) if scenario=='feedback_fault' and index==5 else (
                    (10,15,20,121) if scenario=='completion_fault' and index==5 else (10,15,20,30)))
                clock.cycle(at,offsets)
                started=time.perf_counter_ns()
                if index==0:
                    clock.queue=clock.queue[:2]
                    trial.preflight(market(at),backlog_frames=0,schedule=slot)
                    preflight_ms=(time.perf_counter_ns()-iteration_started)/1e6
                    schedule=DecisionSchedule(origin_ns=at,cadence_ms=1000,mode='ABSOLUTE',min_spacing_ms=t.min_spacing_ms)
                    if trial.stop_reason:break
                    continue
                outcome=trial.cycle(market(at),schedule=slot)
                elapsed=(time.perf_counter_ns()-started)/1e6
                points=clock.points
                rows.append(dict(index=index,supervised_call_ms=elapsed,
                    loop_ms=(time.perf_counter_ns()-iteration_started)/1e6,
                    physical_D_to_route_ms=(points[3]-points[1])/1e6 if len(points)>3 else None,
                    physical_D_to_feedback_ms=(points[4]-points[1])/1e6 if len(points)>4 else None,
                    physical_D_to_completion_ms=(points[5]-points[1])/1e6 if len(points)>5 else None,
                    synthetic_D_to_route_ms=offsets[1] if len(points)>3 else None,
                    synthetic_D_to_feedback_ms=offsets[2] if len(points)>4 else None,outcome=outcome,
                    synthetic_D_to_completion_ms=offsets[3] if len(points)>5 else None,
                    lateness_ms=slot['lateness_ns']/1e6,rss_mib=memory()[0]/2**20))
                if progressive and not trial.stop_reason:
                    # D-LR-9: in the slack after the cycle, never inside D->completion.
                    verification_started=time.perf_counter_ns()
                    owner.advance_verification()
                    rows[-1]['verification_ms']=(time.perf_counter_ns()-verification_started)/1e6
                schedule.next_due(at+35*MS)
                if trial.stop_reason:break
        finish_started=time.perf_counter_ns()
        end=trial.finish('FIXTURE_LIMIT' if not trial.stop_reason else None)
        native_finish_ms=(time.perf_counter_ns()-finish_started)/1e6
        (out/'summary.json').write_text(json.dumps(dict(trial=end,closure=dict(status='OFFLINE_NOT_REAL_CLOSURE'),
            evidence_final_sha256=evidence.previous),indent=1))
        (out/'plan.json').write_text(json.dumps(plan,indent=1))
        (out/'market_metadata.json').write_text(json.dumps(metadata,indent=1))
        # Open the closed WAL journal before enumerating archive files: SQLite
        # may create its read-only WAL/SHM sidecars on the first reader.
        journal=records(snapshot.journal_path)
        expected=manifest(out)
        (out.parent/(out.name+'_MANIFEST.json')).write_text(json.dumps(expected,indent=1))
        verified=verify_trial_evidence(out/'trial_evidence.ndjson',snapshot.journal_path,frames_path=out/'frames.ndjson',
            expected_final_sha256=evidence.previous)
        if verifier is not None:
            economic=verifier(out=out,owner=owner,snapshot=snapshot,plan=plan,expected=expected,verified=verified,end=end)
        elif end['completed_cycles']<=100:
            economic=report(out,expected)
        else:
            # Full final replay is independent. Per-checkpoint report's O(n^2)
            # cost is offline and separately exercised on the short v3 cases.
            session=private_session(owner)
            restored=restore_owners(snapshot.journal_path,session.risk.risk_config,verified_genesis=session.genesis)
            live=_state(session.store,session.audit,session.accounting,session.fills,session.risk,session.ids,session.guard)
            replay=_state(restored.order_store,restored.audit_trail,restored.accounting_state,restored.processed_fill_ids,
                restored.risk_session,restored.id_generator,restored.local_time_guard)
            economic=dict(L1=verified,L2=dict(status='FINAL_REPLAY_VERIFIED',
                current_owner_differences=canonical_diff(replay,live),
                per_checkpoint_report='NOT_EXECUTED_LONG_CASE'),L3='NOT_EXECUTED',L4='NOT_EXECUTED',valid_for_economics=False)
        metrics={key:quantiles([r[key] for r in rows if r[key] is not None]) for key in
            ('physical_D_to_route_ms','physical_D_to_feedback_ms','physical_D_to_completion_ms','lateness_ms')
            if any(r[key] is not None for r in rows)}
        cycle_rows=[r['payload'] for r in read_evidence(out/'trial_evidence.ndjson') if r['kind']=='CYCLE']
        placements,cancels,acks,confirms={},{},{},{}
        for row in cycle_rows:
            for kind,cid,*_ in row['intents']:
                (placements if kind=='PLACE' else cancels).setdefault(cid,row['decision_local_ms'])
            for response in row['responses']:
                if response['type'] in ('ORDER_ACCEPTED','CANCEL_CONFIRMED'):
                    (acks if response['type']=='ORDER_ACCEPTED' else confirms).setdefault(response['client_order_id'],row['decision_local_ms'])
        restricted=[c for c in cycle_rows if 'RECONCILIATION_UNAVAILABLE' in c['risk']['reasons']]
        result=dict(scenario=scenario,duration=duration,requested_opening=t.opening_cycles,summary=end,preflight_blocking_ms=preflight_ms,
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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True);p.add_argument('--metadata',required=True)
    p.add_argument('--duration',type=int,default=1800);p.add_argument('--limit',type=int)
    p.add_argument('--scenario',choices=('flat','churn','fills','route_fault','feedback_fault','completion_fault','late','expiry'),default='churn')
    a=p.parse_args();meta=json.loads(Path(a.metadata).read_bytes());meta=meta.get('markets',meta).get('ETH/USDT',meta)
    with offline_only():r=run(a.output,meta,duration=a.duration,scenario=a.scenario,limit=a.limit)
    print(json.dumps({k:r[k] for k in ('scenario','summary','loop_ms','checkpoint_versions','genesis_checkpoint_version')}))


if __name__=='__main__':main()
