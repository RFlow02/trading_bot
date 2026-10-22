"""Portable offline delivery check. Run this copy from docs/.../harness/."""
from pathlib import Path,PurePosixPath
import hashlib,json,os,subprocess,sys,tempfile,time,zipfile

docs=Path(__file__).resolve().parent.parent;repo=docs.parent.parent
sys.path.insert(0,str(repo))
def no_external(event,args):
    if event=='socket.connect' and not (isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1')):
        raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
    if event in ('socket.getaddrinfo','socket.sendto'):raise RuntimeError('OFFLINE_ARTIFACT_VERIFICATION_ONLY')
sys.addaudithook(no_external)
from common.research_encoding import digest
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window,_window_outputs,build_campaign
from orchestration.hyperliquid_policy import CampaignConfig
from orchestration.hyperliquid_qualification import verify_public_receipt

def load(path):return json.loads(path.read_bytes())
def safe(name):return not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts and '\\' not in name
manifest=load(docs/'ARTIFACT_SHA256.json')
for name,row in manifest['files'].items():
    assert safe(name),name
    raw=(docs/name).read_bytes()
    if row['text_lf']:raw=raw.replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()==row['sha256'],name
for p in docs.glob('*.zip'):
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None,p.name
        assert len(z.namelist())==len(set(z.namelist())) and all(safe(n) for n in z.namelist())
source=code_manifest();assert source==load(docs/'evidence/SOURCE_MANIFEST.json')
with zipfile.ZipFile(docs/'QUALIFICATION_EVIDENCE.zip') as z:
    assert json.loads(z.read('SOURCE_MANIFEST.json'))==source
    report=json.loads(z.read('SUITE_REPORT.json'))
    assert report['tests']==4787 and report['status_counts']=={'ok':4784,'skip':3} and report['verdict']=='PASS'
old=load(docs/'evidence/M0_BASELINE.json');original=load(docs/'evidence/ORIGINAL_CAPTURE_SHA256.json')
with zipfile.ZipFile(docs/'HISTORICAL_CAPTURE.zip') as z:
    assert set(z.namelist())==set(original['files'])
    for name,h in original['files'].items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
with zipfile.ZipFile(docs/'BASELINE_SOURCES.zip') as z:
    for name,h in old['source_manifest']['files'].items():assert hashlib.sha256(z.read(name).replace(b'\r\n',b'\n')).hexdigest()==h,name
cfg=CampaignConfig(**load(repo/'config/hyperliquid_u1_paper_pilot_v1.json'));now=time.time_ns()//1000000+1
for p in (docs/'evidence/PRE_REMEDIATION_RECEIPTS').glob('*.json'):
    assert verify_public_receipt(load(p),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='REFUSED'
    assert verify_public_receipt(load(repo/'config'/p.name),cfg,now,root=repo,source_sha256=source['sha256'])['status']=='PASS'
with tempfile.TemporaryDirectory(prefix='stark_clock_review_') as tmp:
    scratch=Path(tmp)
    for file,folder in (('HISTORICAL_CAPTURE.zip','history'),('CLOCK_SIMULATION.zip','simulation'),('BASELINE_SOURCES.zip','baseline')):
        with zipfile.ZipFile(docs/file) as z:z.extractall(scratch/folder)
    history=scratch/'history';plan=load(history/'design/plan.json');after=load(docs/'evidence/HISTORICAL_AFTER.json')
    for w,expected in zip(plan['windows'],after['windows']):
        try:
            h,m,s,a,b,deadlines=_replay_window(history/'capture'/w['id'],plan,w,capture_source_manifest=old['source_manifest'])
            rows=_window_outputs(plan,w,h,m,s,a,b,deadlines)
        except ValueError as error:
            assert expected['original_contract']['status']=='REFUSED' and str(error)=='HL_CHECKPOINT_CLOCK_DOMAINS_DIVERGED'
        else:
            assert expected['original_contract']['status']=='PASS'
            assert digest(rows)==expected['original_contract']['rows_sha256']
    sim=scratch/'simulation';p=load(sim/'plan.json');result=build_campaign(sim,p)
    assert result['failures']==[] and result['operational_use'] is False
    baseline=scratch/'baseline';sha=hashlib.sha256((history/'design/plan.json').read_bytes()).hexdigest()
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
    env.update(PYTHONPATH=str(docs/'harness/offline_guard'),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONHASHSEED='0')
    target=scratch/'baseline_evaluation.json';errors=scratch/'baseline_evaluation.stderr'
    with target.open('wb') as out,errors.open('wb') as err:
        proc=subprocess.run([sys.executable,'-B','-s','-m','research.run_hyperliquid_v2','evaluate','--plan',str(history/'design/plan.json'),
            '--plan-sha256',sha,'--research',str(history/'capture')],cwd=baseline,env=env,stdout=out,stderr=err)
    assert proc.returncode==0,errors.read_text(encoding='utf-8',errors='replace')
    saved=(history/'acquire_output.txt').read_bytes()
    expected=json.loads(saved.decode('utf-16' if saved.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'))
    assert digest(load(target))==digest(expected)
print(json.dumps(dict(artifact_hashes=len(manifest['files']),runtime_source=source['sha256'],tests=4787,
    historical=['PASS','PASS','REFUSED'],exact_original_evaluation=True,synthetic_campaign='PASS',receipts=3,external_network=False)))
