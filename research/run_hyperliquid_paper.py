"""Autonomous public-data Hyperliquid Spot research + LOCAL Paper. Never orders/signs.

run: full HL Research V2 evidence -> separate selection -> Registry/Portfolio/U1/Risk/OMS/Paper.
replay/inspect: offline only. Credentials, wallet and exchange endpoints do not exist.
"""
import argparse,asyncio,json,time
from pathlib import Path
from market_data.market_files.hyperliquid_public import PublicMarketClient,public_frames,SerialWorker
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy,discover,frozen_observation_coins
from orchestration.hyperliquid_policy import CampaignConfig,ROOT,QUALIFICATION_SOURCES
from orchestration.contracts import source_manifest
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign


async def run_public(config_path,output,seconds,max_candidates=12,qualification_path=None,*,
                     campaign_factory=HyperliquidCampaign,header_extra=None):
    """Legacy comparison API; the primary run CLI explicitly supplies the V2 factory."""
    config=CampaignConfig(**(config_path if isinstance(config_path,dict) else json.loads(Path(config_path).read_bytes())))
    if seconds<config.observation_seconds+2:raise ValueError('duration must include observation and shutdown grace')
    root=Path(output);root.mkdir(parents=True,exist_ok=False)
    fixed=(header_extra or {}).get('observation_coins')
    client=PublicMarketClient();policy=UniversePolicy(max_candidates=100 if fixed is not None else max_candidates)
    metadata=await asyncio.to_thread(client.metadata)
    known=time.time_ns()//1000000
    universe=discover(metadata,policy,known_at_ms=known)
    observed=frozen_observation_coins(universe,fixed)
    candles={}
    for coin in observed:
        candles[coin]=await asyncio.to_thread(client.closed_candles,coin,time.time_ns()//1000000)
    receipt_path=Path(qualification_path) if qualification_path else ROOT/'config/hyperliquid_paper_qualification_v1.json'
    receipt=json.loads(receipt_path.read_bytes()) if receipt_path.is_file() else None
    header=dict(schema='STARK_HL_CAMPAIGN_HEADER_V1',data_origin='HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA',
        code_manifest=source_manifest(ROOT,QUALIFICATION_SOURCES),
        config=config.payload(),metadata=metadata,metadata_known_at_ms=known,universe_policy=policy.__dict__,
        candles=candles,qualification_receipt=receipt,rest_requests=client.client.log,
        clock_semantics='source_receive -> common_event_bus_receive -> processing; exchange clock separate')
    if header_extra:header.update(header_extra)
    worker=SerialWorker();capture=campaign=None;primary_failure=False
    def initialize():
        cap=HyperliquidRecording(root/'capture',header=header,max_bytes=config.max_capture_mib*1024*1024)
        try:runtime=campaign_factory(root/'runtime',header,cap)
        except BaseException:cap.close(False,'INITIALIZATION_FAILED');raise
        return cap,runtime
    try:
        capture,campaign=await worker.call(initialize)
        queue=asyncio.Queue(256);end=time.monotonic()+seconds
        def publish(frame):
            frame=dict(frame)
            if 'received_ms' in frame:frame['source_received_ms']=frame['received_ms']
            frame['received_ms']=time.monotonic_ns()//1000000
            frame['received_wall_ms']=time.time_ns()//1000000
            queue.put_nowait(frame)

        async def ws_source():
            if not observed:return
            async for frame in public_frames(observed,seconds,
                    **(dict(l2_fast=True) if header.get('l2_fast',False) else {})):publish(frame)

        async def deadlines():
            while time.monotonic()<end:
                publish(dict(channel='clock',data=dict(request_stop=time.monotonic()>=end-2)))
                await asyncio.sleep(min(1,max(.01,end-time.monotonic())))

        async def candle_refresh():
            last=time.time_ns()//1000000//900000
            while time.monotonic()<end:
                await asyncio.sleep(min(1,max(.01,end-time.monotonic())))
                current=time.time_ns()//1000000//900000
                if current==last:continue
                last=current
                for coin in observed:
                    closed=await asyncio.to_thread(client.closed_candles,coin,time.time_ns()//1000000)
                    publish(dict(channel='candles',data=dict(coin=coin,candles=closed)))

        def process(frame):
            frame['processing_ms']=time.monotonic_ns()//1000000
            frame['processing_wall_ms']=time.time_ns()//1000000
            campaign.process(frame)

        async def consumer():
            while True:
                frame=await queue.get()
                if frame is None:return
                await worker.call(process,frame)

        async def sources():
            async with asyncio.TaskGroup() as group:
                group.create_task(ws_source());group.create_task(deadlines());group.create_task(candle_refresh())
            await queue.put(None)

        async with asyncio.TaskGroup() as group:
            group.create_task(sources());group.create_task(consumer())
        report=await worker.call(campaign.finish)
        await worker.call(capture.close)
        return report
    except BaseException as error:
        primary_failure=True
        if campaign is not None:
            try:await worker.call(campaign.quarantine,'CLI_FAILURE:'+type(error).__name__)
            except BaseException:pass
        if capture is not None:
            try:await worker.call(capture.close,False,type(error).__name__)
            except BaseException:pass  # preserve original failure; OPEN manifest is still not COMPLETE
        raise
    finally:
        try:
            if campaign is not None:await worker.call(campaign.close_resources)
        except BaseException:
            if not primary_failure:raise
        finally:worker.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    live=sub.add_parser('run');live.add_argument('--config',type=Path)
    live.add_argument('--output',type=Path,required=True);live.add_argument('--seconds',type=int,default=180)
    live.add_argument('--max-candidates',type=int);live.add_argument('--qualification',type=Path)
    live.add_argument('--plan',type=Path,required=True);live.add_argument('--plan-sha256',required=True)
    live.add_argument('--research',type=Path,required=True)
    replay=sub.add_parser('replay');replay.add_argument('--capture',type=Path,required=True)
    replay.add_argument('--output',type=Path,required=True);replay.add_argument('--allow-incomplete',action='store_true')
    replay.add_argument('--queue-multiplier',type=int);replay.add_argument('--policy',choices=['U1','H1','TRADITIONAL','U2'])
    inspect=sub.add_parser('inspect');inspect.add_argument('--capture',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.command=='run':
        from research.run_hyperliquid_v2 import run_paper
        from research.research_files.hyperliquid_v2_plan import load_plan
        from research.research_files.research_evidence import read_json
        plan=load_plan(args.plan,args.plan_sha256)
        if args.config and read_json(args.config,1024*1024)!=plan['paper_config']:
            raise ValueError('EXPLICIT_CONFIG_DIFFERS_FROM_FROZEN_PLAN')
        if args.max_candidates is not None and args.max_candidates!=len(plan['instruments']):
            raise ValueError('EXPLICIT_CANDIDATE_BUDGET_DIFFERS_FROM_FROZEN_PLAN')
        result=asyncio.run(run_paper(args.plan,args.plan_sha256,args.research,args.output,args.seconds,args.qualification))
        print(json.dumps(dict(status=result['status'],shortlist=list(result['pairs']),counts=result['counts'])))
    elif args.command=='replay':
        result=replay_campaign(args.capture,args.output,allow_incomplete=args.allow_incomplete,
            queue_multiplier=args.queue_multiplier,strategy=args.policy)
        print(json.dumps(dict(status=result['status'],events_checked=result['events_checked'])))
    else:
        _,manifest=recording_info(args.capture,allow_incomplete=True)
        count=sum(1 for _ in iter_recording(args.capture,manifest))
        print(json.dumps(dict(manifest=manifest,verified_records=count)))


if __name__=='__main__':main()
