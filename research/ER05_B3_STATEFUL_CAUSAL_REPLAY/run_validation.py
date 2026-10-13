from pathlib import Path
from datetime import datetime, timezone
import json, os, subprocess, sys, time
OUT=Path(__file__).resolve().parent
REPO=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
PYTHON=Path(r'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe')
commands={
 'focused':['-m','pytest','-p','no:cacheprovider','research/ER05_B_MULTIBAND_QUALIFICATION/test_multiband_closed_loop.py','market_data/market_tests/test_mexc_causal_driver.py','integration/integration_tests/test_causal_clock.py','recovery/recovery_tests/test_market_event_adapter.py','replay/replay_tests/test_validated_market_recorder.py','-q','-ra'],
 'regressions':['-m','pytest','-p','no:cacheprovider','quote_engine/quote_tests','oms/oms_tests','paper_execution/paper_tests','accounting/accounting_tests','integration/integration_tests','risk/risk_tests','-q','-ra'],
 'full':['run_tests.py'],
}
mode=sys.argv[1];seed=sys.argv[2] if len(sys.argv)>2 else '0';tag=sys.argv[3] if len(sys.argv)>3 else ''
env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
cmd=[str(PYTHON),'-B','-s',*commands[mode]]
started=time.monotonic();name=f'{mode}_seed{seed}{tag}'
with (OUT/f'{name}.log').open('wb') as log:r=subprocess.run(cmd,cwd=REPO,env=env,stdout=log,stderr=subprocess.STDOUT)
data={'command':cmd,'cwd':str(REPO),'mode':mode,'seed':seed,'exit_code':r.returncode,'elapsed_seconds':round(time.monotonic()-started,3),'finished_utc':datetime.now(timezone.utc).isoformat(),'log':name+'.log'}
(OUT/f'{name}.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps(data));print((OUT/f'{name}.log').read_text(encoding='utf-8')[-800:]);sys.exit(r.returncode)
