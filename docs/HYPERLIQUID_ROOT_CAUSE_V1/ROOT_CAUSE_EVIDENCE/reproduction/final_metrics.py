from pathlib import Path
import sys,json,collections,hashlib
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent;repo=ROOT/'checkout';sys.path.insert(0,str(repo))
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_forensics import trace_markouts
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
traces=json.loads((ROOT/'analysis/MARKOUT_CAUSAL_TRACES.json').read_bytes());cross=[]
for study in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE'):
    counts=collections.Counter();entry=collections.Counter()
    for trace in traces:
        if trace['study']!=study:continue
        for r in trace['rows']:
            entry[r['entry_reason']]+=1
            if r['reason']=='CENSORED_BY_FIXED_WINDOW_END':counts['CENSORED']+=1
            else:counts[('ENTRY_OK' if r['entry_mid'] is not None else 'ENTRY_MISSING')+'__'+('FUTURE_OK' if r['future_within_lag'] else 'FUTURE_MISSING')]+=1
    cross.append(dict(study=study,cross=dict(counts),entry_all_outcomes=dict(entry)))
(ROOT/'analysis/CAUSE_CROSSTAB.json').write_bytes(encoded(cross))
plan=json.loads((ROOT/'public_corrected/design/plan.json').read_bytes());w=plan['windows'][0]
h,m=recording_info(ROOT/'public_corrected/research'/w['id']);state=ResearchChannels(plan,window_start_wall_ms=w['start_wall_ms'])
clocks=[]
for kind,p in iter_recording(ROOT/'public_corrected/research'/w['id'],m):
    if kind=='frame':
        state.frame(p)
        clocks.append(dict(bus_to_processing_ms=p['processing_ms']-p['received_ms'],transport_to_bus_ms=p['received_ms']-p['source_received_ms'],
            drift_ms=abs(p['received_wall_ms']-(h['clock_anchor']['wall_ms']+p['received_ms']-h['clock_anchor']['mono_ns']//1000000))))
rows=[trace_markouts(state.events,c,h['start_ns'],h['end_ns']) for c in state.instruments]
alternative=[trace_markouts(state.events,c,h['start_ns'],h['end_ns'],include_l2=True) for c in state.instruments]
result=dict(start_utc=datetime.fromtimestamp(w['start_wall_ms']/1000,timezone.utc).isoformat(),
    end_utc=datetime.fromtimestamp(w['end_wall_ms']/1000,timezone.utc).isoformat(),source=h['code_manifest']['sha256'],
    traces=rows,bbo_l2=alternative,clock_maxima={k:max(x[k] for x in clocks) for k in clocks[0]},
    files_bytes=sum(p.stat().st_size for p in (ROOT/'public_corrected').rglob('*') if p.is_file()),
    plan_file_sha256=hashlib.sha256((ROOT/'public_corrected/design/plan.json').read_bytes()).hexdigest())
(ROOT/'analysis/NEW_PUBLIC_CAUSAL_TRACES.json').write_bytes(encoded(result))
print(json.dumps(dict(cross=cross,new_public={k:v for k,v in result.items() if k not in ('traces','bbo_l2')},
    new_counts=[r['counts'] for r in rows]),indent=2))
