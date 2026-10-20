"""Run against any checkout: deterministic regression for an in-window queued frame."""
from pathlib import Path
import sys,asyncio,json,tempfile,time,inspect
from unittest.mock import patch
repo=Path(sys.argv[1]).resolve();sys.path.insert(0,str(repo))
from research import run_hyperliquid_v2 as runner
from research.research_tests.hl_v2_fixture import plan_fixture
plan=plan_fixture();plan['instruments']=plan['instruments'][:1];window=plan['windows'][0]
window['end_wall_ms']=window['start_wall_ms']+1
wall=window['start_wall_ms'];start=1000000000
frame=dict(channel='trades',data=[],received_ms=start//1000000,received_wall_ms=wall)
async def source(*args,**kwargs):yield frame
class Client:
    def closed_candles(self,*args):return []
async def run():
    expired=False
    def clock():
        nonlocal expired
        caller=inspect.currentframe().f_back
        while caller is not None:
            if caller.f_code.co_name=='publish':expired=True;break
            caller=caller.f_back
        return start+2000000 if expired else start
    with tempfile.TemporaryDirectory() as d,patch.object(runner,'public_frames',source),patch.object(runner.time,'monotonic_ns',side_effect=clock):
        try:
            result=await runner._window(Path(d),plan,window,dict(clock_domain_id=plan['clock_domain_id'],mono_ns=start,wall_ms=wall),Client())
            manifest=json.loads((Path(d)/window['id']/'manifest.json').read_bytes())
            print(json.dumps(dict(behavior='SILENT_IN_WINDOW_FRAME_LOSS' if result['frames']==0 else 'PROBE_NOT_REPRODUCED',result=result,capture_status=manifest['status'])));return 1
        except BaseException as error:
            detail=runner.failure_detail(error)
            manifest=json.loads((Path(d)/window['id']/'manifest.json').read_bytes())
            print(json.dumps(dict(behavior='FAIL_CLOSED',detail=detail,capture_status=manifest['status'])))
            return 0 if 'IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE' in detail else 2
raise SystemExit(asyncio.run(run()))
