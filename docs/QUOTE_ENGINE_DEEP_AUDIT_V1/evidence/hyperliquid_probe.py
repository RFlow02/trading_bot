"""Unsigned installed-adapter fixtures only. Usage: python -B FILE OUTPUT.json."""
import sys,json,hashlib,importlib.metadata
from pathlib import Path
def deny(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):raise RuntimeError('DIAGNOSTIC_NETWORK_DENIED')
sys.addaudithook(deny)
import ccxt.pro
e=ccxt.pro.hyperliquid({'newUpdates':True})
market=dict(id='@1',symbol='TEST/USDC',base='TEST',quote='USDC',baseId='10001',baseName='TEST',
 quoteId='USDC',type='spot',spot=True,swap=False,future=False,option=False,active=True,contract=False,
 linear=None,inverse=None,precision=dict(amount=.001,price=.0001),
 limits=dict(amount=dict(min=None,max=None),cost=dict(min=10,max=None)),info={})
e.set_markets([market])
trade=dict(coin='@1',px='12.345',sz='2',side='B',time=1800000000000,tid=123456,
 hash='fixture-only',oid=999,crossed=False,fee='0.01',builderFee='0.002',feeToken='TEST')
ws=e.parse_ws_trade(trade);rest=e.parse_trade(trade)
result=dict(python=sys.version,ccxt=ccxt.__version__,credentials_used=False,signatures_generated=False,
 amount=dict(input='0.0016',output=e.amount_to_precision('TEST/USDC','0.0016')),
 price=dict(input='12.34567',output=e.price_to_precision('TEST/USDC','12.34567')),
 alo=dict(postOnly=e.create_order_request('TEST/USDC','limit','buy','0.1','12.345',{'postOnly':True})['t'],
  postOnly_Gtc=e.create_order_request('TEST/USDC','limit','buy','0.1','12.345',{'postOnly':True,'timeInForce':'Gtc'})['t']),
 fees=dict(input=trade,ws=ws['fee'],rest=rest['fee'],ws_takerOrMaker=ws['takerOrMaker']),
 milliseconds_samples=[e.milliseconds() for _ in range(10)],
 nonce_note='These samples are the clock primitive used at create_orders line 2210, not signed requests. Inherited nonce() is not used on that path.',
 packages={p:None for p in ['ccxt','cryptography','coincurve','hyperliquid-python-sdk']})
for p in result['packages']:
    try:result['packages'][p]=importlib.metadata.version(p)
    except importlib.metadata.PackageNotFoundError:pass
class Client:
    def resolve(self,*args):pass
c=Client()
for time,b,a in [(1,'10','11'),(2,'9','12')]:
    e.handle_order_book(c,dict(channel='l2Book',data=dict(coin='@1',time=time,
      levels=[[dict(px=b,sz='1',n=1)],[dict(px=a,sz='1',n=1)]])))
result['l2_replacement']=dict(bids=list(e.orderbooks['TEST/USDC']['bids']),asks=list(e.orderbooks['TEST/USDC']['asks']))
paths=[Path(ccxt.__file__).parent/p for p in ['pro/hyperliquid.py','async_support/hyperliquid.py','base/exchange.py','static_dependencies/eth_account/account.py']]
result['source_hashes']={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.exists()}
Path(sys.argv[1]).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
