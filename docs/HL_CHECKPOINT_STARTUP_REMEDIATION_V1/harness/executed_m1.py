from pathlib import Path
import copy,hashlib,json,subprocess,sys
root=Path(__file__).resolve().parent;repo=root/'hl_checkpoint_startup_remediation_v1';sys.path.insert(0,str(repo))
out=root/'hl_checkpoint_evidence/M1';out.mkdir(parents=True,exist_ok=False)
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files import hyperliquid_clock as c
from research.research_tests.test_hyperliquid_checkpoint_startup import StartupCase
from research.research_tests.test_hyperliquid_clock import VirtualClock
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from market_data.market_files.hyperliquid_public import SerialWorker

m0=root/'hl_checkpoint_evidence/M0_QUALIFIED';base=json.loads((m0/'BASELINE.json').read_bytes());source=code_manifest()
cases=[]
for name in ('sqlite_initialization','worker_startup','transport_bootstrap','first_checkpoint_late','later_checkpoint_gap','real_owner_thread'):
    case=StartupCase()
    if name in ('sqlite_initialization','worker_startup'):
        # Exactly the baseline frozen synthetic plan and 1500 ms delay.
        p=case.plan;p['created_wall_ms']=case.window['start_wall_ms']-2000
        p['discovery']['metadata_known_at_ms']=p['created_wall_ms']-1
        for v in p['classification_registry'].values():v['checked_wall_ms']=p['created_wall_ms']-1
        case.sim=VirtualClock(p['created_wall_ms'])
        if name=='sqlite_initialization':case.sqlite_delay_ms=1500
        else:case.worker_delay_ms=1500
    if name=='transport_bootstrap':case.bootstrap_delay_ms=1500
    if name=='first_checkpoint_late':case.first_delay_ms=1001
    if name=='later_checkpoint_gap':case.gap_delay_ms=501
    directory=out/name;directory.mkdir();(directory/'plan.json').write_bytes(encoded(case.plan))
    try:result=case.run(directory,worker=SerialWorker if name=='real_owner_thread' else None)
    except Exception as error:
        result=dict(status='FAILED',error=str(error),diagnostics=error.window_diagnostics)
    (directory/'result.json').write_bytes(encoded(result))
    h,m=recording_info(directory/case.window['id'],allow_incomplete=True)
    assert h['code_manifest']==source
    records=list(iter_recording(directory/case.window['id'],m))
    if result['status']=='COMPLETE':
        replay=case.replay(directory)
        assert records[-1][1]['checkpoint_sha256']==digest(replay[2].checkpoints.summary())
        first=next(p for k,p in records if k=='checkpoint')
        first_delay=first['monotonic_ns']-h['start_ns']
        assert first_delay<=1000000000
        native=dict(status='PASS',checkpoint_sha256=digest(replay[2].checkpoints.summary()),checkpoints=len(replay[-1]),first_checkpoint_delay_ns=first_delay)
    else:
        assert m['status']=='UNAVAILABLE' and not any(k=='seal' for k,_ in records)
        native=dict(status='REFUSED',diagnostics=result['diagnostics'])
    if name in ('sqlite_initialization','worker_startup'):
        old_h=json.loads((m0/name/'0/header.json').read_bytes())
        assert h['plan_sha256']==old_h['plan_sha256']
        assert result['status']=='COMPLETE' and native['first_checkpoint_delay_ns']==0
    if name=='first_checkpoint_late':
        assert m['count']==0 and native['diagnostics']['checkpoint_failures'][0]['phase']=='FIRST_CHECKPOINT'
    if name=='later_checkpoint_gap':assert native['diagnostics']['checkpoint_failures'][0]['phase']=='CHECKPOINT_GAP'
    cases.append(dict(name=name,plan_sha256=digest(case.plan),manifest=m,result_status=result['status'],replay=native))
original=json.loads((m0/'ORIGINAL_FILES.json').read_bytes())
assert all(hashlib.sha256((Path(original['path'])/n).read_bytes()).hexdigest()==h for n,h in original['files'].items())
old_checkout=json.loads((m0/'ORIGINAL_CHECKOUT_BEFORE.json').read_bytes())
original_repo=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
assert all(hashlib.sha256((original_repo/n).read_bytes()).hexdigest()==h for n,h in old_checkout['files'].items())
assert hashlib.sha256((original_repo/'.git/index').read_bytes()).hexdigest()==old_checkout['index_sha256']
history=m0/'capture_input/capture/window_01';h,m=recording_info(history,allow_incomplete=True)
assert h['code_manifest']==base['source_manifest'] and list(iter_recording(history,m))==[]
c.verify_header(json.loads((m0/'capture_input/design/plan.json').read_bytes()),h['window'],h)
summary=dict(schema='STARK_HL_CHECKPOINT_STARTUP_AFTER_V1',source_manifest=source,cases=cases,
    historical_originals_unchanged=True,original_checkout_bytes_and_index_unchanged=True,
    historical_recording_status=m['status'],historical_records=0,historical_promoted=False,
    simulated_delays_only=True,public_acquisition=False,paper_sessions=False,wallet_connections=False,venue_orders=0)
(out/'AFTER.json').write_bytes(encoded(summary))
print(json.dumps(dict(source=source['sha256'],cases=[(x['name'],x['result_status'],x['replay']['status']) for x in cases],historical_unchanged=True)))
