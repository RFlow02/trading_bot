"""Bounded offline component measurements; not an end-to-end replay speedup."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import random
import sqlite3
import sys
import time


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repository',required=True)
    p.add_argument('--catalog',required=True)
    p.add_argument('--output',required=True)
    a=p.parse_args()
    repo=Path(a.repository).resolve()
    sys.path[:] = [str(repo)] + [s for s in sys.path if s and Path(s).resolve().is_relative_to(Path(sys.base_prefix).resolve())]
    from paper_execution.paper_files.event_queue import EventQueue
    from paper_execution.paper_files.paper_models import BookLevelUpdate,PaperEventType
    from integration.integration_files.decision_schedule import DecisionSchedule
    from recovery.recovery_benchmarks.benchmark_state_bridge import peak_working_set
    result=dict(python=sys.version,sqlite=sqlite3.sqlite_version,platform=platform.platform(),components={})
    def measure(name,operation):
        wall,cpu=time.perf_counter(),time.process_time()
        value=operation()
        result['components'][name]=dict(wall_seconds=time.perf_counter()-wall,cpu_seconds=time.process_time()-cpu,witness=value)
    def sql():
        connection=sqlite3.connect(Path(a.catalog).resolve().as_uri()+'?mode=ro',uri=True)
        try:
            rows=connection.execute('SELECT payload FROM events WHERE symbol=? ORDER BY t,priority,seq,item LIMIT 10000',('ETH/USDT',)).fetchall()
        finally:connection.close()
        return [v[0] for v in rows]
    payloads=[]
    def read():
        payloads.extend(sql())
        return dict(rows=len(payloads),bytes=sum(len(v) for v in payloads))
    measure('sqlite_10000_payloads',read)
    parsed=[]
    measure('json_decode_10000',lambda: (parsed.extend(json.loads(v) for v in payloads) or len(parsed)))
    encoded=[]
    measure('json_encode_10000',lambda: (encoded.extend(json.dumps(v,sort_keys=True,separators=(',',':')) for v in parsed) or len(encoded)))
    raw=''.join(encoded).encode()
    measure('sha256_100_payload_blocks',lambda: [hashlib.sha256(raw).hexdigest() for _ in range(100)][-1])
    rng=random.Random(20261015)
    times=[rng.randrange(0,10000) for _ in range(5000)]
    def queue():
        q=EventQueue()
        for at in times:
            q.schedule(at,PaperEventType.BOOK_UPDATE,None,0,book_update=BookLevelUpdate('ETH/USDT','BID',100.,1.,at))
        witness=[]
        while event:=q.pop_next():
            witness.append((event.scheduled_at_ms,event.sequence_id))
        return hashlib.sha256(json.dumps(witness).encode()).hexdigest()
    measure('queue_5000_schedule_and_pop',queue)
    def scheduler():
        schedule=DecisionSchedule(origin_ns=0,cadence_ms=1000,mode='ABSOLUTE')
        last=None
        for index in range(10000):
            last=schedule.start(schedule.due_ns)
            schedule.next_due(last['started_ns'])
        return last
    measure('scheduler_10000_slots',scheduler)
    result['peak_rss_bytes']=peak_working_set()
    Path(a.output).write_text(json.dumps(result,sort_keys=True,indent=1)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
