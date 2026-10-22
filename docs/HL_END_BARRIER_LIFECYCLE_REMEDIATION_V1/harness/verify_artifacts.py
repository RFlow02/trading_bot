"""Portable offline verification from docs/HL_END_BARRIER.../harness."""
from pathlib import Path,PurePosixPath
import hashlib,json,os,subprocess,sys,tempfile,time,zipfile
docs=Path(__file__).resolve().parent.parent;repo=docs.parent.parent;sys.path.insert(0,str(repo))
def offline(event,args):
    if event=='socket.connect' and not (isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1')):raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
    if event in ('socket.getaddrinfo','socket.sendto'):raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
sys.addaudithook(offline)
from common.research_encoding import digest
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window
from research.research_files.hyperliquid_clock import WindowClock,verify_header
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from orchestration.hyperliquid_policy import CampaignConfig
from orchestration.hyperliquid_qualification import verify_public_receipt
def load(path):return json.loads(path.read_bytes())
def safe(name):return not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts and '\\' not in name
artifacts=load(docs/'ARTIFACT_SHA256.json')
for name,row in artifacts['files'].items():
    assert safe(name);raw=(docs/name).read_bytes()
    if row['text_lf']:raw=raw.replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()==row['sha256'],name
for path in docs.glob('*.zip'):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        assert all(safe(name) for name in z.namelist())
        assert sum(info.file_size for info in z.infolist())<256*1024*1024
source=code_manifest();assert source==load(docs/'evidence/SOURCE_MANIFEST.json')
for name,sha in load(docs/'evidence/CANONICAL_TEST_SOURCE_SHA256.json').items():
    assert hashlib.sha256((repo/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==sha,name
with zipfile.ZipFile(docs/'QUALIFICATION_EVIDENCE.zip') as z:
    assert json.loads(z.read('SOURCE_MANIFEST.json'))==source
    report=json.loads(z.read('SUITE_REPORT.json'))
    assert report['tests']==4858 and report['status_counts']=={'ok':4855,'skip':3} and report['verdict']=='PASS'
comparison=load(docs/'evidence/REGRESSION_IDENTITIES.json')
assert not comparison['only_in_reference'] and not comparison['status_changed'] and len(comparison['only_in_candidate'])==43
cfg=CampaignConfig(**load(repo/'config/hyperliquid_u1_paper_pilot_v1.json'));now=time.time_ns()//1000000+1
for old in (docs/'evidence/PREVIOUS_RECEIPTS').glob('*.json'):
    assert verify_public_receipt(load(old),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='REFUSED'
    assert verify_public_receipt(load(repo/'config'/old.name),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='PASS'
checks=load(docs/'evidence/RECEIPT_VERIFICATION.json')['checks']
assert len(checks)==3 and sum(len(v['operational_mutations']) for v in checks)==45
assert all(v['status']=='REFUSED' for row in checks for v in row['operational_mutations'].values())
old=load(docs/'evidence/HISTORICAL.json');original=load(docs/'evidence/ORIGINAL_FILES.json')
with zipfile.ZipFile(docs/'HISTORICAL_INCIDENT.zip') as z:
    assert set(z.namelist())==set(original['files'])
    for name,sha in original['files'].items():assert hashlib.sha256(z.read(name)).hexdigest()==sha
with zipfile.ZipFile(docs/'BASELINE_SOURCES.zip') as z:
    for name,sha in old['source_manifest']['files'].items():assert hashlib.sha256(z.read(name).replace(b'\r\n',b'\n')).hexdigest()==sha
with tempfile.TemporaryDirectory(prefix='stark_end_barrier_review_') as d:
    scratch=Path(d)
    for filename,folder in (('HISTORICAL_INCIDENT.zip','history'),('BASELINE_SOURCES.zip','baseline'),('CONTROLLED_REPRODUCTIONS.zip','cases')):
        with zipfile.ZipFile(docs/filename) as z:z.extractall(scratch/folder)
    history=scratch/'history';plan=load(history/'design/plan.json');window=plan['windows'][0]
    h,m=recording_info(history/'capture/window_01',allow_incomplete=True);verify_header(plan,window,h)
    assert m['status']=='UNAVAILABLE' and m['count']==7889 and h['code_manifest']==old['source_manifest']
    guard=WindowClock(plan,window,h);count=0
    for kind,value in iter_recording(history/'capture/window_01',m):guard.accept(kind,value);count+=1
    assert count==7889
    try:guard.finish(old['end_observation'])
    except ValueError as error:assert str(error)=='HL_FIXED_WINDOW_END_MISSED'
    else:raise AssertionError('historical end violation was accepted')
    comparison=load(scratch/'cases/COMPARISON.json')
    for row in comparison['cases']:
        directory=scratch/'cases'/(row['version']+'_'+row['phase']);result=load(directory/'result.json');p=load(directory/'plan.json');w=p['windows'][0]
        assert result['source_manifest']['sha256']==row['source']
        if row['status']=='COMPLETE':
            _,_,state,*_= _replay_window(directory/w['id'],p,w,capture_source_manifest=source)
            assert digest(state.checkpoints.summary())==row['replay']['checkpoint_sha256']
        else:
            _,manifest=recording_info(directory/w['id'],allow_incomplete=True)
            assert manifest['status']=='UNAVAILABLE' and not any(k=='seal' for k,_ in iter_recording(directory/w['id'],manifest))
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0')
    frozen_plan=scratch/'cases/corrected_feed_shutdown/plan.json';runs=[]
    for version,sources in (('baseline',scratch/'baseline'),('corrected',repo)):
        for phase in ('feed_shutdown','writer_drain','combined'):
            destination=scratch/(version+'_'+phase)
            run=subprocess.run([sys.executable,'-B','-s',str(docs/'harness/reproduce_end.py'),'--sources',str(sources),
                '--plan',str(frozen_plan),'--output',str(destination),'--phase',phase],env=env,capture_output=True,text=True,timeout=45)
            assert run.returncode==0,run.stderr
            status=load(destination/'result.json')['result']['status'];assert status==('FAILED' if version=='baseline' else 'COMPLETE')
            runs.append((version,phase,status))
print(json.dumps(dict(artifacts=len(artifacts['files']),source_manifest=source['sha256'],tests=4858,
    receipts='3 PASS; 3 old REFUSED; 45 mutations REFUSED',historical='UNCHANGED_UNAVAILABLE_7889_RECORDS_END_MISSED',
    independent_reproductions=runs,network='EXTERNAL_DENIED')))
