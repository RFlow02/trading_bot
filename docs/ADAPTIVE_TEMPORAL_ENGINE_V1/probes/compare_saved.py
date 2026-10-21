"""Offline forensic projections of source-pinned public archives; no repinning.

python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/compare_saved.py --output DIR
Original SQLite/headers remain byte-identical. New evidence has no admission authority.
"""
import argparse,sys,json,zipfile,hashlib
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from common.research_encoding import encoded,digest
from common.temporal_config import TemporalConfig
from common.temporal_engine import TemporalObservationEngine
from research.research_files.temporal_adapter import normalized_observations,evaluate_temporal_campaign,distribution
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_identity,snapshot_depth,channel_expiry
from research.research_files.hyperliquid_observation_profile import data_profile,OBSERVATION_PROFILE,observed_quote_events,snapshot_bounds
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from research.research_files.temporal_stream_io import stream_evidence,verify_stream


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    datasets={k:ROOT/'docs/HYPERLIQUID_V2_FINAL_QUALIFICATION/evidence'/(k+'.zip') for k in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE')}
    datasets.update({k:ROOT/'docs/HYPERLIQUID_OBSERVATION_CONTRACT_V1/EVIDENCE'/(k+'.zip') for k in ('PUBLIC_OBSERVATIONS','PUBLIC_FAST_NATIVE')})
    profiles={p.stem:TemporalConfig.from_payload(json.loads(p.read_bytes())) for p in sorted((ROOT/'config').glob('temporal_*_v1.json'))
        if p.name!='temporal_stream_resources_v1.json'}
    all_rows=[];trace=[];inputs=[];campaigns=[];differentials=[];stream_comparisons=[]
    (out/'streams').mkdir()
    for study,archive in datasets.items():
        extract=out/'inputs'/study;extract.mkdir(parents=True)
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                target=(extract/item.filename).resolve()
                if not target.is_relative_to(extract.resolve()):raise ValueError('archive escape')
            z.extractall(extract)
        plans=list(extract.rglob('design/plan.json'))
        if len(plans)!=1:raise ValueError('unique original design required')
        planpath=plans[0];plan=json.loads(planpath.read_bytes());studyroot=planpath.parent.parent
        by_config={name:{} for name in profiles}
        for window in plan['windows']:
            path=studyroot/'research'/window['id'];header,manifest=recording_info(path)
            state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms']);grid=[]
            for kind,payload in iter_recording(path,manifest):
                if kind=='frame':state.frame(payload)
                if kind=='checkpoint':grid.append(payload['monotonic_ns'])
            events=observed_quote_events(state.events,freshness_ms=state.limits.ticker_ms) if data_profile(plan)==OBSERVATION_PROFILE else state.events
            inputs.append(dict(study=study,window=window['id'],archive=str(archive.relative_to(ROOT)),
                archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),database_sha256=manifest['database_sha256'],
                original_source_sha256=header['code_manifest']['sha256'],plan_sha256=digest(plan),
                original_data_profile=data_profile(plan),start_ns=header['start_ns'],end_ns=header['end_ns']))
            for coin in state.instruments:
                native=replay_symbol(events,coin,header['start_ns'],header['end_ns'],grid,state.limits.freshness,
                    book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,markout_clock_ns=True,
                    **(dict(book_bounds=snapshot_bounds) if data_profile(plan)==OBSERVATION_PROFILE else {}))
                normalized=list(normalized_observations([r for r in events if r.symbol==coin],venue='HYPERLIQUID_SPOT_MAINNET_PUBLIC',clock_domain=plan['clock_domain_id']))
                for name,config in profiles.items():
                    report=TemporalObservationEngine(config).run(normalized,start_ns=header['start_ns'],end_ns=header['end_ns'])
                    outcomes=report['results']
                    stream_path=out/'streams'/(str(len(stream_comparisons))+'.jsonl')
                    stream_evidence(iter(normalized),stream_path,config=config,start_ns=header['start_ns'],end_ns=header['end_ns'])
                    verified=verify_stream(stream_path)
                    streamed=[];policies={}
                    with stream_path.open(encoding='utf-8') as source:
                        for line in source:
                            record=json.loads(line)
                            if record['type']=='OBSERVATION':streamed.append(record['value'])
                            if record['type']=='POLICY':policies[record['id']]=record['value']
                    key=lambda r:(r['reference_id'],r['horizon_ns'])
                    exact=sorted(streamed,key=key)==sorted(outcomes,key=key) and policies==report['policies']
                    if not exact:raise AssertionError('BATCH_STREAM_DIFFERENCE:'+study+':'+coin+':'+name)
                    stream_comparisons.append(dict(study=study,window=window['id'],coin=coin,profile=name,
                        rows=len(outcomes),exact=True,stream_file=str(stream_path.relative_to(out)),
                        prefix_sha256=verified['footer']['prefix_sha256']))
                    trace.append(dict(study=study,window=window['id'],coin=coin,profile=name,report=report))
                    for horizon in config.horizons_ns:
                        rows=[r for r in outcomes if r['horizon_ns']==horizon];counts=Counter(r['status'] for r in rows)
                        all_rows.append(dict(study=study,window=window['id'],coin=coin,profile=name,estimand=config.estimand,horizon_ns=horizon,
                            outcomes=len(rows),counts=dict(counts),valid_fraction=counts['VALID']/len(rows) if rows else None,
                            missing_fraction_uncensored=(counts['MISSING']+counts['UNAVAILABLE'])/(len(rows)-counts['CENSORED']) if len(rows)>counts['CENSORED'] else None,
                            lag_ns=distribution([r['lag_ns'] for r in rows if r['lag_ns'] is not None]),
                            entry_age_ns=distribution([r['entry_age_ns'] for r in rows if r['entry_age_ns'] is not None]),
                            effective_max_lag_ns=distribution([r['effective_max_lag_ns'] for r in rows if r['effective_max_lag_ns'] is not None]),
                            reasons=dict(Counter(r['reason'] for r in rows))))
                    window_evidence=dict(id=window['id'],regime=window['regime'],start_ns=header['start_ns'],end_ns=header['end_ns'],
                        acquisition_status='COMPLETE',channel=native,temporal_evidence=dict(report=report))
                    by_config[name].setdefault(coin,[]).append(window_evidence)
                    if name=='temporal_legacy_equivalent_v1':
                        differences=[]
                        if len(native['markouts'])!=len(outcomes):differences.append(dict(field='length',before=len(native['markouts']),after=len(outcomes)))
                        for i,(old,new) in enumerate(zip(native['markouts'],outcomes)):
                            projected=dict(side=new['side'],horizon_seconds=new['horizon_ns']/1e9,gross_bps=new['gross_bps'],
                                post_fill_bps=new['post_fill_bps'],lag_ms=None if new['lag_ns'] is None else new['lag_ns']/1e6,
                                horizon_within_window=new['status']!='CENSORED')
                            for field,value in projected.items():
                                if old[field]!=value:differences.append(dict(row=i,field=field,before=old[field],after=value))
                        differentials.append(dict(study=study,window=window['id'],coin=coin,outcomes=len(outcomes),differences=differences))
        for name,coins in by_config.items():
            temporal_plan=dict(plan,temporal_config=profiles[name].payload())
            for coin,windows in coins.items():campaigns.append(dict(study=study,coin=coin,profile=name,shadow=evaluate_temporal_campaign(windows,temporal_plan)))
    totals={}
    for name in profiles:
        rows=[r for r in all_rows if r['profile']==name]
        totals[name]=dict(outcomes=sum(r['outcomes'] for r in rows),counts=dict(sum((Counter(r['counts']) for r in rows),Counter())),
            configuration_sha256=profiles[name].sha256)
    result=dict(schema='STARK_TEMPORAL_SAVED_COMPARISON_V1',scope='FORENSIC_REANALYSIS_NOT_NATIVE_REQUALIFICATION',
        profiles={n:c.payload() for n,c in profiles.items()},inputs=inputs,rows=all_rows,campaigns=campaigns,totals=totals,
        legacy_differentials=differentials,legacy_difference_count=sum(len(r['differences']) for r in differentials),
        stream_differentials=stream_comparisons,stream_difference_count=sum(not r['exact'] for r in stream_comparisons),
        economic_edge='NOT_DEMONSTRATED',tolerance_selection='EXAMPLES_COMMITTED_BEFORE_THIS_ANALYSIS_NO_FIT')
    (out/'COMPARISON.json').write_bytes(encoded(result));(out/'TRACES.json').write_bytes(encoded(trace))
    print(json.dumps(dict(totals=totals,legacy_difference_count=result['legacy_difference_count'],input_windows=len(inputs)),indent=2))


if __name__=='__main__':main()
