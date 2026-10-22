"""Public-only full HL Research V2 -> separate qualification -> LOCAL U1 Paper.

prepare freezes a future design before acquisition. acquire never extends windows
or repairs gaps. evaluate/replay are offline. No wallets, accounts, or orders.
"""
import argparse,asyncio,hashlib,json,time,uuid,sys
from dataclasses import asdict
from functools import partial
from pathlib import Path
from common.research_encoding import digest,encoded
from research.research_files.hyperliquid_v2_plan import ResearchLimits,validate_plan,load_plan
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import code_manifest
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy,discover
from orchestration.hyperliquid_policy import CampaignConfig,ROOT
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from market_data.market_files.hyperliquid_public import PublicMarketClient,public_frames,SerialWorker
from research.research_files.hyperliquid_v2_resources import rss_bytes,check_rss
from research.research_files.hyperliquid_clock import PLAN_V2,CONTRACT,CampaignClock,WindowClock,sample_clock,point


def write_new(path,value):
    with Path(path).open('xb') as out:out.write(encoded(value))


def failure_detail(error):
    if isinstance(error,BaseExceptionGroup):return ';'.join(failure_detail(e) for e in error.exceptions)[:4000]
    return (type(error).__name__+':'+str(error))[:1000]


def prepare(output,*,config,windows,purpose,classification=None,max_candidates=3,assumptions=None,coins=None,limits=None,data_profile=None,l2_fast=False,temporal_config=None):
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
    plan=dict(schema=PLAN_V2,clock_contract=CONTRACT,id=str(uuid.uuid4()),clock_domain_id=str(uuid.uuid4()),purpose=purpose,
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


def frame_for_window(payload,ns,wall,end):
    """A transport frame from this window cannot disappear in a delayed queue drain."""
    if ns>end:
        if payload['received_ms']*1000000<=end:
            raise ValueError('HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE')
        return None
    return dict(payload,source_received_ms=payload['received_ms'],source_received_wall_ms=payload['received_wall_ms'],
        received_ms=ns//1000000,received_wall_ms=wall)


async def _window(root,plan,window,anchor,client):
    limits=ResearchLimits(**plan['research_limits'])
    discipline=anchor if isinstance(anchor,CampaignClock) else None
    if discipline:
        await discipline.wait_wall((window['start_wall_ms']-120000)*1000000)
    else:
        # Retain the legacy warm-up probe API, but never acquire a legacy feed.
        start=anchor['mono_ns']+(window['start_wall_ms']-anchor['wall_ms'])*1000000
        warmup=start-120000000000
        while time.monotonic_ns()<warmup:
            await asyncio.sleep(min(30,(warmup-time.monotonic_ns())/1e9))
    # Fetch closed candles before the fixed window. Slow REST cannot shift the design.
    candles={};candle_known={}
    for instrument in plan['instruments']:
        coin=instrument['coin']
        call=discipline.checked_call if discipline else asyncio.to_thread
        candles[coin]=await call(client.closed_candles,coin,time.time_ns()//1000000)
        candle_known[coin]=time.time_ns()//1000000
    if discipline is None:raise ValueError('HL_ACQUISITION_REQUIRES_CLOCK_PLAN_V2')
    sources_manifest=code_manifest()
    state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms'])
    clock_header=await discipline.begin(window)
    start,end=clock_header['start_ns'],clock_header['end_ns']
    header=dict(clock_header,plan_sha256=digest(plan),window=window,
        code_manifest=sources_manifest,candles=candles,candles_known_at_wall_ms=candle_known,
        data_origin=plan['purpose'],contract='HL_FULL_SNAPSHOT_NO_WIRE_SEQUENCE_PROOF')
    clock=WindowClock(plan,window,header)
    worker=SerialWorker();capture=None;queue=asyncio.Queue(limits.queue_size)
    metrics=dict(max_queue_depth=0,peak_observed_rss_bytes=0,post_window_frames=0)
    started=time.perf_counter();cpu_started=time.process_time()
    try:
        capture=await worker.call(lambda:HyperliquidRecording(root/window['id'],header=header,max_bytes=limits.max_mib*1024*1024))
        def publish(kind,payload):
            observed=discipline.observe();now,wall=point(observed)
            if kind=='frame':
                payload=frame_for_window(payload,now,wall,end)
                if payload is None:metrics['post_window_frames']+=1;return
            elif now>end:return
            if wall>window['end_wall_ms']:raise ValueError('HL_CLOCK_RECEIPT_AFTER_UTC_END')
            queue.put_nowait((kind,payload,now,wall,observed))
            metrics['max_queue_depth']=max(metrics['max_queue_depth'],queue.qsize())
        async def source():
            seconds=max(.001,(end-time.monotonic_ns())/1e9)
            async for frame in public_frames(list(state.instruments),seconds,queue_size=limits.queue_size,max_reconnects=0,
                    **(dict(l2_fast=True) if plan.get('l2_fast',False) else {})):
                publish('frame',frame)
        async def checkpoints():
            while time.monotonic_ns()<end:
                publish('checkpoint',None)
                await asyncio.sleep(min(limits.sample_ms/1000,max(.001,(end-time.monotonic_ns())/1e9)))
        def consume(kind,payload,ns,wall,observed):
            check_rss(limits)
            metrics['peak_observed_rss_bytes']=max(metrics['peak_observed_rss_bytes'],rss_bytes())
            processed=sample_clock();pn,pw=point(processed)
            clocks=dict(clock_observation=observed,processing_clock_observation=processed,
                processing_ms=pn//1000000,processing_wall_ms=pw)
            if kind=='frame':
                payload=dict(payload,**clocks);clock.accept(kind,payload)
                capture.append('frame',payload);state.frame(payload)
            else:
                payload=dict(monotonic_ns=ns,wall_ms=wall,**clocks);clock.accept(kind,payload)
                rows=state.checkpoint(ns,wall)
                capture.append('checkpoint',dict(payload,rows=rows))
        async def reader():
            while True:
                item=await queue.get()
                if item is None:return
                await worker.call(consume,*item)
        async def sources():
            async with asyncio.TaskGroup() as group:group.create_task(source());group.create_task(checkpoints())
            await queue.put(None)
        async with asyncio.TaskGroup() as group:group.create_task(sources());group.create_task(reader())
        end_observation=await discipline.close(window,start,end)
        clock_seal=await worker.call(clock.finish,end_observation)
        await worker.call(capture.append,'seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
            events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary()),clock_seal=clock_seal))
        await worker.call(capture.close)
        metrics.update(elapsed_seconds=time.perf_counter()-started,cpu_seconds=time.process_time()-cpu_started)
        return dict(window=window['id'],status='COMPLETE',frames=state.frames,events=len(state.events),resources=metrics)
    except BaseException as error:
        discipline.sequence.failed=True
        if capture is not None:await worker.call(capture.close,False,failure_detail(error))
        raise
    finally:worker.close()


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
    plan=load_plan(plan_path,sha);evidence,selection=select_verified(research,plan)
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
            temporal_config=read_config(args.temporal_config).payload() if args.temporal_config else None)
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
