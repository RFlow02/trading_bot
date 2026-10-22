"""Verified HL raw/checkpoint replay -> the unchanged native V2 statistics.

Every fixed window is retained. Incomplete, absent or invalid recordings cannot
qualify. Rebuilding is mandatory at the decision boundary; a Shadow JSON alone
is never an admission credential.
"""
from dataclasses import asdict
from pathlib import Path
from decimal import Decimal
from orchestration.hyperliquid_policy import ROOT,QUALIFICATION_SOURCES,CampaignConfig
from orchestration.contracts import source_manifest
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from replay.replay_files.raw_market_models import RawRecordType as K
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_identity,snapshot_depth,channel_expiry
from research.research_files.hyperliquid_v2_plan import validate_plan,classify_hl,dynamic_tick,ResearchLimits
from research.research_files.hyperliquid_v2_resources import check_rss,bounded_json_size
from common.research_encoding import digest
from common.source_clock import source_contract,RECEIPT_CAUSAL_CAPTURE,SourceTimeQualificationError
from research.research_files.research_evidence import replay_symbol
from pair_selection.selector_files.research_selector_v2 import evaluate_campaign
from pair_selection.selector_files.pair_selector import SelectorConfig,build_pair_profile,select_pairs
from pair_selection.selector_files import pair_metrics_updated as m
from research.research_files.hyperliquid_observation_profile import data_profile,OBSERVATION_PROFILE,snapshot_bounds,gate_evidence,observed_quote_events
from research.research_files.hyperliquid_clock import modern,HEADER_V2,HEADER_V3,WindowClock,CampaignClockChain,CHECKPOINT_EDGE_NS


def code_manifest():return source_manifest(ROOT,QUALIFICATION_SOURCES)


def profile_from_channels(events,channel,start,end,config,notional):
    tickers=[r for r in events if r.record_type is K.MARKET_TICKER and r.symbol==channel['symbol']]
    idx=0;last=None;spreads=[];bids=[];asks=[]
    for row in channel['samples']:
        ns=row['monotonic_ns'];t=ns/1e9
        while idx<len(tickers) and tickers[idx].timing.local_received_monotonic_ns<=ns:
            last=tickers[idx];idx+=1
        valid=row['label']=='LIVE_VALID'
        spreads.append((t,m.spread_bps(last.payload.best_bid,last.payload.best_ask) if valid else None))
        exact=valid and row['depth'] is not None
        bids.append((t,row['depth'][0] if exact else None));asks.append((t,row['depth'][1] if exact else None))
    mids=[(r.timing.local_received_monotonic_ns/1e9,(r.payload.best_bid+r.payload.best_ask)/2) for r in tickers]
    returns=m.fixed_horizon_returns(mids,1.,.25)
    vol=m.rolling_volatility(returns,5) if returns else []
    moves={s:{h:[] for h in (1.,5.)} for s in ('BID','ASK')};markouts={s:{h:[] for h in (1.,5.)} for s in moves}
    for row in channel['markouts']:
        for target,key in ((moves,'post_fill_bps'),(markouts,'gross_bps')):
            if row[key] is not None:target[row['side']][row['horizon_seconds']].append(row[key])
    return build_pair_profile(channel['symbol'],start/1e9,end/1e9,spreads,bids,asks,returns,vol,
        config.min_spread_mean_bps,notional,.1,[10.,100.],1.,5,2.,
        m.markout_profile(markouts['BID'],markouts['ASK']),m.markout_profile(moves['BID'],moves['ASK']))


