"""Pure snapshot diagnostics using the existing Selector, Quote Engine and normalizer."""
from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal as D, InvalidOperation
import math

from market_data.market_files.market_state import MarketState
from oms.oms_files.order_normalizer import ExecutionConstraints, normalize_quote_decision, quantize_amount_down
from pair_selection.selector_files.market_universe_updated import (
    filter_gate0, minimum_order_notional, is_budget_compatible, prescreen_market_making_candidates, filter_budget_compatible,
)
from quote_engine.quote_files.quote_engine import (
    QuoteConfig, InstrumentConstraints, calculate_market_geometry, build_quote_ladder,
    generate_quotes, quantize_price,
)

REFERENCE_QUOTE=dict(num_levels=3,bid_k=2.,ask_k=2.,bid_step=2.,ask_step=2.,
    bid_target_notional=300.,ask_target_notional=300.,bid_size_decay=1.,ask_size_decay=1.,min_spread_bps=0.)
CONFIG_KEYS={'schema','exchange','market_type','quote_currency','min_quote_volume_usdt','min_spread_bps',
 'max_spread_bps','shortlist_count','venue_check_budget_usdt','request_timeout_ms','total_timeout_seconds',
 'strategy','inventory_skew_k','volatility_config','sizing_config'}
GATES=('spot_usdt','active','api_enabled','limit_maker','valid_top','quote_volume','spread_min','spread_max','venue_budget')


def number(value):
    if isinstance(value,bool) or value is None or not isinstance(value,(int,float,str,D)):
        return None
    try:
        parsed=D(str(value))
        return parsed if parsed.is_finite() and math.isfinite(float(parsed)) else None
    except (InvalidOperation,ValueError,OverflowError):
        return None


def validate_config(config):
    if not isinstance(config,dict) or set(config)!=CONFIG_KEYS:
        raise ValueError('Explicit ER05-E1 config fields required; unknown fields are refused')
    if (config['schema'],config['exchange'],config['market_type'],config['quote_currency'])!=('ER05_E1_V1','mexc','spot','USDT'):
        raise ValueError('Only the explicit MEXC spot USDT preparation is supported')
    for name in ('min_quote_volume_usdt','min_spread_bps','max_spread_bps','venue_check_budget_usdt'):
        value=number(config[name])
        if value is None or value<0:raise ValueError(f'{name} must be finite nonnegative')
    if number(config['min_spread_bps'])>number(config['max_spread_bps']):raise ValueError('spread range reversed')
    for name in ('shortlist_count','request_timeout_ms','total_timeout_seconds'):
        if type(config[name]) is not int or config[name]<=0:raise ValueError(f'{name} must be a positive integer')
    if config['strategy']!=REFERENCE_QUOTE or any(isinstance(v,bool) for v in config['strategy'].values()):
        raise ValueError('ER05-D3 reference strategy must remain unchanged')
    if config['inventory_skew_k']!=0 or isinstance(config['inventory_skew_k'],bool) or config['volatility_config'] is not None or config['sizing_config'] is not None:
        raise ValueError('No optional strategy adaptations in this preparation')
    QuoteConfig(**config['strategy'])
    return config


def gate(status,reason,value=None):
    return dict(status=status,reason=reason,observed=None if value is None else str(value))


def bool_gate(value,reason):
    return gate('UNAVAILABLE',reason+'_missing') if type(value) is not bool else gate('PASS' if value else 'FAIL',reason,value)


def venue_constraints(market,precision_mode):
    precision=market.get('precision') or {};limits=market.get('limits') or {}
    if not isinstance(precision,Mapping) or not isinstance(limits,Mapping):raise ValueError('venue_metadata_shape')
    values={name:number(precision.get(name)) for name in ('price','amount')}
    if precision_mode in ('DECIMAL_PLACES',2):
        for name,value in values.items():
            if value is None or value<0 or value!=int(value) or value>300:raise ValueError('decimal_places_unavailable')
            values[name]=D(1).scaleb(-int(value))
    elif precision_mode not in ('TICK_SIZE',4):
        raise ValueError('precision_mode_unavailable_or_unsupported')
    minimum_amount=number((limits.get('amount') or {}).get('min'))
    minimum_cost=number((limits.get('cost') or {}).get('min'))
    if any(v is None or v<=0 for v in values.values()) or minimum_amount is None or minimum_cost is None:
        raise ValueError('venue_grid_or_minimum_unavailable')
    if minimum_amount<0 or minimum_cost<0:raise ValueError('venue_minimum_invalid')
    instrument=InstrumentConstraints(float(values['price']),float(minimum_cost))
    return ExecutionConstraints(instrument,float(values['amount']),float(minimum_amount))


