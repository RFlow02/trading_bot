"""Physical monotonic 1 s schedule, entirely local synthetic feed/server.

Unlike the accelerated fixture, every authoritative ReceiveClock comes from
sample_receive_clock. There is no public network capture and no live operation.
"""
import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import time
from unittest.mock import patch

from integration.integration_files.decision_schedule import DecisionSchedule
from integration.integration_files.public_clock import select_clock
from market_data.market_files.mexc_feed_evidence import sample_receive_clock
from replay.replay_files.raw_market_models import ClockSample
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from . import offline_fixture as fixture
from .offline_plan import Renewer

MS=1_000_000


class PhysicalTimeline:
    physical=True

    def __init__(self,q,start):
        self.q,self.queue,self.points=q,[],[]

    @property
    def at(self):return time.monotonic_ns()

    @at.setter
    def at(self,value):
        remaining=(value-time.monotonic_ns())/1e9
        if remaining>0:time.sleep(remaining)

    def observation(self,at):return sample_receive_clock()

    def sample(self):
        value=sample_receive_clock();self.points.append(time.perf_counter_ns())
        return value

    def cycle(self,at,offsets):
        self.at=at
        self.queue=[];self.points=[]


class PhysicalSchedule(DecisionSchedule):
    def start(self,now_ns):
        remaining=(self.due_ns-time.monotonic_ns())/1e9
        if remaining>0:time.sleep(remaining)
        return super().start(time.monotonic_ns())

    def next_due(self,now_ns):return super().next_due(time.monotonic_ns())


class PhysicalRenewer(Renewer):
    async def endpoint(self):
        await asyncio.sleep(0)
        return time.time_ns()//MS


def initial_shape():
    assumptions=dict(quantization_ms=1,server_event_skew_ms=5,drift_ppm=100,
                     wall_monotonic_tolerance_ns=15_000_000,local_drift_ppm=50)
    samples=[]
    for i in range(21):
        before=sample_receive_clock();server=time.time_ns()//MS;after=sample_receive_clock()
        row=dict(index=i-1,status='VALID',sample=asdict(ClockSample(before.wall_ms,before.monotonic_before_ns,
                    server,after.wall_ms,after.monotonic_after_ns)))
        if i:samples.append(row)
    time.sleep(.06)
    anchor=sample_receive_clock()
    q,index=select_clock(samples,anchor,expires_monotonic_ns=anchor.monotonic_after_ns+80_000*MS,
        qualification_ref='LOCAL_SYNTHETIC_PHYSICAL_SEED',**{k:v for k,v in assumptions.items() if k!='local_drift_ppm'})
    initial=dict(assumptions,anchor=asdict(anchor),sample=asdict(q.sample))
    return dict(supervised_diagnostics=dict(local_discipline_declaration=initial))


def physical_plan(plan):
    plan['name']='STARK_MULTI_EPOCH_PHYSICAL_SYNTHETIC_V1'
    plan['bootstrap_seconds']=5
    plan['owner_inputs']['safety_profile']=plan['name']
    plan['renewal'].update(epoch_lifetime_ms=80_000,drain_bound_ms=20_000,halt_bound_ms=10_000,
        shutdown_bound_ms=1000,final_closure_ms=1000,safety_margin_ms=3000)
    plan['clock_policy_limits'].update(stop_reserve_ms=35_000,segment_cycles=44)
    return plan


def run(output,metadata,*,duration=180,scenario='churn',**options):
    started=time.monotonic_ns()
    with offline_only(),patch.object(fixture,'Timeline',PhysicalTimeline),patch.object(fixture,'DecisionSchedule',PhysicalSchedule),\
            patch.object(fixture,'Renewer',PhysicalRenewer),patch.object(fixture,'archived_shape',initial_shape):
        result=fixture.run(output,metadata,duration=duration,scenario=scenario,variant=physical_plan,**options)
    result.update(qualification='PHYSICAL_1S_LOCAL_SYNTHETIC_NOT_PUBLIC_CAPTURE',
                  physical_elapsed_s=(time.monotonic_ns()-started)/1e9)
    path=Path(output).resolve();rows=[]
    # One evidence file, or (D-LR-10) its sealed segments in order.
    files=[path/'trial_evidence.ndjson'] if (path/'trial_evidence.ndjson').exists() else sorted(path.glob('evidence-*.ndjson'))
    for name in files:
      with name.open() as stream:
        for raw in stream:
            row=json.loads(raw)
            if row['kind']=='CYCLE':
                p=row['payload']
                rows.append(dict(cycle=p['cycle_id'],due_ns=p['schedule']['due_ns'],
                    decision_ns=p['decision']['monotonic_before_ns'],
                    decision_lateness_ms=(p['decision']['monotonic_before_ns']-p['schedule']['due_ns'])/MS))
    result['physical_decisions']=rows
    result['physical_decision_lateness_violations']=[r for r in rows if r['decision_lateness_ms']>250]
    (path.parent/(path.name+'_RESULT.json')).write_text(json.dumps(result,indent=1,default=str),encoding='utf-8')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True);parser.add_argument('--metadata',required=True)
    parser.add_argument('--duration',type=int,default=180)
    args=parser.parse_args();meta=json.loads(Path(args.metadata).read_bytes())
    meta=meta.get('markets',meta).get('ETH/USDT',meta)
    result=run(args.output,meta,duration=args.duration)
    print(json.dumps({k:result[k] for k in ('summary','evidence','physical_elapsed_s','renewals','violations')}))


if __name__=='__main__':main()
