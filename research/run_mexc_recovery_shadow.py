"""Opt-in public-only ETH/USDT Shadow. No QuoteEngine/OMS/route/advance.

python -B -m research.run_mexc_recovery_shadow --live --plan <json> --output <outside-repo>
All numeric inputs are explicit trial assumptions. Percentiles never qualify P/B.
"""
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, fields
from decimal import Decimal
from enum import Enum
import json
from pathlib import Path
import time
from uuid import uuid4

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.causal_clock import ClockQualification, TimedProfile
from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_files.risk_inputs_builder import require_timed_health_config
from integration.integration_files.shadow_consumer import build_shadow_market, drain_frames, percentiles
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_feed_evidence import MexcFrameBuffer, sample_receive_clock
from market_data.market_files.mexc_stream_supervisor import MexcStreamSupervisor
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from recovery.recovery_files.health_evidence import TimedHealthPolicy
from recovery.recovery_files.prepared_batch_journal import _risk
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_codec import config_payload
from replay.replay_files.raw_market_models import ClockSample
from research.run_mexc_feed_validation import _clock_probe
from risk.risk_files.risk_config import RiskConfig
from risk.risk_files.risk_models import ControlInputs, RiskAction, UnavailablePolicy, RiskLatch, LatchPhase


def json_scalar(value):
    if isinstance(value,Enum): return value.name
    raise TypeError('unsupported Shadow diagnostic value')


def risk_config(payload):
    """Read an explicit native canonical config; no defaults or threshold tuning."""
    enums = {'RiskAction':RiskAction,'UnavailablePolicy':UnavailablePolicy}
    def scalar(value):
        if not isinstance(value,dict): return value
        if set(value)=={'decimal'}: return Decimal(value['decimal'])
        if set(value)=={'enum','name'}: return enums[value['enum']][value['name']]
        raise ValueError('invalid native config scalar')
    args={}
    for field in fields(RiskConfig):
        if field.name=='hard_stop_unresolved_after_ms':
            args[field.name]=payload[field.name]
        else:
            args[field.name]=field.type(**{k:scalar(v) for k,v in payload[field.name].items() if v!={'unset':True}})
    result=RiskConfig(**args)
    if config_payload(result)!=payload: raise ValueError('native Risk configuration differs')
    return result


def validate_plan(plan):
    limits={'duration_seconds':(1,600),'poll_ms':(10,100),'startup_seconds':(1,20),
        'http_timeout_ms':(1000,20000),
        'max_frames':(1,10000),'max_bytes':(1024,32*1024*1024),'trade_retention_limit':(1,10000),
        'max_loop_block_ms':(1,100),'quantization_ms':(0,1000),'server_event_skew_ms':(0,1000),
        'drift_ppm':(0,1000),'wall_tolerance_ns':(0,10_000_000)}
    expected=set(limits)|{'timed_profile','health_policy','owner_inputs','risk_config'}
    if set(plan)!=expected: raise ValueError('complete explicit Shadow plan required')
    for key,(low,high) in limits.items():
        if type(plan[key]) is not int or not low<=plan[key]<=high: raise ValueError('invalid Shadow limit: '+key)
    require_timed_health_config(risk_config(plan['risk_config']))
    TimedHealthPolicy(**plan['health_policy'])
    if plan['owner_inputs']['quote_config']['bid_target_notional']!=0 or plan['owner_inputs']['quote_config']['ask_target_notional']!=0:
        raise ValueError('Shadow quote budgets must be zero')
    timing=plan['timed_profile']
    if set(timing)!={'publication_delay_ms','routing_budget_ms','feedback_budget_ms','max_step_ms','expiry_margin_ms','completeness_ref'}:
        raise ValueError('explicit native timed profile required')
    for key,value in timing.items():
        if key=='completeness_ref':
            if type(value) is not str or not value.strip() or len(value)>128: raise ValueError('invalid completeness reference')
        elif type(value) is not int or value<0: raise ValueError('invalid native timing assumption: '+key)
    if timing['max_step_ms']<1 or timing['feedback_budget_ms']<timing['routing_budget_ms']:
        raise ValueError('invalid native step or budget')
    return plan


