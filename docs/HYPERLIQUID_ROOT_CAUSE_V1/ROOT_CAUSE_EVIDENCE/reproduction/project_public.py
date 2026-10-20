"""Same-new-raw differential, NOT native qualification on the old checkout."""
from pathlib import Path
import sys,json,inspect,time
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]).resolve();label=sys.argv[2];sys.path.insert(0,str(repo))
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_identity,snapshot_depth,channel_expiry
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from research.research_files.research_recording import encoded,digest
plan=json.loads((ROOT/'public_corrected/design/plan.json').read_bytes());window=plan['windows'][0]
path=ROOT/'public_corrected/research'/window['id'];header,manifest=recording_info(path)
state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms']);deadlines=[];rawclocks=[];depth=[]
for kind,p in iter_recording(path,manifest):
    if kind=='frame':
        state.frame(p);rawclocks.append({k:p[k] for k in ('channel','wire_sha256','source_received_ms','received_ms','processing_ms','received_wall_ms')})
        if p['channel']=='l2Book':
            fields=state.books[p['data']['coin']].raw_state_fields()
            depth.append(dict(coin=p['data']['coin'],source_ms=p['data']['time'],bid_band_covered=fields['bid_depth_band_covered'],
                ask_band_covered=fields['ask_depth_band_covered']))
    elif kind=='checkpoint':deadlines.append(p['monotonic_ns'])
kwargs={'markout_clock_ns':True} if 'markout_clock_ns' in inspect.signature(replay_symbol).parameters else {}
channels={coin:replay_symbol(state.events,coin,header['start_ns'],header['end_ns'],deadlines,state.limits.freshness,
    book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,**kwargs) for coin in state.instruments}
result=dict(label=label,qualification='DIFFERENTIAL_PROJECTION_ONLY; NATIVE_SOURCE_PIN_NOT_BYPASSED',
    frames=state.frames,events=len(state.events),duplicates=state.duplicates,pre_window_exclusions=state.pre_window_trades,
    channels=channels,rawclocks=rawclocks,depth=depth)
(ROOT/'analysis'/('PUBLIC_PROJECTION_'+label+'.json')).write_bytes(encoded(result))
print(json.dumps(dict(label=label,frames=state.frames,events=len(state.events),kwargs=kwargs,
    summaries={c:r['event_markout_summary'] for c,r in channels.items()}),indent=2))
