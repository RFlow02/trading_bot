"""Compare g2_differential.py RESULTS.json files into one equivalence verdict.

Economic and safety witnesses must be identical case by case. The quarantine
marker embeds the run's own output directory (journal_path); it is compared
after replacing that directory; across checkpoint versions its embedded last
checkpoint record is also excluded. Journal bytes are compared only between
runs of the same checkpoint version.
"""
import argparse
import hashlib
import json
from pathlib import Path

ECONOMIC = ('completed_cycles', 'journal_records', 'counts', 'risk_reasons', 'accounting', 'orders_retained',
            'audit_entries', 'processed_fill_ids', 'normalized_final_state_sha256', 'quarantine_reason', 'clean_halt',
            'quarantine', 'halt_denied', 'aborted_at_checkpoint', 'error', 'stopped_by_safety', 'cycles_sha256',
            'health_sha256', 'halt_reconciliation_sha256')


def quarantine_digest(run_dir, case, *, same_version):
    kind, horizon = case.split('@')
    markers = list((run_dir / f'{kind}_{horizon}' / 'domain').glob('session-*/quarantine.json'))
    if not markers:
        return None
    text = markers[0].read_text(encoding='utf-8')
    text = text.replace(json.dumps(str(run_dir))[1:-1], 'RUN').replace('00000000000000000000000000000001', 'SESSION')
    marker = json.loads(text)
    if not same_version and 'session_snapshot' in marker:
        marker['session_snapshot'].pop('last_checkpoint', None)  # the checkpoint record itself is version-specific
    return hashlib.sha256(json.dumps(marker, sort_keys=True).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', required=True, help='baseline run directory')
    parser.add_argument('--candidates', nargs='+', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    reference = Path(args.reference)
    base = json.loads((reference / 'RESULTS.json').read_text(encoding='utf-8'))
    report = dict(reference=str(reference), candidates={})
    for candidate in map(Path, args.candidates):
        data = json.loads((candidate / 'RESULTS.json').read_text(encoding='utf-8'))
        differences, same_version = [], data['mode'] == base['mode']
        for case, entry in base['cases'].items():
            other = data['cases'].get(case)
            if other is None:
                differences.append(dict(case=case, field='MISSING'))
                continue
            for field in ECONOMIC:
                if entry['witness'].get(field) != other['witness'].get(field):
                    differences.append(dict(case=case, field=field))
            if quarantine_digest(reference, case, same_version=same_version) != quarantine_digest(
                    candidate, case, same_version=same_version):
                differences.append(dict(case=case, field='quarantine_marker'))
            if same_version and entry['normalized_journal_sha256'] != other['normalized_journal_sha256']:
                differences.append(dict(case=case, field='journal_bytes'))
        report['candidates'][str(candidate)] = dict(mode=data['mode'], cases=len(data['cases']),
            journal_bytes_compared=same_version, differences=differences,
            v3_shadow_mismatches=sum(len(c['mismatches']) for c in data['cases'].values()),
            restore_equal=sorted({str(c['witness'].get('restore_equal')) for c in data['cases'].values()}),
            verdict='EQUIVALENT' if not differences and not any(c['mismatches'] for c in data['cases'].values())
            else 'DIFFERENT')
    Path(args.output).write_text(json.dumps(report, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({k: (v['verdict'], len(v['differences']), v['v3_shadow_mismatches']) for k, v in report['candidates'].items()}))


if __name__ == '__main__':
    main()
