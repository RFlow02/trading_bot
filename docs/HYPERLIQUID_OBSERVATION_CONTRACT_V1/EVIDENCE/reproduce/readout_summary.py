from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parent
d=json.loads((ROOT/'public_observations/DIFFERENTIAL.json').read_bytes())
e=json.loads((ROOT/'public_observations/READOUT.json').read_bytes())
summary=[]
for row in d['rows']:
    before,after=row['comparison']
    native=e['evidence']['windows'][row['coin']]
    w=next(w for w in native if w['id']==row['window'])
    summary.append(dict(coin=row['coin'],window=row['window'],before_depth=before['gate_results']['two_sided_depth_persistence']['status'],
        after_depth=after['gate_results']['two_sided_depth_persistence']['status'],depth_proof=after['gate_results']['two_sided_depth_persistence']['proof'],
        exact_depth_p25=w['profile']['bid_depth_p25'],exact_replenishment=w['profile']['two_sided_replenishment_ratio'],
        coverage=after['coverage'],before_valid=before['valid'],after_valid=after['valid'],
        other_gates={k:g['status'] for k,g in after['gate_results'].items() if k!='two_sided_depth_persistence'},
        source_counts=w['provenance']['quotes'],timing=row['timing']))
result=dict(rows=summary,ranking=e['selection']['ranking'],states=e['comparison']['v2_states'],
    frames=sum(json.loads((ROOT/'public_observations/research'/f'observability_{i}.result.json').read_bytes())['frames'] for i in range(1,4)),
    events=sum(json.loads((ROOT/'public_observations/research'/f'observability_{i}.result.json').read_bytes())['events'] for i in range(1,4)))
(ROOT/'PUBLIC_SUMMARY.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
