"""USER-run public-only acceptance. No long live run is part of implementation."""
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import time

from market_data.market_files.book_integrity import BookValidity, FaultKind, RecoveryLimits, RecoveryPolicy
from market_data.market_files.mexc_stream_supervisor import MexcStreamSupervisor
from replay.replay_files.validated_market_models import BookRecordSettings
from replay.replay_files.validated_market_recorder import ValidatedMarketRecorder
from research.mexc_adoption_probe import AdoptionProbe, ProbedValidatedMexc, FORMAT, SAMPLE_CAP, distribution, source_provenance
from research.mexc_reconnect_lifecycle import abort_public_transport as abort_transport


@dataclass(frozen=True)
class SoakConfig:
    symbols:tuple=('BTC/USDT','PYTH/USDT')
    duration_seconds:float=900
    book_policy:str='FAIL_STOP'
    transport_policy:str='FAIL_STOP'
    fault_times_seconds:tuple=()
    fault_kinds:tuple=()
    fault_durations_seconds:tuple=()
    fault_symbol:str='BTC/USDT'
    rest_cadence_seconds:float=120
    record:bool=False
    record_band_bps:float=100
    record_max_levels_per_side:int=5000
    recorder_queue_capacity:int=10000
    max_recovery_attempts:int=2
    recovery_window_seconds:float=600
    recovery_backoff_seconds:float=1
    recovery_backoff_multiplier:float=2
    startup_timeout_seconds:float=90

    def validate(self):
        if len(self.symbols)<2 or len(set(self.symbols))!=len(self.symbols):raise ValueError('at least two distinct public spot symbols required')
        for value in (self.duration_seconds,self.rest_cadence_seconds,self.startup_timeout_seconds):
            if not math.isfinite(value) or value<=0:raise ValueError('positive finite duration/cadence/timeout required')
        if self.fault_symbol not in self.symbols:raise ValueError('fault symbol must be subscribed')
        if len(self.fault_times_seconds)!=len(self.fault_kinds) or len(self.fault_kinds)!=len(self.fault_durations_seconds):
            raise ValueError('fault kinds, times and imposed durations must have equal lengths')
        previous=-1
        for stamp,kind,duration in zip(self.fault_times_seconds,self.fault_kinds,self.fault_durations_seconds):
            if not math.isfinite(stamp) or stamp<=previous or stamp<0 or stamp>=self.duration_seconds:raise ValueError('fault times must increase within the run')
            if not math.isfinite(duration) or duration<0:raise ValueError('nonnegative finite fault durations required')
            if kind not in ('transport','book_gap','book_crossed','explicit_invalidation'):raise ValueError('unknown fault kind')
            previous=stamp
        if type(self.recorder_queue_capacity) is not int or self.recorder_queue_capacity<1:raise ValueError('positive recorder queue required')
        BookRecordSettings(self.record_band_bps,self.record_max_levels_per_side)
        RecoveryLimits(self.max_recovery_attempts,self.recovery_window_seconds,self.recovery_backoff_seconds,self.recovery_backoff_multiplier)
        # Scope validation is shared with production, without making an Exchange or socket.
        from market_data.market_files.book_integrity import BookSupervisor
        BookSupervisor(book_policy=self.book_policy,transport_policy=self.transport_policy)


def expand(values,count,default):
    values=tuple(values or (default,))
    if count==0:return ()
    if len(values)==1:return values*count
    if len(values)!=count:raise ValueError('provide one value or one per fault time')
    return values


