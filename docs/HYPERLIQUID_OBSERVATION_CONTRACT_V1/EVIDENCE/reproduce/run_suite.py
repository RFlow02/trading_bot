from pathlib import Path
import sys,os,json,subprocess,time,hashlib
ROOT=Path(__file__).resolve().parent
repo=Path(sys.argv[1]).resolve();label=sys.argv[2]
env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
env.update(PYTHONHASHSEED='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(ROOT/'guard'))
out=ROOT/'tests'/label;out.mkdir(parents=True,exist_ok=True)
paths=subprocess.check_output(['git','ls-files','-z'],cwd=repo).decode().split('\0')
manifest={p:hashlib.sha256((repo/p).read_bytes()).hexdigest() for p in paths if p}
(out/'source_before.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
cmd=[sys.executable,'-B','-s','-m','tools.run_suite','FULL','--jobs','8','--output',str(out/'suite')]
start=time.perf_counter()
with (out/'console.log').open('w',encoding='utf-8') as log:
    result=subprocess.run(cmd,cwd=repo,env=env,stdout=log,stderr=subprocess.STDOUT)
changed=[p for p,h in manifest.items() if hashlib.sha256((repo/p).read_bytes()).hexdigest()!=h]
data=dict(command=cmd,exit=result.returncode,elapsed=time.perf_counter()-start,source_changed=changed,environment='system allowlist; no trading credentials',network='audit hook blocks external sockets except subprocess -E ignores PYTHONPATH')
(out/'RUN.json').write_text(json.dumps(data,indent=2),encoding='utf-8');print(json.dumps(data,indent=2))
