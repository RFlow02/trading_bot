"""Portable verification from docs/.../harness; no public sockets or acquisition."""
from pathlib import Path,PurePosixPath
import hashlib,json,os,subprocess,sys,tempfile,time,zipfile
docs=Path(__file__).resolve().parent.parent;repo=docs.parent.parent;sys.path.insert(0,str(repo))
def no_network(event,args):
    if event=='socket.connect' and not (isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1')):raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
    if event in ('socket.getaddrinfo','socket.sendto'):raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
sys.addaudithook(no_network)
from common.research_encoding import digest
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window
from research.research_files.hyperliquid_clock import verify_header
from orchestration.hyperliquid_policy import CampaignConfig
from orchestration.hyperliquid_qualification import verify_public_receipt
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
def load(p):return json.loads(p.read_bytes())
def safe(n):return not PurePosixPath(n).is_absolute() and '..' not in PurePosixPath(n).parts and '\\' not in n
manifest=load(docs/'ARTIFACT_SHA256.json')
for name,row in manifest['files'].items():
    assert safe(name);raw=(docs/name).read_bytes()
    if row['text_lf']:raw=raw.replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()==row['sha256'],name
for path in docs.glob('*.zip'):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(set(z.namelist())) and all(safe(n) for n in z.namelist())
source=code_manifest();assert source==load(docs/'evidence/SOURCE_MANIFEST.json')
with zipfile.ZipFile(docs/'QUALIFICATION_EVIDENCE.zip') as z:
    assert json.loads(z.read('SOURCE_MANIFEST.json'))==source
    report=json.loads(z.read('SUITE_REPORT.json'))
    assert report['tests']==4815 and report['status_counts']=={'ok':4812,'skip':3} and report['verdict']=='PASS'
comparison=load(docs/'evidence/REGRESSION_IDENTITIES.json')
assert not comparison['only_in_reference'] and not comparison['status_changed'] and len(comparison['only_in_candidate'])==28
base=load(docs/'evidence/M0_BASELINE.json');original=load(docs/'evidence/ORIGINAL_FILES.json');after=load(docs/'evidence/AFTER.json')
with zipfile.ZipFile(docs/'HISTORICAL_INCIDENT.zip') as z:
    assert set(z.namelist())==set(original['files'])
    for n,h in original['files'].items():assert hashlib.sha256(z.read(n)).hexdigest()==h,n
with zipfile.ZipFile(docs/'BASELINE_SOURCES.zip') as z:
    for n,h in base['source_manifest']['files'].items():assert hashlib.sha256(z.read(n).replace(b'\r\n',b'\n')).hexdigest()==h,n
cfg=CampaignConfig(**load(repo/'config/hyperliquid_u1_paper_pilot_v1.json'));now=time.time_ns()//1000000+1
for old in (docs/'evidence/PREVIOUS_RECEIPTS').glob('*.json'):
    assert verify_public_receipt(load(old),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='REFUSED'
    assert verify_public_receipt(load(repo/'config'/old.name),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='PASS'
with tempfile.TemporaryDirectory(prefix='stark_checkpoint_review_') as tmp:
    scratch=Path(tmp)
    for filename,folder in (('HISTORICAL_INCIDENT.zip','history'),('BASELINE_SOURCES.zip','baseline'),('CONTROLLED_REPRODUCTIONS.zip','cases')):
        with zipfile.ZipFile(docs/filename) as z:z.extractall(scratch/folder)
    history=scratch/'history';plan=load(history/'design/plan.json');h,m=recording_info(history/'capture/window_01',allow_incomplete=True)
    verify_header(plan,plan['windows'][0],h)
    assert h['code_manifest']==base['source_manifest'] and m['count']==0 and m['status']=='UNAVAILABLE'
    assert list(iter_recording(history/'capture/window_01',m))==[]
    for case in after['cases']:
        directory=scratch/'cases/current'/case['name'];p=load(directory/'plan.json');window=p['windows'][0]
        if case['result_status']=='COMPLETE':
            result=_replay_window(directory/window['id'],p,window,capture_source_manifest=source)
            assert digest(result[2].checkpoints.summary())==case['replay']['checkpoint_sha256']
        else:
            try:_replay_window(directory/window['id'],p,window,capture_source_manifest=source)
            except ValueError:pass
            else:raise AssertionError('failed capture admitted')
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
    env.update(PYTHONPATH=str(docs/'harness/offline_guard'),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0')
    p=scratch/'cases/current/sqlite_initialization/plan.json';reproductions=[]
    for version,sources,expected in (('baseline',scratch/'baseline','FAILED'),('corrected',repo,'COMPLETE')):
        for phase in ('sqlite','worker'):
            destination=scratch/(version+'_'+phase)
            run=subprocess.run([sys.executable,'-B','-s',str(docs/'harness/reproduce_startup.py'),'--sources',str(sources),
                '--plan',str(p),'--phase',phase,'--output',str(destination)],env=env,capture_output=True,text=True,timeout=45)
            assert run.returncode==0,run.stderr
            result=load(destination/'result.json');assert result['status']==expected,result
            if expected=='FAILED':assert result['records']==0 and result['error']=='ValueError:HL_CHECKPOINT_ORDER_OR_SCHEDULE'
            else:assert result['first_checkpoint']['start_delay_ns']==0
            reproductions.append((version,phase,result['status']))
print(json.dumps(dict(artifacts=len(manifest['files']),source=source['sha256'],tests=4815,receipts='3 PASS; old refused',
    historical='UNCHANGED_UNAVAILABLE_ZERO_RECORDS',synthetic_reproductions=reproductions,network='EXTERNAL_DENIED')))
