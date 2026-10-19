"""Offline independent diagnostic. Usage: python -B quote_probe.py REPO OUTPUT.json.
No production/test files are modified; mutants exist only in memory.
"""
import sys, json, random, math, types, hashlib
from pathlib import Path
from dataclasses import replace, asdict
from decimal import Decimal as D

REPO=Path(sys.argv[1]).resolve(); OUT=Path(sys.argv[2]).resolve()
sys.path.insert(0,str(REPO))
def deny(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):
        raise RuntimeError('DIAGNOSTIC_NETWORK_DENIED')
sys.addaudithook(deny)
from market_data.market_files.market_state import MarketState
from quote_engine.quote_files import quote_engine as q
from quote_engine.quote_files.inventory import InventoryState,InventoryConfig
from quote_engine.quote_files.volatility import VolatilityConfig
from quote_engine.quote_files.sizing import SizingConfig
from oms.oms_files.order_normalizer import ExecutionConstraints,normalize_quote_decision,quantize_amount_down
from market_data.market_files.mexc_client import calculate_sampled_volatility_bps

def state(b=99.,a=101.,**kw):
    fields=dict(symbol='TEST/USDC',local_timestamp_ms=1000,ticker_timestamp_ms=1000,
      ticker_received_ms=1000,depth_timestamp_ms=1000,depth_received_ms=1000,
      trade_timestamp_ms=1000,trade_received_ms=1000,best_bid=b,best_ask=a,
      bid_quantity=10.,ask_quantity=10.,bid_depth=10000.,ask_depth=10000.,
      buy_volume_5s=1.,sell_volume_5s=1.,volatility_bps=20.,volatility_updated_ms=1000)
    fields.update(kw);return MarketState(**fields)
def config(**kw):
    fields=dict(num_levels=3,bid_k=1.,ask_k=1.,bid_step=.5,ask_step=.5,
      bid_target_notional=150.,ask_target_notional=150.,bid_size_decay=.7,
      ask_size_decay=.7,min_spread_bps=0.)
    fields.update(kw);return q.QuoteConfig(**fields)
def decision_summary(d):return asdict(d)
def capture(fn):
    try:return dict(outcome='RETURN',value=fn())
    except Exception as e:return dict(outcome='RAISE',type=type(e).__name__,message=str(e))

cases={}
def scenario(name,fn):cases[name]=capture(fn)
for name,b,a in [('crossed',101,99),('locked',100,100),('empty',None,None),
                  ('tiny',.000000099,.000000101),('flash_crash',1,101),
                  ('float_mid_overflow',1e308,1.1e308),('spread_multiply_overflow',1e304,1.1e304)]:
    tick=1e-10 if name=='tiny' else .01
    scenario(name,lambda b=b,a=a,t=tick: decision_summary(q.generate_quotes(state(b,a),config(),q.InstrumentConstraints(t,0))))
