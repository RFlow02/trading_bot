"""Same frozen synthetic plan and injected costs against baseline or corrected sources."""
import argparse,asyncio,copy,json,sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

def offline(event,args):
    if event=='socket.connect' and not (isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1')):raise RuntimeError('OFFLINE_REPRODUCTION_ONLY')
    if event in ('socket.getaddrinfo','socket.sendto'):raise RuntimeError('OFFLINE_REPRODUCTION_ONLY')
sys.addaudithook(offline)

p=argparse.ArgumentParser()
p.add_argument('--sources',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--phase',choices=('feed_shutdown','writer_drain','starvation','loop_blocking','combined','clock_jump'),required=True)
a=p.parse_args();sys.path.insert(0,str(a.sources.resolve()))
from common.research_encoding import encoded,digest
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording

plan=json.loads(a.plan.read_bytes());window=plan['windows'][0]
assert plan['purpose']=='SYNTHETIC_TEST_ONLY'
class Sim:
    def __init__(self):self.elapsed=0;self.adjustment=0
    def advance(self,n):self.elapsed+=n
    def read(self):return dict(monotonic_before_ns=10**12+self.elapsed,monotonic_after_ns=10**12+self.elapsed,
        wall_ns=plan['created_wall_ms']*c.NS+self.elapsed+self.adjustment)
sim=Sim();owner=c.CampaignClock(plan);real_sleep=asyncio.sleep;header={};injected={}
async def until(target):
    while sim.read()['monotonic_before_ns']<target:await real_sleep(0)
async def delay(name,ms):
    for _ in range(32):await real_sleep(0)
    before=sim.read()['monotonic_before_ns'];sim.advance(ms*c.NS)
    injected[name]=dict(started_ns=before,completed_ns=sim.read()['monotonic_before_ns'],duration_ns=ms*c.NS)
async def sleep(seconds):sim.advance(round(seconds*1e9));await real_sleep(0)
begin=owner.begin
async def opening(w):
    value=await begin(w);header.update(value);return value
class Client:
    def closed_candles(self,*a):return []
class Worker:
    async def call(self,fn,*args):
        if a.phase in ('writer_drain','combined') and getattr(fn,'__name__',None)=='consume' and args[0]=='checkpoint' and args[2]>=header['end_ns']-500*c.NS and 'writer' not in injected:
            await until(header['end_ns']);await delay('writer',400)
        return fn(*args)
    def close(self):pass
sent=[]
async def feed(*args,**kwargs):
    if a.phase in ('combined','loop_blocking','clock_jump'):
        await until(header['end_ns']-500*c.NS)
        if a.phase=='clock_jump':sim.adjustment+=1000*c.NS;owner.observe()
        if a.phase=='loop_blocking':sim.advance(900*c.NS);injected['loop_blocking_ns']=900*c.NS
        else:
            ns,wall=c.point(sim.read());coin=plan['instruments'][0]['coin']
            frame=dict(channel='bbo',data=dict(coin=coin,time=wall,bbo=[dict(px='99',sz='1',n=1),dict(px='101',sz='1',n=1)]),received_ms=ns//c.NS,received_wall_ms=wall)
            sent.append(copy.deepcopy(frame));yield frame
            sim.advance(100*c.NS);injected['cooperative_cpu_ns']=100*c.NS
    await until(header['end_ns'])
    await delay('feed_shutdown',400 if a.phase in ('feed_shutdown','combined') else 0)
    if False:yield {}
closing=getattr(owner,'observe_end',owner.close)
async def ending(*args):
    if a.phase=='starvation':await until(header['end_ns']);sim.advance(251*c.NS);injected['timekeeper_ns']=251*c.NS
    return await closing(*args)
a.output.mkdir(parents=True,exist_ok=False)
with ExitStack() as stack:
    for obj,name,value in ((c,'sample_clock',sim.read),(r,'sample_clock',sim.read),(c.asyncio,'sleep',sleep),
            (r.time,'monotonic_ns',lambda:sim.read()['monotonic_before_ns']),(r.time,'time_ns',lambda:sim.read()['wall_ns']),
            (r,'SerialWorker',Worker),(r,'public_frames',feed),(owner,'begin',opening),
            (owner,'observe_end' if hasattr(owner,'observe_end') else 'close',ending)):
        stack.enter_context(patch.object(obj,name,value))
    try:result=asyncio.run(r._window(a.output,plan,window,owner,Client()))
    except Exception as error:result=dict(status='FAILED',error=r.failure_detail(error),diagnostics=error.window_diagnostics)
_,manifest=recording_info(a.output/window['id'],allow_incomplete=True)
records=list(iter_recording(a.output/window['id'],manifest));replay=None
if result['status']=='COMPLETE':
    rebuilt=_replay_window(a.output/window['id'],plan,window,capture_source_manifest=code_manifest())
    replay=dict(checkpoint_sha256=digest(rebuilt[2].checkpoints.summary()),exact=records[-1][1]['checkpoint_sha256']==digest(rebuilt[2].checkpoints.summary()))
    assert replay['exact']
else:
    assert manifest['status']=='UNAVAILABLE' and not any(k=='seal' for k,_ in records)
assert len([v for k,v in records if k=='frame'])==len(sent) if result['status']=='COMPLETE' else True
summary=dict(schema='STARK_HL_END_REPRODUCTION_V1',phase=a.phase,source_manifest=code_manifest(),result=result,manifest=manifest,
    recorded_frames=[dict(received_ms=v['received_ms'],source_received_ms=v['source_received_ms'],data=v['data']) for k,v in records if k=='frame'],
    injected=injected,replay=replay,terminal=owner.sequence.failed)
(a.output/'plan.json').write_bytes(encoded(plan));(a.output/'result.json').write_bytes(encoded(summary))
print(json.dumps(dict(phase=a.phase,status=result['status'],error=result.get('error'),records=manifest['count'],replay=replay)))
