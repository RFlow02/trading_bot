"""Default shared replay regression capsule, with no venue callbacks."""
from pathlib import Path
from types import SimpleNamespace as N
import sys,json
sys.path.insert(0,str(Path(sys.argv[1])))
from replay.replay_files.raw_market_models import RawRecordType as K,TickerData,TradeData,ReceiveTiming
from research.research_files.research_evidence import replay_symbol
rows=[]
for i in range(101):
    ns=i*100_000_000;source=100000+i*100
    if i%2==0:
        rows.append(N(symbol='ETH_USDT',record_type=K.MARKET_TICKER,payload=TickerData(99.+i/10000,101.+i/10000,1.,1.),timing=ReceiveTiming(source,source,ns,ns)))
        rows.append(N(symbol='ETH_USDT',record_type=K.MARKET_BOOK,payload=N(nonce=i,bids=((99.,10.),),asks=((101.,10.),)),timing=ReceiveTiming(source,source,ns,ns)))
    else:rows.append(N(symbol='ETH_USDT',record_type=K.MARKET_TRADE,payload=TradeData('sell' if i%4==1 else 'buy',100.,1.,str(i)),timing=ReceiveTiming(source,source,ns,ns)))
result=replay_symbol(rows,'ETH_USDT',0,10_000_000_000,range(0,10_000_000_001,500_000_000))
print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
