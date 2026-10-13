"""Deterministic offline qualification; no live script is invoked."""
import asyncio
from copy import deepcopy
from dataclasses import asdict
from decimal import Decimal as D
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from research.ER05_E1_MARKET_SCREENING import screen as s
from research.ER05_E1_MARKET_SCREENING import run_screen as cli
from quote_engine.quote_files.quote_engine import generate_quotes, InstrumentConstraints, QuoteConfig
from oms.oms_files.order_normalizer import normalize_quote_decision, ExecutionConstraints
from market_data.market_files.market_state import MarketState

HERE=Path(__file__).resolve().parent


def config():return json.loads((HERE/'screening_config.json').read_text())


def market(symbol='AAA/USDT',tick=.01,amount=.01,cost=1.,minimum_amount=.01):
    return dict(symbol=symbol,id=symbol.replace('/',''),spot=True,quote='USDT',active=True,
        info=dict(orderTypes=['LIMIT','LIMIT_MAKER']),precision=dict(price=tick,amount=amount),
        limits=dict(cost=dict(min=cost),amount=dict(min=minimum_amount)))


def packet(bid=99.95,ask=100.05,volume=100000.):
    return dict(observed_at_utc='2026-10-13T00:00:00Z',precision_mode='TICK_SIZE',
        markets={'AAA/USDT':market()},api_symbols=['AAAUSDT'],
        tickers={'AAA/USDT':dict(bid=bid,ask=ask,quoteVolume=volume)},
        provenance=dict(mode='SYNTHETIC_FIXTURE'),errors=[])


@pytest.mark.parametrize('key,value,gate,status',[
 ('active',False,'active','FAIL'),('active',None,'active','UNAVAILABLE'),
 ('spot',False,'spot_usdt','FAIL'),('spot','true','spot_usdt','UNAVAILABLE'),
 ('quote','BTC','spot_usdt','FAIL'),('info',{},'limit_maker','UNAVAILABLE'),
 ('info',{'orderTypes':['LIMIT']},'limit_maker','FAIL'),
])
def test_metadata_gates(key,value,gate,status):
    p=packet();p['markets']['AAA/USDT'][key]=value
    result=s.screen_snapshot(p,config())
    assert not result['shortlist']
    assert result['markets'][0]['gates'][gate]['status']==status
    assert any(e['gate']==gate and e['status']==status for e in result['markets'][0]['exclusions'])


@pytest.mark.parametrize('volume,passes',[(99999.99,False),(100000.,True),(100000.01,True)])
def test_volume_threshold(volume,passes):
    result=s.screen_snapshot(packet(volume=volume),config())
    assert bool(result['shortlist']) is passes


@pytest.mark.parametrize('spread,passes',[(D('2.999'),False),(D('3'),True),(D('3.001'),True),
                                        (D('99.999'),True),(D('100'),True),(D('100.001'),False)])
def test_spread_inclusive_decimal_boundaries(spread,passes):
    # Mid 1000: precisely 3 bps loses precision below the legacy float threshold.
    p=packet(bid=str(D(1000)-spread/20),ask=str(D(1000)+spread/20))
    result=s.screen_snapshot(p,config())
    assert result['markets'][0]['snapshot_eligible'] is passes
    if passes:assert result['shortlist']
    if spread==3:assert result['baseline_order']==[] and result['screen_order']==['AAA/USDT']


@pytest.mark.parametrize('bid,ask',[(0,100),(-1,100),(101,100),(100,100),(None,100),
                                 (99,None),(float('nan'),100),(99,float('inf')),(True,100)])
def test_invalid_quotes_are_unavailable_or_fail(bid,ask):
    result=s.screen_snapshot(packet(bid=bid,ask=ask),config())
    assert not result['shortlist']
    assert result['markets'][0]['gates']['valid_top']['status']!='PASS'
    assert result['economic_ranking']=='UNAVAILABLE'


def test_geometries_use_the_real_quote_engine_and_normalizer():
    p=packet();result=s.screen_snapshot(p,config());geo=result['shortlist'][0]['geometry']
    state=MarketState('AAA/USDT',0,None,None,None,None,None,None,99.95,100.05,None,None,None,None,None,None)
    instrument=InstrumentConstraints(.01,1.)
    q=generate_quotes(state,QuoteConfig(**s.REFERENCE_QUOTE),instrument)
    orders=normalize_quote_decision(q,ExecutionConstraints(instrument,.01,.01))
    assert geo['desired_order_count']==6
    assert [(x['side'],x['price'],x['quantity']) for x in geo['normalized_orders']]==[(o.side,o.price,o.quantity) for o in orders.orders]
    assert [round(x['theoretical_mid_distance_bps'],6) for x in geo['theoretical_levels']]==[10,20,30,10,20,30]
    assert all(x['theoretical_notional_usdt']==100 for x in geo['theoretical_levels'])
    assert geo['inventory_and_funding']=='UNAVAILABLE'


