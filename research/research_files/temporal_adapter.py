"""Explicit normalized-record adapter and research-only V2 temporal statistics.

Native selection remains under its frozen contract. New estimands are never
substituted for legacy post-fill samples or promoted because coverage improves.
"""
from collections import Counter
from statistics import median,NormalDist
from math import sqrt,isfinite
import json
from common.temporal_config import TemporalConfig,ConfigurationBinding
from common.temporal_engine import ObservationEvent,TemporalObservationEngine
from common.research_encoding import digest
from replay.replay_files.raw_market_models import RawRecordType as K,StreamEventType as S


def normalized_observations(records,*,venue,clock_domain):
    """ReceiveTiming writer dequeue is NOT business processing availability."""
    for ordinal,row in enumerate(records):
        if row.record_type is K.STREAM_EVENT:
            event=row.payload.event
            kind=('DISCONNECTED' if event in (S.STREAM_FAILURE,S.STREAM_STOP) else
                  'CONNECTED' if event is S.STREAM_START else 'GAP' if event is S.DATA_INVALID_GAP else None)
            if kind is None and getattr(row.payload,'book_validity',None) in ('INVALID','FAIL_STOP','RESEEDING'):kind='GAP'
            if kind is not None:
                yield ObservationEvent(venue,row.symbol,'NORMALIZED_TOP_OF_BOOK','health:'+str(ordinal),kind,
                    row.payload.observed_monotonic_ns,clock_domain,origin='NORMALIZED_STREAM_HEALTH')
            continue
        if row.record_type not in (K.MARKET_TICKER,K.MARKET_TRADE):continue
        timing=row.timing;p=row.payload
        if type(timing.exchange_timestamp_ms) is not int:raise ValueError('TEMPORAL_SOURCE_TIMESTAMP_UNAVAILABLE')
        common=dict(venue=venue,instrument=row.symbol,channel='NORMALIZED_TOP_OF_BOOK',
            received_ns=timing.local_received_monotonic_ns,clock_domain=clock_domain,
            source_ns=timing.exchange_timestamp_ms*1000000,
            received_wall_ns=timing.local_received_wall_clock_ms*1000000,
            processing_ns=getattr(row,'processing_monotonic_ns',None))
        if row.record_type is K.MARKET_TICKER:
            yield ObservationEvent(**common,kind='QUOTE',identity='quote:'+json.dumps(
                [timing.exchange_timestamp_ms,p.best_bid,p.best_ask],separators=(',',':')),
                bid=p.best_bid,ask=p.best_ask,origin=getattr(row,'quote_origin','ACTUAL_NORMALIZED_TICKER'))
        else:
            if p.public_trade_id is None:raise ValueError('TEMPORAL_REFERENCE_IDENTITY_UNAVAILABLE')
            yield ObservationEvent(**common,kind='REFERENCE',identity='trade:'+json.dumps(p.public_trade_id,separators=(',',':')),
                price=p.price,side='BID' if p.side=='sell' else 'ASK' if p.side=='buy' else 'INVALID',origin='PUBLIC_TRADE_PROXY_NOT_OWN_FILL')


def analyze_records(records,config,*,venue,clock_domain,start_ns,end_ns,source_manifest_sha256,paper_config,instruments=None):
    if not isinstance(config,TemporalConfig):config=TemporalConfig.from_payload(config)
    instruments=tuple(sorted({r.symbol for r in records})) if instruments is None else instruments
    binding=ConfigurationBinding(config,venue,instruments,source_manifest_sha256,
        digest(dict(policy=paper_config['policy'],configuration=paper_config['selector'])),
        digest(dict(operational_configuration=paper_config,domain='RISK_CONFIG_NOT_OVERRIDDEN')),
        digest(dict(execution_configuration=paper_config,domain='EXECUTION_CONFIG_NOT_OVERRIDDEN')))
    report=TemporalObservationEngine(config).run(normalized_observations(records,venue=venue,clock_domain=clock_domain),
        start_ns=start_ns,end_ns=end_ns)
    return dict(schema='STARK_TEMPORAL_V2_ADAPTER_V1',binding=binding.payload(),binding_sha256=binding.sha256,
        report=report,selection_authority='NONE_REQUIRES_SEPARATE_ESTIMAND_QUALIFICATION',
        operational_use=False,legacy_samples_replaced=False)


