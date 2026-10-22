from pathlib import Path
import asyncio,hashlib,json,shutil,subprocess,sys
import faulthandler
faulthandler.dump_traceback_later(15,repeat=True)
from unittest.mock import patch
root=Path(__file__).resolve().parent;repo=root/'hl_checkpoint_startup_remediation_v1';sys.path.insert(0,str(repo))
out=root/'hl_checkpoint_evidence'/sys.argv[1];out.mkdir(parents=True,exist_ok=False)
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_v2_plan import load_plan
from research.research_files import hyperliquid_clock as c
from research import run_hyperliquid_v2 as r
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording,HyperliquidRecording
from research.research_tests.test_hyperliquid_clock import plan_v2,VirtualClock
def snap(p):return {f.relative_to(p).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file()}
original=Path(r'C:\Users\flavi\stark_experiments\hl_clock_v2_20261022_091204');before=snap(original)
(out/'ORIGINAL_FILES.json').write_bytes(encoded(dict(path=str(original),files=before)))
copy=out/'capture_input';shutil.copytree(original,copy);assert snap(copy)==before
sha=hashlib.sha256((copy/'design/plan.json').read_bytes()).hexdigest();p=load_plan(copy/'design/plan.json',sha)
prereg=json.loads((copy/'design/PREREGISTRATION.json').read_bytes());assert prereg['plan_file_sha256']==sha and prereg['canonical_plan_sha256']==digest(p)
source=code_manifest();assert source['sha256']=='7eff359e8ab479b51bef644fbe3cbe2f30041ee734ef114299b871d205398555'
h,m=recording_info(copy/'capture/window_01',allow_incomplete=True)
assert h['code_manifest']==source==prereg['code_manifest']
assert (copy/'capture/plan.json').read_bytes()==(copy/'design/plan.json').read_bytes()
assert list(iter_recording(copy/'capture/window_01',m))==[] and m['count']==0 and m['status']=='UNAVAILABLE'
d=c.verify_header(p,p['windows'][0],h);barrier=d['preflight'][-1];ns,wall=c.point(barrier)
acquisition=json.loads((copy/'capture/ACQUISITION_END.json').read_bytes())
assert [x['error'] for x in acquisition['windows']]==['ValueError:HL_CHECKPOINT_ORDER_OR_SCHEDULE','ValueError:HL_CLOCK_DISCIPLINE_TERMINAL','ValueError:HL_CLOCK_DISCIPLINE_TERMINAL']
assert not any((copy/'capture'/w['id']).exists() for w in p['windows'][1:])
original_checkout=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
def git(*args):return subprocess.check_output(['git','--no-optional-locks','-c','safe.directory='+original_checkout.as_posix(),'-c','core.bare=false','--work-tree='+original_checkout.as_posix(),'--git-dir='+(original_checkout/'.git').as_posix(),*args],cwd=original_checkout,text=True).strip()
files=git('ls-files','--cached','--others','--exclude-standard','-z').split('\0')
(out/'ORIGINAL_CHECKOUT_BEFORE.json').write_bytes(encoded(dict(head=git('rev-parse','HEAD'),index_sha256=hashlib.sha256((original_checkout/'.git/index').read_bytes()).hexdigest(),
    files={f:hashlib.sha256((original_checkout/f).read_bytes()).hexdigest() for f in files if f and (original_checkout/f).is_file()})))
cases=[]
for phase in ('sqlite_initialization','worker_startup'):
    print('controlled reproduction: '+phase,flush=True)
    plan=plan_v2();w=plan['windows'][0];sim=VirtualClock(plan['created_wall_ms']);owner=c.CampaignClock(plan)
    class Client:
        def closed_candles(self,*a):return []
    class Worker:
        def __init__(self):
            if phase=='worker_startup':sim.advance(1500*c.NS)
        async def call(self,fn,*a,**kw):return fn(*a,**kw)
        def close(self):pass
    class Recording(HyperliquidRecording):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw)
            if phase=='sqlite_initialization':sim.advance(1500*c.NS)
    async def quiet(*a,**kw):
        if False:yield {}
    directory=out/phase;directory.mkdir()
    with patch.object(c,'sample_clock',side_effect=sim.read),patch.object(r,'sample_clock',side_effect=sim.read),patch.object(c.asyncio,'sleep',side_effect=sim.sleep),patch.object(r.time,'monotonic_ns',side_effect=lambda:sim.read()['monotonic_before_ns']),patch.object(r.time,'time_ns',side_effect=lambda:sim.read()['wall_ns']),patch.object(r,'SerialWorker',Worker),patch.object(r,'HyperliquidRecording',Recording),patch.object(r,'public_frames',quiet):
        try:asyncio.run(r._window(directory,plan,w,owner,Client()))
        except Exception as error:reason=r.failure_detail(error)
        else:raise AssertionError('Baseline unexpectedly passed injected startup delay')
    _,manifest=recording_info(directory/w['id'],allow_incomplete=True)
    assert reason=='ValueError:HL_CHECKPOINT_ORDER_OR_SCHEDULE' and manifest['count']==0 and manifest['status']=='UNAVAILABLE'
    cases.append(dict(phase=phase,injected_delay_ms=1500,reason=reason,manifest=manifest,terminal=owner.sequence.failed))
result=dict(schema='STARK_HL_CHECKPOINT_INCIDENT_BASELINE_V1',baseline_commit='33498847d376d5422a7bcfc612b85cd36acc8a32',source_manifest=source,
    plan_sha256=sha,header_sha256=m['header_sha256'],manifest=m,acquisition=acquisition,
    barrier=dict(observation=barrier,scheduled_start_ns=h['start_ns'],actual_start_delay_ns=ns-h['start_ns'],utc_delay_ms=wall-p['windows'][0]['start_wall_ms']),
    preflight_probes=len(d['preflight']),first_checkpoint='LATE_FIRST_CHECKPOINT_ESTABLISHED_BY_ZERO_COMMITTED_PREFIX_AND_SERIAL_CODE_PATH',
    first_checkpoint_elapsed_ns=None,exact_component_durations='NOT_RECORDED',actual_first_checkpoint_lower_bound_ns=1000000000,
    measured_startup_components='UNAVAILABLE',controlled_reproductions=cases,original_files_unchanged=snap(original)==before)
assert result['original_files_unchanged']
(out/'BASELINE.json').write_bytes(encoded(result))
print(json.dumps({k:result[k] for k in ('plan_sha256','preflight_probes','barrier','first_checkpoint','exact_component_durations','original_files_unchanged')}))
print(json.dumps(dict(reproductions=[(x['phase'],x['reason']) for x in cases],source=source['sha256'])))
faulthandler.cancel_dump_traceback_later()
