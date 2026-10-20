"""Bounded public feed comparison, never selection or qualification authority."""
from pathlib import Path
from types import SimpleNamespace as Row
from collections import Counter
import asyncio,json,sys,time,hashlib,os
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
for k in list(os.environ):
    if k.upper() not in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}:os.environ.pop(k,None)
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_v2_channels import ResearchChannels,SnapshotPayload
from research.research_files.hyperliquid_observation_profile import observed_quote_events
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument,parse_l2_snapshot
from market_data.market_files.hyperliquid_experimental_depth import visible_depth

out=ROOT/'fast_feed_probe';out.mkdir(exist_ok=False)
plan=json.loads((ROOT/'public_observations/design/plan.json').read_bytes());plan.pop('data_profile',None)
coins=['@107','@142'];start=time.monotonic_ns()+3_000_000_000;end=start+30_000_000_000
wall=time.time_ns()//1000000;records=[];raw_bytes=0
protocol=dict(id='HL_DOCUMENTED_FAST_L2_VS_SLOW_30S_V1',source=code_manifest(),created_wall_ms=wall,start_ns=start,end_ns=end,start_wall_ms=wall+3000,
    duration_seconds=30,max_total_wall_seconds=60,coins=coins,max_connections=2,max_reconnects=0,
    default_subscription_channels=['l2Book','bbo','trades'],fast_subscription=dict(type='l2Book',fast=True,nSigFigs=None),
    max_records=20000,max_raw_bytes=16*1024*1024,entry_max_age_ms=250,markout_max_lag_ms=250,
    hypothesis='Documented fast L2 may supply more actual eligible quotes than slow L2; does not justify extrapolation',
    qualification=False,paper_started=False,orders=0)
(out/'PROTOCOL.json').write_bytes(encoded(protocol))

async def reader(mode):
    import aiohttp
    global raw_bytes
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None,connect=10)) as session:
        async with session.ws_connect('wss://api.hyperliquid.xyz/ws',heartbeat=15,max_msg_size=2*1024*1024) as ws:
            for coin in coins:
                for channel in (['l2Book'] if mode=='fast' else ['l2Book','bbo','trades']):
                    request=dict(type=channel,coin=coin)
                    if mode=='fast':request['fast']=True
                    await ws.send_json(dict(method='subscribe',subscription=request))
            while time.monotonic_ns()<end:
                try:msg=await ws.receive(timeout=max(.01,(end-time.monotonic_ns())/1e9))
                except asyncio.TimeoutError:break
                if msg.type is not aiohttp.WSMsgType.TEXT:raise ValueError('NON_TEXT_OR_CLOSED_PUBLIC_STREAM')
                ns=time.monotonic_ns()//1000000*1000000;received_wall=time.time_ns()//1000000
                raw_bytes+=len(msg.data.encode())
                if len(records)>=20000 or raw_bytes>16*1024*1024:raise ValueError('BOUNDED_PROBE_CAP_EXHAUSTED')
                records.append(dict(mode=mode,received_ns=ns,received_wall_ms=received_wall,
                    wire_text=msg.data,wire_sha256=hashlib.sha256(msg.data.encode()).hexdigest()))

async def run():await asyncio.wait_for(asyncio.gather(reader('slow'),reader('fast')),60)
error=None
try:asyncio.run(run())
except Exception as e:error=type(e).__name__+':'+str(e)
(out/'RAW.jsonl').write_bytes(b''.join(encoded(r)+b'\n' for r in records))
state=ResearchChannels(plan,window_start_wall_ms=protocol['start_wall_ms'])
all_events=[];fast_events=[];depth=[];acks=[]
for record in records:
    raw=json.loads(record['wire_text']);kind=raw.get('channel');data=raw.get('data')
    if kind=='subscriptionResponse':acks.append(dict(mode=record['mode'],wire=raw));continue
    if kind not in ('l2Book','bbo','trades'):continue
    if not start<=record['received_ns']<=end:continue
    if record['mode']=='slow':
        before=len(state.events)
        state.frame(dict(channel=kind,data=data,received_ms=record['received_ns']//1000000,
            received_wall_ms=record['received_wall_ms'],wire_text=record['wire_text'],wire_sha256=record['wire_sha256']))
        all_events.extend(state.events[before:])
    else:
        ins=state.instruments[data['coin']];s=parse_l2_snapshot(data,ins)
        event=Row(symbol=ins.coin,record_type=K.MARKET_BOOK,
            timing=ReceiveTiming(s.exchange_time_ms,record['received_wall_ms'],record['received_ns'],record['received_ns']),
            payload=SnapshotPayload((1,s.exchange_time_ms,record['wire_sha256']),
                tuple((float(x.price),float(x.size)) for x in s.bids),tuple((float(x.price),float(x.size)) for x in s.asks),None))
        fast_events.append(event);all_events.append(event)
        depth.append(visible_depth(data,ins,request=dict(type='l2Book',coin=ins.coin,fast=True)))
results=[]
for coin in coins:
    modes={}
    for name,events in [('SLOW_WITH_BBO',state.events),('FAST_PLUS_SLOW_BBO',all_events)]:
        projected=observed_quote_events(events)
        channel=replay_symbol(projected,coin,start,end,[],markout_clock_ns=True)
        modes[name]=dict(outcomes=len(channel['markouts']),valid=sum(m['post_fill_bps'] is not None for m in channel['markouts']),
            censored=sum(not m['horizon_within_window'] for m in channel['markouts']),outcome_rows=channel['markouts'])
    times=[e.timing.local_received_monotonic_ns for e in fast_events if e.symbol==coin]
    gaps=sorted((b-a)//1000000 for a,b in zip(times,times[1:]))
    results.append(dict(coin=coin,fast_snapshots=len(times),fast_gaps_ms=dict(p50=gaps[len(gaps)//2] if gaps else None,max=max(gaps) if gaps else None),comparison=modes))
result=dict(protocol=protocol,error=error,raw_records=len(records),raw_bytes=raw_bytes,acks=acks,
    rows=results,fast_depth=depth,selection_authority=False)
(out/'READOUT.json').write_bytes(encoded(result))
print(json.dumps(dict(error=error,raw_records=len(records),acks=len(acks),summary=[dict(coin=r['coin'],fast_snapshots=r['fast_snapshots'],fast_gaps_ms=r['fast_gaps_ms'],
    comparison={k:{x:v[x] for x in ('outcomes','valid','censored')} for k,v in r['comparison'].items()}) for r in results]),indent=2))
