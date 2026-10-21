"""Versioned, receipt-causal missingness ledger. No admission authority or I/O.

The native entry estimand is strict SOURCE-before with source age <=250ms;
the future estimand is first RECEIVED quote at/after the local horizon, <=250ms.
These clocks are recorded separately. Equal source times never become prior.
"""
from bisect import bisect_left
from math import isfinite

from common.research_encoding import digest
from pair_selection.selector_files.pair_metrics_updated import post_fill_move_bps
from replay.replay_files.raw_market_models import RawRecordType as K
from research.research_files.research_evidence import quote_valid
from research.research_files.temporal_adapter import distribution

SCHEMA='STARK_HL_CAUSAL_MARKOUT_DIAGNOSTIC_V1'
CAUSES=('VALID','NO_PRECEDING_QUOTE','PRE_ENTRY_QUOTE_STALE','PRE_ENTRY_TIMESTAMP_AMBIGUOUS',
    'PRE_ENTRY_EVENT_UNAVAILABLE_AT_RECEIPT','FUTURE_QUOTE_ABSENT','FUTURE_QUOTE_OUTSIDE_250MS','WINDOW_END_CENSORED')


def diagnose_markouts(events,symbol,start_ns,end_ns,*,clock_anchor,clock_domain,
                      freshness_ms=8000,trade_freshness_ms=None,frame_provenance=None):
    """Independent integer join, with one exclusive cause and both failure axes.

    Native-compatible priority: censoring, future availability, then entry.
    Additional simultaneous obstacles are retained, never added to the totals.
    Input must already be authenticated/projected; provenance is descriptive.
    """
    if type(start_ns) is not int or type(end_ns) is not int or not 0<=start_ns<end_ns:
        raise ValueError('HL_CAUSAL_FIXED_WINDOW_REQUIRED')
    if not clock_domain or clock_anchor.get('clock_domain_id')!=clock_domain:
        raise ValueError('HL_CAUSAL_CLOCK_DOMAIN_DIFFERS')
    if type(freshness_ms) is not int or not 0<freshness_ms<=60000:raise ValueError('HL_CAUSAL_FRESHNESS_REQUIRED')
    trade_freshness_ms=freshness_ms if trade_freshness_ms is None else trade_freshness_ms
    if type(trade_freshness_ms) is not int or not 0<trade_freshness_ms<=60000:raise ValueError('HL_CAUSAL_TRADE_FRESHNESS_REQUIRED')
    if len(events)>200000:raise ValueError('HL_CAUSAL_EVENT_BUDGET')
    frames=frame_provenance or {};quotes=[];trades=[];seen_trades={};last_ns=-1
    duplicates=0;last_source=None;last_touch=None
    for order,event in enumerate(events):
        t,p=event.timing,event.payload;ns=t.local_received_monotonic_ns
        if ns<last_ns:raise ValueError('HL_CAUSAL_RECEIPT_ROLLBACK')
        last_ns=ns
        expected=clock_anchor['wall_ms']+(ns-clock_anchor['mono_ns'])//1000000
        if abs(t.local_received_wall_clock_ms-expected)>250:raise ValueError('HL_CAUSAL_RECEIPT_CLOCK_DOMAINS_DIVERGED')
        if event.symbol!=symbol or ns>end_ns:continue
        frame=getattr(event,'source_frame_ordinal',None)
        point=dict(order=order,received_ns=ns,received_wall_ms=t.local_received_wall_clock_ms,
            source_ms=t.exchange_timestamp_ms,frame_ordinal=frame,
            normalized_event_ordinal=getattr(event,'source_event_ordinal',None),
            capture_record=(frames.get(frame) if frame is not None else None))
        if event.record_type is K.MARKET_TICKER and quote_valid(p):
            touch=(p.best_bid,p.best_ask);source=t.exchange_timestamp_ms
            if last_source is not None and source<last_source:raise ValueError('HL_CAUSAL_SOURCE_ROLLBACK')
            if source==last_source:
                if touch!=last_touch:raise ValueError('HL_CAUSAL_SAME_SOURCE_CONFLICT')
                duplicates+=1;continue
            last_source,last_touch=source,touch
            if not 0<=t.local_received_wall_clock_ms-source<=freshness_ms:continue
            quotes.append(dict(point,mid=p.best_bid+(p.best_ask-p.best_bid)/2,
                origin=getattr(event,'quote_origin','ACTUAL_NORMALIZED_TICKER')))
        elif event.record_type is K.MARKET_TRADE and ns>=start_ns:
            if p.public_trade_id is None or p.side not in ('buy','sell') or not all(isfinite(v) and v>0 for v in (p.price,p.quantity)):
                raise ValueError('HL_CAUSAL_TRADE_IDENTITY_OR_TERMS_INVALID')
            terms=(t.exchange_timestamp_ms,p.side,p.price,p.quantity)
            if p.public_trade_id in seen_trades:
                if seen_trades[p.public_trade_id]!=terms:raise ValueError('HL_CAUSAL_CONFLICTING_TRADE')
                continue
            seen_trades[p.public_trade_id]=terms
            if not 0<=t.local_received_wall_clock_ms-t.exchange_timestamp_ms<=trade_freshness_ms:
                raise ValueError('HL_CAUSAL_TRADE_SOURCE_DOMAIN_OR_FRESHNESS')
            trades.append(dict(point,trade_id=p.public_trade_id,price=p.price,side='BID' if p.side=='sell' else 'ASK'))
    sources=[q['source_ms'] for q in quotes];orders=[q['order'] for q in quotes]
    futures=[q for q in quotes if q['received_ns']>=start_ns];times=[q['received_ns'] for q in futures]
    results=[];entry_ages=[];receipt_ages=[];lags=[]
    for trade in trades:
        available=bisect_left(orders,trade['order'])
        strict=bisect_left(sources,trade['source_ms'])
        i=min(available,strict)-1
        nearest=quotes[i] if i>=0 else None
        source_age=None if nearest is None else trade['source_ms']-nearest['source_ms']
        receipt_age=None if nearest is None else trade['received_ns']-nearest['received_ns']
        entry=nearest if nearest is not None and source_age<=250 else None
        same_source=(quotes[strict] if strict<available and sources[strict]==trade['source_ms'] else None)
        # A later received quote can explain absence, but never supply an entry.
        later=(quotes[strict-1] if strict>available and trade['source_ms']-quotes[strict-1]['source_ms']<=250 else None)
        entry_reason=('VALID' if entry is not None else 'PRE_ENTRY_QUOTE_STALE' if nearest is not None else
            'PRE_ENTRY_EVENT_UNAVAILABLE_AT_RECEIPT' if later is not None else
            'PRE_ENTRY_TIMESTAMP_AMBIGUOUS' if same_source is not None else 'NO_PRECEDING_QUOTE')
        if source_age is not None:entry_ages.append(source_age)
        if receipt_age is not None:receipt_ages.append(receipt_age/1000000)
        for horizon in (1,5):
            target=trade['received_ns']+horizon*1000000000
            j=bisect_left(times,target);future=futures[j] if j<len(futures) else None
            lag=None if future is None else future['received_ns']-target
            future_reason=('WINDOW_END_CENSORED' if target>end_ns else 'FUTURE_QUOTE_ABSENT' if future is None else
                'FUTURE_QUOTE_OUTSIDE_250MS' if lag>250000000 else 'VALID')
            reason=future_reason if future_reason!='VALID' else entry_reason
            if lag is not None and target<=end_ns:lags.append(lag/1000000)
            value=post_fill_move_bps(trade['price'],entry['mid'],future['mid'],trade['side']) if reason=='VALID' else None
            results.append(dict(trade=trade,side=trade['side'],horizon_seconds=float(horizon),target_ns=target,
                entry=entry,nearest_strict_source_quote=nearest,same_source_quote=same_source,
                later_received_strict_quote=later,entry_source_age_ms=source_age,entry_receipt_age_ns=receipt_age,
                entry_reason=entry_reason,first_future_quote=future,
                last_quote_before_target=futures[j-1] if j else None,future_lag_ns=lag,future_reason=future_reason,
                reason=reason,post_fill_bps=value,known_at_monotonic_ns=future['received_ns'] if reason=='VALID' else None))
    counts={reason:sum(r['reason']==reason for r in results) for reason in CAUSES}
    assert sum(counts.values())==len(results)
    conditional=[]
    for lo,hi in ((0,50),(50,100),(100,250),(250,500),(500,1000),(1000,None)):
        group=[r for r in results if r['entry_source_age_ms'] is not None and lo<=r['entry_source_age_ms']
               and (hi is None or r['entry_source_age_ms']<hi)]
        conditional.append(dict(source_age_ms=[lo,hi],proxy_horizon_count=len(group),
            valid=sum(r['reason']=='VALID' for r in group),future_available=sum(r['future_reason']=='VALID' for r in group)))
    report=dict(schema=SCHEMA,symbol=symbol,clock_domain=clock_domain,start_ns=start_ns,end_ns=end_ns,
        contract=dict(entry_clock='EXCHANGE_SOURCE_MS',entry_strict_before=True,entry_max_age_ms=250,
            horizon_clock='LOCAL_RECEIPT_MONOTONIC_NS',future_max_lag_ns=250000000,
            same_receipt_time_order='PRESERVED_INPUT_ORDINAL',cause_priority='WINDOW_END_THEN_FUTURE_THEN_ENTRY'),
        counts=counts,unique_trade_proxies=len(trades),proxy_horizon_results=len(results),duplicate_quotes_removed=duplicates,
        pre_entry_source_age_ms=distribution(entry_ages),pre_entry_receipt_age_ms=distribution(receipt_ages),
        future_lag_ms=distribution(lags),conditional_availability=conditional,rows=results,
        quote_cadence_ms=distribution([(b['received_ns']-a['received_ns'])/1000000 for a,b in zip(quotes,quotes[1:])]),
        operational_use=False,selection_authority='NONE',native_samples_replaced=False,
        interpretation='DESCRIPTIVE_CAUSAL_MISSINGNESS; PROXY_HORIZONS_ARE_DEPENDENT_NOT_EXECUTIONS')
    report['sha256']=digest(report)
    return report
