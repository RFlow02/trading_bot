"""Compact, versioned summaries of the external G2 evidence (no per-cycle rows).

Reads stark_evidence/g2_bounded_state_20261015 and writes results/*.json in this
package: benchmark windows and acceptance checks, profile stage costs, and the
equivalence verdicts. Raw evidence stays outside the repository.
"""
import argparse
import hashlib
import json
from pathlib import Path


def windows_near(bench, first):
    return next(w for w in bench['windows'] if w['first_cycle'] == first)


def bench_summary(path):
    data = json.loads((path / 'BENCH.json').read_text(encoding='utf-8'))
    windows = data['windows']
    early = windows_near(data, 100) if len(windows) > 1 else windows[0]
    late = windows[-1]
    rows = data['rows']
    spikes = [dict(cycle=i, blocking_ms=round(r['blocking_ms'], 3), checkpoint_ms=r['checkpoint_ms'], cpu_ms=round(r['cpu_ms'], 3),
                   gc_ms=r.get('gc_ms')) for i, r in enumerate(rows) if r['blocking_ms'] > 30]
    increase = {key: (late['blocking_ms'][key] - early['blocking_ms'][key]) / early['blocking_ms'][key]
                for key in ('mean', 'p50', 'p95', 'p99')}
    return dict(mode=data['mode'], profile=data['profile'], fills=data['fills'], cycles_requested=data['cycles_requested'],
        completed_cycles=data['completed_cycles'], stopped_by_safety=data['stopped_by_safety'],
        quarantine_reason=data['quarantine_reason'], wall_seconds=data['wall_seconds'], cpu_seconds=data['cpu_seconds'],
        peak_rss_mib=data['peak_rss_mib'], blocking_all=data['blocking_all'], early_window=early, late_window=late,
        late_vs_early_increase=increase, spikes_over_30ms=spikes,
        windows=[dict(first_cycle=w['first_cycle'], blocking_ms=w['blocking_ms'], checkpoint_p99_ms=w['checkpoint_ms']['p99'],
                      reconciliation_p99_ms=w['reconciliation_ms']['p99'], cpu_mean_ms=w['cpu_ms']['mean'],
                      rss_mib=w['rss_mib_last'], working_set_max=w['working_set_max'], orders=w['orders_last'],
                      audit_entries=w['audit_last']) for w in windows],
        source_sha256=hashlib.sha256((path / 'BENCH.json').read_bytes()).hexdigest())


def profile_summary(path):
    data = json.loads((path / 'PROFILE.json').read_text(encoding='utf-8'))
    names = ('begin_recovery_cycle', 'run_paper_decision_cycle', 'run_paper_feedback_cycle', 'record_state_checkpoint',
             '_reconciliation_health', 'inspect_verified_prefix', 'reconcile_paper_state', '_state', 'digest', '_restore_state',
             'build_risk_inputs', 'append', 'checkpoint_state', 'reconcile', 'verify_live')
    result = {}
    for window, value in data['windows'].items():
        result[window] = {}
        for part in ('cycle', 'reconciliation'):
            functions = value[part]['functions']
            result[window][part] = dict(tottime_ms=value[part]['tottime_per_cycle_ms'], cumulative_ms={
                name: round(sum(x['cumtime_ms'] for key, x in functions.items() if key.endswith(':' + name)), 3)
                for name in names if any(key.endswith(':' + name) for key in functions)})
    return dict(cycles=data['cycles'], wall_seconds=data['wall_seconds'], windows=result,
                note='cProfile per-cycle times (inflated by profiling), 10 cycles per window')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    evidence, output = Path(args.evidence), Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    final = evidence / 'final'
    benches = {path.name: bench_summary(path) for path in sorted(final.glob('bench_*')) if (path / 'BENCH.json').exists()}
    (output / 'BENCHMARKS.json').write_text(json.dumps(benches, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    profiles = dict(baseline_v2_2000=profile_summary(evidence / 'baseline_profile_2000'),
                    candidate_v3_9000=profile_summary(final / 'profile_v3_9000'))
    (output / 'PROFILES.json').write_text(json.dumps(profiles, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    equivalence = {path.name: json.loads(path.read_text(encoding='utf-8')) for path in sorted(final.glob('*.json'))
                   if path.name.startswith(('EQUIVALENCE', 'DETERMINISM'))}
    (output / 'EQUIVALENCE.json').write_text(json.dumps(equivalence, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({name: dict(completed=b['completed_cycles'], p99=b['blocking_all']['p99'], max=b['blocking_all']['max'],
                                 increase=b['late_vs_early_increase']) for name, b in benches.items()}, indent=1))


if __name__ == '__main__':
    main()
