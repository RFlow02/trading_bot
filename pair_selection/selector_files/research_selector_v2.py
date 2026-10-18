"""Pure, offline, conditional Research shadow contract. Never a trading selector.

Statistical design constants were frozen in PROTOCOL_V1. Block counts are NOT an
estimate of independent effective N. Intervals are conditional on the explicit
fixed-design assumptions and target the distribution of block medians.
"""
import copy
from dataclasses import asdict, replace
from math import comb, isfinite, sqrt
from statistics import median

from pair_selection.selector_files.discovery_features import concept_plates, tick_size
from research.research_files.research_recording import digest

SCHEMA = 'STARK_PAIR_SELECTOR_V2_RESEARCH_SHADOW_1'
CRYPTO_TAGS = frozenset({'Layer 1','Layer 2','DeFi','Ethereum Ecosystem','Solana Ecosystem',
                         'Meme','Infrastructure','Gaming','AI'})
PROPERTY_GATES = frozenset({'spread_mean_bps','spread_persistence_ratio',
                            'two_sided_depth_persistence','volatility_to_spread_ratio'})
INDEPENDENCE = 'PREREGISTERED_INDEPENDENT_REPRESENTATIVE_BLOCKS'
MISSINGNESS = 'PREREGISTERED_NONINFORMATIVE'


def classify_instrument(market, admission):
    from common.instrument import Instrument
    try:
        instrument = Instrument.from_market(market)
    except (ValueError,TypeError,KeyError):
        return dict(status='UNKNOWN',reason='INSTRUMENT_IDENTITY_UNAVAILABLE')
    if admission.get('status') != 'PASS' or admission.get('symbol') != instrument.symbol:
        return dict(status='EXCLUDED',reason='NATIVE_ADMISSION_NOT_PASS')
    plates = concept_plates(market)
    if plates is None or not plates:
        return dict(status='UNKNOWN',reason='VENUE_CATEGORY_MISSING_OR_EMPTY')
    if 'Tokenized Stocks' in plates:
        return dict(status='EXCLUDED',reason='UNSUPPORTED_TOKENIZED_STOCK',venue_tags=plates)
    if not set(plates) <= CRYPTO_TAGS:
        return dict(status='UNKNOWN',reason='AMBIGUOUS_OR_UNSUPPORTED_VENUE_TAGS',venue_tags=plates)
    return dict(status='VENUE_TAGGED_CRYPTO_RESEARCH',venue_tags=plates,
                classification_authority='VENUE_METADATA_CLAIM_NOT_INDEPENDENT_ASSET_VERIFICATION')


