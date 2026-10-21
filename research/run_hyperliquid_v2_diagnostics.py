"""Offline observability diagnostics on sealed HL V2 captures, never admission.

Incomplete prefixes stay explicitly failed. Snapshot proportions and causal time
coverage have different denominators. Unpublished depth is UNKNOWN, never zero.
"""
import argparse,json,math
from collections import Counter,defaultdict
from pathlib import Path
from statistics import median
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument,L2SnapshotBook
from market_data.market_files.hyperliquid_events import trade_identity
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from research.research_files.hyperliquid_v2_plan import load_plan,ResearchLimits
from common.research_encoding import digest


def distribution(values):
    values=sorted(values)
    if not values:return dict(n=0,min=None,median=None,p95=None,max=None)
    return dict(n=len(values),min=values[0],median=median(values),p95=values[math.ceil(.95*len(values))-1],max=values[-1])


def depth_observation(raw,instrument,band_bps,*,l2_fast=False):
    from market_data.market_files.hyperliquid_snapshot_feed import snapshot_core
    book=L2SnapshotBook(instrument,band_bps/100);book.apply(snapshot_core(raw,instrument,fast=l2_fast),1)
    s=book.snapshot;fields=book.raw_state_fields()
    return dict(bid_levels=len(s.bids),ask_levels=len(s.asks),
        bid_extent_bps=float((s.bids[0].price-s.bids[-1].price)/s.bids[0].price*10000),
        ask_extent_bps=float((s.asks[-1].price-s.asks[0].price)/s.asks[0].price*10000),
        spread_bps=float((s.asks[0].price-s.bids[0].price)/((s.asks[0].price+s.bids[0].price)/2)*10000),
        bid_band_covered=fields['bid_depth_band_covered'],ask_band_covered=fields['ask_depth_band_covered'],
        full_band_covered=fields['bid_depth_band_covered'] and fields['ask_depth_band_covered'],
        observed_bid_band_notional=fields['bid_depth'],observed_ask_band_notional=fields['ask_depth'])


def causal_durations(rows,end,limits):
    """Integrate only observed intervals, clipped by BOTH receipt and source expiry."""
    totals=Counter();span=0
    for index,row in enumerate(rows):
        ns=row['monotonic_ns'];until=min(end,rows[index+1]['monotonic_ns'] if index+1<len(rows) else ns)
        duration=max(0,until-ns);span+=duration;active={}
        for name,limit in zip(('ticker','book','trade'),limits.freshness):
            raw=row['raw'].get(name)
            expiry=None if raw is None else raw['received_ns']+min(limit,limit-(raw['received_wall_ms']-raw['source_ms']))*1000000
            active[name]=max(0,min(until,expiry)-ns) if expiry is not None and raw['received_ns']<=ns else 0
            totals[name+'_fresh_ns']+=active[name]
        full=bool(row['raw'].get('book') and row['raw']['book']['payload']['depth'] is not None)
        if full:
            totals['full_depth_fresh_ns']+=active['book']
            totals['quote_ready_ns']+=min(active['book'],active['ticker'])
            totals['all_three_ready_ns']+=min(active.values())
        totals['markout_ready_ns']+=min(active['ticker'],active['trade'])
    return dict(observed_interval_ns=span,**dict(totals))


def correlation(pairs):
    if len(pairs)<3:return None
    xs,ys=zip(*pairs);xm=sum(xs)/len(xs);ym=sum(ys)/len(ys)
    xx=sum((x-xm)**2 for x in xs);yy=sum((y-ym)**2 for y in ys)
    return sum((x-xm)*(y-ym) for x,y in pairs)/math.sqrt(xx*yy) if xx and yy else None