scenario('stale_direct_core',lambda:decision_summary(q.generate_quotes(state(ticker_received_ms=0,depth_received_ms=0,trade_received_ms=0,local_timestamp_ms=10**9),config(),q.InstrumentConstraints(.01,0))))
scenario('zero_depth_sizing',lambda:decision_summary(q.generate_quotes(state(bid_depth=0,ask_depth=0),config(),q.InstrumentConstraints(.01,0),sizing_config=SizingConfig(.1))))
scenario('extreme_volatility',lambda:decision_summary(q.generate_quotes(state(volatility_bps=1e300),config(),q.InstrumentConstraints(.01,0),volatility_config=VolatilityConfig(1.,10.))))
scenario('underflow_weights',lambda:decision_summary(q.generate_quotes(state(),config(num_levels=3,bid_size_decay=1e-200,ask_size_decay=1e-200),q.InstrumentConstraints(.01,0))))
scenario('underflow_budget',lambda:decision_summary(q.generate_quotes(state(),config(bid_target_notional=5e-324,ask_target_notional=0),q.InstrumentConstraints(.01,0))))
scenario('bool_prices',lambda:decision_summary(q.generate_quotes(state(True,2),config(),q.InstrumentConstraints(.01,0))))
scenario('missing_string_price',lambda:decision_summary(q.generate_quotes(state('missing',101),config(),q.InstrumentConstraints(.01,0))))
scenario('minimum_notional',lambda:decision_summary(q.generate_quotes(state(),config(),q.InstrumentConstraints(.01,100))))
scenario('maximum_inventory',lambda:decision_summary(q.generate_quotes(state(),config(),q.InstrumentConstraints(.01,0),InventoryState('TEST/USDC',1000,0),InventoryConfig(.5,.2,.2,.8))))
scenario('price_snap_bid',lambda:dict(input=99.9999995,tick=1.,output=q.quantize_price(99.9999995,1.,'BID')))
scenario('price_snap_ask',lambda:dict(input=100.0000005,tick=1.,output=q.quantize_price(100.0000005,1.,'ASK')))
scenario('amount_snap',lambda:dict(input=.9999999999995,step=1.,output=quantize_amount_down(.9999999999995,1.)))
scenario('vanishing_k',lambda:decision_summary(q.generate_quotes(state(),config(bid_k=1e-20,ask_k=1e-20),q.InstrumentConstraints(.01,0))))
scenario('trend_population_sigma',lambda:dict(samples=[[0,100],[1000,110],[2000,121]],sigma_bps=calculate_sampled_volatility_bps([(0,100),(1000,110),(2000,121)],2)))
scenario('absent_depth_when_sizing_enabled',lambda:decision_summary(q.generate_quotes(state(bid_depth=None),config(),q.InstrumentConstraints(.01,0),sizing_config=SizingConfig(.1))))
scenario('fees_above_spread',lambda:dict(assumptions='Synthetic equal base round trip, no price drift or other costs',buy=99.99,sell=100.01,fee_rate=.0003,net_quote_per_base=float((D('100.01')-D('99.99'))-(D('100.01')+D('99.99'))*D('.0003'))))

# Seeded generated cases, no dependency on repository test helpers.
rng=random.Random(20261019); passed=0; failures=[]
for i in range(3000):
    m=10**rng.uniform(-6,7); half=rng.uniform(.00001,.02)
    s=state(m*(1-half),m*(1+half)); t=m*1e-7
    cfg=config(num_levels=rng.randint(1,8),bid_k=rng.uniform(.5,3),ask_k=rng.uniform(.5,3),
      bid_step=rng.uniform(.01,1),ask_step=rng.uniform(.01,1),bid_size_decay=rng.uniform(.1,1),
      ask_size_decay=rng.uniform(.1,1),bid_target_notional=rng.uniform(1,1e5),ask_target_notional=rng.uniform(1,1e5))
    try:
        d=q.generate_quotes(s,cfg,q.InstrumentConstraints(t,0))
        assert d.should_quote
        assert d.bids[0].price<d.asks[0].price
        for levels,target,side in ((d.bids,cfg.bid_target_notional,'BID'),(d.asks,cfg.ask_target_notional,'ASK')):
            assert all(math.isfinite(x.price) and x.price>0 and x.notional>0 for x in levels)
            assert math.isclose(sum(x.notional for x in levels),target,rel_tol=1e-12)
            assert all((x.price>y.price if side=='BID' else x.price<y.price) for x,y in zip(levels,levels[1:]))
        ec=ExecutionConstraints(q.InstrumentConstraints(t,0),.000001,0)
        normalized=normalize_quote_decision(d,ec)
        for order in normalized.orders:
            level=next(x for x in d.bids+d.asks if x.side==order.side and x.price==order.price)
            assert order.quantity*order.price<=level.notional+max(1e-9,level.notional*1e-12)
        passed+=1
    except Exception as e:failures.append(dict(case=i,error=type(e).__name__,message=str(e),mid=m,config=asdict(cfg)))

# Independent monotonic/symmetry properties on realistic finite domains.
checks=[]
base=config(num_levels=1)
for sigma in (0.,1.,10.,100.,1000.):
    d=q.generate_quotes(state(volatility_bps=sigma),base,q.InstrumentConstraints(.0001,0),volatility_config=VolatilityConfig(1,10))
    checks.append((sigma,d.bids[0].price,d.asks[0].price))
assert all(x[1]>=y[1] and x[2]<=y[2] for x,y in zip(checks,checks[1:]))
assert all(abs((100-b)-(a-100))<=1e-10 for _,b,a in checks)
invchecks=[]
for ratio in (.21,.3,.4,.5,.6,.7,.79):
    d=q.generate_quotes(state(),base,q.InstrumentConstraints(.0001,0),InventoryState('TEST/USDC',ratio*10,(1-ratio)*1000),InventoryConfig(.5,.2,.2,.8))
    invchecks.append((ratio,d.bids[0].price,d.asks[0].price))
