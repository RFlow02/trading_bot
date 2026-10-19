"""Local microbenchmark, no I/O in timed paths. python -B FILE REPO OUTPUT.json"""
import sys,json,time,statistics,tracemalloc,platform,gc
from pathlib import Path
REPO=Path(sys.argv[1]).resolve();sys.path.insert(0,str(REPO))
from oms.oms_files.order_models import OrderState,OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder,DesiredOrderSet
from oms.oms_files.diff_engine import diff_orders
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_store import OrderStore
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.audit_trail import AuditTrail
from quote_engine.quote_files.quote_engine import QuoteConfig,InstrumentConstraints,generate_quotes
from market_data.market_files.market_state import MarketState
def measure(fn,n):
    for _ in range(3):fn()
    values=[]
    for _ in range(n):
        start=time.perf_counter_ns();fn();values.append((time.perf_counter_ns()-start)/1000)
    tracemalloc.start();fn();_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    return dict(samples=n,median_us=statistics.median(values),p95_us=sorted(values)[min(n-1,int(.95*n))],peak_traced_bytes_single_call=peak)
rows=[]
for n in (1,6,20,100,300,1000):
    desired=tuple(DesiredOrder('TEST/USDC','BID',100-i*.01,1.) for i in range(n))
    actual=tuple(OrderState(f'c{i}',f'e{i}','TEST/USDC','BID',d.price,1.,0.,OrderStatus.OPEN,False,0,0) for i,d in enumerate(desired))
    changed=DesiredOrderSet('TEST/USDC',tuple(DesiredOrder('TEST/USDC','BID',d.price+.001,1.) for d in desired))
    desired_set=DesiredOrderSet('TEST/USDC',desired)
    reps=21 if n<=100 else 7
    def prepare():return run_oms_cycle(DesiredOrderSet('TEST/USDC',desired),OrderStore(),ClientOrderIdGenerator('b'),AuditTrail(),'d',1)
    rows.append(dict(levels=n,stable_diff=measure(lambda:diff_orders(desired_set,actual),reps),
      changed_diff=measure(lambda:diff_orders(changed,actual),reps),fresh_prepare_legacy_no_capital_gate=measure(prepare,reps),
      changed_actions={a:sum(x.action_type.value==a for x in diff_orders(changed,actual)) for a in ['KEEP','REPLACE','PLACE','CANCEL']}))
state=MarketState('TEST/USDC',1000,1000,1000,1000,1000,1000,1000,99.,101.,10.,10.,10000.,10000.,1.,1.)
quote=[]
for n in (1,3,10,100,1000):
    cfg=QuoteConfig(n,1.,1.,.01,.01,100.,100.,.999,.999,0.)
    quote.append(dict(levels_per_side=n,measurement=measure(lambda:generate_quotes(state,cfg,InstrumentConstraints(.0001,0.)),31 if n<100 else 9)))
result=dict(python=sys.version,platform=platform.platform(),cpu=platform.processor(),timer='perf_counter_ns',
 gc_enabled=gc.isenabled(),unit='microseconds; traced memory measured separately',
 oms=rows,quote=quote,limitations=['One host, microbenchmarks only','No network/disk/signing/queueing latency','No throughput or exchange rate-limit qualification','Legacy no-capital preparation intentionally isolates local OMS cost'])
Path(sys.argv[2]).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
