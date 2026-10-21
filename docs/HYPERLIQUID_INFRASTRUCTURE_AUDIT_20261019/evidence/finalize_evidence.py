from pathlib import Path
import collections, hashlib, json, re

OUT = Path(__file__).resolve().parent
REAL = Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
before = json.loads((OUT/'source_manifest_before.json').read_text())
after = {name:hashlib.sha256((REAL/name).read_bytes()).hexdigest() if (REAL/name).is_file() else None
         for name in before}
snapshot = {name:hashlib.sha256((OUT/'snapshot'/name).read_bytes()).hexdigest() if (OUT/'snapshot'/name).is_file() else None
            for name in before}
preservation = dict(tracked_files=len(before),
    original_changed=[n for n in before if before[n]!=after[n]],
    audit_snapshot_changed=[n for n in before if before[n]!=snapshot[n]])
(OUT/'source_manifest_after.json').write_text(json.dumps(after,indent=2),encoding='utf-8')
(OUT/'preservation.json').write_text(json.dumps(preservation,indent=2),encoding='utf-8')

def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
full = [r for f in (OUT/'suite_verified').glob('*.ndjson') for r in rows(f)]
rerun = rows(OUT/'rerun_attestation.ndjson')
report = json.loads((OUT/'suite_verified'/'SUITE_REPORT.json').read_text())
failures = [r for r in full if r['kind']=='TEST' and r.get('status') not in ('ok','skip')]
initial_tests = [r for r in full if r['kind']=='TEST']
rerun_tests = [r for r in rerun if r['kind']=='TEST']
rerun_by_id = {r['id']:r for r in rerun_tests}
unresolved = [r['id'] for r in failures if rerun_by_id.get(r['id'],{}).get('status')!='ok']
assert not report['identity_problems'] and not report['fixture_errors']
assert len(initial_tests)==report['tests']==len({r['id'] for r in initial_tests})
for module in {r['module'] for r in rerun_tests}:
    assert {r['id'] for r in initial_tests if r['module']==module}=={r['id'] for r in rerun_tests if r['module']==module}
det = {}
for seed in ('0','12345'):
    run = rows(OUT/f'determinism_seed{seed}.ndjson')
    det[seed] = {r['id']:r['status'] for r in run if r['kind']=='TEST'}
summary = dict(full=report, rerun_tests=len(rerun_tests),
    rerun_status_counts=dict(collections.Counter(r['status'] for r in rerun_tests)),
    effective_tests=len(initial_tests), effective_passed=sum(r['status']=='ok' for r in initial_tests)+len(failures)-len(unresolved),
    effective_skipped=sum(r['status']=='skip' for r in initial_tests), unresolved=unresolved,
    deterministic_subset=dict(tests_per_seed=len(det['0']),seeds=[0,12345],same_ids_and_statuses=det['0']==det['12345'],
                              status_counts=dict(collections.Counter(det['0'].values()))),
    caveat='Full raw report retains FAIL; evidence resolves its three harness import-path errors by unchanged-source module rerun. Not a second full green run.')
(OUT/'TEST_EVIDENCE.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
lines=['# Evidenza corrente dei test', '',
       f'Run completo: {report["tests"]} test, {report["modules"]} moduli, {report["wall_seconds"]} secondi; {report["status_counts"]}.', '',
       f'Rerun di due moduli non modificati: {len(rerun_tests)} test; {summary["rerun_status_counts"]}.', '',
       f'Evidenza combinata per ID: {summary["effective_passed"]} pass, {summary["effective_skipped"]} skip, errori irrisolti: {unresolved}.', '',
       'Il report raw mantiene FAIL. I tre errori erano RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME introdotti dal percorso PYTHONPATH del guard audit: rimozione del solo percorso esterno dopo installazione dell’audit hook, poi rerun degli stessi moduli. Nessun sorgente/test è stato modificato.', '',
       '## Errori del run completo e rerun', '', '| Test | Full | Rerun |', '|---|---|---|']
for r in failures:
    lines.append(f'| {r["id"]} | {r["status"]}: import-path audit | {rerun_by_id.get(r["id"],{}).get("status","NOT RUN")} |')
lines += ['', '## Skip presenti nel repository', '']
for r in initial_tests:
    if r['status']=='skip':
        lines += [f'- `{r["id"]}`: {r["detail"]}']
lines += ['', '## Determinismo mirato', '', json.dumps(summary['deterministic_subset'],indent=2), '',
          'I test selezionati sono Quote Engine, OMS boundary acceptance (payload audit confrontato con riferimento fisso), event queue e clock-corrected replay. Stessi ID/esiti non costituiscono una prova generale di determinismo per ogni artefatto o scheduling live.', '',
          '## Esiti per componente del run completo (prima del rerun)', '', '| Componente | Pass | Skip | Error |', '|---|---:|---:|---:|']
for component in sorted({r['module'].split('.')[0] for r in initial_tests}):
    count=collections.Counter(r['status'] for r in initial_tests if r['module'].split('.')[0]==component)
    lines += [f'| {component} | {count["ok"]} | {count["skip"]} | {count["ERROR"]+count["FAIL"]} |']
(OUT/'TEST_EVIDENCE.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps(dict(preservation=preservation,effective_passed=summary['effective_passed'],skipped=summary['effective_skipped'],
                     unresolved=unresolved,rerun=len(rerun_tests),determinism=summary['deterministic_subset']),indent=2))
