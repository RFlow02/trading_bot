"""Reproduce saved captures without source-pin bypass or retroactive qualification.

Raw transport/normalization forensic projection only. Native V2 readouts are
reproduced separately using the original source commits.
"""
from pathlib import Path
import json,sys,hashlib,zipfile,time
from collections import Counter
ROOT=Path(__file__).resolve().parent;repo=ROOT/'checkout';sys.path.insert(0,str(repo))
from common.research_encoding import encoded,digest
from research.research_files.hyperliquid_v2_channels import ResearchChannels,snapshot_identity,snapshot_depth,channel_expiry
from research.research_files.hyperliquid_forensics import trace_markouts
from research.research_files.research_evidence import replay_symbol
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument,parse_l2_snapshot
from market_data.market_files.hyperliquid_experimental_depth import visible_depth
from market_data.market_files.hyperliquid_aggregate_quarantine import inspect_aggregate

OUT=ROOT/'analysis';OUT.mkdir(exist_ok=True)
def save(name,obj):(OUT/name).write_bytes(encoded(obj))
start=time.perf_counter();integrity=[]
for folder in ('HYPERLIQUID_V2_FINAL_QUALIFICATION/evidence','HYPERLIQUID_PAIR_SELECTION_V2/evidence/review_final_frozen'):
    manifest=json.loads((repo/'docs'/folder/'ARTIFACT_MANIFEST.json').read_bytes())
    errors=[]
    for path,expected in manifest['files'].items():
        import subprocess
        source=manifest.get('frozen_source_commit') or ('c017d1d0ebecaf16bd2afe3231272a694c76e3df' if 'PAIR_SELECTION' in folder else '62947389807bdb46c33b56a16f176a427ffd67ea')
        # Historical review manifests also pin runtime files superseded in the next release.
        raw=subprocess.check_output(['git','show',source+':'+path],cwd=ROOT/'baseline') if 'PAIR_SELECTION' in folder else (ROOT/'baseline'/path).read_bytes()
        if not path.endswith('.zip'):raw=raw.replace(b'\r\n',b'\n')
        if hashlib.sha256(raw).hexdigest()!=expected:errors.append(path)
    integrity.append(dict(folder=folder,hashes=len(manifest['files']),errors=errors))
    assert not errors, (folder,errors)

base=repo/'docs/HYPERLIQUID_V2_FINAL_QUALIFICATION/evidence'
captures=ROOT/'saved';captures.mkdir(exist_ok=True)
for name in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE','AGGREGATION_EXPERIMENT'):
    target=captures/name
    with zipfile.ZipFile(base/(name+'.zip')) as z:
        assert z.testzip() is None
        if not target.exists():
            target.mkdir()
            for info in z.infolist():
                dest=(target/info.filename).resolve()
                if not dest.is_relative_to(target.resolve()):raise ValueError('archive escape')
                z.extract(info,target)
    integrity.append(dict(archive=name,crc='PASS',sha256=hashlib.sha256((base/(name+'.zip')).read_bytes()).hexdigest()))
