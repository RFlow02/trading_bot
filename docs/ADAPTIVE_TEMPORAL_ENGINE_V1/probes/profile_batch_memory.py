"""Locate retained state and final full-report serialization allocations."""
import argparse,sys,tracemalloc,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from dataclasses import replace
from common.temporal_config import TemporalConfig
import common.temporal_engine as module
from common.research_encoding import encoded


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    checkpoints=[];original=module.encoded
    def probe(value):
        if type(value) is dict and value.get('schema')=='STARK_TEMPORAL_REPORT_V1':
            before=tracemalloc.get_traced_memory();raw=original(value);after=tracemalloc.get_traced_memory()
            checkpoints.append(dict(phase='FINAL_FULL_REPORT_SERIALIZATION',before_current=before[0],before_peak=before[1],
                after_current=after[0],after_peak=after[1],serialized_bytes=len(raw)))
            return raw
        return original(value)
    def events():
        for i in range(20000):
            ns=i*100000000
            common=dict(venue='SYNTHETIC',instrument='TOKEN',channel='TOP',identity=str(i),received_ns=ns,clock_domain='PROFILE',source_ns=ns)
            yield module.ObservationEvent(**common,kind='REFERENCE',price=100.,side='BID') if i%2 else module.ObservationEvent(**common,kind='QUOTE',bid=99.,ask=101.)
    module.encoded=probe;tracemalloc.start()
    report=module.TemporalObservationEngine(replace(TemporalConfig(),estimand='ADAPTIVE_TOLERANCE',max_output_bytes=128*1024*1024)).run(events(),start_ns=0,end_ns=2000000000000)
    current,peak=tracemalloc.get_traced_memory();snapshot=tracemalloc.take_snapshot()
    allocations=[dict(location=str(x.traceback),bytes=x.size,count=x.count) for x in snapshot.statistics('lineno')[:15]]
    tracemalloc.stop();module.encoded=original
    a.output.write_bytes(encoded(dict(events=20000,results=len(report['results']),retained_after_run=current,peak=peak,
        phases=checkpoints,retained_top_allocations=allocations,cause='BATCH_STATE_AND_RESULT_RETENTION_PLUS_FULL_SERIALIZATION; NOT_AN_UNBOUNDED_LEAK_CLAIM')))


if __name__=='__main__':main()
