"""Manual one-shot public MEXC screening, or an entirely offline saved snapshot."""
import argparse
import asyncio
from collections.abc import Mapping
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

from market_data.market_files.mexc_client import fetch_mexc_api_symbols
from research.ER05_E1_MARKET_SCREENING.screen import screen_snapshot, validate_config, number

PUBLIC_PATHS=frozenset(('/api/v3/exchangeInfo','/api/v3/defaultSymbols','/api/v3/ticker/24hr','/api/v3/ticker/bookTicker'))


def utc_now():return datetime.now(timezone.utc).isoformat()


def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False)+'\n'


def public_request_allowed(url,method,headers=None,body=None):
    parsed=urlsplit(url)
    return (method=='GET' and parsed.scheme=='https' and parsed.hostname=='api.mexc.com'
        and parsed.port in (None,443) and parsed.username is None and parsed.password is None
        and parsed.path in PUBLIC_PATHS and not parsed.fragment and body is None
        and not any(k.lower() in ('signature','timestamp','recvwindow','apikey') for k,_ in parse_qsl(parsed.query))
        and not any(k.lower() in ('authorization','x-mexc-apikey') for k in (headers or {})))


def create_public_client(config):
    # Lazy import: fixture mode and package imports cannot create a connection.
    import ccxt.async_support as ccxt
    class PublicSnapshotMexc(ccxt.mexc):
        async def fetch_markets(self,params=None):
            # The pinned MEXC fetch_markets also requests swaps; explicitly use
            # its existing spot parser, with load_markets/set_markets unchanged.
            return await self.fetch_spot_markets(params or {})

        async def fetch(self,url,method='GET',headers=None,body=None):
            if not public_request_allowed(url,method,headers,body):
                raise ValueError('Only the four approved public GET endpoints are allowed')
            path=urlsplit(url).path
            if path in self.screening_requested_paths:
                raise ValueError('No repeated request or automatic acquisition loop is allowed')
            self.screening_requested_paths.append(path)
            return await super().fetch(url,method,headers,body)

    client=PublicSnapshotMexc(dict(enableRateLimit=True,timeout=config['request_timeout_ms'],
                                 options=dict(defaultType='spot',adjustForTimeDifference=False)))
    client.maxRetriesOnFailure=0
    client.screening_requested_paths=[]
    return client


async def collect_public_once(client,config):
    """Read at most four public endpoints; record failures, no invented fallback."""
    validate_config(config)
    stages=[];errors=[];markets=None;api_symbols=None;tickers={};statistics={};books=[]
    async def read(name,operation):
        started=utc_now()
        try:
            result=await operation()
            stages.append(dict(stage=name,status='PASS',started_utc=started,finished_utc=utc_now(),
                normalized_result_sha256=hashlib.sha256(canonical(result).encode()).hexdigest()))
            return result
        except Exception as error:
            errors.append(dict(stage=name,status='UNAVAILABLE',error_type=type(error).__name__))
            stages.append(dict(stage=name,status='UNAVAILABLE',started_utc=started,finished_utc=utc_now()))
            return None
    try:
        async with asyncio.timeout(config['total_timeout_seconds']):
            markets=await read('spot_metadata',client.load_markets)
            if not isinstance(markets,Mapping) or not markets:
                if markets is not None:errors.append(dict(stage='spot_metadata',status='UNAVAILABLE',error_type='InvalidMetadata'))
                markets=None
            if markets is not None:
                # The pinned parser defaults active=False when its raw inputs
                # are missing. Preserve missing status as UNAVAILABLE instead.
                markets={symbol:dict(market) if isinstance(market,Mapping) else market for symbol,market in markets.items()}
                for market in markets.values():
                    if not isinstance(market,Mapping):continue
                    raw=market.get('info')
                    if (not isinstance(raw,Mapping) or raw.get('status') is None
                            or type(raw.get('isSpotTradingAllowed')) is not bool):
                        market['active']=None
                async def symbols():return sorted(await fetch_mexc_api_symbols(client))
                api_symbols=await read('api_enabled_symbols',symbols)
                async def stats():return await client.fetch_tickers(params={'type':'spot'})
                statistics=await read('24h_statistics',stats)
                books=await read('book_ticker',client.spotPublicGetTickerBookTicker)
                if statistics is not None and not isinstance(statistics,Mapping):
                    errors.append(dict(stage='24h_statistics',status='UNAVAILABLE',error_type='InvalidStatistics'));statistics=None
                if isinstance(books,Mapping) and 'symbol' in books:books=[books]
                if books is not None and (not isinstance(books,list) or any(not isinstance(row,Mapping) or type(row.get('symbol')) is not str for row in books)):
                    errors.append(dict(stage='book_ticker',status='UNAVAILABLE',error_type='InvalidBookTicker'));books=None
                indexed={}
                for row in books or []:
                    if row['symbol'] in indexed:
                        errors.append(dict(stage='book_ticker',status='UNAVAILABLE',error_type='DuplicateBookIdentity'))
                        indexed={};break
                    indexed[row['symbol']]=row
                for symbol,market in markets.items():
                    market=market if isinstance(market,Mapping) else {}
                    statistic=(statistics or {}).get(symbol) or {}
                    statistic=statistic if isinstance(statistic,Mapping) else {}
                    raw=statistic.get('info') or {}
                    raw=raw if isinstance(raw,Mapping) else {}
                    book=indexed.get(market.get('id'),{})
                    # CCXT may derive quoteVolume if raw quoteVolume is missing.
                    # Use the directly reported quote volume, never last*volume.
                    tickers[symbol]=dict(bid=book.get('bidPrice'),ask=book.get('askPrice'),
                        quoteVolume=raw.get('quoteVolume'),timestamp=raw.get('closeTime'),
                        top_timestamp=book.get('timestamp'),bidVolume=book.get('bidQty'),askVolume=book.get('askQty'))
    except TimeoutError:
        errors.append(dict(stage='overall_deadline',status='UNAVAILABLE',error_type='TimeoutError'))
    finally:
        try:await asyncio.wait_for(client.close(),timeout=config['request_timeout_ms']/1000)
        except Exception as error:errors.append(dict(stage='close',status='UNAVAILABLE',error_type=type(error).__name__))
    return dict(observed_at_utc=utc_now(),markets=markets,api_symbols=api_symbols,tickers=tickers,
        precision_mode=getattr(client,'precisionMode',None),errors=errors,
        provenance=dict(mode='manual_public_once',exchange='mexc',market_type='spot',public_only=True,
            endpoints=sorted(PUBLIC_PATHS),stages=stages,requests=getattr(client,'screening_requested_paths',[]),
            ccxt_version=importlib.metadata.version('ccxt'),
            top_source='public_book_ticker',quote_volume_source='raw_public_24h_quoteVolume',
            simultaneous_snapshot=False,top_exchange_timestamp='UNAVAILABLE_if_not_reported'))


