from pathlib import Path
import os, subprocess, sys, json, time

ROOT = Path(__file__).resolve().parent
RUNTIME = Path(r'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe')
env = {k:v for k,v in os.environ.items() if k.upper() in
       {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
env.update(PYTHONPATH=str(ROOT / 'guard'), PYTHONDONTWRITEBYTECODE='1', PYTHONHASHSEED='0', PYTHONUTF8='1')
if 'seed' in (sys.argv[1] if len(sys.argv)>1 else ''):
    env['PYTHONHASHSEED'] = sys.argv[1].rsplit('seed',1)[1]
temp = ROOT / 'temp'
temp.mkdir(exist_ok=True)
env.update(TEMP=str(temp), TMP=str(temp))
name = sys.argv[1] if len(sys.argv) > 1 else 'suite'
cmd = [str(RUNTIME), '-B', '-s', '-m', 'tools.run_suite', 'FULL', '--jobs', '8', '--output', str(ROOT / name)]
if len(sys.argv) > 2:
    cmd = [str(RUNTIME), '-B', '-s', '-m', 'tools.suite_worker', '--modules', *sys.argv[2:],
           '--output', str(ROOT / (name + '.ndjson'))]
start = time.monotonic()
with (ROOT / (name + '_console.log')).open('w', encoding='utf-8') as log:
    process = subprocess.run(cmd, cwd=ROOT / 'snapshot', env=env, stdout=log, stderr=subprocess.STDOUT)
result = dict(command=cmd, returncode=process.returncode, seconds=time.monotonic()-start,
              credentials_environment='allowlist only; no credential variables forwarded',
              network_guard='sitecustomize socket connect/getaddrinfo/sendto denial; -E child interpreters ignore PYTHONPATH')
(ROOT / (name + '_execution.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
sys.exit(process.returncode)
