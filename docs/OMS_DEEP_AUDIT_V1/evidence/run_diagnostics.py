"""Portable diagnostic driver. python -B FILE --repo REPO --out EMPTY_DIR
Uses current interpreter, sanitized environment, no credentials. Outputs from
different hash seeds must match byte-for-byte. Never invokes live adapters.
"""
import argparse,subprocess,sys,os,json,hashlib
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--repo',required=True);p.add_argument('--out',required=True)
a=p.parse_args();root=Path(__file__).resolve().parent;out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','TEMP','TMP','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
results=[]
for script in ('quote_probe','oms_probe'):
    files=[]
    for seed in ('0','12345'):
        path=out/f'{script}_seed{seed}.json';env['PYTHONHASHSEED']=seed
        command=[sys.executable,'-B','-s',str(root/f'{script}.py'),a.repo,str(path)]
        proc=subprocess.run(command,env=env,capture_output=True,text=True)
        (out/f'{script}_seed{seed}.log').write_text(proc.stdout+proc.stderr,encoding='utf-8')
        results.append(dict(command=command,returncode=proc.returncode));assert proc.returncode==0,proc.stderr
        files.append(path)
    assert files[0].read_bytes()==files[1].read_bytes(),script+' hash seed drift'
    results.append(dict(script=script,byte_identical=True,sha256=hashlib.sha256(files[0].read_bytes()).hexdigest()))
(out/'determinism.json').write_text(json.dumps(results,indent=2),encoding='utf-8');print(json.dumps(results,indent=2))
