"""Same causal input: exact +250ms must match; +250ms+1ns must not."""
from pathlib import Path
import sys,inspect,json
from types import SimpleNamespace as N
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming,TickerData,TradeData
def event(kind,ns,source,payload):return N(symbol='@1',record_type=kind,timing=ReceiveTiming(source,source,ns,ns),payload=payload)
kwargs={'markout_clock_ns':True} if 'markout_clock_ns' in inspect.signature(replay_symbol).parameters else {}
results=[]
for late in (0,1):
    rows=[event(K.MARKET_TICKER,100_000_000,100,TickerData(99,101,1,1)),
          event(K.MARKET_TRADE,118_000_000,118,TradeData('sell',99,1,'trade:1')),
          event(K.MARKET_TICKER,1_368_000_000+late,1368,TickerData(100,102,1,1))]
    out=replay_symbol(rows,'@1',0,10_000_000_000,[],**kwargs)['markouts'][0]
    results.append(dict(late_ns=late,matching=kwargs,output=out))
print(json.dumps(results,indent=2))
assert results[0]['output']['post_fill_bps'] is not None,'EXACT_250MS_FALSE_MISSING'
assert results[1]['output']['post_fill_bps'] is None,'OUTSIDE_250MS_FALSE_MATCH'
