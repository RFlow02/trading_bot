"""Deterministic resource benchmark. Reports measurements, not an SLA."""
import argparse,sys,time,json,tracemalloc,platform
from pathlib import Path
from dataclasses import replace
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from common.temporal_config import TemporalConfig
from common.temporal_engine import TemporalObservationEngine,ObservationEvent as E
from common.research_encoding import encoded,digest


def events(n):
    for i in range(n):
        ns=i*100000000
        common=dict(venue='SYNTHETIC',instrument='TOKEN',channel='TOP',identity=str(i),received_ns=ns,clock_domain='BENCHMARK',source_ns=ns)
        if i%2:yield E(**common,kind='REFERENCE',price=100.,side='BID' if i%4==1 else 'ASK')
        else:yield E(**common,kind='QUOTE',bid=99.,ask=101.)


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    measurements=[]
    for mode in ('FIXED_HORIZON','ADAPTIVE_TOLERANCE'):
        for n in (5000,10000,20000):
            config=replace(TemporalConfig(),estimand=mode,max_output_bytes=128*1024*1024)
            tracemalloc.start();wall=time.perf_counter();cpu=time.process_time()
            report=TemporalObservationEngine(config).run(events(n),start_ns=0,end_ns=n*100000000)
            cpu=time.process_time()-cpu;wall=time.perf_counter()-wall;current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
            measurements.append(dict(mode=mode,input_events=n,output_rows=len(report['results']),wall_seconds=wall,cpu_seconds=cpu,
                python_heap_peak_bytes=peak,serialized_bytes=len(encoded(report)),report_sha256=digest(report)))
    a.output.write_bytes(encoded(dict(python=platform.python_version(),platform=platform.platform(),measurements=measurements,
        complexity='O(E*bounded_cadence_work + R*H*logQ + serialized_output); memory O(E+R*H+policy_history)',
        note='tracemalloc adds overhead; includes final JSON byte-budget serialization and transient copies; no latency SLA')))
    print(json.dumps(measurements,indent=2))


if __name__=='__main__':main()
