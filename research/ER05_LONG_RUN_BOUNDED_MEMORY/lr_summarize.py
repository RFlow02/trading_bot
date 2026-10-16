"""Summarize Phase A raw evidence into a small, committed JSON (raw data stays external)."""
import argparse
import hashlib
import json
from pathlib import Path

from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import quantiles

STAGES = ('reconciliation', 'journal_start', 'decision_other', 'risk_inputs_other', 'risk_order_inputs', 'risk_engine',
          'oms', 'oms_rejected_since', 'paper_advance', 'journal_prepared', 'feedback_accounting', 'journal_feedback',
          'checkpoint', 'diag_orders_digest', 'diag_other', 'gc')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def window(rows, first, last):
    part = [r for r in rows if first <= r['cycle'] < last and not r['profiled']]
    if not part:
        return None
    stages = {name: sum(r['stages'].get(name, 0.) for r in part) / len(part) for name in STAGES}
    stages['gc_gen2'] = sum(r['stages'].get('gc_gen2', 0.) for r in part) / len(part)
    full = [r['full_cycle_ms'] for r in part]
    stages['unattributed'] = sum(full) / len(full) - sum(stages[name] for name in STAGES)
    return dict(first=first, last=last, n=len(part), full_cycle_ms=quantiles(full), mean_stage_ms=stages,
                rss_mib=part[-1]['rss_mib'], working_set=part[-1]['working_set'])


