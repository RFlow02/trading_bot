from pathlib import Path
import sys,json,hashlib
repo,study=map(Path,sys.argv[1:3]);sys.path.insert(0,str(repo))
from research.run_hyperliquid_v2 import evaluate
from common.research_encoding import digest
plan=study/'design/plan.json';sha=hashlib.sha256(plan.read_bytes()).hexdigest()
result=evaluate(plan,sha,study/'research');expected=json.loads((study/'EXACT_REBUILD.json').read_bytes())['readout_sha256']
assert digest(result)==expected,(digest(result),expected)
print(json.dumps(dict(study=study.name,exact=True,sha256=digest(result),source=result['evidence']['source_manifest']['sha256'],failures=result['evidence']['failures'])))
