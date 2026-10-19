"""Diagnostic fixtures only. No keys, signatures, wallets, requests or transmitted orders."""
from pathlib import Path
import asyncio, collections, hashlib, importlib.metadata, json, re, sys
import faulthandler
faulthandler.dump_traceback_later(25)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'snapshot'))
sys.path.insert(0, str(ROOT / 'guard'))
import sitecustomize
import ccxt.pro
from common.instrument import Instrument
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from accounting.accounting_files.accounting_models import FeeSchedule
from decimal import Decimal
from pair_selection.selector_files.market_universe_updated import filter_gate0
from research.research_files import research_evidence
import tempfile, gzip

exchange = ccxt.pro.hyperliquid({'newUpdates': True})
market = dict(id='@1', symbol='TEST/USDC', base='TEST', quote='USDC', baseId='10001',
              baseName='TEST', quoteId='USDC', type='spot', spot=True, swap=False, future=False,
              option=False, active=True, contract=False, linear=None, inverse=None,
              precision=dict(amount=0.001, price=0.0001),
              limits=dict(amount=dict(min=None,max=None), cost=dict(min=10,max=None)), info={})
exchange.set_markets([market])
trade = dict(coin='@1', px='12.345', sz='2', side='B', time=1800000000000, tid=123456,
             hash='fixture-only', oid=999, crossed=False, fee='0.01', builderFee='0.002', feeToken='TEST')
ws, rest = exchange.parse_ws_trade(trade), exchange.parse_trade(trade)
result = dict(
    environment=dict(python=sys.version, ccxt=ccxt.__version__, no_credentials=True,
                     coincurve_installed=bool(importlib.metadata.packages_distributions().get('coincurve'))),
    fee_parsers=dict(input_fee=trade['fee'], input_builderFee=trade['builderFee'], input_feeToken=trade['feeToken'],
                     websocket_fee=ws['fee'], rest_fee=rest['fee'], websocket_takerOrMaker=ws['takerOrMaker']),
    amount_rounding=dict(input='0.0016', result=exchange.amount_to_precision('TEST/USDC','0.0016')),
    price_rounding=dict(input='12.34567', result=exchange.price_to_precision('TEST/USDC','12.34567')),
    cloid=dict(stark=ClientOrderIdGenerator('audit').next_id()),
)
try:
    Instrument.from_market(market)
except Exception as e:
    result['instrument'] = dict(accepted=False, error=str(e))
result['pair_gate'] = dict(eligible=list(filter_gate0({'TEST/USDC': market}, {'@1'})[0]))
try:
    FeeSchedule(Decimal('-0.00001'), Decimal('0.0003'))
except Exception as e:
    result['rebate'] = dict(accepted=False, error=str(e))
# Unsigned in-memory serializer only: it cannot send or sign; no account exists.
result['alo_serializer'] = {
    'postOnly': exchange.create_order_request('TEST/USDC','limit','buy','0.1','12.345',{'postOnly': True})['t'],
    'postOnly_and_Gtc': exchange.create_order_request('TEST/USDC','limit','buy','0.1','12.345',{'postOnly': True,'timeInForce':'Gtc'})['t'],
}
class Client:
    def resolve(self, *args):
        pass
client = Client()
exchange.handle_trades(client, dict(channel='trades',data=[trade,trade]))
result['public_trade_duplicate_cache'] = dict(received=2, cached=len(exchange.trades['TEST/USDC']))
exchange.handle_order_book(client, dict(channel='l2Book', data=dict(coin='@1',time=1,
    levels=[[dict(px='10',sz='1',n=1)],[dict(px='11',sz='1',n=1)]])))
exchange.handle_order_book(client, dict(channel='l2Book', data=dict(coin='@1',time=2,
    levels=[[dict(px='9',sz='1',n=1)],[dict(px='12',sz='1',n=1)]])))
result['l2_reset'] = dict(bids=list(exchange.orderbooks['TEST/USDC']['bids']),
                          asks=list(exchange.orderbooks['TEST/USDC']['asks']),
                          nonce=exchange.orderbooks['TEST/USDC'].get('nonce'))
calls = []
async def mocked_approval(builder, max_fee):
    calls.append(dict(method='approve_builder_fee (MOCKED)', max_fee=max_fee))
exchange.approve_builder_fee = mocked_approval
exchange.options['builderFee'] = False
coroutine = exchange.handle_builder_fee_approval()
try:
    coroutine.send(None)
except StopIteration:
    pass
result['builder_disabled_mock'] = calls
fetch = exchange.fetch_trades('TEST/USDC')
try:
    fetch.send(None)
except Exception as error:
    result['fetch_trades_without_account'] = dict(exception=type(error).__name__, message=str(error))
requests = []
async def mocked_info(request):
    requests.append(request)
    return []
exchange.publicPostInfo = mocked_info
fetch = exchange.fetch_trades('TEST/USDC', since=1800000000000, params={'user':'fixture-account-only'})
try:
    fetch.send(None)
except StopIteration:
    pass
result['fetch_trades_mocked_request'] = requests
parsed_ticker = exchange.parse_ws_ticker(dict(prevDayPx='12',dayNtlVlm='1000',markPx='12.345',midPx='12.345'),market)
result['spot_context_ticker'] = {key:parsed_ticker.get(key) for key in
                               ('timestamp','bid','ask','bidVolume','askVolume','quoteVolume','last')}
with tempfile.TemporaryDirectory(prefix='audit-gzip-',dir=ROOT) as directory:
    path = Path(directory)
    compressed = gzip.compress(b'x' * 8192, mtime=0)
    (path/'events.jsonl.gz').write_bytes(compressed)
    manifest = dict(schema='STARK_RESEARCH_RECORDING_V1',status='COMPLETE',event_byte_budget=4096,
                    event_encoding='gzip',event_file='events.jsonl.gz',event_file_bytes=len(compressed),
                    event_file_sha256=hashlib.sha256(compressed).hexdigest())
    (path/'manifest.json').write_text(json.dumps(manifest))
    original_decompress = research_evidence.gzip.decompress
    allocations = []
    def observed_decompress(data):
        output = original_decompress(data)
        allocations.append(len(output))
        return output
    research_evidence.gzip.decompress = observed_decompress
    try:
        research_evidence.load_recording(path)
    except Exception as error:
        result['gzip_budget'] = dict(declared_budget=4096,fixture_expanded_bytes=8192,
            unbounded_decompress_outputs=allocations,error=str(error))
    finally:
        research_evidence.gzip.decompress = original_decompress
exchange.set_sandbox_mode(True)
result['sandbox'] = dict(rest=exchange.urls['api'],sandboxMode=exchange.options['sandboxMode'])
source_paths = [Path(ccxt.__file__).parent / f for f in
    ('pro/hyperliquid.py','async_support/hyperliquid.py','hyperliquid.py','base/exchange.py')]
result['installed_source_sha256'] = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}
(ROOT / 'offline_probes.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
faulthandler.cancel_dump_traceback_later()