def initialize_owner(owner, root, market, source, qualification, plan):
    values=plan['owner_inputs']
    constraints=InstrumentConstraints(**values['instrument_constraints'])
    execution=ExecutionConstraints(constraints,**values['execution_constraints'])
    account=AccountingState('ETH/USDT',Decimal(0),Decimal(values['quote_quantity']),None,Decimal(0),Decimal(0))
    risk=start_risk_session(account,market,risk_config(plan['risk_config']),RiskLatch(LatchPhase.NORMAL,None,(),None))
    profile=TimedProfile(qualification=qualification,clock_sampler=sample_receive_clock,**plan['timed_profile'])
    observed=sample_receive_clock()
    initial=qualification.exchange_interval(observed.monotonic_before_ns)[0]-profile.publication_delay_ms
    return owner.initialize_fresh_session(session_root=root,market_state=market,initial_exchange_ms=initial,
        accounting_state=account,risk_session=risk,risk_control=ControlInputs(False),
        fee_schedule=FeeSchedule(**{k:Decimal(v) for k,v in values['fee_schedule'].items()}),
        quote_config=QuoteConfig(**values['quote_config']),instrument_constraints=constraints,execution_constraints=execution,
        inventory_config=InventoryConfig(**values['inventory_config']),latency_config=PaperLatencyConfig(**values['latency_config']),
        timed_profile=profile,market_data_source=source,health_policy=TimedHealthPolicy(**plan['health_policy']))


