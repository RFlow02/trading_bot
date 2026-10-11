"""Opt-in same-host WAL/legacy measurements with native payloads and sessions.

Clock/feed trajectories are deterministic fixtures; elapsed CPU/I/O is measured.
Short mode=ro reads and an fsynced 4 KiB/20ms evidence writer are explicit load.
No order endpoint or live Paper is called. All output must be outside the repo.
"""
from contextlib import closing
import argparse,json,math,os,sqlite3,time
from pathlib import Path
from threading import Event,Thread
from unittest.mock import patch
from recovery.recovery_files import durable_journal as module
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_benchmarks.benchmark_trial_timing import trial_run,_payloads,_outside

def quantiles(rows):
    values=sorted(rows)
    return dict(n=len(values),**{name:values[min(len(values)-1,math.ceil(p*len(values))-1)] if values else None
        for name,p in (('p50',.5),('p95',.95),('p99',.99),('p99_9',.999),('max',1))})

class Load:
    def __init__(self,directory):
        self.stop=Event();self.path=None;self.writes=self.reads=self.busy=0;self.directory=directory
    def __enter__(self):
        def writer():
            with (self.directory/'concurrent_evidence.bin').open('wb') as stream:
                while not self.stop.is_set():
                    stream.write(b'x'*4096);stream.flush();os.fsync(stream.fileno());self.writes+=1
                    self.stop.wait(.02)
        def reader():
            while not self.stop.is_set():
                if self.path and self.path.exists():
                    try:
                        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=.05)) as c:
                            c.execute('SELECT count(*) FROM journal_records').fetchone();self.reads+=1
                    except sqlite3.Error:self.busy+=1
                self.stop.wait(.025)
        self.threads=[Thread(target=writer),Thread(target=reader)]
        for t in self.threads:t.start()
        return self
    def __exit__(self,*_):
        self.stop.set()
        for t in self.threads:t.join(timeout=10);assert not t.is_alive()
    def summary(self):return dict(fsynced_writes=self.writes,short_ro_reads=self.reads,reader_busy=self.busy,
        load='4KiB fsync every20ms + short mode=ro read every25ms; surrogate, not worst-case host load')

def io_campaign(output,*,journals=60):
    output=_outside(output);payloads=_payloads(output);result=[]
    for campaign in range(3):
        for mode in (('DELETE','WAL') if campaign%2==0 else ('WAL','DELETE')):
            directory=output/f'{campaign}_{mode}';directory.mkdir();rows=[];checkpoints=[];growth=[]
            with Load(directory) as load:
                for index in range(journals):
                    path=directory/f'journal-{index}.db';j=DurableJournal(path,storage_mode=mode);load.path=path
                    for number,(kind,payload) in enumerate(payloads):
                        start=time.perf_counter_ns()
                        j.append(session_id='io',record_id=f'{index}:{number}',event_type=kind,correlation_id='c',payload=payload)
                        rows.append(dict(kind=kind,ms=(time.perf_counter_ns()-start)/1e6))
                    if mode=='WAL':
                        wal=Path(str(path)+'-wal');before=wal.stat().st_size
                        start=time.perf_counter_ns();status=j.checkpoint('PASSIVE')
                        checkpoints.append(dict(ms=(time.perf_counter_ns()-start)/1e6,status=status))
                        j.checkpoint('TRUNCATE');growth.append(dict(before_bytes=before,after_bytes=wal.stat().st_size))
                    j.close()
            result.append(dict(campaign=campaign,mode=mode,appends=len(rows),latency_ms=quantiles([r['ms'] for r in rows]),
                checkpoint_ms=quantiles([r['ms'] for r in checkpoints]),samples=rows,checkpoints=checkpoints,wal_growth=growth,load=load.summary()))
            print(json.dumps({k:v for k,v in result[-1].items() if k not in ('samples','checkpoints','wal_growth')}),flush=True)
    (output/'summary.json').write_text(json.dumps(dict(sqlite=sqlite3.sqlite_version,campaigns=result),indent=1))

def trials(output,*,mode,trials,cadence,opening,route,feedback,deadline):
    output=_outside(output);runs=[]
    original_open=DurableJournal.__init__
    def observed_open(journal,path,**kwargs):
        original_open(journal,path,**kwargs)
        load.path=Path(path).resolve()
    with Load(output) as load,patch.object(module,'NEW_JOURNAL_MODE',mode),patch.object(DurableJournal,'__init__',observed_open):
        for index in range(trials):
            directory=output/f'{index:03d}';load.path=None
            # Native trajectories contain feed decoding, reconciliations and durable checkpoints.
            run=trial_run(directory,cadence=cadence,opening_cycles=opening,max_cycles=40,deadline_ms=deadline,
                fill=index%4==3,routing_budget_ms=route,feedback_budget_ms=feedback)
            runs.append(run)
            paths=list(directory.rglob('journal.sqlite3'));load.path=paths[-1] if paths else None
            if index%10==0:print(json.dumps(dict(completed=index+1,mode=mode)),flush=True)
    rows=[r for run in runs for r in run['cycles']]
    summary=dict(sqlite=sqlite3.sqlite_version,mode=mode,trials=trials,cadence_ms=cadence,opening_cycles=opening,
        route_budget_ms=route,feedback_budget_ms=feedback,deadline_ms=deadline,runs=runs,cycles=len(rows),load=load.summary(),
        route_ms=quantiles([r['D_to_route_ms'] for r in rows]),completion_ms=quantiles([r['D_to_completion_ms'] for r in rows]),
        owner_ms=quantiles([r['owner_ms'] for r in rows]),route_over=sum(r['D_to_route_ms']>route for r in rows),
        completion_over=sum(r['D_to_completion_ms']>feedback for r in rows),
        drained=sum(run.get('drain',{}).get('complete',False) for run in runs),
        errors=[run.get('error') for run in runs if run.get('error')],
        limitation='CPU/I/O overruns measured; fixture Clock does not authorize a live deadline')
    (output/'summary.json').write_text(json.dumps(summary,indent=1));print(json.dumps({k:v for k,v in summary.items() if k!='runs'}),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('kind',choices=('io','trial'));p.add_argument('--output',required=True)
    p.add_argument('--journals',type=int,default=60);p.add_argument('--trials',type=int,default=60);p.add_argument('--mode',choices=('DELETE','WAL'),default='WAL')
    p.add_argument('--cadence',type=int,default=250);p.add_argument('--opening',type=int,default=6);p.add_argument('--route',type=int,default=213)
    p.add_argument('--feedback',type=int,default=239);p.add_argument('--deadline',type=int,default=3739)
    a=p.parse_args()
    if not 1<=a.journals<=100 or not 1<=a.trials<=200 or not 1<=a.cadence<=1000 or not 0<=a.opening<=30:
        p.error('bounded campaign required')
    if a.kind=='io':io_campaign(a.output,journals=a.journals)
    else:trials(a.output,mode=a.mode,trials=a.trials,cadence=a.cadence,opening=a.opening,route=a.route,feedback=a.feedback,deadline=a.deadline)
