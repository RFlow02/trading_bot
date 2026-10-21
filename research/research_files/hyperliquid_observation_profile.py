"""Versioned HL observations: interval depth, actual quotes, frozen 250ms joins.

This profile changes identification, never the seven thresholds or V2 inference.
Exact depth quantiles/replenishment stay unavailable on a truncated prefix.
"""
from dataclasses import asdict,replace
from fractions import Fraction

LEGACY_PROFILE='HL_EXACT_FULL_BAND_BBO_V1'
OBSERVATION_PROFILE='HL_FULL_PRECISION_MINIMUM_DEPTH_OBSERVED_QUOTES_V1'


def data_profile(plan):
    value=plan.get('data_profile',LEGACY_PROFILE)
    if value not in (LEGACY_PROFILE,OBSERVATION_PROFILE):raise ValueError('unsupported HL data profile')
    if value==OBSERVATION_PROFILE and plan['research_limits']['depth_band_bps']!=10:
        raise ValueError('minimum-depth profile requires original ten-bps band')
    fast=plan.get('l2_fast',False)
    if type(fast) is not bool or (fast and value!=OBSERVATION_PROFILE):raise ValueError('fast L2 requires explicit observation profile')
    return value


def profile_contract(plan):
    return dict(id=data_profile(plan),depth='EXACT_VISIBLE_LOWER_BOUND; UNKNOWN_UPPER_UNLESS_EXTERNAL_WITNESS',
        persistence='MIN_PER_SIDE_TIME_FRACTION_INTERVAL; OBSERVED_FRESH_INTERVALS; NO_TAIL',
        quotes='ACTUAL_BBO_AND_FULL_PRECISION_L2_TOUCH; RECEIPT_ORDER; NO_INTERPOLATION',
        entry_max_age_ms=250,markout_max_lag_ms=250,horizons_seconds=[1,5],
        feed=dict(type='l2Book',nSigFigs=None,fast=plan.get('l2_fast',False)),
        ranking='V2_COST_MARGIN_REGIME_CONCENTRATION_COVERAGE; V1_RANK_NOT_REQUIRED',
        research_freshness_ms=[plan['research_limits'][k] for k in ('ticker_ms','depth_ms','trade_ms')],
        paper_freshness_ms=plan['paper_config']['freshness_ms'])


def snapshot_bounds(event):return event.payload.bounds


def observed_quote_events(events,*,freshness_ms=8000):
    """Project actual full-precision L2 touches as quotes, never as BBO messages.

    Preserve recorded order/availability. Stale-source snapshots still supply
    their book, but cannot roll a newer quote backwards. Same source time with
    different touches invalidates the window. A duplicate never refreshes age.
    The caller must first authenticate recordings/full-precision feed provenance.
    """
    from types import SimpleNamespace
    from replay.replay_files.raw_market_models import RawRecordType as K,TickerData
    if type(freshness_ms) is not int or not 0<freshness_ms<=60000:raise ValueError('HL_QUOTE_FRESHNESS_REQUIRED')
    if len(events)>200000:raise ValueError('HL_QUOTE_PROJECTION_EVENT_BUDGET')
    seen={};latest={};out=[];last=-1
    for event in events:
        ns=event.timing.local_received_monotonic_ns
        if ns<last:raise ValueError('HL_QUOTE_RECEIPT_ROLLBACK')
        last=ns;p=event.payload;quote=None
        if event.record_type is K.MARKET_BOOK:
            out.append(event)
            quote=TickerData(p.bids[0][0],p.asks[0][0],p.bids[0][1],p.asks[0][1])
            origin='ACTUAL_FULL_PRECISION_L2_TOUCH'
        elif event.record_type is K.MARKET_TICKER:quote=p;origin='ACTUAL_BBO'
        else:out.append(event)
        if quote is None:continue
        if not 0<=event.timing.local_received_wall_clock_ms-event.timing.exchange_timestamp_ms<=freshness_ms:continue
        if not 0<quote.best_bid<quote.best_ask:raise ValueError('HL_QUOTE_PROJECTION_INVALID_TOUCH')
        coin=event.symbol;source=event.timing.exchange_timestamp_ms;key=(coin,source)
        terms=(quote.best_bid,quote.best_ask)
        if key in seen:
            if seen[key]!=terms:raise ValueError('HL_QUOTE_SAME_SOURCE_CONFLICT')
            continue
        seen[key]=terms
        if source<latest.get(coin,-1):continue
        latest[coin]=source
        out.append(SimpleNamespace(symbol=coin,record_type=K.MARKET_TICKER,timing=event.timing,
            payload=quote,quote_origin=origin,
            source_frame_ordinal=getattr(event,'source_frame_ordinal',None),
            source_event_ordinal=getattr(event,'source_event_ordinal',None)))
    return out


