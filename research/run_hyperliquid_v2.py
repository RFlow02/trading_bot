"""Public-only full HL Research V2 -> separate qualification -> LOCAL U1 Paper.

prepare freezes a future design before acquisition. acquire never extends windows
or repairs gaps. evaluate/replay are offline. No wallets, accounts, or orders.
"""
import argparse,asyncio,hashlib,json,time,uuid,sys
from copy import deepcopy
from inspect import iscoroutinefunction
from dataclasses import asdict
from functools import partial
from pathlib import Path
from common.research_encoding import digest,encoded
from common.checkpoint_timing import checkpoint_failures
from common.source_clock import source_clock_failures,source_contract,STRICT_SOURCE_TIME,RECEIPT_CAUSAL_CAPTURE
from research.research_files.hyperliquid_v2_plan import ResearchLimits,validate_plan,load_plan
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import code_manifest
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy,discover
from orchestration.hyperliquid_policy import CampaignConfig,ROOT
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from market_data.market_files.hyperliquid_public import PublicMarketClient,public_frames,SerialWorker
from research.research_files.hyperliquid_v2_resources import rss_bytes,check_rss
from research.research_files.hyperliquid_clock import (PLAN_V2,CONTRACT,HEADER_V3,END_CONTRACT,LIFECYCLE_SCHEMA,
    CHECKPOINT_EDGE_NS,TOLERANCE,SAMPLE_SPAN,NS,CampaignClock,WindowClock,sample_clock,point)


def write_new(path,value):
    with Path(path).open('xb') as out:out.write(encoded(value))


def failure_detail(error):
    if isinstance(error,BaseExceptionGroup):return ';'.join(failure_detail(e) for e in error.exceptions)[:4000]
    return (type(error).__name__+':'+str(error))[:1000]


def lifecycle_durations(value):
    """Observed intervals, not a claim about CPU/OS attribution."""
    def interval(a,b):
        x,y=value.get(a),value.get(b)
        return max(0,y-x) if type(x) is int and type(y) is int else None
    return dict(feed_shutdown_ns=interval('producer_stop_requested_ns','feed_completed_ns'),
        producers_shutdown_ns=interval('producer_stop_requested_ns','producers_completed_ns'),
        final_queue_drain_ns=interval('producers_completed_ns','queue_drain_completed_ns'),
        post_end_persistence_ns=interval('deadline_ns','last_event_persisted_ns'))


def failed_clock_samples(error):
    pending=[error];samples=[];visited=0
    while pending and visited<32 and len(samples)<4:
        current=pending.pop();visited+=1
        value=getattr(current,'clock_observation',None)
        if (type(value) is dict and set(value)=={'wall_ns','monotonic_before_ns','monotonic_after_ns'}
                and all(type(n) is int for n in value.values())):samples.append(deepcopy(value))
        if isinstance(current,BaseExceptionGroup):pending.extend(reversed(current.exceptions[:8]))
    return samples


def primary_failure(error):
    pending=[error];visited=0
    while pending and visited<32:
        current=pending.pop();visited+=1
        if isinstance(current,BaseExceptionGroup):pending.extend(reversed(current.exceptions[:8]));continue
        if isinstance(current,asyncio.CancelledError) or str(current)=='HL_CLOCK_DISCIPLINE_TERMINAL':continue
        return failure_detail(current)
    return failure_detail(error)[:1000]