def diagnose(root,plan,*,evidence=None):
    root=Path(root);limits=ResearchLimits(**plan['research_limits']);windows=[]
    for window in plan['windows']:
        path=root/window['id'];coins={i['coin']:i for i in plan['instruments']}
        per={c:dict(depth=[],times=defaultdict(list),ages=defaultdict(list),bus=[],worker=[],checkpoints=[],
            trades=Counter(),ids={},blocks=defaultdict(lambda:dict(depth=[],spread=[],trades=0))) for c in coins}
        row=dict(window=window,recording_status='MISSING',errors=[],instruments={})
        try:
            header,manifest=recording_info(path,allow_incomplete=True)
            if header.get('plan_sha256')!=digest(plan) or header.get('window')!=window:raise ValueError('diagnostic plan/window mismatch')
            row.update(recording_status=manifest['status'],manifest=manifest,clock_anchor=header['clock_anchor'])
            seal=None;counts=Counter();last=None
            for kind,payload in iter_recording(path,manifest):
                counts[kind]+=1
                if kind=='seal':seal=payload
                if kind=='checkpoint':
                    for cp in payload['rows']:per[cp['symbol']]['checkpoints'].append(cp)
                if kind!='frame':continue
                last=payload;channel=payload['channel']
                if channel=='gap':counts['gaps']+=1;continue
                for raw in payload['data'] if channel=='trades' else [payload['data']]:
                    c=raw['coin'];p=per[c];received=payload.get('source_received_ms',payload['received_ms'])
                    wall=payload.get('source_received_wall_ms',payload['received_wall_ms'])
                    p['times'][channel].append(received);p['ages'][channel].append(wall-raw['time'])
                    p['bus'].append(payload['received_ms']-received)
                    if 'processing_ms' in payload:p['worker'].append(payload['processing_ms']-payload['received_ms'])
                    block=(payload['received_ms']*1000000-header['start_ns'])//10000000000
                    if channel=='l2Book':
                        obs=depth_observation(raw,HyperliquidSpotInstrument.from_payload(coins[c]),limits.depth_band_bps,l2_fast=plan.get('l2_fast',False))
                        p['depth'].append(obs);p['blocks'][block]['depth'].append(int(obs['full_band_covered']))
                        p['blocks'][block]['spread'].append(obs['spread_bps'])
                    if channel=='trades':
                        key,terms=trade_identity(raw,c);p['trades']['raw_rows']+=1
                        if key in p['ids']:
                            p['trades']['duplicates']+=1
                            if p['ids'][key]!=terms:raise ValueError('conflicting trade identity in diagnostic prefix')
                        else:
                            p['ids'][key]=terms
                            if raw['time']<window['start_wall_ms']:p['trades']['pre_window_unique']+=1
                            else:p['trades']['in_window_unique']+=1;p['blocks'][block]['trades']+=1
            row.update(record_counts=dict(counts),seal=seal)
            if manifest['status']=='COMPLETE' and (seal is None or counts['frame']!=seal['frames']):
                raise ValueError('diagnostic frame/seal reconciliation differs')
            duration=(window['end_wall_ms']-window['start_wall_ms'])/1000
            for c,p in per.items():
                depth=p['depth'];time_coverage=causal_durations(p['checkpoints'],header['end_ns'],limits)
                blocks=[dict(block=int(b),snapshots=len(v['depth']),full_ratio=sum(v['depth'])/len(v['depth']) if v['depth'] else None,
                    mean_spread_bps=sum(v['spread'])/len(v['spread']) if v['spread'] else None,trades=v['trades']) for b,v in sorted(p['blocks'].items())]
                native=next((w for w in (evidence or {}).get('windows',{}).get(c,[]) if w['id']==window['id']),{})
                row['instruments'][c]=dict(identity=coins[c],snapshots=len(depth),
                    depth={k:distribution([d[k] for d in depth]) for k in ('bid_levels','ask_levels','bid_extent_bps','ask_extent_bps','spread_bps','observed_bid_band_notional','observed_ask_band_notional')},
                    full_band_snapshot_ratio=sum(d['full_band_covered'] for d in depth)/len(depth) if depth else None,
                    truncation_both_sides_at_20=sum(d['bid_levels']==20 and d['ask_levels']==20 and not d['full_band_covered'] for d in depth),
                    time_coverage={k:v/(duration*1e9) for k,v in time_coverage.items() if k.endswith('_ns')},
                    source_age_at_transport_ms={k:distribution(v) for k,v in p['ages'].items()},
                    transport_to_bus_ms=distribution(p['bus']),bus_to_processing_ms=distribution(p['worker']),
                    cadence={k:dict(rows=len(v),messages=len(set(v)),rows_per_second=len(v)/duration,
                        inter_message_ms=distribution([b-a for a,b in zip(sorted(set(v)),sorted(set(v))[1:])])) for k,v in p['times'].items()},
                    trades=dict(p['trades']),checkpoints=len(p['checkpoints']),blocks=blocks,
                    exploratory_correlations=dict(full_ratio_vs_spread=correlation([(b['full_ratio'],b['mean_spread_bps']) for b in blocks if b['full_ratio'] is not None]),
                        full_ratio_vs_trade_count=correlation([(b['full_ratio'],b['trades']) for b in blocks if b['full_ratio'] is not None]),
                        inference='DESCRIPTIVE_ONLY_SHORT_DEPENDENT_SAMPLE'),
                    native=dict(status=native.get('data_status'),coverage=native.get('channel',{}).get('simultaneous_coverage_lower_bound'),
                        proxy_count=native.get('channel',{}).get('proxy_count'),event_markout_summary=native.get('channel',{}).get('event_markout_summary')))
        except (OSError,ValueError,KeyError,TypeError,ArithmeticError) as error:row['errors'].append(type(error).__name__+':'+str(error))
        result_path=root/(window['id']+'.result.json')
        if result_path.exists():row['acquisition_result']=json.loads(result_path.read_bytes())
        row['storage_bytes']=sum(p.stat().st_size for p in path.rglob('*') if p.is_file()) if path.exists() else 0
        windows.append(row)
    return dict(schema='STARK_HL_V2_OBSERVABILITY_DIAGNOSTICS_V1',plan_sha256=digest(plan),windows=windows,
        depth_band_bps=limits.depth_band_bps,semantics='NATIVE_STRICT_OUTER_LEVEL_WITNESS; UNKNOWN_OUTSIDE_PUBLISHED_BOOK',
        operational_use=False,statistical_validation=False,timezone='UTC',
        limitations=['NO_WIRE_SEQUENCE_OR_EXHAUSTION_PROOF','NO_INDEPENDENCE_FROM_SHORT_SMOKE','NO_TRUSTED_EXCHANGE_CLOCK',
            'SNAPSHOT_RATIO_IS_NOT_TIME_COVERAGE','CORRELATION_IS_NOT_CAUSATION','RESOURCE_RSS_SAMPLED_NOT_OS_CAP'])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--research',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv);plan=load_plan(args.plan,args.plan_sha256)
    from research.research_files.hyperliquid_v2_evidence import build_campaign
    result=diagnose(args.research,plan,evidence=build_campaign(args.research,plan))
    with args.output.open('x',encoding='utf-8') as out:json.dump(result,out,sort_keys=True,indent=2,allow_nan=False)
    print(json.dumps(dict(windows=len(result['windows']),errors=[w['errors'] for w in result['windows']],operational_use=False)))


if __name__=='__main__':main()