def depth_persistence_proof(samples,required,threshold):
    """For each observed interval L <= true band depth <= U (or U unknown).

    lower=time(L>=required)/observed_time, upper=1-time(U<required)/observed_time.
    Native two-sided statistic is min(side fractions), not their joint fraction.
    Unknown is neither zero depth nor a failing observation. Bounds are exact
    rationals through comparison; floats in the report are display values only.
    """
    required=Fraction(str(required));threshold=Fraction(str(threshold))
    if required<=0 or not 0<=threshold<=1:raise ValueError('positive depth and bounded persistence required')
    total=0;passed=dict(BID=0,ASK=0);failed=dict(BID=0,ASK=0)
    for a,b in zip(samples,samples[1:]):
        if b['monotonic_ns']<=a['monotonic_ns']:raise ValueError('depth sample clocks must increase')
        bounds=a.get('depth_bounds')
        if a['label']!='LIVE_VALID' or bounds is None:continue
        if b['monotonic_ns']-a['monotonic_ns']>2_000_000_000:continue
        until=min(b['monotonic_ns'],a['ticker_expiry_ns'],a['depth_expiry_ns'])
        dt=max(0,until-a['monotonic_ns'])
        total+=dt
        for side in ('BID','ASK'):
            row=bounds[side];lo=Fraction(row['lower_quote']);hi=None if row['upper_quote'] is None else Fraction(row['upper_quote'])
            if lo<0 or (hi is not None and hi<lo):raise ValueError('invalid depth interval')
            if lo>=required:passed[side]+=dt
            elif hi is not None and hi<required:failed[side]+=dt
    lower=min(Fraction(passed[s],total) for s in passed) if total else None
    upper=min(1-Fraction(failed[s],total) for s in failed) if total else None
    status=('UNAVAILABLE' if lower is None else 'PASS' if lower>=threshold else 'FAIL' if upper<threshold else 'UNAVAILABLE')
    return dict(status=status,required_depth_quote=str(required),observed_interval_ns=total,
        lower_fraction=None if lower is None else float(lower),upper_fraction=None if upper is None else float(upper),
        exact_fraction_bounds=None if lower is None else dict(lower=str(lower),upper=str(upper)),
        per_side={s:dict(certain_pass_ns=passed[s],certain_fail_ns=failed[s],unknown_ns=total-passed[s]-failed[s]) for s in passed})


def gate_evidence(profile,channel,config,*,required_depth=None):
    from pair_selection.selector_files.pair_selector import evaluate_hard_gates
    proof=depth_persistence_proof(channel['samples'],profile.required_depth if required_depth is None else required_depth,
        config.min_two_sided_depth_persistence)
    # Spread/volatility/post-fill fields retain native calculations. Availability
    # is fresh observed interval evidence, not a fabricated exact full-band sum.
    coverage=channel['simultaneous_coverage_lower_bound']
    p=replace(profile,coverage_ratio=coverage)
    gates=evaluate_hard_gates(p,config)
    result={k:asdict(v) for k,v in gates.items()}
    observed=proof['lower_fraction'] if proof['status']=='PASS' else proof['upper_fraction'] if proof['status']=='FAIL' else None
    result['two_sided_depth_persistence'].update(status=proof['status'],observed=observed,
        margin=None if observed is None else observed-config.min_two_sided_depth_persistence,
        proof=proof,measurement='CONSERVATIVE_INTERVAL_NOT_EXACT_DEPTH')
    return dict(profile=OBSERVATION_PROFILE,eligible=all(g['status']=='PASS' for g in result.values()),
        gate_results=result,depth_proof=proof,
        ranking_contract='V2_SEPARATE_ECONOMIC_QUALIFICATION; EXACT_V1_RANK_FEATURES_NOT_SYNTHESIZED')
