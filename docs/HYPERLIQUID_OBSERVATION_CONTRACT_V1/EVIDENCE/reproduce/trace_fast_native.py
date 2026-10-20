from pathlib import Path
import sys,json
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_observation_profile import observed_quote_events
from research.research_files.hyperliquid_forensics import trace_markouts
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from research.research_files.hyperliquid_v2_evidence import code_manifest
study=ROOT/'public_fast_native';plan=json.loads((study/'design/plan.json').read_bytes())
readout=json.loads((study/'READOUT.json').read_bytes());traces=[]
for window in plan['windows']:
    path=study/'research'/window['id'];h,manifest=recording_info(path);assert h['code_manifest']==code_manifest()
    state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms'])
    for kind,p in iter_recording(path,manifest):
        if kind=='frame':state.frame(p)
    events=observed_quote_events(state.events,freshness_ms=state.limits.ticker_ms)
    for coin in state.instruments:
        trace=trace_markouts(events,coin,h['start_ns'],h['end_ns'],freshness_ms=state.limits.ticker_ms)
        def annotate(value):
            if isinstance(value,dict):
                if 'order' in value and 'source_ms' in value and 'received_ns' in value:
                    value['origin']=getattr(events[value['order']],'quote_origin','ACTUAL_BBO')
                for child in value.values():annotate(child)
            elif isinstance(value,list):
                for child in value:annotate(child)
        annotate(trace)
        native=readout['evidence']['windows'][coin][0]['channel']['markouts']
        assert len(trace['rows'])==len(native)
        assert all((t['reason']=='VALID_POST_FILL_PROXY')==(m['post_fill_bps'] is not None) for t,m in zip(trace['rows'],native))
        traces.append(dict(window=window['id'],**trace,input_profile='SOURCE_PINNED_NATIVE_FAST_OBSERVATIONS'))
(study/'CAUSAL_TRACES.json').write_bytes(encoded(traces))
print(json.dumps([dict(coin=t['symbol'],counts=t['counts']) for t in traces],indent=2))