def median_interval(values):
    """Exact >=95% central order-statistic interval under independent continuous draws.

    For rank k: tail=P(Bin(n,.5)<k). Integer comparison 40*sum C(n,j)<=2**n
    avoids underflow. With ties coverage is conservative under the median model.
    """
    ordered = sorted(values)
    n = len(ordered)
    if not 1 <= n <= 4096:
        return dict(status='UNAVAILABLE',reason='block count outside [1,4096]')
    cumulative, rank, tail = 0, 0, 0
    for k in range(1,n//2+1):
        cumulative += comb(n,k-1)
        if 40*cumulative <= 1 << n:
            rank,tail = k,cumulative
        else:
            break
    if not rank:
        return dict(status='UNAVAILABLE',reason='no finite 95% median interval at this sample size')
    return dict(status='CONDITIONAL_IID_BLOCK_MEDIAN_INTERVAL',lower=ordered[rank-1],upper=ordered[n-rank],
                confidence_at_least=1-2*tail/(1 << n),order_rank=rank,
                estimand='MEDIAN_OF_BLOCK_MEDIANS_NOT_RAW_TRADE_MEDIAN')


def lag_one(values):
    if len(values) < 3: return None
    a,b = values[:-1],values[1:]
    ma,mb = sum(a)/len(a),sum(b)/len(b)
    va,vb = sum((x-ma)**2 for x in a),sum((x-mb)**2 for x in b)
    return sum((x-ma)*(y-mb) for x,y in zip(a,b))/sqrt(va*vb) if va and vb else None


def summarize_side(windows, side, horizon):
    blocks,all_values,by_window,by_regime,missing,total = {},[],{}, {},0,0
    for window in windows:
        values = []
        for row in window['channel']['markouts']:
            if row['side'] != side or row['horizon_seconds'] != horizon: continue
            total += 1
            value = row['post_fill_bps']
            if value is None:
                missing += 1
                continue
            if type(value) not in (int,float) or not isfinite(value):
                raise ValueError('nonfinite statistical input')
            fill_ns = round(row['fill_time']*1e9)
            if not window['start_ns'] <= fill_ns <= window['end_ns']:
                raise ValueError('fill outside declared window')
            if fill_ns+round(horizon*1e9) > window['end_ns']:
                raise ValueError('future horizon crosses window')
            key = (window['start_ns'],(fill_ns-window['start_ns'])//10_000_000_000,window['id'])
            blocks.setdefault(key,[]).append(value)
            values.append(value)
        by_window[window['id']] = dict(count=len(values),median_bps=median(values) if values else None)
        by_regime.setdefault(window['regime'],[]).extend(values)
        all_values.extend(values)
    block_values = [median(values) for _,values in sorted(blocks.items())]
    weights = [len(v) for v in blocks.values()]
    kish = sum(weights)**2/sum(w*w for w in weights) if weights else 0.
    ordered = sorted(all_values)
    trim = max(1,len(ordered)//20)
    sensitivity = sorted({min(len(block_values),n) for n in (6,10,20,50,len(block_values)) if n and block_values})
    return dict(raw_proxy_count=total,valid_count=len(all_values),missing_count=missing,
                missing_ratio=missing/total if total else 1.,temporal_block_seconds=10.,
                populated_blocks=len(block_values),effective_independent_n=None,
                effective_n_reason='NOT_IDENTIFIABLE_WITHOUT_A_VALIDATED_DEPENDENCE_MODEL',
                kish_block_occupancy=kish,lag_one_block_correlation=lag_one(block_values),
                raw_median_bps=median(all_values) if all_values else None,
                block_median_bps=median(block_values) if block_values else None,
                negative_ratio=sum(x<0 for x in all_values)/len(all_values) if all_values else None,
                block_median_interval=median_interval(block_values),
                leave_one_block_out_median_range=[median(sorted(block_values)[1:]),median(sorted(block_values)[:-1])]
                    if len(block_values)>1 else None,
                extreme_deletion_median_range=[median(ordered[:-trim]),median(ordered[trim:])]
                    if len(ordered)>trim else None,
                prefix_sensitivity=[dict(blocks=n,median_bps=median(block_values[:n]),interval=median_interval(block_values[:n]))
                                    for n in sensitivity],
                windows=by_window,regimes={r:dict(count=len(v),median_bps=median(v) if v else None)
                                         for r,v in sorted(by_regime.items())},
                missingness='UNIDENTIFIED_FROM_OBSERVED_OUTCOMES; NO_IMPUTATION')


def evaluate_campaign(windows, plan):
    """All planned windows, favorable or unfavorable, must be present once.

    Callers must build channel evidence from verified recordings; the CLI does so.
    This pure function cannot authenticate an operator's statistical assumptions.
    """
    expected = plan.get('windows',[])
    expected_ids = [w['id'] for w in expected]
    actual_ids = [w['id'] for w in windows]
    reasons = []
    if (len(expected_ids)<3 or len(set(expected_ids))!=len(expected_ids)
            or sorted(actual_ids)!=sorted(expected_ids) or len(set(actual_ids))!=len(actual_ids)):
        reasons.append('FIXED_WINDOW_DESIGN_INCOMPLETE_OR_DUPLICATED')
    declared = {w['id']:w['regime'] for w in expected}
    if len(set(declared.values())) < 2 or any(declared.get(w['id'])!=w['regime'] for w in windows):
        reasons.append('REGIME_DESIGN_INCOMPLETE')
    if not plan.get('preregistered'):
        reasons.append('PREREGISTRATION_NOT_DECLARED')
    if plan.get('independent_blocks_assumption') != INDEPENDENCE:
        reasons.append('BLOCK_INDEPENDENCE_UNQUALIFIED')
    if plan.get('missingness_assumption') != MISSINGNESS:
        reasons.append('MISSINGNESS_ASSUMPTION_UNQUALIFIED')
    known_clocks = all(type(w.get('start_ns')) is int and type(w.get('end_ns')) is int
                       and w['end_ns'] > w['start_ns'] for w in windows)
    if not known_clocks: reasons.append('WINDOW_CLOCK_UNAVAILABLE')
    ordered = sorted(windows,key=lambda w:w['start_ns']) if known_clocks else []
    if any(a['end_ns'] >= b['start_ns'] for a,b in zip(ordered,ordered[1:])):
        reasons.append('OVERLAPPING_WINDOWS_OR_CLOCK_DOMAIN_AMBIGUITY')
    if not plan.get('clock_domain_id'):
        reasons.append('CLOCK_DOMAIN_UNDECLARED')
    digests = [w['recording_sha256'] for w in windows]
    if len(set(digests)) != len(digests): reasons.append('REUSED_RECORDING_NOT_INDEPENDENT_WINDOW')
    if len({w['symbol'] for w in windows}) != 1: reasons.append('MIXED_INSTRUMENT_CAMPAIGN')
    invalid = any(w.get('data_status') != 'QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE' for w in windows)
    failed = any(w.get('acquisition_status') not in ('COMPLETE','PARTIAL') for w in windows)
    instruments = [classify_instrument(w['market'],w['admission']) for w in windows]
    if not instruments or any(i['status']=='UNKNOWN' for i in instruments): reasons.append('INSTRUMENT_CATEGORY_UNAVAILABLE')
    excluded = any(i['status']=='EXCLUDED' for i in instruments)
    if any(w['channel'].get('simultaneous_coverage_lower_bound',0) is None or
           w['channel'].get('simultaneous_coverage_lower_bound',0)<.8 for w in windows):
        reasons.append('CAUSAL_SIMULTANEOUS_COVERAGE_BELOW_80_PERCENT')
    stats = {side:{str(h):summarize_side(windows,side,h) for h in (1.,5.)} for side in ('BID','ASK')}
    for side, horizons in stats.items():
        for h, row in horizons.items():
            if row['populated_blocks'] < 20 or row['missing_ratio'] > .2:
                reasons.append('STATISTICAL_SUFFICIENCY:'+side+':'+h)
    native = [copy.deepcopy(w['v1_selector']) for w in windows]
    gates = [g for result in native for g in result.get('gate_results',{}).values()]
    if any(len(result.get('gate_results',{})) != 7 for result in native): reasons.append('SEVEN_V1_GATES_REQUIRED')
    if any(g['status']=='UNAVAILABLE' for g in gates): reasons.append('V1_UNAVAILABLE_PRESERVED')
    property_failure = any(g['name'] in PROPERTY_GATES and g['status']=='FAIL' for g in gates)
    native_pass = bool(native) and all(r.get('eligible') and r.get('rankable') and
                           all(g['status']=='PASS' for g in r.get('gate_results',{}).values()) for r in native)
    if invalid: state = 'DATA_INVALID'
    elif failed: state = 'ACQUISITION_FAILURE'
    elif excluded: state = 'OBSERVED_UNSUITABLE'
    elif reasons: state = 'BUDGET_EXHAUSTED' if plan.get('terminal_budget',False) else 'INSUFFICIENT_EVIDENCE'
    elif property_failure: state = 'OBSERVED_UNSUITABLE'
    elif native_pass: state = 'RESEARCH_CANDIDATE'
    else: state = 'INSUFFICIENT_EVIDENCE'
    return dict(schema=SCHEMA,state=state,operational_use=False,economic_status='NOT_DEMONSTRATED',
                plan_sha256=digest(plan),window_ids=actual_ids,
                dimensions=dict(instrument_eligibility=instruments,
                                data_quality=dict(status='DATA_INVALID' if invalid else 'VALID_NORMALIZED_EVIDENCE',
                                                  wire_continuity='NATIVE_PROVENANCE; NOT_REPROVED_FROM_NORMALIZED_BOOKS'),
                                statistical_sufficiency=dict(status='INSUFFICIENT_EVIDENCE' if reasons else 'CONDITIONAL_FIXED_DESIGN',
                                    reasons=sorted(set(reasons)),inference_scope='CONDITIONAL_ON_DECLARED_ASSUMPTIONS_NOT_EMPIRICALLY_VALIDATED',
                                    by_side_and_horizon=stats),
                                market_opportunity_research=dict(v1_property_gate_failure=property_failure,
                                    execution_model='UNAVAILABLE',queue_position='UNIDENTIFIED',fill_probability='UNIDENTIFIED',
                                    fees='UNAVAILABLE_UNVERIFIED_TIER',slippage='UNAVAILABLE',unwind_liquidity='UNIDENTIFIED',
                                    inventory_risk='NOT_ESTIMATED',spread_capture='NOT_ESTABLISHED',
                                    tick_sizes=[tick_size(w['market']) for w in windows])),
                v1_results=native,v1_results_sha256=digest(native),v1_modified=False,
                no_optional_stopping='FIXED_DESIGN_ONLY; ALL_WINDOWS_RETAINED; NO_ACQUISITION_CONTROLLER')


def ranking_sensitivity(profiles,config,epsilon=.001):
    from pair_selection.selector_files.pair_selector import select_pairs
    if type(epsilon) not in (int,float) or not isfinite(epsilon) or not 0 < epsilon < 1:
        raise ValueError('positive finite epsilon below one required')
    original = select_pairs(profiles,config)
    base = {r.symbol:r.rank for r in original}
    trials = []
    for sign in (-1,1):
        altered = []
        for i,p in enumerate(sorted(profiles,key=lambda p:p.symbol)):
            factor = 1+sign*epsilon*(1 if i%2 else -1)
            changes = {name:getattr(p,name)*factor for name in
                       ('spread_mean_bps','spread_p25_bps','spread_p50_bps','spread_p75_bps','spread_p90_bps')
                       if getattr(p,name) is not None}
            if p.volatility_to_spread_ratio is not None:
                changes['volatility_to_spread_ratio'] = p.volatility_to_spread_ratio/factor
            altered.append(replace(p,**changes))
        new = {r.symbol:r.rank for r in select_pairs(altered,config)}
        trials.append(dict(relative_spread_perturbation=sign*epsilon,ranks=new,
                           max_rank_displacement=max((abs(base[s]-new[s]) for s in base if base[s] and new[s]),default=0),
                           availability_changes=[s for s in base if (base[s] is None)!=(new[s] is None)]))
    return dict(baseline_ranks=base,trials=trials,
                interpretation='METRIC_LEVEL_COHORT_SENSITIVITY_NOT_A_RECONSTRUCTED_MARKET_OR_ECONOMIC_VALIDATION')
