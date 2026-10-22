from pathlib import Path
import hashlib,json,subprocess,sys
from unittest.mock import patch
root=Path(__file__).resolve().parent;repo=root/'hl_clock_discipline_remediation_v1';sys.path.insert(0,str(repo))
out=root/'hl_clock_evidence'/sys.argv[1];out.mkdir(parents=True,exist_ok=False)
from common.research_encoding import digest,encoded
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window,_window_outputs,build_window,build_campaign
from research.research_files import hyperliquid_clock as c
from research.research_tests.test_hyperliquid_clock import plan_v2,VirtualClock,header_for,record_window

m0=root/'hl_clock_evidence/M0';capture=m0/'capture_input'
base=json.loads((m0/'BASELINE.json').read_bytes());plan=json.loads((capture/'design/plan.json').read_bytes())
before=json.loads((m0/'REBUILT.json').read_bytes());rows=[]
for w in plan['windows']:
    path=capture/'capture'/w['id']
    try:
        h,m,s,a,b,ds=_replay_window(path,plan,w,capture_source_manifest=base['source_manifest'])
        rebuilt=_window_outputs(plan,w,h,m,s,a,b,ds)
        old={coin:next(row for row in values if row['id']==w['id']) for coin,values in before['evidence']['windows'].items()}
        assert digest(rebuilt)==digest(old)
        status=dict(status='PASS',frames=s.frames,events=len(s.events),checkpoints=len(ds),native_statistics_identical=True,rows_sha256=digest(rebuilt))
    except ValueError as error:
        status=dict(status='REFUSED',error=type(error).__name__+':'+str(error))
    assert status['status']==('REFUSED' if w['id']=='window_03' else 'PASS')
    if status['status']=='REFUSED':assert status['error']=='ValueError:HL_CHECKPOINT_CLOCK_DOMAINS_DIVERGED'
    try:build_window(path,plan,w)
    except ValueError as error:current=dict(status='REFUSED',error=str(error))
    else:raise AssertionError('Historical source promoted to current authority')
    rows.append(dict(window=w['id'],original_contract=status,current_native_source_guard=current))

def snapshot(directory):return {p.relative_to(directory).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.rglob('*')) if p.is_file()}
original=json.loads((m0/'ORIGINAL_FILES.json').read_bytes());assert snapshot(Path(original['path']))==original['files']
assert snapshot(capture)==original['files']
checkout=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+checkout.as_posix(),*args],cwd=checkout,text=True).strip()
old_checkout=json.loads((m0/'ORIGINAL_CHECKOUT_BEFORE.json').read_bytes())
current_checkout=dict(head=git('rev-parse','HEAD'),status=git('status','--porcelain=v1','--untracked-files=all'),
    files={p:hashlib.sha256((checkout/p).read_bytes()).hexdigest() for p in git('ls-files','--cached','--others','--exclude-standard','-z').split('\0') if p and (checkout/p).is_file()})
assert old_checkout==current_checkout
history=dict(schema='STARK_HL_CLOCK_HISTORICAL_AFTER_V1',original_source_manifest_sha256=base['source_manifest']['sha256'],
    analysis_source_manifest_sha256=code_manifest()['sha256'],windows=rows,historical_originals_unchanged=True,
    copied_capture_byte_identical=True,original_checkout_unchanged=True,operational_use=False,selection_authority='NONE')
(out/'HISTORICAL_AFTER.json').write_bytes(encoded(history))

simulation=out/'simulation';simulation.mkdir();p=plan_v2(long=True)
(simulation/'plan.json').write_bytes(encoded(p));sim=VirtualClock(p['created_wall_ms'],ppm=22);owner=c.CampaignClock(p);observations=[]
with patch.object(c,'sample_clock',side_effect=sim.read),patch.object(c.asyncio,'sleep',side_effect=sim.sleep):
    for w in p['windows']:
        h=header_for(p,w,sim,owner);records,state=record_window(simulation,p,w,h,sim,owner)
        replay=_replay_window(simulation/w['id'],p,w,capture_source_manifest=code_manifest())
        assert digest(state.checkpoints.summary())==digest(replay[2].checkpoints.summary())
        observations.append(dict(window=w,anchor=h['clock_anchor'],preflight_samples=len(h['clock_discipline']['preflight']),
            barrier=h['clock_discipline']['preflight'][-1],clock_seal=records[-1][1]['clock_seal'],
            checkpoint_sha256=digest(state.checkpoints.summary()),frames=state.frames,events=len(state.events),
            checkpoints=len(replay[-1]),native_replay='PASS'))
    campaign=build_campaign(simulation,p);assert not campaign['failures']
summary=dict(schema='STARK_HL_CLOCK_MULTIHOUR_SIMULATION_V1',synthetic_only=True,plan_sha256=digest(p),
    source_manifest_sha256=code_manifest()['sha256'],clock_ppm=22,elapsed_ns=sim.elapsed,
    accumulated_wall_monotonic_difference_ns=-sim.elapsed*sim.ppm//1000000,
    windows=observations,campaign_failures=campaign['failures'],operational_use=campaign['operational_use'],
    shadow_states={k:v['state'] for k,v in campaign['shadow'].items()},regimes=sorted({w['regime'] for w in p['windows']}))
(out/'MULTIHOUR_SIMULATION.json').write_bytes(encoded(summary))
print(json.dumps(dict(historical=[r['original_contract']['status'] for r in rows],historical_unchanged=True,
    simulation_windows=len(observations),regimes=summary['regimes'],elapsed_hours=sim.elapsed/3600e9,
    cumulative_difference_ms=summary['accumulated_wall_monotonic_difference_ns']/1e6,source=code_manifest()['sha256'])))
