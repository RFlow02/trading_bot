"""G2 performance acceptance on the native long workload (same as FWD-01 long_2000).

offline_churn, synthetic trades removed by default (--keep-fills keeps them),
opt-in incremental recovery, one harness reconciliation per cycle (trace_all),
no cProfile. Modes: v2 (FWD-01 path) or v3 (bounded checkpoints). Per cycle:
event-loop blocking (the harness measure), checkpoint and reconciliation time,
process CPU, working-set RSS, v3 working-set size, retained orders and audit
entries. Windows of 100 cycles get p50/p95/p99/max. Evidence outside the tree.
"""
import argparse
import ctypes
import gc
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from uuid import UUID


def memory():
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
            'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.argtypes, process.restype = [], wintypes.HANDLE
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    assert query(process(), ctypes.byref(counters), counters.cb)
    return counters.WorkingSetSize, counters.PeakWorkingSetSize


def quantiles(values):
    ordered = sorted(values)
    pick = lambda q: ordered[min(len(ordered) - 1, int(q * len(ordered)))]
    return dict(n=len(ordered), mean=sum(ordered) / len(ordered), p50=pick(.5), p95=pick(.95), p99=pick(.99), max=ordered[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('v2', 'v3'), required=True)
    parser.add_argument('--cycles', type=int, required=True)
    parser.add_argument('--profile', default='offline_churn')
    parser.add_argument('--keep-fills', action='store_true')
    parser.add_argument('--window', type=int, default=100)
    parser.add_argument('--gc-log', action='store_true', help='record per-cycle garbage-collection time by generation')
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
    from recovery.recovery_tests.test_supervised_session import private_session
    from paper_execution.paper_files.paper_models import AggressiveTradeEvent
    original_events = bench.synthetic_events
    if not args.keep_fills:
        bench.synthetic_events = lambda *a, **k: tuple(item for item in original_events(*a, **k)
            if not isinstance(getattr(item, 'event', item), AggressiveTradeEvent))
    rows, current = [], {}
    collected = dict(ms=[0.0, 0.0, 0.0], started=None)

    def on_gc(phase, info):
        if phase == 'start':
            collected['started'] = time.perf_counter_ns()
        elif collected['started'] is not None:
            collected['ms'][info['generation']] += (time.perf_counter_ns() - collected['started']) / 1e6
            collected['started'] = None

    if args.gc_log:
        gc.callbacks.append(on_gc)
    original_checkpoint = fresh_session.record_state_checkpoint
    original_cycle, original_timed = RecoveryCoordinator.run_cycle, RecoveryCoordinator.run_timed_cycle
    original_init = RecoveryCoordinator.initialize_fresh_session

    def checkpoint(*a, **k):
        started = time.perf_counter_ns()
        try:
            return original_checkpoint(*a, **k)
        finally:
            current['checkpoint_ms'] = (time.perf_counter_ns() - started) / 1e6

    def measured(function):
        def wrapper(self, *a, **k):
            cpu = time.process_time()
            collected['ms'] = [0.0, 0.0, 0.0]
            try:
                return function(self, *a, **k)
            finally:
                session = private_session(self)
                rss, peak = memory()
                prefix = session.journal._verified_prefix if session.journal is not None else None
                state = getattr(prefix, 'state', None)
                rows.append(dict(cpu_ms=(time.process_time() - cpu) * 1e3, rss=rss, peak_rss=peak,
                    gc_ms=list(collected['ms']) if args.gc_log else None,
                    checkpoint_ms=current.pop('checkpoint_ms', None),
                    working_set=None if state is None else len(state.working),
                    retired=None if state is None else len(state.retired),
                    orders=len(session.store.orders_by_client_id), audit=session.audit.entry_count()
                        if hasattr(session.audit, 'entry_count') else len(session.audit.entries())))
        return wrapper

    def initialize(owner, **kw):
        kw['incremental_recovery'] = True
        if args.mode == 'v3':
            kw['checkpoint_version'] = 3
        return original_init(owner, **kw)

    started_wall, started_cpu = time.perf_counter(), time.process_time()
    with patch.object(RecoveryCoordinator, 'run_cycle', measured(original_cycle)), \
            patch.object(RecoveryCoordinator, 'run_timed_cycle', measured(original_timed)), \
            patch.object(RecoveryCoordinator, 'initialize_fresh_session', initialize), \
            patch.object(fresh_session, 'record_state_checkpoint', checkpoint), \
            patch.object(fresh_session, 'uuid4', return_value=UUID(int=1)):
        sample = bench.trajectory(out / 'trajectory', args.profile, max_checkpoint=args.cycles - 1,
                                  reconciliation_repeats=1, instrumented=False, trace_all=True)
    blocking = [row['event_loop_blocking_ms'] for row in sample['all_cycles']]
    reconciliation = [s['reconciliation_repeated_ms'][0] for s in sample['samples']]
    for index, row in enumerate(rows[:len(blocking)]):
        row.update(blocking_ms=blocking[index], reconciliation_ms=reconciliation[index] if index < len(reconciliation) else None)
    windows = []
    for start in range(0, len(blocking), args.window):
        part = rows[start:start + args.window]
        if not part:
            continue
        windows.append(dict(first_cycle=start, last_cycle=start + len(part) - 1,
            blocking_ms=quantiles([r['blocking_ms'] for r in part]),
            checkpoint_ms=quantiles([r['checkpoint_ms'] for r in part if r['checkpoint_ms'] is not None] or [0]),
            reconciliation_ms=quantiles([r['reconciliation_ms'] for r in part if r['reconciliation_ms'] is not None] or [0]),
            cpu_ms=quantiles([r['cpu_ms'] for r in part]), rss_mib_last=part[-1]['rss'] / 2**20,
            working_set_max=max((r['working_set'] or 0) for r in part), orders_last=part[-1]['orders'],
            audit_last=part[-1]['audit']))
    result = dict(mode=args.mode, cycles_requested=args.cycles, profile=args.profile, fills=args.keep_fills,
        python=sys.version, completed_cycles=sample.get('completed_cycles'), error=sample.get('error'),
        stopped_by_safety=sample.get('stopped_by_safety'), quarantine_reason=sample.get('quarantine_reason'),
        accounting=sample.get('accounting'), counts=sample.get('counts'),
        normalized_final_state_sha256=sample.get('normalized_final_state_sha256'),
        wall_seconds=time.perf_counter() - started_wall, cpu_seconds=time.process_time() - started_cpu,
        peak_rss_mib=memory()[1] / 2**20, blocking_all=quantiles(blocking) if blocking else None,
        windows=windows, rows=rows)
    (out / 'BENCH.json').write_text(json.dumps(result, indent=1, sort_keys=True, default=str) + '\n', encoding='utf-8')
    print(json.dumps(dict(completed=result['completed_cycles'], wall=round(result['wall_seconds'], 1),
        first=windows[1]['blocking_ms'] if len(windows) > 1 else None, last=windows[-1]['blocking_ms'] if windows else None)))


if __name__ == '__main__':
    main()
