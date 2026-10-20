from pathlib import Path
import sys,json,hashlib,time,subprocess
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]).resolve();name=sys.argv[2]
sys.path.insert(0,str(repo))
from research.run_hyperliquid_v2 import evaluate
from research.research_files.research_recording import digest
plan=next((ROOT/'saved'/name).rglob('design/plan.json'));study=plan.parent.parent
sha=hashlib.sha256(plan.read_bytes()).hexdigest();start=time.perf_counter()
a=evaluate(plan,sha,study/'research');b=evaluate(plan,sha,study/'research')
expected={'PUBLIC_SMOKE':'0b2b18ec9135cfb4f12d3652bccadc70ba3bb838730c5b83286222663228377d',
'RELEASE_SMOKE':'85d695613dffcef0ace5e407d927f4c4f8053a7bed5d6e3108d93e45e35db9f0',
'FINAL_GATE_PROBE':'4aed050f7498fd246c2d7c1fcb4bf6a2b424199a43816134e953a5d6d0861f78'}[name]
result=dict(study=name,source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo).decode().strip(),
    expected=expected,recomputed=digest(a),exact=digest(a)==digest(b)==expected,elapsed_seconds=time.perf_counter()-start,
    failures=a['evidence']['failures'],ranking=a['selection']['ranking'],states=a['comparison']['v2_states'])
(ROOT/'analysis'/('NATIVE_REPLAY_'+name+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
assert result['exact'],result
print(json.dumps(result,indent=2))