def profile_summary(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    bench = json.loads((Path(path).parent / 'bench' / 'RESULT.json').read_text(encoding='utf-8'))
    rows = data['rows']
    windows = [window(rows, first, first + 500) for first in (0, 500, 900, 2500, 4400, 6500, 8400)]
    loop_windows = []
    for first in range(0, len(bench['rows']), 1000):
        part = bench['rows'][first:first + 1000]
        pauses = [g for g in bench['gc'] if first <= g['cycle'] < first + 1000]
        loop_windows.append(dict(first=first, loop_ms=quantiles([r['loop_ms'] for r in part]),
            diagnostic_ms=quantiles([r['diagnostic_ms'] for r in part]), over_250=sum(r['loop_ms'] > 250 for r in part),
            over_120=sum(r['loop_ms'] > 120 for r in part), rss_mib=part[-1]['rss_mib'], orders=part[-1]['orders'],
            working_set=part[-1]['working_set'], fills=part[-1]['fills'], rejects=part[-1]['rejects'],
            gc_max_ms={str(g): max([p['ms'] for p in pauses if p['generation'] == g], default=0.) for g in (0, 1, 2)},
            gc2_count=sum(p['generation'] == 2 for p in pauses)))
    marks = {}
    for mark, value in data['marks_inventory'].items():
        marks[mark] = {key: value[key] for key in ('sizes', 'retained_exclusive', 'retained_standalone', 'gc_tracked_objects',
                                                  'gc_generation_sizes', 'top_types', 'referrers', 'journal_bytes', 'rss_mib',
                                                  'restart_probe', 'inventory_ms') if key in value}
    bench_summary = {k: v for k, v in data['bench'].items() if k not in ('budget_exceedances',)}
    bench_summary['budget_exceedance_counts'] = {k: len(v) for k, v in data['bench']['budget_exceedances'].items()}
    return dict(source=str(path), source_sha256=sha256(path), bench_result_sha256=sha256(Path(path).parent / 'bench' / 'RESULT.json'),
                bench=bench_summary, stage_windows=[w for w in windows if w], loop_windows=loop_windows, marks=marks,
                cprofile_top=dict((k, v[:15]) for k, v in data['cprofile_windows'].items()), gc_collections=data['gc_collections'])


def bench_summary(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    keep = ('loop_ms', 'owner_ms', 'diagnostic_ms', 'over_65', 'over_120', 'over_250', 'rss_mib', 'peak_rss_mib', 'gc',
            'gc_tracked_objects', 'resident', 'history', 'journal_bytes', 'index_lookups', 'index_lookup_ms')
    return dict(source_sha256=sha256(path), **{k: data[k] for k in ('profile', 'requested', 'completed', 'checkpoint_version',
        'diagnostics', 'error', 'counts', 'risk_reasons', 'loop_ms', 'exceedances', 'wall_s', 'cpu_s', 'halt_ms', 'halt_error',
        'quarantine_marker', 'probes', 'final_probes', 'gc_totals', 'health_causes')},
        windows=[dict(first=w['first'], last=w['last'], **{k: w[k] for k in keep}) for w in data['windows']])


def phase_c(raw, folder='phase_c'):
    result = {}
    root = raw / folder
    for path in sorted(root.glob('*/BENCH.json')) if root.exists() else ():
        result[path.parent.name] = bench_summary(path)
    for name, file in (('differential', 'DIFFERENTIAL.json'), ('legacy42', 'LEGACY42.json')):
        for path in sorted(root.glob(f'*/{file}')) if root.exists() else ():
            data = json.loads(path.read_text(encoding='utf-8'))
            if name == 'differential':
                result[name] = dict(source_sha256=sha256(path), cases={k: dict(verdict=v['verdict'], differences=v['differences'],
                    completed_cycles=v['completed_cycles'], replay=v['replay'], health_causes=v['health_causes'])
                    for k, v in data['cases'].items()})
            else:
                result[name] = dict(source_sha256=sha256(path), identical_outcomes=data['identical_outcomes'],
                    scenarios=data['scenarios'], status={k: v['status'] for k, v in data['results'].items()})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--phase', choices=('A', 'C', 'C5', 'C6'), default='A')
    args = parser.parse_args()
    raw = Path(args.raw)
    if args.phase in ('C', 'C5', 'C6'):
        folder = dict(C='phase_c', C5='phase_c5', C6='phase_c6')[args.phase]
        result = dict(schema='STARK_LONG_RUN_PHASE_C_SUMMARY_V1', branch_head='long-run-bounded-memory',
                      d_lr_5=args.phase in ('C5', 'C6'), d_lr_6=args.phase == 'C6', d_lr_8=args.phase == 'C6',
                      **phase_c(raw, folder))
        Path(args.output).write_text(json.dumps(result, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        return
    result = dict(schema='STARK_LONG_RUN_PHASE_A_SUMMARY_V1', baseline='595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9')
    for name in ('diagnostics_9000', 'combined_9000'):
        path = raw / 'phase_a' / name / 'LR_PROFILE.json'
        if path.exists():
            result[name] = profile_summary(path)
    traced = raw / 'phase_a' / 'diagnostics_tracemalloc_3000' / 'LR_TRACEMALLOC.json'
    if traced.exists():
        data = json.loads(traced.read_text(encoding='utf-8'))
        result['tracemalloc_3000'] = dict(source_sha256=sha256(traced),
            growth={k: v[:20] for k, v in data['growth'].items()})
    gc_runs = {}
    for path in sorted((raw / 'phase_b5').glob('*/GC_EXPERIMENT.json')) if (raw / 'phase_b5').exists() else ():
        data = json.loads(path.read_text(encoding='utf-8'))
        gc_runs[path.parent.name] = dict(source_sha256=sha256(path), policy=data['policy'], every=data['every'],
            loop_ms=data['bench']['loop_ms'], completed=data['bench']['completed'], replay_ms=data['bench']['replay_ms'],
            halt_ms=data['bench']['halt_ms'], peak_rss_mib=data['bench']['peak_rss_mib'], windows=data['windows'],
            slack_ms=data['slack_ms'], frozen_at_end=data['frozen_at_end'], freed_after_unfreeze=data['freed_after_unfreeze'])
    if gc_runs:
        result['gc_experiments'] = gc_runs
    Path(args.output).write_text(json.dumps(result, indent=1, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
