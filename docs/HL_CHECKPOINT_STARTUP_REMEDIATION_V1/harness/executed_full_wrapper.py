from pathlib import Path
import hashlib, json, os, subprocess, sys, time
root = Path(__file__).resolve().parent
repo = root / 'hl_checkpoint_startup_remediation_v1'
out = root / 'hl_checkpoint_evidence' / sys.argv[1]
out.mkdir(parents=True, exist_ok=False)
env = {k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
env.update(PYTHONHASHSEED='0', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(root/'master_integration_20261021'/'guard'))
files = [p for p in repo.rglob('*') if p.is_file() and '.git' not in p.relative_to(repo).parts and '__pycache__' not in p.parts]
manifest = {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
(out/'source_before.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
cmd = [sys.executable, '-B','-s','-m','tools.run_suite','FULL','--jobs','8','--output',str(out/'suite')]
start = time.perf_counter()
with (out/'console.log').open('w', encoding='utf-8') as log:
    result = subprocess.run(cmd, cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT)
changed = [p for p,h in manifest.items() if not (repo/p).is_file() or hashlib.sha256((repo/p).read_bytes()).hexdigest()!=h]
data = dict(command=cmd, exit=result.returncode, elapsed=time.perf_counter()-start, source_changed=changed, environment='system allowlist, no trading credentials', network='external socket audit guard; opt-in network tests remain disabled')
(out/'RUN.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
print(json.dumps(data,indent=2))
sys.exit(result.returncode)
