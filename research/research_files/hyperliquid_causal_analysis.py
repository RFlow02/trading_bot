"""Read-only historical reconstruction, never a native evidence credential."""
from pathlib import Path
from math import isclose

from common.research_encoding import digest
from orchestration.contracts import canonical_sha256
from pair_selection.selector_files.research_selector_v2 import summarize_side,evaluate_campaign
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window,_window_outputs
from research.research_files.hyperliquid_v2_plan import validate_plan,classify_hl,dynamic_tick,ResearchLimits
from research.research_files.hyperliquid_observation_profile import data_profile,OBSERVATION_PROFILE,observed_quote_events
from research.research_files.hyperliquid_causal_markouts import diagnose_markouts
from research.research_files.hyperliquid_v2_resources import bounded_json_size
from replay.replay_files.hyperliquid_recording import iter_recording
from research.research_files.hyperliquid_clock import modern,CampaignClockChain


def analyze_preserved_causal(root,plan,*,capture_source_manifest):
    validate_plan(plan)
    if (type(capture_source_manifest) is not dict or set(capture_source_manifest)!={'files','sha256'}
            or not capture_source_manifest['files'] or canonical_sha256(capture_source_manifest['files'])!=capture_source_manifest['sha256']):
        raise ValueError('CAUSAL_CAPTURE_SOURCE_MANIFEST_INTEGRITY')
    original=digest(plan);analysis_sources=code_manifest();limits=ResearchLimits(**plan['research_limits'])
    by_coin={i['coin']:[] for i in plan['instruments']};reports=[];anchors=[]
    chain=CampaignClockChain(plan)
    for window in plan['windows']:
        path=Path(root)/window['id']
        header,manifest,state,start,end,deadlines=_replay_window(path,plan,window,capture_source_manifest=capture_source_manifest)
        if not modern(plan) and anchors and anchors[0]!=header['clock_anchor']:raise ValueError('CAUSAL_CAMPAIGN_CLOCK_ANCHOR_CHANGED')
        if modern(plan):chain.accept(dict(id=window['id'],clock_evidence=state.clock_evidence))
        anchors.append(header['clock_anchor'])
        rows=_window_outputs(plan,window,header,manifest,state,start,end,deadlines)
        frames={};ordinal=0
        for record,(kind,payload) in enumerate(iter_recording(path,manifest),1):
            if kind!='frame':continue
            ordinal+=1
            frames[ordinal]=dict(record_id='event-'+str(record),wire_sha256=payload.get('wire_sha256'),
                channel=payload['channel'],bus_received_ms=payload['received_ms'],
                transport_received_ms=payload.get('source_received_ms'),processing_ms=payload.get('processing_ms'))
        events=observed_quote_events(state.events,freshness_ms=state.limits.ticker_ms) if data_profile(plan)==OBSERVATION_PROFILE else state.events
        diagnostics={}
        for coin,row in rows.items():
            diagnostic=diagnose_markouts(events,coin,start,end,clock_anchor=header['clock_anchor'],
                clock_domain=plan['clock_domain_id'],freshness_ms=state.limits.ticker_ms,
                trade_freshness_ms=state.limits.trade_ms,frame_provenance=frames)
            native=row['channel']['markouts']
            if len(native)!=len(diagnostic['rows']):raise ValueError('CAUSAL_NATIVE_PROXY_POPULATION_DIFFERS')
            for actual,observed in zip(native,diagnostic['rows']):
                a,b=actual['post_fill_bps'],observed['post_fill_bps']
                if (a is None)!=(b is None) or (a is not None and not isclose(a,b,rel_tol=0,abs_tol=1e-10)):
                    raise ValueError('CAUSAL_INDEPENDENT_JOIN_DIFFERS_FROM_NATIVE')
            diagnostics[coin]=diagnostic;by_coin[coin].append(row)
        reports.append(dict(window=window,recording_manifest=manifest,diagnostics=diagnostics))
    cells=[];shadow={}
    for coin,windows in by_coin.items():
        for side in ('BID','ASK'):
            for horizon in (1.,5.):
                traced=[r for w in reports for r in w['diagnostics'][coin]['rows'] if r['side']==side and r['horizon_seconds']==horizon]
                cells.append(dict(symbol=coin,side=side,horizon=horizon,raw_proxy_horizons=len(traced),
                    causes={reason:sum(r['reason']==reason for r in traced) for reason in reports[0]['diagnostics'][coin]['counts']},
                    statistics=summarize_side(windows,side,horizon)))
        shadow[coin]=evaluate_campaign(windows,plan,
            instrument_classifier=lambda market,admission:classify_hl(market,admission,plan['classification_registry']),
            price_tick=dynamic_tick,**(dict(native_gate_evidence=lambda w:w.get('v2_gate_evidence',{}))
                if data_profile(plan)==OBSERVATION_PROFILE else {}))
    result=dict(schema='STARK_HL_PRESERVED_CAUSAL_ANALYSIS_V1',capture_plan_sha256=original,
        capture_source_manifest=capture_source_manifest,analysis_source_manifest=analysis_sources,
        windows=reports,cells=cells,native_math_shadow=shadow,independent_integer_join='EXACT_WITHIN_1E_10_BPS',
        operational_use=False,selection_authority='NONE',native_plan_modified=False,native_samples_promoted=False,
        analysis_timing='POSTHOC_RESEARCH_NOT_CURRENT_NATIVE_CAPTURE',
        authorization='NO_REGISTRY_PORTFOLIO_RISK_OMS_OR_PAPER_AUTHORITY')
    if digest(plan)!=original:raise ValueError('CAUSAL_MUTATED_CAPTURE_PLAN')
    bounded_json_size(result,limits.max_evidence_mib*1024*1024)
    result['sha256']=digest(result)
    return result
