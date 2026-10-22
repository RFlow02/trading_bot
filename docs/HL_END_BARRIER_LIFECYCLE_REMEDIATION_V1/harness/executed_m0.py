from pathlib import Path
import asyncio,hashlib,json,shutil,sys
from unittest.mock import patch
root=Path(__file__).resolve().parent;repo=root/'hl_end_barrier_remediation_v1';sys.path.insert(0,str(repo))
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_v2_plan import load_plan
from research.research_files import hyperliquid_clock as c
from research import run_hyperliquid_v2 as r
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from research.research_tests.test_hyperliquid_checkpoint_startup import StartupCase,Client,InlineWorker,REAL_SLEEP
out=root/'hl_end_barrier_evidence/M0';out.mkdir(parents=True,exist_ok=False)
original=Path(r'C:\Users\flavi\stark_experiments\hl_temporal_6h_20261022_143503180')
def snapshot(folder):return {f.relative_to(folder).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.rglob('*')) if f.is_file()}
before=snapshot(original);(out/'ORIGINAL_FILES.json').write_bytes(encoded(dict(path=str(original),files=before)))
copy=out/'historical';shutil.copytree(original,copy);assert snapshot(copy)==before
sha=hashlib.sha256((copy/'design/plan.json').read_bytes()).hexdigest();p=load_plan(copy/'design/plan.json',sha)
h,m=recording_info(copy/'capture/window_01',allow_incomplete=True);source=code_manifest()
assert h['code_manifest']==source and source['sha256']=='f4b1c7aeabd0421edea58db97600156f6e513430a1962acae20672cbed4f5657'
assert (copy/'capture/plan.json').read_bytes()==(copy/'design/plan.json').read_bytes()
prereg=json.loads((copy/'design/PREREGISTRATION.json').read_bytes());assert prereg['canonical_plan_sha256']==digest(p) and prereg['plan_file_sha256']==sha
c.verify_header(p,p['windows'][0],h);guard=c.WindowClock(p,p['windows'][0],h);counts={};last={}
for kind,value in iter_recording(copy/'capture/window_01',m):
    counts[kind]=counts.get(kind,0)+1;guard.accept(kind,value)
    last[kind]=dict(receipt=value['clock_observation'],processing=value['processing_clock_observation'],source_received_ms=value.get('source_received_ms'),source_received_wall_ms=value.get('source_received_wall_ms'))
assert sum(counts.values())==m['count']==7889 and m['status']=='UNAVAILABLE'
diag=m['failure_diagnostics'];end=diag['last_clock_observation'];ns,wall=c.point(end)
assert ns-h['end_ns']==272*c.NS and wall-p['windows'][0]['end_wall_ms']==278
try:guard.finish(end)
except ValueError as e:assert str(e)=='HL_FIXED_WINDOW_END_MISSED'
else:raise AssertionError('historical failed end was accepted')
acquisition=json.loads((copy/'capture/ACQUISITION_END.json').read_bytes())
assert all(x['error']=='ValueError:HL_CLOCK_DISCIPLINE_TERMINAL' for x in acquisition['windows'][1:])
assert all(not (copy/'capture'/w['id']).exists() for w in p['windows'][1:])
history=dict(schema='STARK_HL_END_BARRIER_INCIDENT_V1',baseline_commit='2423358c9f0e6bba8300b7771f3bf1c457e3a179',source_manifest=source,
    plan_sha256=sha,header_sha256=m['header_sha256'],manifest=m,windows=p['windows'],counts=counts,last=last,end_observation=end,
    end_deadline_ns=h['end_ns'],monotonic_lateness_ns=ns-h['end_ns'],wall_lateness_ms=wall-p['windows'][0]['end_wall_ms'],
    first_checkpoint_delay_ns=diag['startup']['first_checkpoint']['start_delay_ns'],checkpoint_failures=diag['checkpoint_failures'],
    acquisition=acquisition,component_durations=None,attribution='CONTROL_FLOW_DEPENDENCY_PROVEN; PHYSICAL_COMPONENT_SPLIT_NOT_RECORDED')
(out/'HISTORICAL.json').write_bytes(encoded(history))

cases=[]
for phase in ('feed_shutdown','writer_drain'):
    case=StartupCase();case.window['end_wall_ms']=case.window['start_wall_ms']+2000
    async def stream(*a,**kw):
        end=c.bounds(case.window,case.header_clock['clock_anchor'])[1]
        while case.sim.read()['monotonic_before_ns']<end:await REAL_SLEEP(0)
        for _ in range(20):await REAL_SLEEP(0)
        if phase=='feed_shutdown':case.sim.advance(400*c.NS)
        if False:yield {}
    class Worker(InlineWorker):
        async def call(self,fn,*a):
            if phase=='writer_drain' and fn.__name__=='consume' and a[0]=='checkpoint' and a[2]>=case.header_clock['end_ns']-500*c.NS:
                while case.sim.read()['monotonic_before_ns']<case.header_clock['end_ns']:await REAL_SLEEP(0)
                for _ in range(20):await REAL_SLEEP(0)
                case.sim.advance(400*c.NS)
            return fn(*a)
    folder=out/phase;folder.mkdir();reason=None
    try:case.run(folder,worker=Worker,stream=stream)
    except Exception as error:reason=r.failure_detail(error)
    assert reason=='ValueError:HL_FIXED_WINDOW_END_MISSED',reason
    _,manifest=recording_info(folder/case.window['id'],allow_incomplete=True)
    observed=manifest['failure_diagnostics']['last_clock_observation'];n,w=c.point(observed)
    cases.append(dict(phase=phase,injected_delay_ms=400,reason=reason,monotonic_lateness_ns=n-case.header_clock['end_ns'],
        wall_lateness_ms=w-case.window['end_wall_ms'],manifest=manifest))
    (folder/'plan.json').write_bytes(encoded(case.plan))
assert snapshot(original)==before
(out/'BASELINE_REPRODUCTIONS.json').write_bytes(encoded(dict(cases=cases,original_unchanged=True)))
print(json.dumps(dict(history_counts=counts,end_lateness_ns=history['monotonic_lateness_ns'],wall_lateness_ms=history['wall_lateness_ms'],last=last,
    reproductions=[(x['phase'],x['reason'],x['monotonic_lateness_ns']) for x in cases],original_unchanged=True)))