assert all(x[1]>=y[1] and x[2]>=y[2] for x,y in zip(invchecks,invchecks[1:]))
depthchecks=[]
for depth in (0.,1.,10.,100.,1000.,10000.):
    d=q.generate_quotes(state(bid_depth=depth,ask_depth=depth),base,q.InstrumentConstraints(.01,0),sizing_config=SizingConfig(.1))
    b=sum(x.notional for x in d.bids);a=sum(x.notional for x in d.asks)
    assert b<=min(150.,.1*depth)+1e-10 and a<=min(150.,.1*depth)+1e-10
    depthchecks.append((depth,b,a))

# Targeted properties against five source mutants; exact single replacements.
source=(REPO/'quote_engine/quote_files/quote_engine.py').read_text(encoding='utf-8-sig')
mutations=[('bid_sign','(1 - (distance_bps / 10000))','(1 + (distance_bps / 10000))','price'),
 ('bid_round','rounding = ROUND_FLOOR','rounding = ROUND_CEILING','round'),
 ('missing_half','half_spread_bps = spread_bps / 2','half_spread_bps = spread_bps','half'),
 ('flat_allocation','weight = decay ** (level - 1)','weight = 1.0','weights'),
 ('reversed_levels','k + step * (level - 1)','k - step * (level - 1)','levels')]
mutant_results=[]
for name,old,new,oracle in mutations:
    assert source.count(old)==1,(name,source.count(old))
    mod=types.ModuleType('audit_mutant_'+name);sys.modules[mod.__name__]=mod
    exec(compile(source.replace(old,new),'<in-memory-'+name+'>','exec'),mod.__dict__)
    try:
        if oracle=='price':assert mod.calculate_level_price(100,100,'BID')==99
        if oracle=='round':assert mod.quantize_price(99.91,.1,'BID')<=99.91
        if oracle=='half':assert math.isclose(mod.calculate_market_geometry(99,101)[2],100)
        if oracle=='weights':assert mod.calculate_level_notionals(2,150,.5)==(100.,50.)
        if oracle=='levels':assert mod.calculate_level_distance(2,1,.5,10)>mod.calculate_level_distance(1,1,.5,10)
        killed=False
    except AssertionError:killed=True
    mutant_results.append(dict(name=name,killed=killed,oracle=oracle))

sensitivity=[]
for spread in (.1,1.,10.,100.):
    for vol in (0.,1.,10.,100.,1000.):
        for ratio in (0.,.2,.49,.5,.51,.8,1.):
            d=q.generate_quotes(state(100*(1-spread/20000),100*(1+spread/20000),volatility_bps=vol),config(),q.InstrumentConstraints(.0001,0),InventoryState('TEST/USDC',ratio*10,(1-ratio)*1000),InventoryConfig(.5,.2,.2,.8),VolatilityConfig(1,10))
            sensitivity.append(dict(spread_bps=spread,vol_bps=vol,ratio=ratio,reason=d.reason,bid=None if not d.bids else d.bids[0].price,ask=None if not d.asks else d.asks[0].price,bid_notional=sum(x.notional for x in d.bids),ask_notional=sum(x.notional for x in d.asks)))
result=dict(seed=20261019,baseline='9dcc77d3777784d240b1c481b1817c9f5c64120f',source_sha256=hashlib.sha256(source.encode()).hexdigest(),cases=cases,generated=dict(count=3000,passed=passed,failures=failures),monotonic_properties=dict(volatility=checks,inventory=invchecks,depth=depthchecks,assertions='PASSED'),mutation=mutant_results,sensitivity=sensitivity,
 limitations=['No economic performance measured','Generated properties use numerical tolerances, not exact proof','5 hand-selected mutants; not repository-wide mutation coverage','Core stale-state acceptance is a documented boundary'])
OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
print(json.dumps(dict(generated_passed=passed,generated_failures=len(failures),mutants_killed=sum(x['killed'] for x in mutant_results),scenarios={k:v['outcome'] for k,v in cases.items()}),indent=2))
