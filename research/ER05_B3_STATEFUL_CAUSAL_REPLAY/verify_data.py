from pathlib import Path
import hashlib,json,collections
OUT=Path(__file__).resolve().parent
REPO=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
inputs=json.loads((REPO/'research/ER04_MICROPRICE_PREDICTIVE_VALIDATION/config/ER04_INPUTS.json').read_text())
checks=[]
for spec in inputs['sessions']:
    manifest=Path(spec['manifest']).read_text()
    summary=json.loads(Path(spec['summary']).read_text())
    for key in ('raw','summary'):
        p=Path(spec[key]);h=hashlib.sha256(p.read_bytes()).hexdigest()
        assert h==spec[key+'_sha256'] and h in manifest
        checks.append({'path':str(p),'hash':h,'original_manifest_verified':True})
    counts=collections.Counter()
    with Path(spec['raw']).open(encoding='utf-8') as f:
        for l in f:
            r=json.loads(l);assert r['session_id']==spec['session_id'];counts[r['record_type']]+=1
    assert dict(counts)=={k:v for k,v in summary['record_counts'].items() if v}
    assert summary['recorder_health']['complete'] and summary['recorder_health']['dropped_event_count']==0 and summary['recorder_health']['rejected_event_count']==0
    checks.append({'session':spec['label'],'counts_equal':True,'record_counts':dict(counts)})
    for name,expected in summary['provenance']['repository_source_sha256'].items():
        actual=hashlib.sha256((REPO/name).read_bytes()).hexdigest();assert actual==expected
        checks.append({'session':spec['label'],'source':name,'captured_source_pin_equals_current':True,'sha256':actual})
freeze=json.loads((OUT/'PROTOCOL_FREEZE.json').read_text())
assert hashlib.sha256((OUT/'PROTOCOL.md').read_bytes()).hexdigest()==freeze['protocol_sha256']
coverage=json.loads((OUT/'COVERAGE_AUDIT.json').read_text());assert coverage['protocol_sha256']==freeze['protocol_sha256']
assert all(v['coverage_counts'].get('outside_band_levels',0)==0 for s in coverage['sessions'] for v in s['symbols'])
assert coverage['economic_runs']==0
(OUT/'INPUT_VERIFICATION.json').write_text(json.dumps({'checks':checks,'protocol_unchanged':True,'economic_runs':0},indent=2)+'\n',encoding='utf-8',newline='\n')
print('Input, source pins, counts and protocol:',len(checks),'checks PASS')
