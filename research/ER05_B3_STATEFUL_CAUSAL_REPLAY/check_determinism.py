from pathlib import Path
import json,os,subprocess,shutil,hashlib,sys
OUT=Path(__file__).resolve().parent
outputs=[]
for seed in ('0','12345'):
    d=OUT/f'geometry_v2_seed{seed}'
    d.mkdir(exist_ok=False)
    for n in ('coverage_audit.py','PROTOCOL.md'):shutil.copyfile(OUT/n,d/n)
    env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    cmd=[sys.executable,'-B','-s',str(d/'coverage_audit.py')]
    r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
    (d/'run.log').write_bytes(r.stdout)
    assert r.returncode==0,r.stdout.decode('utf-8')
    outputs.append((d/'COVERAGE_AUDIT.json').read_bytes())
assert outputs[0]==outputs[1]==(OUT/'COVERAGE_AUDIT.json').read_bytes()
report={'seeds':[0,12345],'complete_geometry_json_byte_identical':True,'sha256':hashlib.sha256(outputs[0]).hexdigest(),'stateful_replay_executed':False,'scope':'pure quote geometry and input coverage, no fills/economics'}
(OUT/'DETERMINISM_v2.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
print(report)
