"""Quote geometry over recorded snapshots only; never schedule or simulate orders."""
from pathlib import Path
from decimal import Decimal
from bisect import bisect_right
from collections import Counter
import hashlib, json, sys
OUT=Path(__file__).resolve().parent
REPO=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
sys.path.insert(0,str(REPO))
from quote_engine.quote_files.quote_engine import generate_quotes, QuoteConfig, InstrumentConstraints
from market_data.market_files.market_state import MarketState
cfg=QuoteConfig(3,2.,2.,2.,2.,300.,300.,1.,1.,0.)
inputs=json.loads((REPO/'research/ER04_MICROPRICE_PREDICTIVE_VALIDATION/config/ER04_INPUTS.json').read_text())
result={'economic_runs':0,'quote_geometry_only':True,'grid_ms':1000,'protocol_sha256':hashlib.sha256((OUT/'PROTOCOL.md').read_bytes()).hexdigest(),'sessions':[]}
for spec in inputs['sessions']:
    path=Path(spec['raw']);books={s:[] for s in inputs['symbols']};trades={s:[] for s in inputs['symbols']};types=Counter();availability=Counter();trade_examples=[]
    with path.open(encoding='utf-8') as f:
        for n,line in enumerate(f,1):
            r=json.loads(line);t=r['record_type'];sym=r.get('symbol');types[t]+=1
            if t in ('MARKET_BOOK','MARKET_TICKER','MARKET_TRADE'):
                availability['market_records']+=1
                if any('avail' in k.lower() for k in (r.get('timing') or {})):availability['availability_field_present']+=1
                timing=r['timing']
                if timing.get('recorder_enqueued_monotonic_ns') is not None:
                    availability['recorder_enqueue_after_payload_copy']+=1
                    if not timing['local_received_monotonic_ns']<=timing['recorder_enqueued_monotonic_ns']<=timing['writer_dequeued_monotonic_ns']:
                        availability['receive_enqueue_dequeue_regression']+=1
                if t=='MARKET_TRADE' and r['payload'].get('public_trade_id') is not None:availability['public_trade_id_present']+=1
            if sym not in books:continue
            if t=='MARKET_BOOK':books[sym].append((r['timing']['local_received_monotonic_ns'],n,r))
            if t=='MARKET_TRADE':
                trades[sym].append((r['timing']['exchange_timestamp_ms'],n,r))
                if len(trade_examples)<3:trade_examples.append({'line':n,'payload_keys':list(r['payload'])})
    series=[]
    for symbol,bs in books.items():
        times=[b[0] for b in bs];counter=Counter();outside=[];shapes=Counter();spread_range=[];prices_seen=0
        for d in range(times[0],times[-1]+1,1_000_000_000):
            i=bisect_right(times,d)-1;ns,n,r=bs[i];counter['decision_slots']+=1
            if d-ns>1_000_000_000:counter['stale_book_slots']+=1;continue
            p=r['payload'];bid=float(p['bids'][0][0]);ask=float(p['asks'][0][0]);local=d//1_000_000
            state=MarketState(symbol,local,0,local,0,local,0,local,bid,ask,float(p['bids'][0][1]),float(p['asks'][0][1]),0.,0.,0.,0.,None,None)
            quotes=generate_quotes(state,cfg,InstrumentConstraints(float(inputs['ticks'][symbol]),1.))
            # Disabled optional depth/volatility inputs are not observations or execution inputs.
            counter['fresh_book_slots']+=1;shapes[f'{len(quotes.bids)}/{len(quotes.asks)}']+=1
            if quotes.spread_bps is not None:spread_range.append(quotes.spread_bps)
            in_this=True
            for side,levels,arr,touch in [('BID',quotes.bids,p['bids'],Decimal(str(bid))),('ASK',quotes.asks,p['asks'],Decimal(str(ask)))]:
                recorded={Decimal(str(x[0])) for x in arr}
                edge=touch*(Decimal('.99') if side=='BID' else Decimal('1.01'))
                for level in levels:
                    price=Decimal(str(level.price));counter['theoretical_levels']+=1
                    covered=(edge<=price<=touch) if side=='BID' else (touch<=price<=edge)
                    if not covered:
                        counter['outside_band_levels']+=1;in_this=False
                        if len(outside)<5:outside.append({'raw_line':n,'decision_ns':d,'side':side,'price':str(price),'touch':str(touch),'edge':str(edge)})
                    elif price in recorded:counter['explicit_positive_level']+=1
                    else:counter['absent_within_band']+=1
            counter['all_theoretical_prices_in_band_slots']+=int(in_this)
        book_ms={b[2]['timing']['exchange_timestamp_ms'] for b in bs};trade_ms=Counter(x[0] for x in trades[symbol]); fingerprints=Counter()
        for ts,n,r in trades[symbol]:
            p=r['payload'];fingerprints[(ts,p.get('side'),p.get('price'),p.get('quantity'))]+=1
        series.append({'symbol':symbol,'book_count':len(bs),'trade_count':len(trades[symbol]),'first_book_exchange_ms':bs[0][2]['timing']['exchange_timestamp_ms'],'last_book_exchange_ms':bs[-1][2]['timing']['exchange_timestamp_ms'],
            'coverage_counts':dict(counter),'ladder_shape_counts':dict(shapes),'spread_bps_minmax':[min(spread_range),max(spread_range)],'out_of_band_examples':outside,
            'trade_records_at_book_ms':sum(v for k,v in trade_ms.items() if k in book_ms),'multi_trade_ms':sum(v>1 for v in trade_ms.values()),
            'identical_trade_fingerprint_groups':sum(v>1 for v in fingerprints.values()),'identical_trade_fingerprint_extra_records':sum(v-1 for v in fingerprints.values() if v>1)})
    actual=hashlib.sha256(path.read_bytes()).hexdigest();assert actual==spec['raw_sha256']
    summary=Path(spec['summary']);assert hashlib.sha256(summary.read_bytes()).hexdigest()==spec['summary_sha256']
    result['sessions'].append({'label':spec['label'],'session_id':spec['session_id'],'raw_sha256':actual,'summary_sha256':spec['summary_sha256'],'record_counts':dict(types),'availability':dict(availability),'trade_field_examples':trade_examples,'symbols':series})
(OUT/'COVERAGE_AUDIT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
for s in result['sessions']:
    for v in s['symbols']:print(s['label'],v['symbol'],v['coverage_counts'], 'ties:',v['trade_records_at_book_ms'],'identical groups:',v['identical_trade_fingerprint_groups'])
