from pathlib import Path
import sys,json,subprocess,hashlib,ast
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);base=ROOT/'baseline'
def files(r):return subprocess.check_output(['git','ls-files','-z'],cwd=r).decode().split('\0')
def sha(p):return hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
old={p:sha(base/p) for p in files(base) if p and p.endswith('.py')}
changed=[p for p,h in old.items() if sha(repo/p)!=h]
new=[p for p in files(repo) if p.endswith('.py') and p not in old]
oldtests=[p for p in old if any(part.endswith('_tests') for part in Path(p).parts)]
testchanges=[p for p in oldtests if p in changed]
assert not testchanges,testchanges
preserved=('oms','risk','accounting','recovery','quote_engine','paper_execution','integration')
assert not [p for p in changed if p.split('/')[0] in preserved]
for p in changed+new:ast.parse((repo/p).read_text(encoding='utf-8-sig'))
sys.path.insert(0,str(repo))
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_tests.hl_v2_fixture import plan_fixture
from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE,profile_contract
from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
from common.research_encoding import digest
plan=plan_fixture();legacy=digest(qualification_profile(plan));plan['data_profile']=OBSERVATION_PROFILE
result=dict(baseline_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=base).decode().strip(),
    source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo).decode().strip(),source=code_manifest(),changed_existing_python=changed,added_python=new,
    existing_test_files=len(oldtests),existing_test_files_modified=testchanges,
    protected_packages_git_text_identical=list(preserved),hash_semantics='CRLF_NORMALIZED_AS_GIT_TEXT',profile_contract=profile_contract(plan),
    synthetic_profile_sha256=digest(qualification_profile(plan)),legacy_synthetic_profile_sha256=legacy)
(ROOT/'STRUCTURAL_AUDIT.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(dict(changed=changed,added=new,protected_packages_git_text_identical=list(preserved),source=result['source']['sha256']),indent=2))
