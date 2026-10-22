"""Portable synthetic startup reproduction against an explicit source directory."""
import argparse,asyncio,json,sys
from pathlib import Path
from unittest.mock import patch

def no_network(event,args):
    if event=='socket.connect' and not (isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1')):raise RuntimeError('OFFLINE_REPRODUCTION_ONLY')
    if event in ('socket.getaddrinfo','socket.sendto'):raise RuntimeError('OFFLINE_REPRODUCTION_ONLY')
sys.addaudithook(no_network)
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--sources',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
p.add_argument('--phase',choices=('sqlite','worker'),required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.sources.resolve()))
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_evidence import _replay_window,code_manifest
from replay.replay_files import hyperliquid_recording as storage
plan=json.loads(a.plan.read_bytes())
if plan['purpose']!='SYNTHETIC_TEST_ONLY':raise ValueError('synthetic plan required; no public acquisition')
a.output.mkdir(parents=True,exist_ok=False);window=plan['windows'][0];elapsed=[0];sleep=asyncio.sleep
def observe():return dict(monotonic_before_ns=10**12+elapsed[0],monotonic_after_ns=10**12+elapsed[0],wall_ns=plan['created_wall_ms']*1000000+elapsed[0])
async def advance(seconds):elapsed[0]+=round(seconds*1e9);await sleep(0)
class Worker:
    def __init__(self):
        if a.phase=='worker':elapsed[0]+=1500000000
    async def call(self,fn,*args):return fn(*args)
    def close(self):pass
class Client:
    def closed_candles(self,*args):return []
async def stream(*args,**kwargs):
    if False:yield {}
journal=storage.DurableJournal
def initialize(*args,**kwargs):
    if a.phase=='sqlite':elapsed[0]+=1500000000
    return journal(*args,**kwargs)
owner=c.CampaignClock(plan)
with patch.object(c,'sample_clock',observe),patch.object(r,'sample_clock',observe),patch.object(c.asyncio,'sleep',advance),patch.object(r.time,'monotonic_ns',lambda:observe()['monotonic_before_ns']),patch.object(r.time,'time_ns',lambda:observe()['wall_ns']),patch.object(r,'SerialWorker',Worker),patch.object(r,'public_frames',stream),patch.object(storage,'DurableJournal',initialize):
    try:result=asyncio.run(r._window(a.output,plan,window,owner,Client()))
    except Exception as error:result=dict(status='FAILED',error=r.failure_detail(error),diagnostics=getattr(error,'window_diagnostics',None))
h,m=storage.recording_info(a.output/window['id'],allow_incomplete=True)
assert h['code_manifest']==code_manifest()
if result['status']=='COMPLETE':
    _replay_window(a.output/window['id'],plan,window,capture_source_manifest=code_manifest())
result=dict(status=result['status'],recording_status=m['status'],records=m['count'],
    source=code_manifest()['sha256'],phase=a.phase,delay_ms=1500,error=result.get('error'),
    first_checkpoint=result.get('resources',{}).get('startup',{}).get('first_checkpoint'))
(a.output/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
