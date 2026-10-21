"""Same new public raw, two causal projections; never retroactive qualification."""
from pathlib import Path
from dataclasses import asdict
from collections import Counter
import sys,json
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_identity,snapshot_depth,channel_expiry
from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE,snapshot_bounds,observed_quote_events,gate_evidence
from research.research_files.hyperliquid_v2_evidence import profile_from_channels
from research.research_files.research_evidence import replay_symbol
from research.research_files.hyperliquid_forensics import trace_markouts
from pair_selection.selector_files.pair_selector import SelectorConfig,select_pairs
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording

study=ROOT/'public_observations';plan=json.loads((study/'design/plan.json').read_bytes())
cfg=SelectorConfig(**plan['paper_config']['selector']);rows=[];traces=[]
def dist(values):
    values=sorted(values)
    return dict(n=len(values),minimum=values[0] if values else None,maximum=values[-1] if values else None,
        **{k:values[min(len(values)-1,int(q*(len(values)-1)))] if values else None for k,q in (('p50',.5),('p95',.95),('p99',.99))})
for window in plan['windows']:
    path=study/'research'/window['id'];h,manifest=recording_info(path)
    raw=[];grid=[]
    for kind,p in iter_recording(path,manifest):
        if kind=='frame':raw.append(p)
        if kind=='checkpoint':grid.append(p['monotonic_ns'])
    states=[]
    for i in range(2):
        p=dict(plan)
        if not i:p.pop('data_profile')
        state=ResearchChannels(p,window_start_wall_ms=window['start_wall_ms'])
        for frame in raw:state.frame(frame)
        states.append(state)
    events=[states[0].events,observed_quote_events(states[1].events,freshness_ms=states[1].limits.ticker_ms)]
    for coin in states[0].instruments:
        comparison=[]
        for i,state in enumerate(states):
            channel=replay_symbol(events[i],coin,h['start_ns'],h['end_ns'],grid,state.limits.freshness,
                book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,markout_clock_ns=True,
                **(dict(book_bounds=snapshot_bounds) if i else {}))
            profile=profile_from_channels(events[i],channel,h['start_ns'],h['end_ns'],cfg,float(plan['paper_config']['per_pair_quote'])/10)
            native=gate_evidence(profile,channel,cfg,required_depth=plan['paper_config']['per_pair_quote']) if i else asdict(select_pairs([profile],cfg)[0])
            trace=trace_markouts(events[i],coin,h['start_ns'],h['end_ns'],freshness_ms=state.limits.ticker_ms)
            def annotate(value):
                if isinstance(value,dict):
                    if 'order' in value and 'source_ms' in value and 'received_ns' in value:
                        value['origin']=getattr(events[i][value['order']],'quote_origin','ACTUAL_BBO')
                    for child in value.values():annotate(child)
                elif isinstance(value,list):
                    for child in value:annotate(child)
            annotate(trace)
            trace['input_profile']='ACTUAL_L2_AND_BBO_PROJECTION' if i else 'ACTUAL_BBO_ONLY'
            assert all((t['reason']=='VALID_POST_FILL_PROXY')==(m['post_fill_bps'] is not None) for t,m in zip(trace['rows'],channel['markouts']))
            traces.append(dict(window=window['id'],coin=coin,mode=i,**trace))
            comparison.append(dict(profile='NEW_OBSERVATION' if i else 'BASELINE_EXACT_BBO',
                coverage=channel['simultaneous_coverage_lower_bound'],valid=sum(m['post_fill_bps'] is not None for m in channel['markouts']),
                outcomes=len(channel['markouts']),censored=sum(not m['horizon_within_window'] for m in channel['markouts']),
                markout_causes=trace['counts'],gate_results=native['gate_results'],outcome_rows=channel['markouts']))
        timing={}
        for channel in ('l2Book','bbo','trades'):
            frames=[f for f in raw if f['channel']==channel and (f['data'][0]['coin'] if channel=='trades' else f['data']['coin'])==coin]
            times=[f['source_received_ms'] for f in frames]
            timing[channel]=dict(frames=len(frames),interarrival_ms=dist([b-a for a,b in zip(times,times[1:])]),
                wire_source_age_ms=dist([f['source_received_wall_ms']-(f['data'][0]['time'] if channel=='trades' else f['data']['time']) for f in frames]))
        rows.append(dict(window=window['id'],coin=coin,raw_sha256=manifest['database_sha256'],comparison=comparison,timing=timing))
summary=dict(mode='TECHNICAL_EXPLORATORY_NOT_QUALIFICATION',rows=rows,
    baseline_valid=sum(r['comparison'][0]['valid'] for r in rows),new_valid=sum(r['comparison'][1]['valid'] for r in rows),
    outcomes=sum(r['comparison'][0]['outcomes'] for r in rows),censored=sum(r['comparison'][0]['censored'] for r in rows),
    before_causes=dict(sum((Counter(t['counts']) for t in traces if t['mode']==0),Counter())),
    after_causes=dict(sum((Counter(t['counts']) for t in traces if t['mode']==1),Counter())))
(study/'DIFFERENTIAL.json').write_bytes(encoded(summary));(study/'CAUSAL_TRACES.json').write_bytes(encoded(traces))
print(json.dumps({k:v for k,v in summary.items() if k!='rows'},indent=2))