def parse_config(argv=None):
    p=argparse.ArgumentParser(description='Manual two-symbol MEXC adoption acceptance; public data only; default FAIL_STOP.')
    p.add_argument('--symbols',nargs='+',default=['BTC/USDT','PYTH/USDT'])
    p.add_argument('--duration-seconds',type=float,default=900)
    p.add_argument('--recovery-policy',choices=[x.value for x in RecoveryPolicy],default='FAIL_STOP',help='selects local or shared candidate for its proper fault scope')
    p.add_argument('--transport-recovery-policy',choices=['FAIL_STOP','SHARED_EXCHANGE_RESEED'],default=None,help='explicit shared policy for a mixed-scope soak')
    p.add_argument('--fault-kind',nargs='+',choices=['transport','book_gap','book_crossed','explicit_invalidation'],default=[])
    p.add_argument('--fault-times-seconds',nargs='+',type=float,default=[])
    p.add_argument('--fault-durations-seconds',nargs='+',type=float,default=[])
    p.add_argument('--fault-symbol',default='BTC/USDT')
    p.add_argument('--rest-cadence-seconds',type=float,default=120)
    p.add_argument('--recorder',action='store_true')
    p.add_argument('--record-band-bps',type=float,default=100)
    p.add_argument('--record-max-levels-per-side',type=int,default=5000)
    p.add_argument('--recorder-queue-capacity',type=int,default=10000)
    p.add_argument('--max-recovery-attempts',type=int,default=2)
    p.add_argument('--recovery-window-seconds',type=float,default=600)
    p.add_argument('--recovery-backoff-seconds',type=float,default=1)
    p.add_argument('--recovery-backoff-multiplier',type=float,default=2)
    p.add_argument('--startup-timeout-seconds',type=float,default=90)
    p.add_argument('--output-prefix',required=True,help='new output prefix, e.g. research/outputs/adoption_phase_a_20261005')
    args=p.parse_args(argv)
    try:
        count=len(args.fault_times_seconds)
        if count==0 and (args.fault_kind or args.fault_durations_seconds):raise ValueError('fault settings require explicit fault times')
        config=SoakConfig(symbols=tuple(args.symbols),duration_seconds=args.duration_seconds,
            book_policy='SYMBOL_INVALIDATE_RESEED' if args.recovery_policy=='SYMBOL_INVALIDATE_RESEED' else 'FAIL_STOP',
            transport_policy=args.transport_recovery_policy or ('SHARED_EXCHANGE_RESEED' if args.recovery_policy=='SHARED_EXCHANGE_RESEED' else 'FAIL_STOP'),
            fault_times_seconds=tuple(args.fault_times_seconds),fault_kinds=expand(args.fault_kind,count,'explicit_invalidation'),
            fault_durations_seconds=expand(args.fault_durations_seconds,count,2),fault_symbol=args.fault_symbol,
            rest_cadence_seconds=args.rest_cadence_seconds,record=args.recorder,record_band_bps=args.record_band_bps,
            record_max_levels_per_side=args.record_max_levels_per_side,recorder_queue_capacity=args.recorder_queue_capacity,
            max_recovery_attempts=args.max_recovery_attempts,recovery_window_seconds=args.recovery_window_seconds,
            recovery_backoff_seconds=args.recovery_backoff_seconds,recovery_backoff_multiplier=args.recovery_backoff_multiplier,
            startup_timeout_seconds=args.startup_timeout_seconds)
        config.validate()
        if config.duration_seconds<60:raise ValueError('live CLI requires at least 60 seconds; mock tests call the runner directly')
        if config.rest_cadence_seconds<30:raise ValueError('live REST cadence must be at least 30 seconds')
    except ValueError as error:p.error(str(error))
    return config,Path(args.output_prefix)


def output_paths(prefix):
    return {name:Path(str(prefix)+suffix) for name,suffix in dict(summary='.summary.json',raw='.raw.jsonl',
        analysis='.analysis.json',report='.report.md',running='.running').items()}