def render_text(result):
    lines=['STARK ER05-E1 — pre-screen da snapshot',f"Fonte: {result['provenance'].get('mode','UNAVAILABLE')}",
        f"Osservazione UTC: {result['observed_at_utc']} | stato: {result['status']}",
        'Ranking preliminare: spread, volume, simbolo. Ranking economico: UNAVAILABLE.',
        f"Controllo minimi venue: {result['config']['venue_check_budget_usdt']} USDT; target teorico: 100 USDT/livello.",
        'Inventario, capitale disponibile, fill e P&L: UNAVAILABLE.','', 'Mercati rimasti dopo ciascun gate:']
    lines.extend(f'  {name}: {count}' for name,count in result['counts'].items())
    lines.extend(['','Prime coppie preliminari (PASS geometria = soli minimi/griglia; PARTIAL = livelli ridotti):'])
    for row in result['shortlist']:
        geo=row['geometry'];counts=geo.get('desired_order_count_by_side',{})
        lines.append(f"{row['rank']:2}. {row['symbol']} | spread {float(row['spread_bps']):.4f} bps | volume {row['quote_volume_usdt']} USDT | geometria {geo['status']} | BID/ASK {counts.get('BID','?')}/{counts.get('ASK','?')}")
        if geo.get('normalized_orders'):
            lines.append('    '+ '; '.join(f"{o['side']} {o['quantity']:.10g} @ {o['price']:.10g} ({o['status']})" for o in geo['normalized_orders']))
        elif geo.get('reason'):lines.append('    '+geo['reason'])
    for error in result['acquisition_errors']:lines.append(f"UNAVAILABLE: {error['stage']} ({error['error_type']})")
    return '\n'.join(lines)+'\n'


def write_outputs(out,packet,result):
    out.mkdir(parents=True,exist_ok=False)
    for name,value in (('snapshot.json',packet),('screening.json',result)):
        (out/name).write_text(canonical(value),encoding='utf-8',newline='\n')
    text=render_text(result);(out/'screening.txt').write_text(text,encoding='utf-8',newline='\n')
    with (out/'shortlist.csv').open('w',encoding='utf-8',newline='') as stream:
        fields=['rank','symbol','mid','spread_bps','quote_volume_usdt','geometry_status','bid_orders','ask_orders']
        writer=csv.DictWriter(stream,fields,lineterminator='\n');writer.writeheader()
        for row in result['shortlist']:
            geo=row['geometry'];counts=geo.get('desired_order_count_by_side',{})
            writer.writerow({**{k:row[k] for k in fields[:5]},'geometry_status':geo['status'],
                'bid_orders':counts.get('BID','UNAVAILABLE'),'ask_orders':counts.get('ASK','UNAVAILABLE')})
    return text


def main(argv=None):
    parser=argparse.ArgumentParser(description='One manual read-only public snapshot, or an offline fixture. No trading.')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--public-once',action='store_true')
    mode.add_argument('--fixture',type=Path)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args(argv)
    if args.output.exists():parser.error('output must be a new directory; nothing will be overwritten')
    try:
        config=validate_config(json.loads(args.config.read_text(encoding='utf-8')))
        if args.fixture:
            packet=json.loads(args.fixture.read_text(encoding='utf-8'))
            packet=dict(packet,provenance={**packet.get('provenance',{}),'input_sha256':hashlib.sha256(args.fixture.read_bytes()).hexdigest()})
        else:
            client=create_public_client(config)
            packet=asyncio.run(collect_public_once(client,config))
        result=screen_snapshot(packet,config)
        result['processing_mode']='offline_saved_snapshot' if args.fixture else 'manual_public_once'
        result['configuration_sha256']=hashlib.sha256(canonical(config).encode()).hexdigest()
        print(write_outputs(args.output,packet,result),end='')
        return 0 if result['status']=='COMPLETE' else 2
    except (ValueError,TypeError,KeyError,OSError,ImportError) as error:
        print(f'UNAVAILABLE: {type(error).__name__}: {error}')
        return 2


if __name__=='__main__':raise SystemExit(main())