def geometry(symbol,market,ticker,precision_mode,config):
    """Unfunded two-sided reference, not a trading decision or fill simulation."""
    constraints=venue_constraints(market,precision_mode)
    bid,ask=float(number(ticker['bid'])),float(number(ticker['ask']))
    mid,spread,half=calculate_market_geometry(bid,ask)
    quote_config=QuoteConfig(**config['strategy'])
    raw_bids,raw_asks=build_quote_ladder(mid,half,quote_config)
    state=MarketState(symbol,0,None,None,None,None,None,None,bid,ask,None,None,None,None,None,None)
    decision=generate_quotes(state,quote_config,constraints.quote_constraints)
    desired=normalize_quote_decision(decision,constraints)
    final={(o.side,o.price):o for o in desired.orders}
    surviving={(o.side,o.price):o for o in decision.bids+decision.asks}
    groups={};raw=[]
    tick=constraints.quote_constraints.tick_size
    for level in raw_bids+raw_asks:
        price=quantize_price(level.price,tick,level.side)
        key=(level.side,price);groups.setdefault(key,[]).append(level.level)
        raw.append(dict(side=level.side,level=level.level,theoretical_price=level.price,
            theoretical_notional_usdt=level.notional,theoretical_mid_distance_bps=level.distance_bps,
            theoretical_touch_distance_quote=bid-level.price if level.side=='BID' else level.price-ask,
            quantized_price=price,quantized_mid_distance_bps=abs(price-mid)*10000/mid,
            quantized_touch_distance_quote=bid-price if level.side=='BID' else price-ask,
            quantized_touch_distance_ticks=(bid-price if level.side=='BID' else price-ask)/tick,
            status='PASS' if key in final else 'FAIL',
            reason='included_in_normalized_order' if key in final else decision.reason if not decision.should_quote
                   else 'below_minimum_notional' if key not in surviving else 'amount_or_actual_notional_below_minimum'))
    orders=[]
    for level in decision.bids+decision.asks:
        key=(level.side,level.price);order=final.get(key)
        quantity=quantize_amount_down(level.notional/level.price,constraints.amount_step)
        actual=quantity*level.price
        orders.append(dict(side=level.side,price=level.price,source_levels=groups[key],notional_target_usdt=level.notional,
            raw_quantity=level.notional/level.price,quantity=quantity,actual_notional_usdt=actual,
            status='PASS' if order is not None else 'FAIL',
            reason='minima_and_grid_compatible' if order is not None else
                   'zero_after_amount_floor' if quantity<=0 else
                   'below_minimum_amount' if quantity<constraints.minimum_amount else 'below_actual_minimum_notional'))
    total=len(desired.orders)
    return dict(status='PASS' if total==2*quote_config.num_levels else 'PARTIAL' if total else 'FAIL',
        basis='unfunded_two_sided_reference_minima_and_grid_only',
        inventory_and_funding='UNAVAILABLE',volatility='UNAVAILABLE',depth='UNAVAILABLE',
        mid=mid,spread_bps=spread,spread_ticks=(ask-bid)/tick,constraints=asdict(constraints),
        quote_reason=decision.reason,theoretical_levels=raw,
        coincident_levels=[dict(side=side,price=price,source_levels=levels) for (side,price),levels in groups.items() if len(levels)>1],
        normalized_orders=orders,desired_order_count=total,
        desired_order_count_by_side={side:sum(o.side==side for o in desired.orders) for side in ('BID','ASK')})


