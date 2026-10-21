from pathlib import Path
from types import SimpleNamespace as Row
from collections import Counter
import json,sys,hashlib
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_channels import ResearchChannels,SnapshotPayload
from research.research_files.hyperliquid_observation_profile import observed_quote_events
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming
from market_data.market_files.hyperliquid_spot import parse_l2_snapshot
from market_data.market_files.hyperliquid_experimental_depth import visible_depth
out=ROOT/'fast_feed_probe';protocol=json.loads((out/'PROTOCOL.json').read_bytes())
records=[json.loads(x) for x in (out/'RAW.jsonl').read_text().splitlines() if x.strip()]
for r in records:assert hashlib.sha256(r['wire_text'].encode()).hexdigest()==r['wire_sha256']
start=protocol['start_ns'];end=protocol['end_ns'];error='INITIAL_STRICT_PARSER_REJECTED_OBSERVED_FAST_METADATA; OFFLINE_EXPLICIT_SHAPE_PROJECTION_ONLY'
raw_bytes=sum(len(r['wire_text'].encode()) for r in records)
plan=json.loads((ROOT/'public_observations/design/plan.json').read_bytes());plan.pop('data_profile',None);coins=['@107','@142']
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
        ins=state.instruments[data['coin']];assert set(data)=={'coin','time','levels','fast'} and data['fast'] is True; core={k:v for k,v in data.items() if k!='fast'}; s=parse_l2_snapshot(core,ins); assert all(len(x)<=5 for x in core['levels'])
        event=Row(symbol=ins.coin,record_type=K.MARKET_BOOK,
            timing=ReceiveTiming(s.exchange_time_ms,record['received_wall_ms'],record['received_ns'],record['received_ns']),
            payload=SnapshotPayload((1,s.exchange_time_ms,record['wire_sha256']),
                tuple((float(x.price),float(x.size)) for x in s.bids),tuple((float(x.price),float(x.size)) for x in s.asks),None))
        fast_events.append(event);all_events.append(event)
        depth.append(visible_depth(core,ins,request=dict(type='l2Book',coin=ins.coin,fast=True)))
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