def test_coarse_tick_merges_and_invalid_quantized_prices_are_visible():
    p=packet();p['markets']['AAA/USDT']['precision']['price']=1.
    result=s.screen_snapshot(p,config());geo=result['shortlist'][0]['geometry']
    assert geo['status']=='PARTIAL' and geo['desired_order_count']==2
    assert all(x['source_levels']==[1,2,3] for x in geo['coincident_levels'])
    assert all(x['notional_target_usdt']==300 for x in geo['normalized_orders'])
    p['markets']['AAA/USDT']['precision']['price']=100.
    result=s.screen_snapshot(p,config());geo=result['markets'][0]['geometry']
    assert result['snapshot_shortlist']==['AAA/USDT'] and not result['shortlist']
    assert geo['status']=='FAIL' and geo['quote_reason']=='invalid_quote_geometry'
    assert any(x['quantized_price']==0 for x in geo['theoretical_levels'])


def test_check_budget_is_not_strategy_sizing_and_actual_minima_apply():
    p=packet();p['markets']['AAA/USDT']['limits']['cost']['min']=101.
    result=s.screen_snapshot(p,config());row=result['markets'][0]
    assert row['gates']['venue_budget']['status']=='PASS'
    assert row['geometry']['status']=='FAIL' and not result['shortlist']
    assert result['baseline_shortlist']==['AAA/USDT']
    p=packet();p['markets']['AAA/USDT']['limits']['cost']['min']=100.
    result=s.screen_snapshot(p,config());geo=result['markets'][0]['geometry']
    assert any(o['actual_notional_usdt']<100 and o['status']=='FAIL' for o in geo['normalized_orders'])
    cfg=config();cfg['venue_check_budget_usdt']=.99
    assert not s.screen_snapshot(packet(),cfg)['snapshot_shortlist']


def test_missing_grid_and_significant_digit_mode_are_not_guessed():
    for mode in (None,'SIGNIFICANT_DIGITS',3):
        p=packet();p['precision_mode']=mode
        result=s.screen_snapshot(p,config())
        assert result['markets'][0]['geometry']['status']=='UNAVAILABLE'
        assert not result['shortlist']
    p=packet();p['markets']['AAA/USDT']['precision']['amount']=None
    assert s.screen_snapshot(p,config())['markets'][0]['geometry']['status']=='UNAVAILABLE'
    p=packet();p['precision_mode']='DECIMAL_PLACES';p['markets']['AAA/USDT']['precision']={'price':2,'amount':2}
    assert s.screen_snapshot(p,config())['shortlist'][0]['geometry']['constraints']['amount_step']==.01


def test_api_failure_is_unavailable_not_false_disabled():
    p=packet();p['api_symbols']=None;p['errors']=[dict(stage='api_enabled_symbols',error_type='TimeoutError')]
    result=s.screen_snapshot(p,config())
    assert result['status']=='INCOMPLETE' and not result['shortlist']
    assert result['markets'][0]['gates']['api_enabled']['status']=='UNAVAILABLE'
    p['api_symbols']=[]
    assert s.screen_snapshot(p,config())['markets'][0]['gates']['api_enabled']['status']=='FAIL'


def test_determinism_ties_counts_and_no_blacklist():
    p=packet();p['markets']={};p['tickers']={};p['api_symbols']=[]
    for name in ('XYZ','AAA','BTC','USDC','ETH'):
        symbol=name+'/USDT';p['markets'][symbol]=market(symbol)
        p['api_symbols'].append(name+'USDT');p['tickers'][symbol]=dict(bid=99.95,ask=100.05,quoteVolume=100000.)
    reverse=deepcopy(p)
    for name in ('markets','tickers'):reverse[name]=dict(reversed(list(reverse[name].items())))
    reverse['api_symbols'].reverse()
    a,b=s.screen_snapshot(p,config()),s.screen_snapshot(reverse,config())
    assert cli.canonical(a)==cli.canonical(b)
    assert a['strategy_compatible_order']==sorted(p['markets'])
    assert list(a['counts'].values())==sorted(a['counts'].values(),reverse=True)
    assert a['baseline_order']==a['screen_order']==a['strategy_compatible_order']


def test_strict_config_and_reference_params():
    for key,value in (('min_quote_volume_usdt',float('nan')),('shortlist_count',True),('quote_currency','BTC'),('inventory_skew_k',.1)):
        cfg=config();cfg[key]=value
        with pytest.raises(ValueError):s.validate_config(cfg)
    cfg=config();cfg['strategy']['bid_k']=3
    with pytest.raises(ValueError):s.validate_config(cfg)
    from research.ER05_C_ETH_STATEFUL_REPLAY.replay import PARAMS
    assert config()['strategy']==PARAMS['quote']


@pytest.mark.parametrize('url,method,headers,body',[
 ('https://api.mexc.com/api/v3/order','GET',None,None),
 ('https://api.mexc.com/api/v3/exchangeInfo','POST',None,None),
 ('https://contract.mexc.com/api/v3/exchangeInfo','GET',None,None),
 ('https://api.mexc.com/api/v3/defaultSymbols?signature=x','GET',None,None),
 ('https://api.mexc.com/api/v3/defaultSymbols','GET',{'X-MEXC-APIKEY':'forbidden'},None),
 ('https://api.mexc.com/api/v3/defaultSymbols','GET',None,'body'),
])
def test_public_boundary_rejects_private_orders_and_auth(url,method,headers,body):
    assert not cli.public_request_allowed(url,method,headers,body)


