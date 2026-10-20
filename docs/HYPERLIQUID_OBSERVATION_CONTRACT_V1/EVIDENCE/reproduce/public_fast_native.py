"""Preregistered 3x60s public technical experiment; no Paper or account calls."""
from pathlib import Path
import os,sys,time,asyncio,json,hashlib
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
allowed={'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}
for key in list(os.environ):
    if key.upper() not in allowed:os.environ.pop(key,None)
from common.research_encoding import encoded,digest
from research.run_hyperliquid_v2 import prepare,acquire,evaluate
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE

out=ROOT/'public_fast_native';out.mkdir(exist_ok=False)
now=time.time_ns()//1000000;start=((now+30000)//1000+1)*1000
protocol=dict(id='HL_OBSERVABILITY_MINIMUM_DEPTH_ACTUAL_FAST_QUOTES_1X20_V1',origin='EXPLORATORY_TECHNICAL_ONLY',
    created_wall_ms=now,source=code_manifest(),fixed_windows=1,seconds_per_window=20,coins=['@107','@142'],
    max_simultaneous_connections=1,total_connections=1,subscriptions_per_connection=6,max_reconnects=0,
    expected_rest_queries=4,max_total_wall_seconds=120,raw_mib_per_window=16,rss_soft_mib=768,
    frame_cap_per_window=5000,event_cap_per_window=10000,queue=256,band_bps=10,entry_max_age_ms=250,markout_max_lag_ms=250,
    hypothesis='Visible full-precision minima identify depth gate without complete band; observed L2 quotes may identify previously missing markouts',
    failure_policy='RETAIN_ALL_WINDOWS_AND_FAILURES; NO_EXTENSIONS_OR_REPLACEMENTS',
    comparison='OLD_AND_NEW_PROJECTION_ON_IDENTICAL_RAW; SOURCE_PINNED_NATIVE_NEW_READOUT',
    paper_started=False,private_endpoints=False,orders=0,statistical_validation=False)
(out/'PROTOCOL.json').write_bytes(encoded(protocol))
windows=[dict(id='observability_'+str(i+1),regime='UTC_'+str(((start+i*65000)//3600000%24)//8),
    start_wall_ms=start+i*65000,end_wall_ms=start+i*65000+20000) for i in range(1)]
prepared=prepare(out/'design',config=repo/'config/hyperliquid_u1_paper_pilot_v1.json',windows=windows,
    purpose='EXPLORATORY',coins=['@107','@142'],classification={},data_profile=OBSERVATION_PROFILE,l2_fast=True,
    limits=dict(max_mib=16,max_frames=5000,max_events=10000))
plan=out/'design/plan.json';sha=hashlib.sha256(plan.read_bytes()).hexdigest()
result=asyncio.run(asyncio.wait_for(acquire(plan,sha,out/'research'),timeout=max(1,120-(time.time_ns()//1000000-now)/1000)))
again=evaluate(plan,sha,out/'research')
assert digest(again)==digest(result)
(out/'READOUT.json').write_bytes(encoded(result))
(out/'EXACT_REBUILD.json').write_bytes(encoded(dict(exact=True,readout_sha256=digest(result),plan_file_sha256=sha,
    source=code_manifest(),orders=0,paper_started=False,statistical_validation=False)))
print(json.dumps(dict(sha256=digest(result),failures=result['evidence']['failures'],ranking=result['selection']['ranking'],
    acquisition=json.loads((out/'research/ACQUISITION_END.json').read_bytes())),indent=2))