def prepare(output,*,config,windows,purpose,classification=None,max_candidates=3,assumptions=None,coins=None,limits=None,data_profile=None,l2_fast=False,temporal_config=None,source_time_contract=RECEIPT_CAUSAL_CAPTURE):
    source_contract(dict(source_time_contract=source_time_contract))
    if type(l2_fast) is not bool:raise ValueError('explicit boolean L2 feed mode required')
    if temporal_config is not None:
        from common.temporal_config import TemporalConfig
        temporal_config=TemporalConfig.from_payload(temporal_config).payload()
    root=Path(output);root.mkdir(parents=True,exist_ok=False)
    cfg=CampaignConfig(**json.loads(Path(config).read_bytes()));client=PublicMarketClient()
    metadata=client.metadata();known=time.time_ns()//1000000
    policy=UniversePolicy(max_candidates=100 if coins is not None else max_candidates)
    universe=discover(metadata,policy,known_at_ms=known)
    chosen=universe['candidates'] if coins is None else coins
    if (not chosen or len(set(chosen))!=len(chosen) or len(chosen)>6
            or any(c not in universe['candidates'] for c in chosen)):
        raise ValueError('explicit universe must contain 1..6 unique metadata-admitted coins')
    instruments=[r['instrument'] for r in universe['universe'] if r['coin'] in chosen]
    plan=dict(schema=PLAN_V2,clock_contract=CONTRACT,source_time_contract=source_time_contract,id=str(uuid.uuid4()),clock_domain_id=str(uuid.uuid4()),purpose=purpose,
        created_wall_ms=time.time_ns()//1000000,preregistered=True,terminal_budget=True,
        windows=windows,instruments=instruments,research_limits=asdict(ResearchLimits(**(limits or {}))),paper_config=cfg.payload(),
        classification_registry=classification or {},
        independent_blocks_assumption=(assumptions or {}).get('independent_blocks_assumption','UNKNOWN'),
        missingness_assumption=(assumptions or {}).get('missingness_assumption','UNKNOWN'),
        economic_policy=dict(roundtrip_fee_bps=8.,unwind_budget_bps=14.,latency_budget_bps=10.,
            minimum_margin_bps=10.,max_kish_concentration=.5,minimum_regime_median_bps=-10.,maximum_age_ms=900000),
        discovery=dict(metadata=metadata,metadata_known_at_ms=known,universe_policy=asdict(policy),
            report_sha256=universe['sha256'],rest_requests=client.client.log))
    if data_profile is not None:plan['data_profile']=data_profile
    if l2_fast:plan['l2_fast']=l2_fast
    if temporal_config is not None:
        plan['temporal_config']=temporal_config
    preflight=validate_plan(plan);write_new(root/'plan.json',plan)
    sha=hashlib.sha256((root/'plan.json').read_bytes()).hexdigest()
    write_new(root/'PREREGISTRATION.json',dict(plan_file_sha256=sha,canonical_plan_sha256=digest(plan),
        frozen_before_acquisition=True,resources=preflight,code_manifest=code_manifest()))
    return dict(plan=str(root/'plan.json'),sha256=sha,resources=preflight,candidates=[i['coin'] for i in instruments])