save('INPUT_INTEGRITY.json',integrity)
# Archives preserve the study directory directly (find its unique plan).
summary=[];depth=[];alltraces=[];allalternate=[];timing=[];differential=[]
for name in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE'):
    plans=list((captures/name).rglob('design/plan.json'));assert len(plans)==1
    planpath=plans[0];study=planpath.parent.parent;plan=json.loads(planpath.read_bytes())
    for window in plan['windows']:
        path=study/'research'/window['id'];header,manifest=recording_info(path)
        state=ResearchChannels(plan,window_start_wall_ms=window['start_wall_ms'])
        clocks=[];frames=[]
        for kind,p in iter_recording(path,manifest):
            if kind=='frame':
                state.frame(p);frames.append(p)
                clocks.append(dict(wire_sha256=p.get('wire_sha256'),channel=p['channel'],bus_received_ms=p['received_ms'],
                    transport_received_ms=p.get('source_received_ms'),processing_ms=p.get('processing_ms'),
                    bus_wall_ms=p['received_wall_ms'],transport_wall_ms=p.get('source_received_wall_ms'),processing_wall_ms=p.get('processing_wall_ms')))
                if p['channel']=='l2Book':
                    ins=state.instruments[p['data']['coin']]
                    depth.append(dict(study=name,window=window['id'],received_ms=p['received_ms'],
                        observation=visible_depth(p['data'],ins,request=dict(type='l2Book',coin=ins.coin))))
        counts=Counter();altcounts=Counter()
        for coin in state.instruments:
            trace=trace_markouts(state.events,coin,header['start_ns'],header['end_ns'])
            alt=trace_markouts(state.events,coin,header['start_ns'],header['end_ns'],include_l2=True)
            native=replay_symbol(state.events,coin,header['start_ns'],header['end_ns'],[],state.limits.freshness,
                book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry)
            corrected=replay_symbol(state.events,coin,header['start_ns'],header['end_ns'],[],state.limits.freshness,
                book_identity=snapshot_identity,book_depth=snapshot_depth,channel_expiry=channel_expiry,markout_clock_ns=True)
            assert len(trace['rows'])==len(native['markouts'])
            diffs=[]
            for a,b in zip(trace['rows'],native['markouts']):
                valid=a['reason']=='VALID_POST_FILL_PROXY'
                if valid != (b['post_fill_bps'] is not None):diffs.append(dict(trace=a,native=b))
            core_fields=('side','horizon_seconds','fill_time','gross_bps','post_fill_bps','horizon_within_window','label')
            changed=[dict(before=a,after=b) for a,b in zip(native['markouts'],corrected['markouts'])
                if any(a[k]!=b[k] for k in core_fields)]
            assert all((a['reason']=='VALID_POST_FILL_PROXY')==(b['post_fill_bps'] is not None)
                for a,b in zip(trace['rows'],corrected['markouts']))
            differential.append(dict(study=name,window=window['id'],coin=coin,comparisons=len(trace['rows']),differences=diffs,
                corrected_core_changes=changed,summary_equal=native['event_markout_summary']==corrected['event_markout_summary']))
            alltraces.append(dict(study=name,window=window['id'],**trace));allalternate.append(dict(study=name,window=window['id'],**alt))
            counts.update(trace['counts']);altcounts.update(alt['counts'])
        timing.append(dict(study=name,window=window['id'],source=header['code_manifest']['sha256'],frames=clocks))
        summary.append(dict(study=name,window=window['id'],frame_count=state.frames,event_count=len(state.events),
            duplicate_count=state.duplicates,pre_window_exclusions=state.pre_window_trades,
            native_reasons=dict(counts),l2_alternative_reasons=dict(altcounts),
            qualification='FORENSIC_PROJECTION_ONLY_NOT_NEW_NATIVE_EVIDENCE'))
save('MARKOUT_CAUSAL_TRACES.json',alltraces);save('L2_BBO_DIAGNOSTIC_TRACES.json',allalternate)
save('INTEGER_NATIVE_DIFFERENTIAL.json',differential);save('EXACT_VISIBLE_DEPTH.json',depth)
save('FRAME_CLOCKS.json',timing)
aggregate=[]
exp=next((captures/'AGGREGATION_EXPERIMENT').rglob('RESULTS.json'));results=json.loads(exp.read_bytes())
instruments={i['coin']:HyperliquidSpotInstrument.from_payload(i) for i in plan['instruments']}
# The main plan includes all six identities; the micro plan has only two.
mainplan=json.loads(next((captures/'PUBLIC_SMOKE').rglob('design/plan.json')).read_bytes())
instruments={i['coin']:HyperliquidSpotInstrument.from_payload(i) for i in mainplan['instruments']}
for index,row in enumerate(results['results'],1):
    rawpath=exp.parent/f'response_{index:03}.raw.json';raw=json.loads(rawpath.read_bytes())
    assert hashlib.sha256(rawpath.read_bytes()).hexdigest()==results['requests'][index-1]['sha256']
    if row['profile']=='FULL_PRECISION':continue
    try:parse_l2_snapshot(raw,instruments[row['coin']]);native='ACCEPTED'
    except ValueError as e:native=type(e).__name__+':'+str(e)
    observation=inspect_aggregate(raw,instruments[row['coin']],n_sig_figs=row['request']['nSigFigs'])
    aggregate.append(dict(index=index,baseline_native=native,quarantine=observation,original_request=row['request']))
save('AGGREGATE_SCHEMA_DIFFERENTIAL.json',aggregate)
save('FORENSIC_SUMMARY.json',dict(windows=summary,integer_native_disagreements=sum(len(r['differences']) for r in differential),
    rows=sum(len(t['rows']) for t in alltraces),aggregate_quarantined=len(aggregate),
    elapsed_seconds=time.perf_counter()-start,depth_snapshots=len(depth)))
print(json.dumps(dict(windows=summary,integer_native_disagreements=sum(len(r['differences']) for r in differential),
    rows=sum(len(t['rows']) for t in alltraces),aggregate_quarantined=len(aggregate),depth_snapshots=len(depth)),indent=2))