def test_native_client_four_public_requests_with_fake_http_only():
    import ccxt.async_support as ccxt
    raw_market=dict(symbol='AAAUSDT',baseAsset='AAA',quoteAsset='USDT',status='1',isSpotTradingAllowed=True,
        baseAssetPrecision='2',quoteAssetPrecision='2',baseSizePrecision='.01',quoteAmountPrecision='1',
        orderTypes=['LIMIT','LIMIT_MAKER'])
    responses={'/api/v3/exchangeInfo':dict(symbols=[raw_market]),'/api/v3/defaultSymbols':dict(data=['AAAUSDT']),
        '/api/v3/ticker/24hr':[dict(symbol='AAAUSDT',quoteVolume='100000',volume='1000',lastPrice='100',closeTime=1234)],
        '/api/v3/ticker/bookTicker':[dict(symbol='AAAUSDT',bidPrice='99.95',askPrice='100.05')]}
    calls=[]
    async def fake(self,url,method='GET',headers=None,body=None):
        from urllib.parse import urlsplit
        path=urlsplit(url).path;calls.append((path,method))
        assert cli.public_request_allowed(url,method,headers,body)
        return responses[path]
    client=cli.create_public_client(config())
    with patch.object(ccxt.mexc,'fetch',new=fake):
        p=asyncio.run(cli.collect_public_once(client,config()))
    assert not p['errors'] and set(x[0] for x in calls)==cli.PUBLIC_PATHS and len(calls)==4
    assert all(x[1]=='GET' for x in calls)
    assert not client.apiKey and not client.secret
    assert s.screen_snapshot(p,config())['shortlist'][0]['symbol']=='AAA/USDT'


def test_quote_volume_missing_is_not_ccxt_derived_and_failures_close():
    class Fake:
        precisionMode=4
        closed=False
        async def load_markets(self):return packet()['markets']
        async def spotPublicGetDefaultSymbols(self):return dict(data=['AAAUSDT'])
        async def fetch_tickers(self,params):return {'AAA/USDT':dict(quoteVolume=100000.,info=dict(volume='1000',lastPrice='100'))}
        async def spotPublicGetTickerBookTicker(self):return [dict(symbol='AAAUSDT',bidPrice='99.95',askPrice='100.05')]
        async def close(self):self.closed=True
    client=Fake();p=asyncio.run(cli.collect_public_once(client,config()))
    assert client.closed and p['tickers']['AAA/USDT']['quoteVolume'] is None
    assert s.screen_snapshot(p,config())['markets'][0]['gates']['quote_volume']['status']=='UNAVAILABLE'
    client=Fake();client.spotPublicGetDefaultSymbols=AsyncMock(side_effect=TimeoutError)
    p=asyncio.run(cli.collect_public_once(client,config()))
    assert client.closed and p['api_symbols'] is None
    assert s.screen_snapshot(p,config())['status']=='INCOMPLETE'


def test_offline_cli_does_not_create_client_and_preserves_output(tmp_path):
    fixture=tmp_path/'fixture.json';fixture.write_text(cli.canonical(packet()),encoding='utf-8')
    out=tmp_path/'result'
    with patch.object(cli,'create_public_client',side_effect=AssertionError('network factory forbidden')):
        assert cli.main(['--config',str(HERE/'screening_config.json'),'--fixture',str(fixture),'--output',str(out)])==0
    saved=json.loads((out/'screening.json').read_text())
    assert saved['provenance']['mode']=='SYNTHETIC_FIXTURE'
    assert all(saved[k]=='UNAVAILABLE' for k in ('economic_ranking','fill_frequency','net_pnl'))
    assert (out/'shortlist.csv').read_text().splitlines()[0].startswith('rank,symbol,mid')
    with pytest.raises(SystemExit):cli.main(['--config',str(HERE/'screening_config.json'),'--fixture',str(fixture),'--output',str(out)])


def test_live_adapter_distinguishes_missing_active_status_from_inactive():
    class Fake:
        precisionMode=4
        async def load_markets(self):
            value=market();value['active']=False
            if self.status is not None:value['info'].update(status=self.status,isSpotTradingAllowed=True)
            return {'AAA/USDT':value}
        async def spotPublicGetDefaultSymbols(self):return dict(data=['AAAUSDT'])
        async def fetch_tickers(self,params):return {'AAA/USDT':dict(info=dict(quoteVolume='100000'))}
        async def spotPublicGetTickerBookTicker(self):return [dict(symbol='AAAUSDT',bidPrice='99.95',askPrice='100.05')]
        async def close(self):pass
    for status,expected in ((None,'UNAVAILABLE'),('2','FAIL')):
        client=Fake();client.status=status
        p=asyncio.run(cli.collect_public_once(client,config()))
        assert s.screen_snapshot(p,config())['markets'][0]['gates']['active']['status']==expected
