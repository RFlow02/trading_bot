from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parent
r=json.loads((ROOT/'public_fast_native/READOUT.json').read_bytes());rows=[]
for coin,windows in r['evidence']['windows'].items():
    for w in windows:
        outcomes=w['channel']['markouts']
        rows.append(dict(coin=coin,window=w['id'],depth_gate=w['v2_gate_evidence']['gate_results']['two_sided_depth_persistence']['status'],
            coverage=w['channel']['simultaneous_coverage_lower_bound'],outcomes=len(outcomes),valid=sum(m['post_fill_bps'] is not None for m in outcomes),
            censored=sum(not m['horizon_within_window'] for m in outcomes),
            gates={k:g['status'] for k,g in w['v2_gate_evidence']['gate_results'].items()},
            quote_sources=w['provenance']['quotes'],exact_replenishment=w['profile']['two_sided_replenishment_ratio']))
result=dict(source=r['evidence']['source_manifest']['sha256'],rows=rows,ranking=r['selection']['ranking'],states=r['comparison']['v2_states'],
    failures=r['evidence']['failures'],readout_sha256=json.loads((ROOT/'public_fast_native/EXACT_REBUILD.json').read_bytes())['readout_sha256'])
(ROOT/'PUBLIC_FAST_SUMMARY.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