def screen_snapshot(packet,config):
    validate_config(config)
    if not isinstance(packet,Mapping) or type(packet.get('observed_at_utc')) is not str:
        raise ValueError('A snapshot mapping with an explicit UTC observation timestamp is required')
    observed=datetime.fromisoformat(packet['observed_at_utc'].replace('Z','+00:00'))
    if observed.utcoffset() is None or observed.utcoffset().total_seconds()!=0:raise ValueError('UTC observation timestamp required')
    markets=packet.get('markets')
    tickers=packet.get('tickers') or {}
    api_symbols=packet.get('api_symbols')
    if markets is not None and not isinstance(markets,Mapping):raise ValueError('markets must be a mapping or unavailable')
    if not isinstance(tickers,Mapping):raise ValueError('tickers must be a mapping or unavailable')
    if api_symbols is not None and (not isinstance(api_symbols,(list,tuple,set)) or any(type(s) is not str for s in api_symbols)):
        raise ValueError('API symbols must be strings or unavailable')
    api_set=set(api_symbols or ())
    records=[];passed={};usable_tickers={};gate0_inputs={}
    for symbol,raw_market in sorted((markets or {}).items()):
        market=raw_market if isinstance(raw_market,Mapping) else {}
        ticker=tickers.get(symbol);ticker=ticker if isinstance(ticker,Mapping) else {}
        gates={}
        spot=market.get('spot');quote=market.get('quote')
        gates['spot_usdt']=gate('UNAVAILABLE' if type(spot) is not bool or type(quote) is not str else
            'PASS' if spot and quote=='USDT' else 'FAIL','requires_spot_usdt')
        gates['active']=bool_gate(market.get('active'),'requires_active')
        identity=market.get('id')
        gates['api_enabled']=gate('UNAVAILABLE' if api_symbols is None or type(identity) is not str else
            'PASS' if identity in api_set else 'FAIL','requires_api_enabled')
        info=market.get('info');types=info.get('orderTypes') if isinstance(info,Mapping) else None
        gates['limit_maker']=gate('UNAVAILABLE' if not isinstance(types,list) or any(type(t) is not str for t in types)
            else 'PASS' if 'LIMIT_MAKER' in types else 'FAIL','requires_limit_maker_metadata')
        bid,ask,volume=(number(ticker.get(key)) for key in ('bid','ask','quoteVolume'))
        valid=bid is not None and ask is not None and 0<bid<ask
        gates['valid_top']=gate('UNAVAILABLE' if bid is None or ask is None else 'PASS' if valid else 'FAIL','requires_positive_uncrossed_top')
        gates['quote_volume']=gate('UNAVAILABLE' if volume is None else 'PASS' if volume>=number(config['min_quote_volume_usdt']) else 'FAIL','min_24h_quote_volume',volume)
        # Exact snapshot bounds avoid the floating cancellation at precisely 3 bps.
        mid=(bid+ask)/2 if valid else None
        spread=(ask-bid)*10000/mid if valid else None
        for name,minimum in (('spread_min',True),('spread_max',False)):
            threshold=number(config['min_spread_bps' if minimum else 'max_spread_bps'])
            passes=spread is not None and (spread>=threshold if minimum else spread<=threshold)
            gates[name]=gate('UNAVAILABLE' if spread is None else 'PASS' if passes else 'FAIL',name,spread)
        limits=market.get('limits')
        minimum=None
        try:
            if valid and isinstance(limits,Mapping):minimum=minimum_order_notional(market,float(mid))
            funded=minimum is not None and is_budget_compatible(market,float(mid),float(config['venue_check_budget_usdt']))
            gates['venue_budget']=gate('UNAVAILABLE' if minimum is None else 'PASS' if funded else 'FAIL','minimum_only_budget_check',minimum)
        except (TypeError,ValueError,AttributeError,OverflowError):
            gates['venue_budget']=gate('UNAVAILABLE','invalid_minimum_metadata')
        accepted=all(gates[name]['status']=='PASS' for name in GATES)
        geo=dict(status='UNAVAILABLE',reason='snapshot_gates_not_passed',inventory_and_funding='UNAVAILABLE')
        if accepted:
            try:geo=geometry(symbol,market,ticker,packet.get('precision_mode'),config)
            except (ValueError,TypeError,AttributeError,ArithmeticError,OverflowError) as error:
                geo=dict(status='UNAVAILABLE',reason=str(error) if isinstance(error,ValueError) else type(error).__name__,inventory_and_funding='UNAVAILABLE')
            passed[symbol]=market
        if valid and volume is not None:
            usable_tickers[symbol]=dict(bid=float(bid),ask=float(ask),quoteVolume=float(volume))
        if all(gates[name]['status']=='PASS' for name in GATES[:4]):gate0_inputs[symbol]=market
        two_sided=geo['status'] in ('PASS','PARTIAL') and all(geo.get('desired_order_count_by_side',{}).get(side,0)>0 for side in ('BID','ASK'))
        gates['strategy_geometry']=gate('PASS' if two_sided else 'FAIL' if geo['status'] in ('FAIL','PARTIAL') else 'UNAVAILABLE',
                                       'requires_known_executable_reference_levels_on_both_sides')
        records.append(dict(symbol=symbol,market_id=identity,gates=gates,snapshot_eligible=accepted,strategy_eligible=accepted and two_sided,
            mid=None if mid is None else str(mid),spread_bps=None if spread is None else str(spread),
            quote_volume_usdt=None if volume is None else str(volume),volume_window_close_ms=ticker.get('timestamp'),
            top_exchange_timestamp_ms=ticker.get('top_timestamp'),geometry=geo,
            exclusions=[dict(gate=name,**gates[name]) for name in (*GATES,'strategy_geometry') if gates[name]['status']!='PASS'],
            temporal_ranking=dict(status='UNAVAILABLE',reason='snapshot_has_no_time_series')))
    # The existing gate/ordering helpers remain authorities; no economic score.
    verified,_=filter_gate0(gate0_inputs,api_set)
    assert set(verified)==set(gate0_inputs)
    ranked=prescreen_market_making_candidates(passed,usable_tickers,0.,0.,None)
    baseline_pool={r['symbol']:(markets or {})[r['symbol']] for r in records
                   if all(r['gates'][name]['status']=='PASS' for name in ('spot_usdt','active','api_enabled','limit_maker','valid_top','venue_budget'))}
    baseline=prescreen_market_making_candidates(baseline_pool,usable_tickers,float(config['min_quote_volume_usdt']),
              float(config['min_spread_bps']),float(config['max_spread_bps']))
    historical=prescreen_market_making_candidates(filter_budget_compatible(baseline_pool,usable_tickers,10.),
                                                 usable_tickers,20000.,3.,100.)
    by_symbol={r['symbol']:r for r in records}
    technical=[c for c in ranked if by_symbol[c['symbol']]['strategy_eligible']]
    shortlist=[dict(rank=i+1,**by_symbol[c['symbol']]) for i,c in enumerate(technical[:config['shortlist_count']])]
    counts={'total_markets':len(records)}
    remaining=records
    for name in GATES:
        remaining=[r for r in remaining if r['gates'][name]['status']=='PASS'];counts[name]=len(remaining)
    counts['strategy_geometry']=sum(r['strategy_eligible'] for r in remaining)
    counts['shortlist']=len(shortlist)
    return dict(schema='ER05_E1_SCREENING_V1',status='UNAVAILABLE' if markets is None else 'INCOMPLETE' if packet.get('errors') else 'COMPLETE',
        config=config,observed_at_utc=packet['observed_at_utc'],provenance=packet.get('provenance',{}),
        acquisition_errors=packet.get('errors',[]),counts=counts,markets=records,shortlist=shortlist,
        preliminary_ordering='existing_spread_desc_volume_desc_symbol_asc',
        baseline_order=[c['symbol'] for c in baseline],screen_order=[c['symbol'] for c in ranked],
        strategy_compatible_order=[c['symbol'] for c in technical],snapshot_shortlist=[c['symbol'] for c in ranked[:config['shortlist_count']]],
        baseline_shortlist=[c['symbol'] for c in baseline[:config['shortlist_count']]],
        historical_live_script_baseline=dict(budget_usdt=10,min_quote_volume_usdt=20000,min_spread_bps=3,max_spread_bps=100,
            order=[c['symbol'] for c in historical],shortlist=[c['symbol'] for c in historical[:20]]),
        ordering_change='same_sort; exact_decimal_threshold_bounds_and_explicit_two_sided_geometry_gate',
        economic_ranking='UNAVAILABLE',fill_frequency='UNAVAILABLE',net_pnl='UNAVAILABLE')
