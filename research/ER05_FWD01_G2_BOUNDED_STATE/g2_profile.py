"""G2 Phase 0: cProfile windows over the unchanged native long_2000 workload.

Same workload as engineering_bench.py long_2000: offline_churn, synthetic trades
removed (--no-fills), opt-in incremental recovery, trace_all with one harness
reconciliation per cycle. Profiling is enabled only inside the declared windows;
the per-cycle event_loop_blocking_ms series of the other cycles is unprofiled.
Evidence is written outside the source tree. No network, no live session.
"""
import argparse
import cProfile
import io
import json
from pathlib import Path
import pstats
import sys
import time
from unittest.mock import patch
from uuid import UUID


KEYS = ('begin_recovery_cycle', 'record_state_checkpoint', 'run_paper_decision_cycle', 'run_paper_feedback_cycle',
        '_reconciliation_health', '_history', '_restore_state', '_state', 'digest', '_canonical_payload',
        '_is_canonical_text', 'audit_payload', 'audit_entry', 'read_snapshot', 'reconcile_paper_state',
        'inspect_verified_prefix', 'verified_records', 'append', 'active_orders', 'rejected_since', 'entries',
        'resolve_response_decision_id', '_cancel_pending_age', 'build_risk_inputs', 'evaluate_risk', '_verified_projection',
        '__post_init__', '_fill_registry', 'loads', 'dumps', 'run_oms_cycle', 'advance_to', 'orders_snapshot',
        'execution_responses_snapshot', 'committed', 'check', '_order', 'session_payload', 'build_order_inputs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--cycles', type=int, required=True)
    parser.add_argument('--windows', type=int, nargs='+', required=True, help='window end cycles; each covers 10 cycles')
    parser.add_argument('--incremental', action='store_true')
    parser.add_argument('--checkpoint-version', type=int, choices=(2, 3), default=2)
    parser.add_argument('--profile', default='offline_churn')
    parser.add_argument('--keep-fills', action='store_true')
    args = parser.parse_args()
    repo, out = Path(args.repository).resolve(), Path(args.output).resolve()
    if out.is_relative_to(repo):
        parser.error('evidence must be outside the source tree')
    out.mkdir(parents=True, exist_ok=False)
    sys.path[:] = [str(repo)] + [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(
        Path(sys.base_prefix).resolve())]
    from recovery.recovery_benchmarks import benchmark_paper_qualification as bench
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from paper_execution.paper_files.paper_models import AggressiveTradeEvent
    original_events = bench.synthetic_events
    if not args.keep_fills:
        bench.synthetic_events = lambda *a, **k: tuple(item for item in original_events(*a, **k)
            if not isinstance(getattr(item, 'event', item), AggressiveTradeEvent))
    windows = {end: range(end - 10, end) for end in args.windows}
    profiles = {end: (cProfile.Profile(), cProfile.Profile()) for end in windows}
    state = dict(index=0)

    def window_of(index):
        return next((end for end, cycles in windows.items() if index in cycles), None)

    original_cycle = RecoveryCoordinator.run_cycle
    original_timed = RecoveryCoordinator.run_timed_cycle
    original_recon = fresh_session._FreshPaperSession._reconciliation_health
    original_init = RecoveryCoordinator.initialize_fresh_session

    def profiled(function, slot):
        def wrapper(self, *a, **k):
            end = window_of(state['index'])
            if end is None:
                return function(self, *a, **k)
            profiler = profiles[end][slot]
            profiler.enable()
            try:
                return function(self, *a, **k)
            finally:
                profiler.disable()
        return wrapper

    def run_cycle(self, *a, **k):
        try:
            return profiled(original_cycle, 0)(self, *a, **k)
        finally:
            state['index'] += 1

    def run_timed(self, *a, **k):
        try:
            return profiled(original_timed, 0)(self, *a, **k)
        finally:
            state['index'] += 1

    def initialize(owner, **kw):
        if args.incremental:
            kw['incremental_recovery'] = True
        if args.checkpoint_version == 3:
            kw['checkpoint_version'] = 3
        return original_init(owner, **kw)

    started = time.perf_counter()
    with patch.object(RecoveryCoordinator, 'run_cycle', run_cycle), \
            patch.object(RecoveryCoordinator, 'run_timed_cycle', run_timed), \
            patch.object(RecoveryCoordinator, 'initialize_fresh_session', initialize), \
            patch.object(fresh_session._FreshPaperSession, '_reconciliation_health', profiled(original_recon, 1)), \
            patch.object(fresh_session, 'uuid4', return_value=UUID(int=1)):
        sample = bench.trajectory(out / 'trajectory', args.profile, max_checkpoint=args.cycles - 1,
                                  reconciliation_repeats=1, instrumented=False, trace_all=True)
    result = dict(repository=str(repo), cycles=args.cycles, profile=args.profile, incremental=args.incremental,
                  fills=args.keep_fills, wall_seconds=time.perf_counter() - started,
                  completed_cycles=sample.get('completed_cycles'), error=sample.get('error'),
                  blocking_ms=[row['event_loop_blocking_ms'] for row in sample['all_cycles']],
                  reconciliation_ms=[s['reconciliation_repeated_ms'][0] for s in sample['samples']],
                  audit_entries=[s['audit_entries'] for s in sample['samples']],
                  orders_retained=[s['orders_retained'] for s in sample['samples']], windows={})
    for end, (cycle_profile, recon_profile) in profiles.items():
        entry = {}
        for name, profiler in (('cycle', cycle_profile), ('reconciliation', recon_profile)):
            stats = pstats.Stats(profiler)
            total = sum(v[3] for v in stats.stats.values() if v)  # not meaningful; use tottime sum
            tottime = sum(v[2] for v in stats.stats.values())
            functions = {}
            for (filename, line, function), (cc, nc, tt, ct, callers) in stats.stats.items():
                if function in KEYS or tt > 0.002 * max(tottime, 1e-9):
                    label = f'{Path(filename).name}:{line}:{function}'
                    functions[label] = dict(calls=nc, tottime_ms=tt * 100, cumtime_ms=ct * 100)  # per cycle (10 cycles)
            buffer = io.StringIO()
            pstats.Stats(profiler, stream=buffer).sort_stats('cumulative').print_stats(45)
            (out / f'window_{end}_{name}.txt').write_text(buffer.getvalue(), encoding='utf-8')
            profiler.dump_stats(out / f'window_{end}_{name}.prof')
            entry[name] = dict(tottime_per_cycle_ms=tottime * 100, functions=functions)
        result['windows'][end] = entry
    (out / 'PROFILE.json').write_text(json.dumps(result, indent=1, sort_keys=True), encoding='utf-8')
    print(json.dumps(dict(completed=result['completed_cycles'], wall=result['wall_seconds'],
                          windows={k: {n: round(v[n]['tottime_per_cycle_ms'], 2) for n in v} for k, v in result['windows'].items()})))


if __name__ == '__main__':
    main()
