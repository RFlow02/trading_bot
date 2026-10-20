"""One preregistered public-only technical smoke; no Paper launch."""
from pathlib import Path
import os,sys,json,hashlib,time,asyncio
ROOT=Path(__file__).resolve().parent;repo=ROOT/'checkout';sys.path.insert(0,str(repo))
allowed={'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}
for key in list(os.environ):
    if key.upper() not in allowed:os.environ.pop(key,None)
from research.run_hyperliquid_v2 import prepare,acquire,evaluate
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_evidence import code_manifest
from market_data.market_files.hyperliquid_public import PublicMarketClient
from research.research_files.hyperliquid_public_data import HttpTransport
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument,parse_l2_snapshot
from market_data.market_files.hyperliquid_aggregate_quarantine import inspect_aggregate
from market_data.market_files.hyperliquid_experimental_depth import visible_depth

out=ROOT/'public_corrected';out.mkdir(exist_ok=False)
now=time.time_ns()//1000000;start=((now+45000)//1000+1)*1000
protocol=dict(origin='EXPLORATORY_TECHNICAL_ONLY',created_wall_ms=now,source=code_manifest(),
    fixed_duration_seconds=12,coins=['@107','@142'],connections=1,subscriptions=6,max_reconnects=0,
    fixed_rest_aggregation_requests=6,max_total_wall_seconds=180,raw_mib=16,rss_soft_mib=768,
    frame_cap=5000,event_cap=10000,queue=256,band_bps=10,markout_lag_ms=250,
    failure_policy='PRESERVE_EVERY_FAILURE; NO_REPLACEMENT',paper_launch=False,private_endpoints=False,
    hypothesis='New code imports independently; exact matching and quarantine syntax do not promote missing depth/outcomes',
    comparison='BASELINE_FLOAT_AND_CORRECTED_INTEGER_ON_IDENTICAL_NEW_RAW; NO_RETROACTIVE_QUALIFICATION')
(out/'PROTOCOL.json').write_bytes(encoded(protocol))
windows=[dict(id='corrected_12s',regime='UTC_'+str((start//3600000%24)//8),start_wall_ms=start,end_wall_ms=start+12000)]
pre=prepare(out/'design',config=repo/'config/hyperliquid_u1_paper_pilot_v1.json',windows=windows,
    purpose='EXPLORATORY',classification={},coins=protocol['coins'],limits=dict(max_mib=16,max_frames=5000,max_events=10000))
planpath=out/'design/plan.json';sha=hashlib.sha256(planpath.read_bytes()).hexdigest()
result=asyncio.run(acquire(planpath,sha,out/'research'));again=evaluate(planpath,sha,out/'research')
(out/'READOUT.json').write_bytes(encoded(result));assert digest(result)==digest(again)
(out/'VERIFIED_REBUILD.json').write_bytes(encoded(dict(exact=True,sha256=digest(result),plan_sha256=sha,
    failures=result['evidence']['failures'],ranking=result['selection']['ranking'])))
assert not result['selection']['ranking']
(out/'ADMISSION.json').write_bytes(encoded(dict(status='NO_V2_QUALIFIED_PAIRS',ranking=[],
    paper_started=False,orders=0,reason='EXPLORATORY; native V2 insufficient; no Paper attempted')))
# Separate syntax observation, with its own plan already frozen above.
class Archive(HttpTransport):
    index=0
    def post(self,url,payload,timeout=30):
        status,raw=super().post(url,payload,min(timeout,10));self.index+=1
        (out/f'aggregate_response_{self.index:02}.raw.json').write_bytes(raw)
        return status,raw
client=PublicMarketClient(transport=Archive());plan=json.loads(planpath.read_bytes());rows=[]
for i in plan['instruments']:
    ins=HyperliquidSpotInstrument.from_payload(i)
    for sig in (None,5,4):
        req=dict(type='l2Book',coin=i['coin'])
        if sig is not None:req['nSigFigs']=sig
        row=dict(request=req)
        try:
            raw=client.client.query(req);row['keys']=sorted(raw);row['raw_canonical_sha256']=digest(raw)
            try:parse_l2_snapshot(raw,ins);row['baseline_native']='ACCEPTED'
            except ValueError as error:row['baseline_native']=type(error).__name__+':'+str(error)
            row['observation']=(inspect_aggregate(raw,ins,n_sig_figs=sig) if sig is not None
                else visible_depth(raw,ins,request=req))
        except Exception as error:row['error']=type(error).__name__+':'+str(error)
        rows.append(row)
(out/'AGGREGATE_RESULTS.json').write_bytes(encoded(dict(results=rows,requests=client.client.log,
    operational_use=False,native_qualified=False)))
print(json.dumps(dict(rebuild_sha256=digest(result),failures=result['evidence']['failures'],
    states=result['comparison']['v2_states'],ranking=result['selection']['ranking'],
    acquisition=json.loads((out/'research/ACQUISITION_END.json').read_bytes()),aggregate_observations=len(rows)),indent=2))