def frame_for_window(payload,ns,wall,end,*,end_wall_ms=None):
    """Intersect both frozen domains; preserve genuinely late in-window vetoes.

    Legacy direct callers may supply only the monotonic bound. Acquisition always
    supplies both, and WindowClock independently checks every admitted record.
    """
    received,received_wall=payload['received_ms'],payload['received_wall_ms']
    if type(received) is not int or type(received_wall) is not int or received<0 or received_wall<0:
        raise ValueError('HL_CLOCK_TRANSPORT_SAMPLE_TYPE')
    source_ns=received*NS
    if source_ns>ns or received_wall>wall:raise ValueError('HL_CLOCK_TRANSPORT_AVAILABILITY_DIFFERS')
    if source_ns>end or (end_wall_ms is not None and received_wall>end_wall_ms):return None
    if ns>end or (end_wall_ms is not None and wall>end_wall_ms):
        raise ValueError('HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE')
    return dict(payload,source_received_ms=received,source_received_wall_ms=received_wall,
        received_ms=ns//NS,received_wall_ms=wall)


async def _window(root,plan,window,anchor,client):
    limits=ResearchLimits(**plan['research_limits'])
    discipline=anchor if isinstance(anchor,CampaignClock) else None
    if discipline is None:
        # Retain the legacy warm-up probe API, but never acquire a legacy feed.
        start=anchor['mono_ns']+(window['start_wall_ms']-anchor['wall_ms'])*1000000
        warmup=start-120000000000
        while time.monotonic_ns()<warmup:
            await asyncio.sleep(min(30,(warmup-time.monotonic_ns())/1e9))
        for instrument in plan['instruments']:
            await asyncio.to_thread(client.closed_candles,instrument['coin'],time.time_ns()//1000000)
        raise ValueError('HL_ACQUISITION_REQUIRES_CLOCK_PLAN_V2')
    worker=None;capture=None;clock=None;queue=asyncio.Queue(limits.queue_size)
    metrics=dict(max_queue_depth=0,peak_observed_rss_bytes=0,post_window_frames=0,persistence_ns=0,max_persistence_ns=0)
    boundary=dict(schema='STARK_DUAL_CLOCK_END_ADMISSION_V1',first_outside_kind=None,first_outside=None,
        excluded_checkpoints=0,excluded_frames=0,late_frames=0)
    metrics['end_boundary']=boundary
    startup=dict(schema='STARK_STREAM_STARTUP_TIMING_V1',phase='WARMUP',phases=[],first_checkpoint=None)
    metrics['startup']=startup
    lifecycle=dict(schema=LIFECYCLE_SCHEMA,deadline_ns=None,deadline_wall_ms=window['end_wall_ms'],end_observation=None,
        monotonic_lateness_ns=None,wall_lateness_ms=None,timekeeper_scheduling_delay_ns=None,
        producer_stop_requested_ns=None,feed_completed_ns=None,checkpoints_completed_ns=None,producers_completed_ns=None,
        queue_drain_completed_ns=None,last_event_persisted_ns=None,finalization_started_ns=None,
        queue_depth_at_end=None,max_queue_depth=0,queue_capacity=limits.queue_size,
        frames_published=0,checkpoints_published=0,records_persisted=0)
    metrics['lifecycle']=lifecycle;wakeup=asyncio.Event();stop=asyncio.Event();primary_error=None
    producer_cleanup_errors=[]
    started=time.perf_counter();cpu_started=time.process_time()

    async def prepare_stage(name,operation):
        startup['phase']=name;before=time.monotonic_ns()
        try:return await discipline.checked_await(operation)
        finally:startup['phases'].append(dict(phase=name,started_ns=before,finished_ns=time.monotonic_ns()))

    async def start_worker():
        nonlocal worker
        worker=SerialWorker()
        await worker.call(lambda:None)  # Start the lazy owner thread before UTC start.

    def prepare_capture():
        nonlocal capture
        capture=HyperliquidRecording.prepare(root/window['id'],max_bytes=limits.max_mib*1024*1024)

    try:
        await discipline.wait_wall((window['start_wall_ms']-120000)*1000000)
        candles={};candle_known={}
        for instrument in plan['instruments']:
            coin=instrument['coin']
            candles[coin]=await discipline.checked_call(client.closed_candles,coin,time.time_ns()//1000000)
            candle_known[coin]=time.time_ns()//1000000
        # All storage allocation and local transport bootstrap precede the barrier.
        sources_manifest=code_manifest();plan_sha=digest(plan)
        state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms'])
        await prepare_stage('WORKER_STARTUP',start_worker())
        await prepare_stage('STORAGE_PREPARATION',worker.call(prepare_capture))
        bootstrap=getattr(public_frames,'prepare',None)
        if callable(bootstrap):
            operation=bootstrap() if iscoroutinefunction(bootstrap) else worker.call(bootstrap)
            await prepare_stage('TRANSPORT_PREPARATION',operation)
        startup['phase']='UTC_START_BARRIER'
        clock_header=await discipline.begin(window)
        start,end=clock_header['start_ns'],clock_header['end_ns']
        header=dict(clock_header,schema=HEADER_V3,end_barrier_contract=END_CONTRACT,plan_sha256=plan_sha,window=window,
            code_manifest=sources_manifest,candles=candles,candles_known_at_wall_ms=candle_known,
            data_origin=plan['purpose'],contract='HL_FULL_SNAPSHOT_NO_WIRE_SEQUENCE_PROOF')
        if state.isolate_source_time:header['source_time_contract']=state.source_contract
        lifecycle['deadline_ns']=end

        def publish(kind,payload):
            observed=discipline.observe();now,wall=point(observed)
            wakeup.set()
            outside=now>end or wall>window['end_wall_ms']
            if outside and boundary['first_outside'] is None:
                mono_delta=observed['monotonic_before_ns']-end
                wall_delta=observed['wall_ns']-window['end_wall_ms']*NS
                boundary.update(first_outside_kind=kind,first_outside=dict(clock_observation=deepcopy(observed),
                    monotonic_delta_ns=mono_delta,wall_delta_ns=wall_delta,domain_discrepancy_ns=wall_delta-mono_delta))
            if kind=='frame':
                try:payload=frame_for_window(payload,now,wall,end,end_wall_ms=window['end_wall_ms'])
                except ValueError as error:
                    if str(error)=='HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE':boundary['late_frames']+=1
                    raise
                if payload is None:
                    metrics['post_window_frames']+=1;boundary['excluded_frames']+=1;return
            elif outside:
                boundary['excluded_checkpoints']+=1;return
            queue.put_nowait((kind,payload,now,wall,observed))
            lifecycle['frames_published' if kind=='frame' else 'checkpoints_published']+=1
            if kind=='checkpoint' and startup['first_checkpoint'] is None:
                startup['first_checkpoint']=dict(received_ns=now,received_wall_ms=wall,
                    clock_observation=deepcopy(observed),processing_ns=None,start_delay_ns=now-start,persisted_ns=None)
            metrics['max_queue_depth']=max(metrics['max_queue_depth'],queue.qsize())
            lifecycle['max_queue_depth']=metrics['max_queue_depth']
            return now
        async def source():
            seconds=max(.001,(end-time.monotonic_ns())/1e9)
            options=dict(l2_fast=True) if plan.get('l2_fast',False) else {}
            if getattr(public_frames,'supports_stop_event',False) is True:options['stop_event']=stop
            stream=None;source_error=None
            try:
                stream=public_frames(list(state.instruments),seconds,queue_size=limits.queue_size,max_reconnects=0,**options)
                async for frame in stream:publish('frame',frame)
            except BaseException as error:
                source_error=error;raise
            finally:
                try:
                    close=getattr(stream,'aclose',None)
                    if callable(close):await close()
                except BaseException as close_error:
                    if source_error is None:raise
                    if len(producer_cleanup_errors)<2:producer_cleanup_errors.append(failure_detail(close_error)[:500])
                finally:
                    lifecycle['feed_completed_ns']=time.monotonic_ns();wakeup.set()
        async def checkpoints():
            last=first_checkpoint_ns;due=last+limits.sample_ms*NS
            # The last checkpoint must lie within the existing 1s end edge even
            # when UTC leads by the permitted coherence/bracket/point budgets.
            margin=TOLERANCE+SAMPLE_SPAN+NS
            final_due=end-(CHECKPOINT_EDGE_NS+margin)//2
            try:
                while time.monotonic_ns()<end:
                    if last<end-CHECKPOINT_EDGE_NS and due>end-margin:due=min(due,final_due)
                    await asyncio.sleep(max(.001,(min(due,end)-time.monotonic_ns())/1e9))
                    if time.monotonic_ns()>=end:return
                    actual=publish('checkpoint',None)
                    if actual is None:return
                    last=actual;due=actual+limits.sample_ms*NS
            finally:
                lifecycle['checkpoints_completed_ns']=time.monotonic_ns();wakeup.set()
        def consume(kind,payload,ns,wall,observed):
            check_rss(limits)
            metrics['peak_observed_rss_bytes']=max(metrics['peak_observed_rss_bytes'],rss_bytes())
            processed=sample_clock();pn,pw=point(processed)
            clocks=dict(clock_observation=observed,processing_clock_observation=processed,
                processing_ms=pn//1000000,processing_wall_ms=pw)
            def persist(record):
                before=time.monotonic_ns()
                try:
                    capture.append(kind,record)
                    lifecycle['last_event_persisted_ns']=time.monotonic_ns()
                    lifecycle['records_persisted']=capture.sequence
                finally:
                    elapsed=time.monotonic_ns()-before
                    metrics['persistence_ns']+=elapsed;metrics['max_persistence_ns']=max(metrics['max_persistence_ns'],elapsed)
            if kind=='frame':
                payload=dict(payload,**clocks);clock.accept(kind,payload)
                persist(payload);state.frame(payload)
            else:
                first=clock.last_checkpoint is None
                if first:startup['first_checkpoint']['processing_ns']=pn
                payload=dict(monotonic_ns=ns,wall_ms=wall,**clocks);clock.accept(kind,payload)
                rows=state.checkpoint(ns,wall)
                persist(dict(payload,rows=rows))
                if first:startup['first_checkpoint']['persisted_ns']=time.monotonic_ns()

        def activate_window():
            nonlocal clock
            before=time.monotonic_ns()
            try:
                clock=WindowClock(plan,window,header)
                capture.activate(header)
                startup['phase']='ACTIVE'
            finally:startup['phases'].append(dict(phase='HEADER_FINALIZATION',started_ns=before,finished_ns=time.monotonic_ns()))

        async def reader():
            await worker.call(activate_window)
            while True:
                item=await queue.get()
                if item is None:
                    lifecycle['queue_drain_completed_ns']=time.monotonic_ns();return
                await worker.call(consume,*item)
        async def sources():
            async with asyncio.TaskGroup() as group:group.create_task(checkpoints());group.create_task(source())
            lifecycle['producers_completed_ns']=time.monotonic_ns()
            await queue.put(None)
        async def timekeeper():
            try:return await discipline.observe_end(window,start,end,wakeup,lifecycle,stop)
            finally:lifecycle['queue_depth_at_end']=queue.qsize()
        # A real observation, never the scheduled timestamp or a backdated barrier.
        # Producers can run while the owner persists the one immutable header.
        startup['phase']='HEADER_FINALIZATION'
        first_checkpoint_ns=publish('checkpoint',None)
        if first_checkpoint_ns is None:raise ValueError('HL_CHECKPOINT_SCHEDULE_INCOMPLETE')
        async with asyncio.TaskGroup() as group:
            ending=group.create_task(timekeeper())
            group.create_task(sources());group.create_task(reader())
        end_observation=ending.result()
        lifecycle['finalization_started_ns']=time.monotonic_ns()
        finalized=discipline.observe()
        clock_seal=await worker.call(partial(clock.finish,end_observation,finalized=finalized,lifecycle=deepcopy(lifecycle)))
        metrics['seal_created_ns']=time.monotonic_ns()
        await worker.call(capture.append,'seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
            events=state.event_count,checkpoint_sha256=digest(state.checkpoints.summary()),clock_seal=clock_seal,**state.capture_fields()))
        await worker.call(capture.close)
        discipline.release(finalized)
        metrics['recording_closed_ns']=time.monotonic_ns()
        metrics['lifecycle_durations']=lifecycle_durations(lifecycle)
        startup['phase']='COMPLETE'
        metrics.update(elapsed_seconds=time.perf_counter()-started,cpu_seconds=time.process_time()-cpu_started)
        return dict(window=window['id'],status='COMPLETE',frames=state.frames,events=state.event_count,resources=metrics,**state.capture_fields())
    except BaseException as error:
        primary_error=error
        discipline.sequence.failed=True
        def failure_report():
            report=dict(schema='STARK_STREAM_WINDOW_FAILURE_V1',window=window['id'],startup=deepcopy(startup),
                checkpoint_failures=checkpoint_failures(error),records_persisted=capture.sequence if capture else 0,
                last_clock_observation=deepcopy(discipline.sequence.previous),lifecycle=deepcopy(lifecycle),
                lifecycle_durations=lifecycle_durations(lifecycle),
                primary_failure=primary_failure(error),resources=dict(max_queue_depth=metrics['max_queue_depth'],
                    peak_observed_rss_bytes=metrics['peak_observed_rss_bytes'],persistence_ns=metrics['persistence_ns'],
                    max_persistence_ns=metrics['max_persistence_ns']),failed_clock_samples=failed_clock_samples(error),
                producer_cleanup_errors=list(producer_cleanup_errors),source_clock_failures=source_clock_failures(error),
                end_boundary=deepcopy(boundary))
            return report
        def cleanup():
            report=failure_report()
            error.window_diagnostics=report
            if capture is not None:
                try:capture.close(False,failure_detail(error),diagnostics=report)
                except Exception as close_error:report['cleanup_error']=failure_detail(close_error)[:1000]
            return report
        try:error.window_diagnostics=await worker.call(cleanup) if worker is not None else cleanup()
        except BaseException as cleanup_error:
            report=getattr(error,'window_diagnostics',failure_report())
            report['cleanup_dispatch_error']=failure_detail(cleanup_error)[:1000];error.window_diagnostics=report
        raise
    finally:
        if worker is not None:
            try:worker.close()
            except Exception as close_error:
                if primary_error is None:raise
                primary_error.window_diagnostics['worker_cleanup_error']=failure_detail(close_error)[:1000]


async def acquire(plan_path,sha,output):
    plan=load_plan(plan_path,sha)
    if plan['purpose']=='SYNTHETIC_TEST_ONLY':raise ValueError('synthetic plans cannot acquire public validation')
    anchor=CampaignClock(plan);anchor.observe()
    root=Path(output);root.mkdir(parents=True,exist_ok=False)
    write_new(root/'plan.json',plan);write_new(root/'ACQUISITION_START.json',dict(plan_file_sha256=sha,
        before_feed_wall_ms=time.time_ns()//1000000,preflight=validate_plan(plan),source=code_manifest()))
    results=[];client=PublicMarketClient()
    # A fresh identity/operational-status check before any subscriptions, never patch the plan.
    metadata=await anchor.checked_call(client.metadata);policy=UniversePolicy(**plan['discovery']['universe_policy'])
    universe=discover(metadata,policy,known_at_ms=time.time_ns()//1000000)
    admitted={r['coin']:r['instrument'] for r in universe['universe'] if not r['reasons']}
    if any(admitted.get(i['coin'])!=i for i in plan['instruments']):raise ValueError('FROZEN_DISCOVERY_IDENTITY_OR_STATUS_CHANGED')
    write_new(root/'LIVE_DISCOVERY.json',dict(metadata=metadata,universe=universe,known_at_wall_ms=time.time_ns()//1000000))
    for window in plan['windows']:
        try:result=await _window(root,plan,window,anchor,client)
        except Exception as error:
            anchor.sequence.failed=True
            result=dict(window=window['id'],status='FAILED',error=failure_detail(error))
            if hasattr(error,'window_diagnostics'):result['diagnostics']=error.window_diagnostics
        results.append(result);write_new(root/(window['id']+'.result.json'),result)
    write_new(root/'ACQUISITION_END.json',dict(windows=results,complete=all(r['status']=='COMPLETE' for r in results)))
    return evaluate(plan_path,sha,root)


def evaluate(plan_path,sha,research):
    plan=load_plan(plan_path,sha);evidence,selection=select_verified(research,plan)
    return dict(evidence=evidence,selection=selection,comparison=compare(evidence,selection))


def compare(evidence,selection):
    legacy={c:[w.get('v1_selector',{}) for w in rows] for c,rows in evidence['windows'].items()}
    return dict(dataset_sha256=digest(evidence['windows']),v1_same_window_results=legacy,
        v2_states={c:r['state'] for c,r in evidence['shadow'].items()},v2_shortlist=selection['ranking'],
        false_candidate_followup='UNKNOWN_NO_OUT_OF_SAMPLE_FOLLOWUP',shortlist_stability='UNKNOWN_SINGLE_FIXED_DESIGN',
        paper_pnl='UNKNOWN_UNLESS_SEPARATE_QUALIFIED_PAPER_CAPTURE',economic_superiority='NOT_DEMONSTRATED',
        methodological_difference='FIXED_WINDOWS_BLOCK_UNCERTAINTY_MISSINGNESS_DEPENDENCE_AND_COST_QUALIFICATION')


async def run_paper(plan_path,sha,research,output,seconds,qualification=None):
    from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
    from research.run_hyperliquid_paper import run_public
    plan=load_plan(plan_path,sha)
    if source_contract(plan)==RECEIPT_CAUSAL_CAPTURE:
        raise ValueError('SOURCE_TIME_CAPTURE_REQUIRES_SEPARATE_PAPER_QUALIFICATION')
    evidence,selection=select_verified(research,plan)
    del evidence  # constructor re-verifies raw inputs; do not retain two full evidence graphs
    if plan['purpose']!='VALIDATION':raise ValueError('only fixed-design VALIDATION may enter public Paper')
    # No V1 fallback, including when zero pairs qualify. Preserve inspectable negative evidence.
    if not selection['ranking']:
        root=Path(output);root.mkdir(parents=True,exist_ok=False)
        report=dict(status='NO_V2_QUALIFIED_PAIRS',selection=selection,pairs={},counts={},venue_orders=0)
        write_new(root/'report.json',report);return report
    factory=partial(HyperliquidV2Campaign,research_root=research,plan=plan)
    extra=dict(research_plan_sha256=digest(plan),v2_selection_sha256=digest(selection),
        observation_coins=[i['coin'] for i in plan['instruments']])
    if plan.get('l2_fast',False):extra['l2_fast']=True
    if qualification is None:
        from orchestration.hyperliquid_qualification import receipt_path_for_plan
        qualification=receipt_path_for_plan(plan,ROOT)
    return await run_public(plan['paper_config'],output,seconds,
        len(plan['instruments']),qualification,campaign_factory=factory,header_extra=extra)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--output',type=Path,required=True);p.add_argument('--config',type=Path,required=True)
    p.add_argument('--windows',type=Path,required=True);p.add_argument('--purpose',choices=['EXPLORATORY','VALIDATION'],required=True)
    p.add_argument('--classification',type=Path);p.add_argument('--assumptions',type=Path);p.add_argument('--max-candidates',type=int,default=3)
    p.add_argument('--coins',nargs='+',help='Explicit metadata wire identities, frozen before observations')
    p.add_argument('--research-limits',type=Path,help='Preregister resource/channel limits; semantic changes require new qualification')
    p.add_argument('--temporal-config',type=Path,help='Opt-in versioned Research estimand; prevents operational admission until separately qualified')
    p.add_argument('--source-time-contract',choices=[RECEIPT_CAUSAL_CAPTURE,STRICT_SOURCE_TIME],default=RECEIPT_CAUSAL_CAPTURE,
        help='Preserve receipt-causal raw capture; uncertain source ages veto the entire window for qualified metrics')
    from research.research_files.hyperliquid_observation_profile import LEGACY_PROFILE,OBSERVATION_PROFILE
    p.add_argument('--data-profile',choices=[LEGACY_PROFILE,OBSERVATION_PROFILE],default=OBSERVATION_PROFILE,
        help='Explicit versioned observations; old plans retain their original profile and receipt')
    p.add_argument('--l2-feed',choices=['FAST_5','SLOW_20'],
        help='Frozen full-precision feed: default FAST_5 for the new profile, SLOW_20 for legacy')
    for name in ('acquire','evaluate','paper','replay'):
        p=sub.add_parser(name);p.add_argument('--plan',type=Path,required=True);p.add_argument('--plan-sha256',required=True)
        if name!='acquire':p.add_argument('--research',type=Path,required=True)
        if name!='evaluate':p.add_argument('--output',type=Path,required=True)
        if name=='paper':p.add_argument('--seconds',type=int,default=180);p.add_argument('--qualification',type=Path)
        if name=='replay':p.add_argument('--capture',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.command=='prepare':
        from research.run_temporal import read_config
        result=prepare(args.output,config=args.config,windows=json.loads(args.windows.read_bytes()),purpose=args.purpose,
            classification=json.loads(args.classification.read_bytes()) if args.classification else None,max_candidates=args.max_candidates,
            assumptions=json.loads(args.assumptions.read_bytes()) if args.assumptions else None,coins=args.coins,
            limits=json.loads(args.research_limits.read_bytes()) if args.research_limits else None,data_profile=args.data_profile,
            l2_fast=(args.l2_feed=='FAST_5' or (args.l2_feed is None and args.data_profile==OBSERVATION_PROFILE)),
            temporal_config=read_config(args.temporal_config).payload() if args.temporal_config else None,
            source_time_contract=args.source_time_contract)
        write_new(args.output/'paper_config.json',json.loads(args.config.read_bytes()))
    elif args.command=='acquire':result=asyncio.run(acquire(args.plan,args.plan_sha256,args.output))
    elif args.command=='evaluate':result=evaluate(args.plan,args.plan_sha256,args.research)
    elif args.command=='paper':result=asyncio.run(run_paper(args.plan,args.plan_sha256,args.research,args.output,args.seconds,args.qualification))
    else:
        plan=load_plan(args.plan,args.plan_sha256)
        from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
        from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
        result=replay_campaign(args.capture,args.output,campaign_factory=partial(HyperliquidV2Campaign,research_root=args.research,plan=plan))
    print(json.dumps(result,sort_keys=True,allow_nan=False))


if __name__=='__main__':main()
