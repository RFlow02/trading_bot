from pathlib import Path
import json,sys,hashlib,collections,time
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'checkout'))
from common.research_encoding import encoded
from research.research_files.hyperliquid_v2_evidence import code_manifest
from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
from research.research_files.hyperliquid_forensics import TRACE_PROFILE,L2_BBO_PROFILE
from market_data.market_files.hyperliquid_experimental_depth import VISIBLE_PROFILE
from market_data.market_files.hyperliquid_aggregate_quarantine import AGGREGATE_PROFILE
def read(name):return json.loads((ROOT/'analysis'/name).read_bytes())
traces=read('MARKOUT_CAUSAL_TRACES.json');alt=read('L2_BBO_DIAGNOSTIC_TRACES.json')
roll=[]
for study in ('PUBLIC_SMOKE','RELEASE_SMOKE','FINAL_GATE_PROBE'):
    native=collections.Counter();alternative=collections.Counter()
    for t in traces:
        if t['study']==study:native.update(t['counts'])
    for t in alt:
        if t['study']==study:alternative.update(t['counts'])
    roll.append(dict(study=study,native=dict(native),bbo_plus_l2=dict(alternative)))
before=read('PUBLIC_PROJECTION_baseline.json');after=read('PUBLIC_PROJECTION_candidate.json')
changes=[]
for coin in before['channels']:
    a,b=before['channels'][coin],after['channels'][coin]
    assert a['event_markout_summary']==b['event_markout_summary']
    assert a['samples']==b['samples']
    core=('side','horizon_seconds','fill_time','gross_bps','post_fill_bps','horizon_within_window','label')
    for x,y in zip(a['markouts'],b['markouts']):
        if any(x[k]!=y[k] for k in core):changes.append(dict(coin=coin,before=x,after=y))
clock_ok=all(r['source_received_ms']<=r['received_ms']<=r['processing_ms'] for r in after['rawclocks'])
aggregate=json.loads((ROOT/'public_corrected/AGGREGATE_RESULTS.json').read_bytes())
public=dict(frames=after['frames'],events=after['events'],pre_window_exclusions=after['pre_window_exclusions'],
    receipt_processing_order_valid=clock_ok,core_differences=changes,
    summaries={coin:row['event_markout_summary'] for coin,row in after['channels'].items()},depth=after['depth'],
    aggregate_requests=len(aggregate['requests']),aggregate_statuses=[r['status'] for r in aggregate['requests']],
    aggregate_keys=[dict(request=r['request'],keys=r.get('keys'),native=r.get('baseline_native'),error=r.get('error')) for r in aggregate['results']])
source=code_manifest();receipt=json.loads((ROOT/'checkout/config/hyperliquid_v2_paper_qualification_v1.json').read_bytes())
profiles=dict(source=source,profiles=[dict(id=i,selection_qualified=False,operational_use=False) for i in
    (TRACE_PROFILE,L2_BBO_PROFILE,VISIBLE_PROFILE,AGGREGATE_PROFILE)],
    receipt='NO_DIAGNOSTIC_PROFILE_HAS_AN_OPERATIONAL_RECEIPT',native_v2_profile_sha256=receipt['v2_profile_sha256'],
    semantics='Same native thresholds/statistics; HL matching uses exact integer ns. New diagnostic representations remain outside native selection.')
(ROOT/'analysis/PROFILE_SOURCE_MANIFEST.json').write_bytes(encoded(profiles))
(ROOT/'analysis/RESULTS_SUMMARY.json').write_bytes(encoded(dict(historical=roll,new_public=public)))
print(json.dumps(dict(historical=roll,new_public={k:v for k,v in public.items() if k not in ('summaries','depth')},source_sha256=source['sha256'],source_files=len(source['files'])),indent=2))