async def run_soak(config,prefix,*,exchange_factory=None,transport_aborter=abort_transport,evidence_kind='USER_RUN_LIVE'):
    config.validate();paths=output_paths(prefix)
    if any(path.exists() for path in paths.values()):raise FileExistsError('output prefix already used; choose a new prefix')
    paths['running'].parent.mkdir(parents=True,exist_ok=True)
    with paths['running'].open('x',encoding='utf-8') as marker:marker.write('in progress; raw file may be incomplete\n')
    settings=BookRecordSettings(config.record_band_bps,config.record_max_levels_per_side)
    probe=AdoptionProbe(config.symbols,settings)
    factory=(lambda s:exchange_factory(s,probe)) if exchange_factory else (lambda s:ProbedValidatedMexc({'newUpdates':True,'enableRateLimit':True,'timeout':20000},supervisor=s,probe=probe))
    limits=RecoveryLimits(config.max_recovery_attempts,config.recovery_window_seconds,config.recovery_backoff_seconds,config.recovery_backoff_multiplier)
    owner=MexcStreamSupervisor(config.symbols,book_policy=config.book_policy,transport_policy=config.transport_policy,
        limits=limits,exchange_factory=factory,startup_timeout_seconds=config.startup_timeout_seconds)
    recorder=ValidatedMarketRecorder(paths['raw'],config.symbols,owner.book_supervisor,config.recorder_queue_capacity,settings=settings) if config.record else None
    owner.recorder=recorder;faults=[];errors=[];tasks=[];started=time.monotonic();run_started=None;runtime_complete=False
    summary=None
    rest_lock=asyncio.Lock()

    async def checks(phase,fault_id=None,symbols=None):
        async with rest_lock:
            for symbol in symbols or config.symbols:await probe.rest_check(owner,symbol,phase,fault_id)

    async def monitor():
        target=time.monotonic()+.05
        while True:
            await asyncio.sleep(max(0,target-time.monotonic()));now=time.monotonic()
            probe.loop_lag_ms.append(max(0,now-target)*1000);probe.loop_sample_count+=1;target=now+.05
            for symbol,status in owner.book_supervisor.books.items():
                raw=owner.book_supervisor.raw_states.get(symbol,{})
                if status.state is not BookValidity.ACTIVE and (raw.get('bid_depth') is not None or raw.get('ask_depth') is not None):
                    probe.counters['invalid_depth_exposed']+=1
                probe.observe_ladder(owner.exchange,symbol)
            # No strategy consumes this analysis deque during the public soak.
            # Reuse the existing public-capture housekeeping; recorder already owns each trade.
            for stream in owner.streams.values():stream['trade_events'].clear()

    async def periodic():
        await checks('initial')
        while True:
            await asyncio.sleep(config.rest_cadence_seconds);await checks('periodic')

    async def inject():
        for index,(stamp,kind,hold) in enumerate(zip(config.fault_times_seconds,config.fault_kinds,config.fault_durations_seconds),1):
            await asyncio.sleep(max(0,run_started+stamp-time.monotonic()))
            supervisor=owner.book_supervisor
            affected=list(config.symbols) if kind=='transport' else [config.fault_symbol]
            row=dict(fault_id=index,kind=kind,scheduled_seconds=stamp,imposed_hold_seconds=hold,affected_symbols=affected,
                old_lineages={s:supervisor.books[s].book_lineage_id for s in config.symbols},
                old_transport_generation=supervisor.transport_generation,pre_active=all(supervisor.books[s].state is BookValidity.ACTIVE for s in config.symbols),
                started_monotonic_ns=time.monotonic_ns(),mechanism=None,invalidated_symbols=[],unaffected_active=True,
                completed=False,recovered=False,new_lineages={},post_fault_rest={})
            faults.append(row)
            try:
                if not row['pre_active']:raise RuntimeError('scheduled fault requires all books ACTIVE; earlier recovery failed or run is too crowded')
                fault_kind=FaultKind.TRANSPORT if kind=='transport' else FaultKind.BOOK_GAP if kind=='book_gap' else FaultKind.BOOK_CROSSED if kind=='book_crossed' else FaultKind.EXPLICIT_INVALIDATION
                owner.defer_recovery(config.fault_symbol,hold,fault_kind)
                if kind=='transport':
                    row['mechanism']=transport_aborter(owner.exchange);row['synthetic']=False
                    # Let actual pinned Client.on_error/on_close own shared invalidation.
                    deadline=time.monotonic()+config.startup_timeout_seconds
                    while not all(supervisor.books[s].state is not BookValidity.ACTIVE for s in affected):
                        if time.monotonic()>deadline:raise TimeoutError('transport abort did not invalidate shared books')
                        await asyncio.sleep(.001)
                else:
                    row['synthetic']=True;row['mechanism']='supervisor injection; no external/native ladder mutation'
                    supervisor.invalidate(config.fault_symbol,fault_kind,'MANUAL_SOAK_SYNTHETIC_'+kind.upper())
                events=[e for e in supervisor.events if e['state']=='INVALID' and e['monotonic_ns']>=row['started_monotonic_ns'] and e['symbol'] in affected]
                row['invalidated_symbols']=sorted({e['symbol'] for e in events})
                row['fault_to_invalid_ms']={e['symbol']:(e['monotonic_ns']-row['started_monotonic_ns'])/1e6 for e in events}
                row['invalidation_channels']={e['symbol']:e['channels'] for e in events}
                if kind!='transport':row['unaffected_active']=all(supervisor.books[s].state is BookValidity.ACTIVE for s in config.symbols if s not in affected)
                selected=config.transport_policy if kind=='transport' else config.book_policy
                if selected=='FAIL_STOP':row['completed']=True;row['result']='DEFAULT_FAIL_STOP';continue
                deadline=time.monotonic()+config.startup_timeout_seconds+hold
                while not all(supervisor.books[s].state is BookValidity.ACTIVE and supervisor.books[s].book_lineage_id>row['old_lineages'][s] for s in affected):
                    if any(supervisor.books[s].state is BookValidity.FAIL_STOP for s in affected):raise RuntimeError('candidate escalated to FAIL_STOP')
                    if time.monotonic()>deadline:raise TimeoutError('candidate recovery gate timed out')
                    if kind!='transport' and any(supervisor.books[s].state is not BookValidity.ACTIVE or supervisor.books[s].book_lineage_id!=row['old_lineages'][s] for s in config.symbols if s not in affected):row['unaffected_active']=False
                    await asyncio.sleep(.01)
                row.update(recovered=True,new_lineages={s:supervisor.books[s].book_lineage_id for s in config.symbols},
                    new_transport_generation=supervisor.transport_generation,recovery_seconds=(time.monotonic_ns()-row['started_monotonic_ns'])/1e9)
                await checks('first_after_recovery',index,affected)
                await asyncio.sleep(min(10,config.rest_cadence_seconds));await checks('stabilized_after_recovery',index,affected)
                row['post_fault_rest']={s:probe.post_fault_aligned[str(index)+'|'+s] for s in affected}
                row['completed']=True
            except Exception as error:row['error']=f'{type(error).__name__}: {error}';errors.append(row['error'])

    try:
        if recorder:await recorder.start()
        await owner.start();await owner.wait_active()
        for symbol in config.symbols:probe.observe_ladder(owner.exchange,symbol)
        run_started=time.monotonic()
        tasks=[asyncio.create_task(monitor()),asyncio.create_task(periodic()),asyncio.create_task(inject())]
        await asyncio.sleep(config.duration_seconds);runtime_complete=True
    except asyncio.CancelledError:errors.append('INTERRUPTED: incomplete acceptance');raise
    except Exception as error:errors.append(f'{type(error).__name__}: {error}')
    finally:
        for task in tasks:task.cancel()
        results=await asyncio.gather(*tasks,return_exceptions=True)
        errors.extend(f'{type(r).__name__}: background task' for r in results if isinstance(r,Exception))
        if owner.exchange is not None:
            for symbol in config.symbols:
                if symbol in owner.book_supervisor.books:probe.observe_ladder(owner.exchange,symbol,force=True)
        await owner.close()
        if recorder:await recorder.close('SOAK_COMPLETE' if runtime_complete else 'SOAK_INCOMPLETE')
        elapsed=time.monotonic()-started;config_dict=asdict(config)
        callbacks=distribution(probe.callback_ms);lag=distribution(probe.loop_lag_ms)
        updates=[v for e in owner.contexts for v in e.receive_to_update_ms]
        recovery=[r['recovery_seconds'] for r in owner.recovery_history if r.get('success')]
        health=asdict(recorder.health) if recorder else None
        raw_bytes=paths['raw'].stat().st_size if paths['raw'].exists() else 0
        timeline=list(owner.book_supervisor.events)[-200:]
        summary=dict(format=FORMAT,evidence_kind=evidence_kind,status='USER_RUN_RESULT_REQUIRES_OFFLINE_ANALYSIS',
            configuration=config_dict,configuration_sha256=hashlib.sha256(json.dumps(config_dict,sort_keys=True).encode()).hexdigest(),
            provenance=source_provenance(),runtime_complete=runtime_complete,elapsed_seconds=elapsed,
            observed_duration_seconds=max(0,time.monotonic()-run_started) if run_started else 0,
            shared_architecture='one Exchange / one public spot Client per context; all spot symbols share transport',
            fault_duration_semantics='minimum imposed hold before authoritative recovery; no truth mutation / no missed-trade reconstruction',
            counters=dict(probe.counters),native_continuity_counts={s:{k:v for (sym,k),v in owner.book_supervisor.native_counts.items() if sym==s} for s in config.symbols},
            aligned_by_symbol=dict(probe.aligned_by_symbol),faults=faults,recoveries=owner.recovery_history,
            breakers={k:dict(attempts=v.total_attempts,trips=v.trips) for k,v in owner.breakers.items()},
            metrics=dict(callback_ms=callbacks,event_loop_lag_ms=lag,receive_to_book_update_ms=distribution(updates),
                recovery_seconds=distribution(recovery),fault_to_invalid_ms=distribution([v for f in faults for v in f.get('fault_to_invalid_ms',{}).values()]),
                callback_observation_count=probe.callback_count,loop_observation_count=probe.loop_sample_count,
                callback_samples_complete=probe.callback_count<=SAMPLE_CAP,loop_samples_complete=probe.loop_sample_count<=SAMPLE_CAP,
                receive_update_samples_complete=all(len(e.receive_to_update_ms)<SAMPLE_CAP for e in owner.contexts)),
            ladders=probe.ladders,recorder=dict(enabled=bool(recorder),health=health,counts=recorder.record_counts if recorder else {},
                max_queue_backlog=recorder.max_queue_backlog if recorder else 0,queue_capacity=config.recorder_queue_capacity,
                blocked_invalid_records=recorder.blocked_record_count if recorder else 0,recorded_levels=recorder.recorded_levels if recorder else {},
                bytes=raw_bytes,bytes_per_second=raw_bytes/elapsed if elapsed else None,raw_path=str(paths['raw']) if recorder else None,
                explicit_gap_semantics=True,record_truncated=False,schema_version=2,
                footer_complete_explanation='planned DATA_INVALID_GAP intentionally makes complete=false; zero recorder loss still required'),
            rest_request_count=sum(getattr(e,'http_request_count',0) for e in owner.contexts),
            rest_429_count=sum(getattr(e,'http_429_count',0) for e in owner.contexts),
            rest_throttler_error_count=sum(getattr(e,'http_throttler_error_count',0) for e in owner.contexts),
            book_reference_requests=probe.counters['rest_checks'],
            bootstrap_request_count=sum(e.snapshot_request_count for e in owner.contexts),
            bootstrap_errors=[v for e in owner.contexts for v in e.snapshot_errors],
            ack_evidence=[dict(raw=a['raw'],unexpected_keys=a['unexpected_keys']) for e in owner.contexts for a in list(e.ack_evidence)[-3:]],
            final_states={s:dict(state=v.state.value,book_lineage_id=v.book_lineage_id,transport_generation=v.transport_generation,recovery_attempts=v.recovery_attempts) for s,v in owner.book_supervisor.books.items()},
            validity_timeline=timeline,validity_event_count=owner.book_supervisor.event_count,timeline_retained=len(timeline),
            rest_checks=list(probe.checks),rest_checks_retained=len(probe.checks),rest_details_bounded=True,
            errors=errors+owner.errors+list(probe.errors),outputs={k:str(v) for k,v in paths.items() if k!='running'},
            acceptance_thresholds=dict(event_loop_lag_p95_ms=100,callback_p95_ms=20))
        paths['summary'].write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        if paths['summary'].stat().st_size>1000000:
            summary['validity_timeline']=timeline[-50:];summary['timeline_retained']=len(summary['validity_timeline']);summary['rest_checks']=list(probe.checks)[-20:]
            summary['rest_checks_retained']=len(summary['rest_checks'])
            paths['summary'].write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        paths['running'].unlink()
    return summary


def main(argv=None):
    config,prefix=parse_config(argv)
    try:summary=asyncio.run(run_soak(config,prefix))
    except KeyboardInterrupt:print('Interrupted; inspect compact summary, acceptance remains incomplete.');return 130
    except (ValueError,FileExistsError) as error:print(str(error));return 2
    print(json.dumps(dict(summary=str(output_paths(prefix)['summary']),runtime_complete=summary['runtime_complete'],
                          errors=summary['errors'],live_acceptance='PENDING_OFFLINE_ANALYSIS'),indent=2))
    return 0 if summary['runtime_complete'] and not summary['errors'] else 1


if __name__=='__main__':raise SystemExit(main())