async def run_shadow(directory, plan, *, observer=None):
    validate_plan(plan)
    directory=Path(directory).resolve()
    repo=Path(__file__).resolve().parents[1]
    if directory==repo or repo in directory.parents: raise ValueError('Shadow output must stay outside repository')
    directory.mkdir(parents=True,exist_ok=False)
    (directory/'plan.json').write_text(json.dumps(plan,indent=2,allow_nan=False))
    supervisor=MexcStreamSupervisor(('ETH/USDT',),startup_timeout_seconds=plan['startup_seconds'],
                                    exchange_factory=lambda shared:source)
    source=None
    owner=RecoveryCoordinator()
    metrics={key:[] for key in ('receipt_to_consumer_ms','receive_to_available_ms','publication_minus_receive_wall_ms',
        'snapshot_to_shadow_ms','receipt_to_shadow_ms','recovery_ms','reconciliation_ms','health_ms','event_loop_lag_ms','snapshot_copy_ms','owner_initialize_ms','D_to_shadow_ms')}
    counts=Counter()
    causes=Counter()
    missing_counts=Counter()
    result=dict(decision='UNQUALIFIED',paper_qualified=False,execution_enabled=False,plan=plan,
                gates={key:'UNQUALIFIED' for key in ('Clock','P','B','Health','feature_availability','execution_model')})
    started=time.monotonic_ns()
    deadline=started+plan['duration_seconds']*1_000_000_000
    frame_count=written_bytes=0
    progress=dict(frames=0,bytes=0)
    last_top=None
    last_proof_sequence=None
    rows=0
    max_rows=plan['duration_seconds']*1000//plan['poll_ms']+2
    expected=started
    frames_file=(directory/'frames.ndjson').open('xb')
    cycles_file=(directory/'observations.ndjson').open('x',encoding='utf-8')
    try:
        source=MexcCausalDriver(dict(newUpdates=True,enableRateLimit=True,timeout=plan['http_timeout_ms']),
            supervisor=supervisor.book_supervisor,frame_buffer=MexcFrameBuffer(uuid4().hex,
                provenance='CCXT_SHARED_CLIENT',max_frames=512,max_bytes=8*1024*1024,
                wall_monotonic_tolerance_ns=plan['wall_tolerance_ns']),
            max_trade_ids=plan['trade_retention_limit'])
        result['source_pins_verified']=True
        result['snapshot_requests']=[]
        result['throttle_observations']=[]
        original_snapshot=source.fetch_order_book
        async def snapshot(*args,**kwargs):
            if result['snapshot_requests']: raise ValueError('Shadow permits one bootstrap snapshot attempt')
            row=dict(started=asdict(sample_receive_clock()))
            result['snapshot_requests'].append(row)
            try:
                book=await original_snapshot(*args,**kwargs)
                row.update(outcome='RECEIVED',nonce=book.get('nonce'))
                return book
            except BaseException as error:
                row.update(outcome=type(error).__name__,error=str(error))
                raise
            finally: row['ended']=asdict(sample_receive_clock())
        source.fetch_order_book=snapshot
        original_throttle=source.throttle
        async def throttle(cost=None):
            if len(result['throttle_observations'])>=64: raise ValueError('Shadow throttle telemetry capacity exceeded')
            row=dict(cost=cost,started_ns=time.monotonic_ns())
            result['throttle_observations'].append(row)
            try: return await original_throttle(cost)
            finally: row['elapsed_ms']=(time.monotonic_ns()-row['started_ns'])/1e6
        source.throttle=throttle
        # Pure diagnostics around the original publisher. No retained policy
        # snapshot, altered receipt, cache or source mutation is introduced.
        original_publish=source._publish
        def publish():
            nonlocal last_top,last_proof_sequence
            original_publish()
            proof=source._health_book
            if proof is not None and proof.frame.receipt.sequence!=last_proof_sequence:
                counts['book_publications']+=1
                if last_top is not None and proof.top!=last_top: counts['effective_top_changes']+=1
                last_top,last_proof_sequence=proof.top,proof.frame.receipt.sequence
        source._publish=publish
        if observer is not None:
            qualification=await observer.qualify(source,deadline,plan,directory)
        else:
            sample=await _clock_probe(source.fetch_time)
            result['clock_probe']=sample
            if 'error' in sample or sample['clock_anomalies']: raise ValueError('public Clock acquisition failed')
            anchor=sample_receive_clock()
            qualification=ClockQualification(ClockSample(**sample['sample']),anchor,deadline,
                plan['quantization_ms'],plan['server_event_skew_ms'],plan['drift_ppm'],plan['wall_tolerance_ns'],
                'D14A_CONDITIONAL_ACQUISITION_ONLY')
        await supervisor.start()
        # start() returns without yielding after task creation. Set the bound
        # before the first consumer task can append a normalized trade.
        stream=supervisor.streams['ETH/USDT']
        stream['raw_state']['trade_retention_limit']=plan['trade_retention_limit']
        expected=time.monotonic_ns()
        while time.monotonic_ns()<deadline:
            if observer is not None and hasattr(observer,"before_iteration"):
                # Acquisition may yield only before snapshot/Recovery composition.
                await observer.before_iteration(source,qualification)
            now=time.monotonic_ns()
            if rows>=max_rows: raise ValueError('Shadow telemetry capacity exceeded')
            metrics['event_loop_lag_ms'].append(max(0,now-expected)/1e6)
            counts['peak_driver_backlog']=max(counts['peak_driver_backlog'],source.backlog)
            counts['peak_driver_bytes']=max(counts['peak_driver_bytes'],source.held_bytes)
            batch,frame_count,written_bytes=drain_frames(source,frames_file,count=frame_count,written_bytes=written_bytes,
                max_frames=plan['max_frames'],max_bytes=plan['max_bytes'],metrics=metrics,progress=progress)
            if observer is not None: observer.frames(source,qualification,batch)
            counts['normalized_trade_events_drained']+=len(stream['trade_events'])
            stream['trade_events'].clear()  # Original canonical frames were retained above.
            counts['peak_trade_window']=max(counts['peak_trade_window'],len(stream['trade_window']))
            if source.failure or source.frame_buffer.failure: raise ValueError(source.failure or source.frame_buffer.failure)
            status=supervisor.book_supervisor.books['ETH/USDT']
            if status.state in (BookValidity.INVALID,BookValidity.FAIL_STOP): raise ValueError(status.invalidation_reason)
            row=dict(index=rows,observed=asdict(sample_receive_clock()),frames_transferred=len(batch),book_state=status.state.value)
            if status.state is BookValidity.ACTIVE:
                result.setdefault('active_since_ns',time.monotonic_ns())
                proof=source.health_book()
                copy_started=time.monotonic_ns()
                market,available,missing=build_shadow_market(source,stream['raw_state'],qualification)
                metrics['snapshot_copy_ms'].append((time.monotonic_ns()-copy_started)/1e6)
                missing_counts.update(missing)
                row.update(snapshot_available=asdict(available),missing_features=missing,book_sequence=proof.frame.receipt.sequence,
                           market=asdict(market),prefix_sha256=proof.frame.prefix_sha256)
                raw_top=tuple(stream['raw_state'].get(k) for k in ('best_bid','best_ask','bid_quantity','ask_quantity'))
                if all(v is not None for v in raw_top):
                    counts['raw_ticker_comparisons']+=1
                    counts['raw_ticker_top_differs']+=raw_top!=proof.top
                if not missing:
                    if owner.state is RecoveryState.BOOT_SAFE:
                        session_start=sample_receive_clock()
                        initialization_started=time.monotonic_ns()
                        initialize_owner(owner,directory/'recovery',market,source,qualification,plan)
                        metrics['owner_initialize_ms'].append((time.monotonic_ns()-initialization_started)/1e6)
                        if observer is not None: observer.started(source,qualification,owner,session_start,plan)
                    # No await/yield from snapshot copy through owned Recovery.
                    before=time.monotonic_ns()
                    observation=owner.observe_timed_shadow(market_state=market,risk_control=ControlInputs(False))
                    after=time.monotonic_ns()
                    metrics['recovery_ms'].append((after-before)/1e6)
                    metrics['D_to_shadow_ms'].append((after-observation.decision.monotonic_before_ns)/1e6)
                    metrics['reconciliation_ms'].append(observation.reconciliation_ns/1e6)
                    metrics['health_ms'].append(observation.health_ns/1e6)
                    metrics['snapshot_to_shadow_ms'].append((after-available.monotonic_before_ns)/1e6)
                    metrics['receipt_to_shadow_ms'].append((after-proof.frame.receipt.clock.monotonic_before_ns)/1e6)
                    counts[observation.status]+=1
                    row.update(shadow_status=observation.status,decision=asdict(observation.decision),
                        reconciliation_available=asdict(observation.reconciled_at),
                        health=asdict(observation.health) if observation.health else None,
                        risk_decision=_risk(observation.risk_decision) if observation.risk_decision else None,
                        recovery_ms=(after-before)/1e6,reconciliation_ms=observation.reconciliation_ns/1e6,
                        health_ms=observation.health_ns/1e6)
                    if observation.health:
                        causes.update(s.cause for s in (observation.health.stream_health,observation.health.reconciliation,
                                                       observation.health.exchange_clock_skew))
                else:
                    counts['FEATURES_INCOMPLETE']+=1
            else:
                counts['BOOTSTRAP']+=1
            cycles_file.write(json.dumps(row,allow_nan=False,default=json_scalar)+'\n')
            rows+=1
            frames_file.flush()
            cycles_file.flush()
            block_ms=(time.monotonic_ns()-now)/1e6
            counts['max_loop_block_us']=max(counts['max_loop_block_us'],int(block_ms*1000))
            if block_ms>plan['max_loop_block_ms']: raise ValueError('SHADOW_LOOP_BLOCK_BUDGET_EXCEEDED')
            expected=now+plan['poll_ms']*1_000_000
            await asyncio.sleep(max(0,expected-time.monotonic_ns())/1e9)
        if observer is not None:
            result['supervised_diagnostics']=await observer.finish(source,qualification)
        result['stop_reason']='DURATION_LIMIT'
    except BaseException as error:
        result.update(stop_reason='FAULT',error_type=type(error).__name__,error=str(error))
        health=getattr(getattr(error,'risk_inputs',None),'health',None)
        if health:
            result['fault_health']=asdict(health)
            causes.update(s.cause for s in (health.stream_health,health.reconciliation,health.exchange_clock_skew))
        decision=getattr(error,'risk_decision',None)
        if decision: result['fault_risk_decision']=_risk(decision)
    finally:
        if observer is not None:
            try: result['supervised_diagnostics']=observer.close()
            except BaseException as error: result['supervised_diagnostics_error']=str(error)
        frame_count,written_bytes=progress['frames'],progress['bytes']
        feed_stopped=time.monotonic_ns()
        result['feed_horizon_ms']=(feed_stopped-started)/1e6
        result['retained_at_stop_rows']=0
        result['retained_at_stop_bytes']=0
        if source is not None:
            # Keep the Supervisor's native shutdown order. Its task teardown can
            # yield before driver.close: append any new raw suffix at that exact
            # boundary, with no yield before native intentional-close is set.
            archived=set()
            stop_path=directory/'retained_at_stop.ndjson'
            def retain_stop_receipts():
                with stop_path.open('ab') as retained:
                    groups=(('FINALIZED_UNTRANSFERRED',(frame.receipt for frame in source._output)),
                            ('PENDING_PUBLICATION',(entry['receipt'] for entry in source._pending)),
                            ('CAPTURE_BUFFERED',iter(source.frame_buffer._frames)))
                    for stage,receipts in groups:
                        for receipt in receipts:
                            key=(receipt.source_id,receipt.transport_generation,receipt.sequence)
                            if key in archived: continue
                            value=asdict(receipt)
                            value['frame']={'hex':receipt.frame.hex()}
                            row=(json.dumps(dict(native_stage=stage,receipt=value),allow_nan=False)+'\n').encode()
                            if (frame_count+result['retained_at_stop_rows']>=plan['max_frames'] or
                                written_bytes+result['retained_at_stop_bytes']+len(row)>plan['max_bytes']):
                                raise ValueError('Shadow stop evidence capacity exceeded')
                            if retained.write(row)!=len(row): raise OSError('incomplete stop evidence write')
                            result['retained_at_stop_rows']+=1
                            result['retained_at_stop_bytes']+=len(row)
                            archived.add(key)
                    retained.flush()
            try:
                with stop_path.open('xb'): pass
                retain_stop_receipts()
            except BaseException as error: result['stop_evidence_error']=f'{type(error).__name__}: {error}'
            original_close=source.close
            async def close_with_retained_suffix():
                try: retain_stop_receipts()
                except BaseException as error: result['stop_evidence_error']=f'{type(error).__name__}: {error}'
                finally: await original_close()
            source.close=close_with_retained_suffix
        if owner.state is RecoveryState.RUNNING:
            if result.get('stop_reason')=='FAULT':
                try: owner.observe_timed_shadow(market_state=market,risk_control=ControlInputs(True))
                except BaseException as error:
                    result['shutdown_stop_reason']=f'{type(error).__name__}: {error}'
                    if getattr(error,'risk_decision',None): result['shutdown_risk_decision']=_risk(error.risk_decision)
        if owner.state is RecoveryState.RUNNING:
            try: owner.halt()
            except BaseException as error: result['halt_error']=f'{type(error).__name__}: {error}'
        result['native_owner_shutdown_ms']=(time.monotonic_ns()-feed_stopped)/1e6
        result['recovery_state']=owner.state.value
        if owner.session_snapshot:
            snapshot=owner.session_snapshot
            result['owner_snapshot']=asdict(snapshot)
            if snapshot.paper_orders or snapshot.execution_responses or snapshot.completed_cycles:
                result['execution_contract_violation']=True
        try: await supervisor.close()
        except BaseException as error: result['supervisor_close_error']=f'{type(error).__name__}: {error}'
        if source is not None and source not in supervisor.contexts:
            try: await source.close()
            except BaseException as error: result['driver_close_error']=f'{type(error).__name__}: {error}'
        result['total_shutdown_ms']=(time.monotonic_ns()-feed_stopped)/1e6
        for stream in (frames_file,cycles_file):
            try: stream.close()
            except BaseException as error:
                result.setdefault('evidence_close_errors',[]).append(f'{type(error).__name__}: {error}')
        result.update(counts=dict(counts),health_causes=dict(causes),missing_features=dict(missing_counts),
            frames_transferred=frame_count,evidence_bytes=written_bytes,observations=rows,
            metrics={key:percentiles(value) for key,value in metrics.items()},
            supervisor_errors=supervisor.errors,supervisor_closed=supervisor._closed,
            feed_acquisition_qualified=bool(result.get('source_pins_verified') and result.get('active_since_ns')),
            driver_metrics=dict(source.metrics) if source else {},driver_failure=source.failure if source else None)
        result['feature_snapshots_observed']=counts['FEATURES_INCOMPLETE']+counts['OBSERVED']+counts['HEALTH_VETO']
        if source:
            result['binary_frames_received']=source.frame_buffer.total_frames
            result['binary_bytes_received']=source.frame_buffer.total_bytes
            result['book_status']=asdict(supervisor.book_supervisor.books['ETH/USDT'])
            result['untransferred_finalized_frames']=len(source._output)
            result['unresolved_on_close']=source.metrics['unfinalized_on_close']
        (directory/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False,default=json_scalar))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--plan',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    if not args.live: parser.error('public acquisition requires explicit --live')
    result=asyncio.run(run_shadow(args.output,json.loads(Path(args.plan).read_text())))
    print(json.dumps({key:result.get(key) for key in ('decision','stop_reason','error','frames_transferred','observations')},indent=2))
    return 0 if result.get('stop_reason')=='DURATION_LIMIT' else 1


if __name__=='__main__': raise SystemExit(main())
