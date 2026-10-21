"""Saved raw differential projection, explicitly not a new qualified recording."""
from pathlib import Path
import sys,json,hashlib
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_depth,snapshot_identity,channel_expiry
from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE,snapshot_bounds,observed_quote_events,gate_evidence
from research.research_files.hyperliquid_v2_evidence import profile_from_channels
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from pair_selection.selector_files.pair_selector import SelectorConfig,select_pairs
from dataclasses import asdict

out=[]
for study in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE'):
    planpath=next((ROOT.parent/'hl_root_cause_20261020/saved'/study).rglob('design/plan.json'))
    plan=json.loads(planpath.read_bytes());root=planpath.parent.parent
    cfg=SelectorConfig(**plan['paper_config']['selector'])
    for window in plan['windows']:
        header,manifest=recording_info(root/'research'/window['id'])
        states=[];grid=[]
        for profile in (None,OBSERVATION_PROFILE):
            p=dict(plan)
            if profile:p['data_profile']=profile
            state=ResearchChannels(p,window_start_wall_ms=window['start_wall_ms'])
            for kind,payload in iter_recording(root/'research'/window['id'],manifest):
                if kind=='frame':state.frame(payload)
                elif kind=='checkpoint' and profile is None:grid.append(payload['monotonic_ns'])
            states.append(state)
        events=[states[0].events,observed_quote_events(states[1].events,freshness_ms=states[1].limits.ticker_ms)]
        for coin in states[0].instruments:
            compared=[]
            for i,state in enumerate(states):
                channel=replay_symbol(events[i],coin,header['start_ns'],header['end_ns'],grid,state.limits.freshness,
                    book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,markout_clock_ns=True,
                    **(dict(book_bounds=snapshot_bounds) if i else {}))
                p=profile_from_channels(events[i],channel,header['start_ns'],header['end_ns'],cfg,float(plan['paper_config']['per_pair_quote'])/10)
                gates=gate_evidence(p,channel,cfg,required_depth=plan['paper_config']['per_pair_quote']) if i else asdict(select_pairs([p],cfg)[0])
                compared.append(dict(profile='NEW_OBSERVATION' if i else 'BASELINE_EXACT_BBO',coverage=channel['simultaneous_coverage_lower_bound'],
                    proxy_count=channel['proxy_count'],outcomes=len(channel['markouts']),valid=sum(m['post_fill_bps'] is not None for m in channel['markouts']),
                    censored=sum(not m['horizon_within_window'] for m in channel['markouts']),
                    gates=gates['gate_results'],outcome_rows=channel['markouts'],exact_replenishment=p.two_sided_replenishment_ratio))
            out.append(dict(study=study,window=window['id'],coin=coin,raw_database_sha256=manifest['database_sha256'],
                original_source_sha256=header['code_manifest']['sha256'],mode='FORENSIC_PROJECTION_NOT_NATIVE_REQUALIFICATION',comparison=compared))
(ROOT/'SAVED_DIFFERENTIAL.json').write_bytes(encoded(out))
print(json.dumps(dict(rows=len(out),outcomes=sum(x['comparison'][0]['outcomes'] for x in out),
    baseline_valid=sum(x['comparison'][0]['valid'] for x in out),new_valid=sum(x['comparison'][1]['valid'] for x in out),
    depth_status_changes=[dict(study=x['study'],window=x['window'],coin=x['coin'],before=x['comparison'][0]['gates']['two_sided_depth_persistence']['status'],after=x['comparison'][1]['gates']['two_sided_depth_persistence']['status'])
        for x in out if x['comparison'][0]['gates']['two_sided_depth_persistence']['status']!=x['comparison'][1]['gates']['two_sided_depth_persistence']['status']]),indent=2))
