"""Single preregistered 12-second public observation; zero Paper/private calls."""
from pathlib import Path
import sys,os,time,asyncio,json,hashlib
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
allowed={'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}
for key in list(os.environ):
    if key.upper() not in allowed:os.environ.pop(key,None)
from common.research_encoding import encoded,digest
from research.run_hyperliquid_v2 import prepare,acquire,evaluate
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE

out=ROOT/'public_temporal_smoke';out.mkdir(exist_ok=False)
now=time.time_ns()//1000000;start=((now+30000)//1000+1)*1000
config=json.loads((repo/'config/temporal_adaptive_v1.json').read_bytes())
protocol=dict(schema='STARK_TEMPORAL_PUBLIC_SMOKE_V1',created_wall_ms=now,source_manifest=code_manifest(),
    fixed_windows=1,seconds=12,coins=['@107','@142'],purpose='EXPLORATORY',max_connections=1,max_reconnects=0,
    max_wall_seconds=90,temporal_config=config,private_endpoints=False,paper=False,orders=0,
    terminal_failure_policy='NO_EXTENSION_NO_REPLACEMENT',statistical_qualification=False)
(out/'PROTOCOL.json').write_bytes(encoded(protocol))
windows=[dict(id='temporal_smoke_1',regime='UTC_'+str((start//3600000%24)//8),start_wall_ms=start,end_wall_ms=start+12000)]
prepared=prepare(out/'design',config=repo/'config/hyperliquid_u1_paper_pilot_v1.json',windows=windows,
    purpose='EXPLORATORY',coins=['@107','@142'],classification={},data_profile=OBSERVATION_PROFILE,l2_fast=True,
    limits=dict(max_mib=16,max_frames=5000,max_events=10000),temporal_config=config)
plan=out/'design/plan.json';sha=hashlib.sha256(plan.read_bytes()).hexdigest()
result=asyncio.run(asyncio.wait_for(acquire(plan,sha,out/'research'),timeout=max(1,90-(time.time_ns()//1000000-now)/1000)))
again=evaluate(plan,sha,out/'research')
assert digest(again)==digest(result)
(out/'READOUT.json').write_bytes(encoded(result))
summary=dict(exact_rebuild=True,readout_sha256=digest(result),plan_file_sha256=sha,
    failures=result['evidence']['failures'],ranking=result['selection']['ranking'],
    temporal_states={c:r['state'] for c,r in result['evidence']['temporal_shadow'].items()},
    source_manifest_sha256=code_manifest()['sha256'],orders=0,paper_started=False,statistical_qualification=False)
(out/'SUMMARY.json').write_bytes(encoded(summary));print(json.dumps(summary,indent=2))