def distribution(values):
    ordered=sorted(values)
    return dict(count=len(ordered),minimum=ordered[0] if ordered else None,maximum=ordered[-1] if ordered else None,
        median=median(ordered) if ordered else None,
        p95=ordered[max(0,(95*len(ordered)+99)//100-1)] if ordered else None)


def evaluate_temporal_campaign(windows,plan):
    """Same block-median/IID machinery, explicit new family and estimand.

    This is a separate research shadow, never a qualified operational ranking.
    """
    from pair_selection.selector_files.research_selector_v2 import (
        median_interval,adjacent_block_pairs,pair_correlation,INDEPENDENCE,MISSINGNESS)
    config=TemporalConfig.from_payload(plan['temporal_config']);stats=config.statistics
    reports=[];failures=[]
    domain=None;identity=None
    expected={w['id']:w for w in plan['windows']}
    if len(expected)!=len(plan['windows']) or len({w['id'] for w in windows})!=len(windows):raise ValueError('TEMPORAL_DUPLICATE_WINDOW')
    prior_end=None
    for w in windows:
        if w['id'] not in expected or w['regime']!=expected[w['id']]['regime']:raise ValueError('TEMPORAL_WINDOW_DESIGN_DIFFERS')
        if w.get('start_ns') is not None:
            if type(w['start_ns']) is not int or type(w.get('end_ns')) is not int or w['end_ns']<=w['start_ns'] or (prior_end is not None and w['start_ns']<=prior_end):
                raise ValueError('TEMPORAL_OVERLAPPING_OR_UNORDERED_WINDOWS')
            prior_end=w['end_ns']
        if w.get('acquisition_status')!='COMPLETE':failures.append(w['id']);continue
        temporal=w.get('temporal_evidence')
        if not temporal or temporal.get('report',{}).get('configuration_sha256')!=config.sha256:
            failures.append(w.get('id'));continue
        report=temporal['report']
        if report.get('schema')!='STARK_TEMPORAL_REPORT_V1' or digest(report.get('configuration'))!=config.sha256:
            raise ValueError('TEMPORAL_EFFECTIVE_CONFIGURATION_DIFFERS')
        if report['clock_domain'] is None and report['input_event_count']==0 and not report['results']:
            failures.append(w['id']);continue
        if domain is not None and report['clock_domain']!=domain:raise ValueError('TEMPORAL_CAMPAIGN_CLOCK_DOMAIN_DIFFERS')
        domain=report['clock_domain']
        if report['start_ns']!=w['start_ns'] or report['end_ns']!=w['end_ns']:raise ValueError('TEMPORAL_WINDOW_BOUNDARY_DIFFERS')
        if any(r['estimand']!=config.estimand or r['configuration_sha256']!=config.sha256 for r in report['results']):
            raise ValueError('TEMPORAL_ESTIMAND_MIXTURE_REFUSED')
        references={};seen=set()
        for row in report['results']:
            pair=(row['venue'],row['instrument'],row['channel'])
            if identity is not None and pair!=identity:raise ValueError('TEMPORAL_STREAM_IDENTITY_MIXTURE')
            identity=pair
            key=(row['reference_id'],row['horizon_ns'])
            if key in seen:raise ValueError('TEMPORAL_DUPLICATE_STATISTICAL_SAMPLE')
            seen.add(key);references.setdefault(row['reference_id'],set()).add(row['horizon_ns'])
            if (row['horizon_ns'] not in config.horizons_ns or row['side'] not in ('BID','ASK')
                    or not w['start_ns']<=row['reference_received_ns']<=w['end_ns']
                    or row['target_ns']!=row['reference_received_ns']+row['horizon_ns']):
                raise ValueError('TEMPORAL_STATISTICAL_SAMPLE_CONTRACT_DIFFERS')
            if row['status']=='VALID' and (type(row['post_fill_bps']) not in (float,int) or not isfinite(row['post_fill_bps'])
                    or row['known_at_ns'] is None or not row['target_ns']<=row['known_at_ns']<=w['end_ns']):
                raise ValueError('TEMPORAL_VALID_SAMPLE_NOT_FINITE_OR_CAUSAL')
        if any(h!=set(config.horizons_ns) for h in references.values()):raise ValueError('TEMPORAL_HORIZON_POPULATION_DIFFERENT')
        reports.append((w,report))
    dimensions={};reasons=[];family_size=2*len(config.horizons_ns)
    z=NormalDist().inv_cdf(1-stats.family_alpha_num/stats.family_alpha_den/family_size)
    for side in ('BID','ASK'):
        dimensions[side]={}
        for horizon in config.horizons_ns:
            rows=[];blocks={};censored=0;by_regime={}
            for w,report in reports:
                for row in report['results']:
                    if row['side']!=side or row['horizon_ns']!=horizon:continue
                    if row['status']=='CENSORED':censored+=1;continue
                    rows.append(row)
                    if row['status']=='VALID' and row['post_fill_bps'] is not None:
                        key=(w['start_ns'],(row['reference_received_ns']-w['start_ns'])//stats.block_ns,w['id'])
                        blocks.setdefault(key,[]).append(row['post_fill_bps'])
                        by_regime.setdefault(w['regime'],[]).append(row['post_fill_bps'])
                if len(blocks)>stats.max_blocks:raise ValueError('TEMPORAL_STATISTICAL_BLOCK_BUDGET')
            valid=[r for r in rows if r['status']=='VALID'];missing=len(rows)-len(valid)
            medians=[median(v) for _,v in sorted(blocks.items())]
            interval=median_interval(medians)
            earlier,later,correction=adjacent_block_pairs(blocks)
            correlation=pair_correlation(earlier,later)
            correlation=None if correlation is None else correlation+correction
            bound=z/sqrt(len(earlier)) if earlier else None
            contradicted=bool(correlation is not None and bound is not None and len(blocks)>=stats.min_blocks and correlation>bound)
            sufficient=(len(blocks)>=stats.min_blocks and bool(rows)
                and missing*stats.missing_den<=len(rows)*stats.missing_num and interval.get('status')!='UNAVAILABLE')
            if not sufficient:reasons.append('STATISTICAL_INSUFFICIENCY:'+side+':'+str(horizon))
            if contradicted:reasons.append('BLOCK_INDEPENDENCE_CONTRADICTED:'+side+':'+str(horizon))
            lag_bands={};lower=-1
            for upper in (*stats.lag_bands_ns,None):
                selected=[r for r in rows if r['lag_ns'] is not None and r['lag_ns']>lower and (upper is None or r['lag_ns']<=upper)]
                lag_bands[str(lower+1)+':'+('INF' if upper is None else str(upper))]=dict(observed=len(selected),valid=sum(r['status']=='VALID' for r in selected))
                if upper is not None:lower=upper
            dimensions[side][str(horizon)]=dict(estimand=config.estimand,horizon_ns=horizon,raw_proxy_count=len(rows),
                valid_count=len(valid),missing_count=missing,censored_by_window_end=censored,
                missing_ratio=missing/len(rows) if rows else None,populated_blocks=len(blocks),
                block_ns=stats.block_ns,block_median_interval=interval,
                independence_falsification=dict(statistic=correlation,bound=bound,family_size=family_size,
                    family_alpha=stats.family_alpha_num/stats.family_alpha_den,contradicted=contradicted),
                lag_ns_all_observed=distribution([r['lag_ns'] for r in rows if r['lag_ns'] is not None]),
                lag_ns_valid=distribution([r['lag_ns'] for r in valid]),
                entry_age_ns=distribution([r['entry_age_ns'] for r in rows if r['entry_age_ns'] is not None]),
                effective_max_lag_ns=distribution([r['effective_max_lag_ns'] for r in rows if r['effective_max_lag_ns'] is not None]),
                lag_bands=lag_bands,reasons=dict(Counter(r['reason'] for r in rows)),
                regimes={k:dict(count=len(v),median_bps=median(v)) for k,v in by_regime.items()},
                effective_independent_n=None,missingness_bias='NOT_IDENTIFIABLE_FROM_OBSERVED_OUTCOMES')
    if failures:reasons.append('TEMPORAL_WINDOWS_MISSING_OR_CONFIG_DIFFERENT')
    if (len(windows)<3 or len({w.get('regime') for w in windows})<2
            or sorted(w.get('id') for w in windows)!=sorted(w['id'] for w in plan['windows'])):
        reasons.append('FIXED_WINDOW_OR_REGIME_DESIGN_INCOMPLETE')
    if plan.get('independent_blocks_assumption')!=INDEPENDENCE:reasons.append('INDEPENDENCE_UNQUALIFIED')
    if plan.get('missingness_assumption')!=MISSINGNESS:reasons.append('MISSINGNESS_UNQUALIFIED')
    if any(w.get('channel',{}).get('simultaneous_coverage_lower_bound',0) is None or
            w.get('channel',{}).get('simultaneous_coverage_lower_bound',0)*stats.coverage_den<stats.coverage_num for w in windows):
        reasons.append('ACQUISITION_CHANNEL_COVERAGE_INSUFFICIENT')
    return dict(schema='STARK_TEMPORAL_V2_SHADOW_V1',configuration_sha256=config.sha256,estimand=config.estimand,
        state='INSUFFICIENT_OR_UNQUALIFIED' if reasons else 'CONDITIONAL_RESEARCH_ONLY',reasons=sorted(set(reasons)),
        side_and_horizon=dimensions,operational_use=False,economic_edge='NOT_DEMONSTRATED',
        old_v2_formulas='REUSED_BLOCK_MEDIAN_INTERVAL_AND_ADJACENT_BLOCK_FALSIFICATION',
        interpretation='NEW_ESTIMAND_REQUIRES_INDEPENDENT_QUALIFICATION; MISSINGNESS_REDUCTION_IS_NOT_EDGE')
