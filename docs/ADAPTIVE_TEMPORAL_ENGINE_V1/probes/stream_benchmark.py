"""Fresh-process plateau measurements; larger N never retains output in RAM."""
import argparse,sys,subprocess,json,time,tempfile,tracemalloc,ctypes,gc
from pathlib import Path
from dataclasses import replace
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from common.temporal_config import TemporalConfig
from common.research_encoding import encoded
from research.research_files.temporal_stream_io import stream_evidence,verify_stream
from common.temporal_engine import ObservationEvent as E


def memory():
    if sys.platform!='win32':return dict(working_set=None,private_bytes=None)
    class Counters(ctypes.Structure):
        _fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in (
            'peak','working','paged_peak','paged','nonpaged_peak','nonpaged','pagefile','pagefile_peak','private')]
    c=Counters();c.cb=ctypes.sizeof(c)
    kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=ctypes.c_void_p
    psapi=ctypes.WinDLL('psapi');psapi.GetProcessMemoryInfo.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong]
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(c),c.cb):raise OSError('memory telemetry unavailable')
    return dict(working_set=c.working,private_bytes=c.private)


def worker(n,mode):
    samples=[];config=replace(TemporalConfig(),estimand=mode,max_events=100000,max_references=50000,
        max_results=100000,max_output_bytes=512*1024*1024)
    def events():
        for i in range(n):
            if i and i%1000==0:
                current,peak=tracemalloc.get_traced_memory()
                samples.append(dict(events=i,wall_seconds=time.perf_counter()-wall,cpu_seconds=time.process_time()-cpu,
                    python_heap_current=current,python_heap_peak=peak,**memory()))
            ns=i*100000000
            common=dict(venue='SYNTHETIC',instrument='TOKEN',channel='TOP',identity=str(i),received_ns=ns,clock_domain='BENCHMARK',source_ns=ns)
            yield E(**common,kind='REFERENCE',price=100.,side='BID' if i%4==1 else 'ASK') if i%2 else E(**common,kind='QUOTE',bid=99.,ask=101.)
    gc.collect();before=memory();tracemalloc.start();wall=time.perf_counter();cpu=time.process_time()
    with tempfile.TemporaryDirectory(prefix='temporal_benchmark_') as d:
        output=Path(d)/'evidence.jsonl'
        footer=stream_evidence(events(),output,config=config,start_ns=0,end_ns=n*100000000)
        elapsed=time.perf_counter()-wall;cpu_elapsed=time.process_time()-cpu;current,peak=tracemalloc.get_traced_memory()
        size=output.stat().st_size;after=memory();tracemalloc.stop()
        verified=verify_stream(output)
    return dict(mode=mode,input_events=n,output_rows=footer['summary']['results'],wall_seconds=elapsed,cpu_seconds=cpu_elapsed,
        cpu_microseconds_per_event=cpu_elapsed*1e6/n,python_heap_peak_bytes=peak,python_heap_after_bytes=current,
        process_before=before,process_after=after,checkpoints=samples,output_bytes=size,verified=verified['observations']==footer['summary']['results'],
        storage='temporary SQLite cache2MiB/query batch128; all output incrementally written; generated files removed on completion')


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path);p.add_argument('--worker',type=int);p.add_argument('--mode');a=p.parse_args()
    if a.worker:print(json.dumps(worker(a.worker,a.mode)));return
    rows=[]
    for mode in ('FIXED_HORIZON','ADAPTIVE_TOLERANCE'):
        for n in (5000,20000,80000):
            result=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--worker',str(n),'--mode',mode],
                cwd=ROOT,capture_output=True,text=True,check=True)
            row=json.loads(result.stdout);rows.append(row)
            print(json.dumps({k:row[k] for k in ('mode','input_events','wall_seconds','cpu_microseconds_per_event','python_heap_peak_bytes','process_after')}),flush=True)
    a.output.write_bytes(encoded(dict(schema='STARK_TEMPORAL_STREAM_BENCHMARK_V1',measurements=rows,
        claim='BOUNDED_PROCESS_MEMORY_FOR_FIXED_STREAMS_AND_RESOURCE_CONFIG; ELAPSED_TIME_AND_DISK_OUTPUT_SCALE_WITH_INPUT',
        note='Fresh interpreter per size; tracemalloc overhead included; CPU/event is amortized, not a worst-case per-event bound')))


if __name__=='__main__':main()
