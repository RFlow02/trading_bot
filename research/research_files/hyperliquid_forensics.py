"""Offline observability profiles; these outputs have NO selection authority.

Inputs must first pass the native recorder/ResearchChannels integrity gates.
No interpolation, feed refresh, exchange-time sorting or inferred fills.
"""
from bisect import bisect_left
from collections import Counter,deque
import math
from replay.replay_files.raw_market_models import RawRecordType as K
from common.market_primitives import find_pre_trade_mid
from research.research_files.research_evidence import quote_valid

TRACE_PROFILE = 'HL_RECEIPT_MARKOUT_CAUSAL_TRACE_V1'
L2_BBO_PROFILE = 'HL_FULL_PRECISION_L2_DERIVED_BBO_DIAGNOSTIC_V1'


def observed_quotes(events, symbol, *, include_l2=False):
    """Actual observations only, in received order, with source and availability.

    L2 is full precision only (native ResearchChannels payload), never aggregated.
    Freshness is source-age AND receipt-age, independent of the 250ms match lag.
    """
    quotes = [];source_mids={};conflicted=set()
    for order, row in enumerate(events):
        if row.symbol != symbol:
            continue
        p, t = row.payload, row.timing
        if row.record_type is K.MARKET_TICKER and quote_valid(p):
            bid, ask, origin = p.best_bid, p.best_ask, 'ACTUAL_BBO'
        elif include_l2 and row.record_type is K.MARKET_BOOK:
            bid, ask, origin = p.bids[0][0], p.asks[0][0], 'ACTUAL_FULL_PRECISION_L2'
            if not 0 < bid < ask:
                raise ValueError('invalid L2 touch')
        else:
            continue
        mid=bid+(ask-bid)/2
        previous=source_mids.setdefault(t.exchange_timestamp_ms,mid)
        if previous!=mid:conflicted.add(t.exchange_timestamp_ms)
        quotes.append(dict(order=order, received_ns=t.local_received_monotonic_ns,
            received_wall_ms=t.local_received_wall_clock_ms, source_ms=t.exchange_timestamp_ms,
            mid=mid, origin=origin,conflict_with_prior_same_source=t.exchange_timestamp_ms in conflicted))
    return quotes


def trace_markouts(events, symbol, start_ns, end_ns, *, include_l2=False, freshness_ms=8000):
    """Per-proxy causes, including simultaneous entry/future failures.

    Integer nanoseconds provide an independent matching oracle for the frozen
    native float-seconds implementation. This diagnostic never alters that output.
    """
    if type(start_ns) is not int or type(end_ns) is not int or start_ns >= end_ns:
        raise ValueError('strict monotonic window required')
    if type(freshness_ms) is not int or freshness_ms <= 0:
        raise ValueError('positive freshness required')
    if len(events)>200000:raise ValueError('forensic event capacity exceeded')
    if any(a.timing.local_received_monotonic_ns > b.timing.local_received_monotonic_ns
           for a,b in zip(events, events[1:])):
        raise ValueError('receipt rollback; never sort it away')
    quotes=observed_quotes(events,symbol,include_l2=include_l2)
    usable=[q for q in quotes if 0 <= q['received_wall_ms']-q['source_ms'] <= freshness_ms]
    futures=[q for q in usable if start_ns <= q['received_ns'] <= end_ns]
    times=[q['received_ns'] for q in futures]
    rows=[];seen={};prior=deque(maxlen=1000);qi=0
    for order,event in enumerate(events):
        t,p=event.timing,event.payload
        ns=t.local_received_monotonic_ns
        if event.symbol != symbol or event.record_type is not K.MARKET_TRADE or not start_ns <= ns <= end_ns:
            continue
        identity=p.public_trade_id
        if identity is None:raise ValueError('trade identity required')
        terms=(t.exchange_timestamp_ms,p.side,p.price,p.quantity)
        if identity in seen:
            if seen[identity] != terms:raise ValueError('conflicting trade identity')
            continue
        seen[identity]=terms
        if p.side not in ('buy','sell') or not all(math.isfinite(v) and v>0 for v in (p.price,p.quantity)):
            raise ValueError('invalid proxy')
        if len(rows)+2>20000:raise ValueError('forensic outcome capacity exceeded')
        while qi<len(usable) and usable[qi]['order']<order:
            prior.append(usable[qi]);qi+=1
        history=[(q['source_ms'],q['mid']) for q in prior]
        entry,age=find_pre_trade_mid(history,t.exchange_timestamp_ms,250)
        strict_prior=[q for q in prior if q['source_ms']<t.exchange_timestamp_ms]
        nearest=max(strict_prior,key=lambda q:q['source_ms']) if strict_prior else None
        ambiguous=bool(nearest and any(q['source_ms']==nearest['source_ms'] and q['conflict_with_prior_same_source'] for q in prior))
        if ambiguous:
            entry=None;age=None;entry_reason='CONFLICTING_QUOTE_SOURCES_SAME_EXCHANGE_TIME'
        elif entry is not None:entry_reason='STRICT_PRETRADE_MID_OBSERVED'
        elif not prior:entry_reason='NO_PRIOR_RECEIVED_BBO'
        elif not any(q['source_ms'] < t.exchange_timestamp_ms for q in prior):
            entry_reason='NO_STRICTLY_EARLIER_SOURCE_BBO'
        else:entry_reason='STRICT_PRETRADE_BBO_OLDER_THAN_250MS'
        for horizon in (1,5):
            target=ns+horizon*1_000_000_000
            i=bisect_left(times,target)
            future=futures[i] if i<len(futures) else None
            lag=None if future is None else future['received_ns']-target
            if target > end_ns:reason='CENSORED_BY_FIXED_WINDOW_END'
            elif future is None:reason='NO_FUTURE_BBO_OBSERVED_IN_WINDOW'
            elif lag > 250_000_000:reason='FIRST_FUTURE_BBO_AFTER_250MS'
            elif future['conflict_with_prior_same_source']:reason='CONFLICTING_QUOTE_SOURCES_SAME_EXCHANGE_TIME'
            elif entry is None:reason=entry_reason
            else:reason='VALID_POST_FILL_PROXY'
            rows.append(dict(trade_id=identity, event_order=order, symbol=symbol,
                trade_source_ms=t.exchange_timestamp_ms,trade_received_ns=ns,
                trade_received_wall_ms=t.local_received_wall_clock_ms,
                side='BID' if p.side=='sell' else 'ASK',horizon_seconds=float(horizon),
                entry_mid=entry,entry_age_ms=age,entry_reason=entry_reason,
                nearest_strict_source_quote=nearest,last_received_quote=prior[-1] if prior else None,
                target_ns=target,first_future=future,future_lag_ns=lag,reason=reason,
                future_within_lag=bool(future is not None and lag<=250_000_000 and target<=end_ns)))
    return dict(profile=L2_BBO_PROFILE if include_l2 else TRACE_PROFILE,operational_use=False,
        statistical_qualification=False,symbol=symbol,rows=rows,
        counts=dict(Counter(r['reason'] for r in rows)))