def _replay_window(path,plan,window,*,capture_source_manifest):
    """Verified replay; callers explicitly identify the original capture sources.

    Operational build_window always requires the current manifest. Only the
    separate non-operational shadow may request preserved historical sources.
    """
    header,manifest=recording_info(path)
    expected_schemas=(HEADER_V2,HEADER_V3) if modern(plan) else ('STARK_HL_RESEARCH_WINDOW_V1',)
    if (header.get('schema') not in expected_schemas or header.get('plan_sha256')!=digest(plan)
            or header.get('window')!=window or header.get('code_manifest')!=capture_source_manifest
            or header.get('data_origin')!=plan['purpose']):
        raise ValueError('HL_RESEARCH_PLAN_SOURCE_OR_WINDOW_DIFFERS')
    start,end=header['start_ns'],header['end_ns']
    for coin in (i['coin'] for i in plan['instruments']):
        known=header.get('candles_known_at_wall_ms',{}).get(coin)
        if type(known) is not int or not plan['created_wall_ms']<=known<=window['start_wall_ms']:
            raise ValueError('HL_CANDLE_AVAILABILITY_UNQUALIFIED')
        if any(type(c.get('T')) is not int or c['T']>=known for c in header.get('candles',{}).get(coin,[])):
            raise ValueError('HL_CANDLE_LOOKAHEAD')
    anchor=header['clock_anchor']
    if (type(start) is not int or type(end) is not int or end-start!=(window['end_wall_ms']-window['start_wall_ms'])*1000000
            or anchor['clock_domain_id']!=plan['clock_domain_id']
            or start!=anchor['mono_ns']+(window['start_wall_ms']-anchor['wall_ms'])*1000000
            or anchor['wall_ms']<plan['created_wall_ms']):raise ValueError('HL_WINDOW_CLOCK_DOMAIN_DIFFERS')
    state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms']);seal=None;deadlines=[];last_checkpoint=None
    clock=WindowClock(plan,window,header) if modern(plan) else None
    check_rss(state.limits);record_count=0
    for kind,payload in iter_recording(path,manifest):
        record_count+=1
        if record_count%256==0:check_rss(state.limits)
        if seal is not None:raise ValueError('HL_RECORD_AFTER_WINDOW_SEAL')
        if clock is not None and kind in ('frame','checkpoint'):clock.accept(kind,payload)
        if kind=='frame':
            if plan['purpose']!='SYNTHETIC_TEST_ONLY' and 'wire_text' not in payload:raise ValueError('PUBLIC_RESEARCH_RAW_WIRE_REQUIRED')
            ns=payload['received_ms']*1000000
            if not start<=ns<=end:raise ValueError('HL_FRAME_OUTSIDE_FIXED_WINDOW')
            if abs(payload['received_wall_ms']-(anchor['wall_ms']+(ns-anchor['mono_ns'])//1000000))>250:
                raise ValueError('HL_RECEIPT_CLOCK_DOMAINS_DIVERGED')
            state.frame(payload)
        elif kind=='checkpoint':
            ns=payload['monotonic_ns'];wall=payload['wall_ms']
            if not start<=ns<=end or (last_checkpoint is not None and ns<=last_checkpoint):raise ValueError('HL_CHECKPOINT_ORDER_OR_WINDOW')
            if abs(wall-(anchor['wall_ms']+(ns-anchor['mono_ns'])//1000000))>250:raise ValueError('HL_CHECKPOINT_CLOCK_DOMAINS_DIVERGED')
            rows=state.checkpoint(ns,wall)
            if digest(rows)!=digest(payload['rows']):raise ValueError('HL_LIVE_OFFLINE_CHECKPOINT_DIFFERS')
            deadlines.append(ns);last_checkpoint=ns
        elif kind=='seal':seal=payload
        else:raise ValueError('HL_UNDECLARED_RESEARCH_RECORD')
    expected_seal=dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
            events=state.event_count,checkpoint_sha256=digest(state.checkpoints.summary()),**state.capture_fields())
    if clock is not None:
        if seal is None or type(seal.get('clock_seal')) is not dict:raise ValueError('HL_CLOCK_SEAL_REQUIRED')
        stored=seal['clock_seal']
        options=dict(finalized=stored.get('finalized_observation'),lifecycle=stored.get('lifecycle')) if clock.independent_end else {}
        verified=clock.finish(stored['end_observation'],**options)
        expected_seal['clock_seal']=verified
        state.clock_evidence=dict(descriptor=clock.descriptor,end_observation=verified['end_observation'])
        if clock.independent_end:state.clock_evidence['finalized_observation']=verified['finalized_observation']
    if seal!=expected_seal:
        raise ValueError('HL_WINDOW_SEAL_OR_COUNTS_DIFFERS')
    if (not deadlines or deadlines[0]-start>CHECKPOINT_EDGE_NS or end-deadlines[-1]>CHECKPOINT_EDGE_NS
            or any(b-a>2*state.limits.sample_ms*1000000 for a,b in zip(deadlines,deadlines[1:]))):
        raise ValueError('HL_CHECKPOINT_SCHEDULE_INCOMPLETE')
    return header,manifest,state,start,end,deadlines


def build_window(path,plan,window):
    header,manifest,state,start,end,deadlines=_replay_window(path,plan,window,capture_source_manifest=code_manifest())
    return _window_outputs(plan,window,header,manifest,state,start,end,deadlines)


def _window_outputs(plan,window,header,manifest,state,start,end,deadlines):
    """Native math shared with explicitly non-authoritative historical analysis.

    Admission still enters through build_window and requires CURRENT sources.
    A historical analysis must preserve its original manifest in a separate schema.
    """
    anchor=header['clock_anchor']
    cfg=CampaignConfig(**plan['paper_config']);selector=SelectorConfig(**cfg.selector)
    events=observed_quote_events(state.events,freshness_ms=state.limits.ticker_ms) if data_profile(plan)==OBSERVATION_PROFILE else state.events
    output={};profiles=[]
    for coin,instrument in sorted(state.instruments.items()):
        schedules={}
        for name,schedule in (('OBSERVED',deadlines),('500MS',range(start,end+1,500000000)),('200MS',range(start,end+1,200000000))):
            check_rss(state.limits)
            schedules[name]=replay_symbol(events,coin,start,end,schedule,state.limits.freshness,
                book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,markout_clock_ns=True,
                **(dict(book_bounds=snapshot_bounds) if data_profile(plan)==OBSERVATION_PROFILE else {}))
            schedules[name]['distinct_snapshots']=schedules[name].pop('distinct_book_nonces')
            schedules[name]['wire_continuity']='OBSERVED_CONNECTION_NO_WIRE_SEQUENCE_PROOF; GAP_FAIL_CLOSED'
        channel=schedules['OBSERVED']
        profile=profile_from_channels(events,channel,start,end,selector,float(Decimal(cfg.per_pair_quote)/10))
        profiles.append(profile);native=asdict(select_pairs([profile],selector)[0])
        mid=next((r['mid'] for r in reversed(channel['samples']) if r['mid'] is not None),None)
        output[coin]=dict(id=window['id'],regime=window['regime'],symbol=coin,start_ns=start,end_ns=end,
            recording_sha256=manifest['database_sha256'],data_status='QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE',
            acquisition_status='COMPLETE',channel=channel,schedules=schedules,profile=asdict(profile),
            market=dict(symbol=coin,instrument=instrument.payload(),mid=mid),
            admission=dict(status='PASS',symbol=coin),v1_selector=native,selector_config_sha256=digest(cfg.selector),
            clock_anchor=anchor,candles=header.get('candles',{}).get(coin,[]),known_at_wall_ms=window['end_wall_ms'],
            provenance=dict(checkpoints='EXACT_LIVE_OFFLINE_RECONCILIATION',raw_wire='HASH_AND_PAYLOAD_IF_PRESENT',
                snapshots='FULL_REPLACEMENT; FULL_BAND_OR_UNAVAILABLE',duplicates=state.duplicates,
                pre_window_trades_retained_raw_not_proxies=state.pre_window_trades))
        if data_profile(plan)==OBSERVATION_PROFILE:
            output[coin]['v2_gate_evidence']=gate_evidence(profile,channel,selector,required_depth=cfg.per_pair_quote)
            output[coin]['provenance']['snapshots']='FULL_PRECISION_INTERVAL_BOUNDS; EXACT_VALUES_REMAIN_SEPARATE'
            output[coin]['provenance']['quotes']=dict(profile=OBSERVATION_PROFILE,
                actual_bbo=sum(r.symbol==coin and getattr(r,'quote_origin',None)=='ACTUAL_BBO' for r in events),
                actual_l2_touch=sum(r.symbol==coin and getattr(r,'quote_origin',None)=='ACTUAL_FULL_PRECISION_L2_TOUCH' for r in events),
                max_entry_age_ms=250,max_future_lag_ms=250,unchanged_price_bridging=False)
        if modern(plan):output[coin]['clock_evidence']=state.clock_evidence
        if 'temporal_config' in plan:
            from research.research_files.temporal_adapter import analyze_records
            output[coin]['temporal_evidence']=analyze_records([r for r in events if r.symbol==coin],
                plan['temporal_config'],venue='HYPERLIQUID_SPOT_MAINNET_PUBLIC',clock_domain=plan['clock_domain_id'],
                start_ns=start,end_ns=end,source_manifest_sha256=header['code_manifest']['sha256'],
                paper_config=plan['paper_config'],instruments=(coin,))
    return output


def build_campaign(root,plan):
    preflight=validate_plan(plan);windows={i['coin']:[] for i in plan['instruments']};failures=[];anchors=[]
    chain=CampaignClockChain(plan)
    limits=ResearchLimits(**plan['research_limits']);evidence_bytes=0;check_rss(limits)
    for window in plan['windows']:
        source_veto={};raw_window={}
        try:
            if source_contract(plan)==RECEIPT_CAUSAL_CAPTURE:
                h,m,state,start,end,deadlines=_replay_window(Path(root)/window['id'],plan,window,capture_source_manifest=code_manifest())
                # A source-age veto must not erase an otherwise verified clock
                # bridge or prevent a later independently complete window's replay.
                chain.accept(dict(id=window['id'],clock_evidence=state.clock_evidence));anchors.append(h['clock_anchor'])
                raw_window=dict(start_ns=start,end_ns=end,recording_sha256=m['database_sha256'],acquisition_status='COMPLETE')
                rows=_window_outputs(plan,window,h,m,state,start,end,deadlines)
            else:
                rows=build_window(Path(root)/window['id'],plan,window)
                chain.accept(next(iter(rows.values())));anchors.append(next(iter(rows.values()))['clock_anchor'])
            evidence_bytes+=bounded_json_size(rows,limits.max_evidence_mib*1024*1024-evidence_bytes)
            check_rss(limits)
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError) as error:
            if isinstance(error,SourceTimeQualificationError):
                source_veto=dict(source_time_qualification=error.source_time_qualification,raw_capture_status='COMPLETE',**raw_window)
            failures.append(dict(window=window['id'],error=type(error).__name__+':'+str(error),**source_veto));rows={}
        for instrument in plan['instruments']:
            coin=instrument['coin']
            unavailable=dict(id=window['id'],regime=window['regime'],symbol=coin,
                start_ns=None,end_ns=None,data_status='UNAVAILABLE',acquisition_status='FAILED',
                recording_sha256='FAILED:'+window['id'],market=dict(instrument=instrument),admission=dict(status='REFUSED'))
            unavailable.update(source_veto);windows[coin].append(rows.get(coin,unavailable))
    if not modern(plan) and anchors and any(a!=anchors[0] for a in anchors):raise ValueError('HL_CAMPAIGN_CLOCK_ANCHOR_CHANGED')
    shadows={coin:evaluate_campaign(rows,plan,
        instrument_classifier=lambda market,admission:classify_hl(market,admission,plan['classification_registry']),
        price_tick=dynamic_tick,**(dict(native_gate_evidence=lambda w:w.get('v2_gate_evidence',{}))
            if data_profile(plan)==OBSERVATION_PROFILE else {})) for coin,rows in windows.items()}
    check_rss(limits)
    result=dict(schema='STARK_HL_RESEARCH_V2_EVIDENCE_V2' if modern(plan) else 'STARK_HL_RESEARCH_V2_EVIDENCE_V1',plan_sha256=digest(plan),source_manifest=code_manifest(),
        origin=plan['purpose'],windows=windows,shadow=shadows,failures=failures,resource_preflight=preflight,
        operational_use=False,economic_status='NOT_DEMONSTRATED')
    if 'temporal_config' in plan:
        from research.research_files.temporal_adapter import evaluate_temporal_campaign
        result['temporal_shadow']={coin:evaluate_temporal_campaign(rows,plan) for coin,rows in windows.items()}
    bounded_json_size(result,limits.max_evidence_mib*1024*1024);check_rss(limits)
    return result
