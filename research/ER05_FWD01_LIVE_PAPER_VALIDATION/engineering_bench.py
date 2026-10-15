"""Offline differential/performance harness for the full and incremental owners.

Invoke this same file with --repository pointing at each source tree. Persistent
evidence is created exclusively outside that tree. No fixture clock is reported
as real elapsed time. Timings come from the unchanged native workload harness.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import sys
import time
from unittest.mock import patch
from uuid import UUID


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repository', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--incremental', action='store_true')
    p.add_argument('--cycles', type=int)
    p.add_argument('--no-fills',action='store_true',help='synthetic cancel/replace stress without trades; Risk unchanged')
    p.add_argument('--profile-work',action='store_true',help='count online parsed rows and projected cycles; timings are instrumented')
    p.add_argument('--instrument',action='store_true',help='measure nested checkpoint/journal stages; separate from physical budget qualification')
    p.add_argument('--profile', choices=('timed_flat','timed_fills','offline_churn','timed_churn'), default='offline_churn')
    args = p.parse_args()
    repo, out = Path(args.repository).resolve(), Path(args.output).resolve()
    if out.is_relative_to(repo):
        p.error('benchmark evidence must be outside the source tree')
    out.mkdir(parents=True, exist_ok=False)
    sys.path[:] = [str(repo)] + [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(Path(sys.base_prefix).resolve())]
    from recovery.recovery_benchmarks import benchmark_paper_qualification as bench
    from recovery.recovery_benchmarks.benchmark_state_bridge import peak_working_set
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from recovery.recovery_files.history_inspection import inspect_recovery_history
    from recovery.recovery_files.paper_reconciliation import reconcile_paper_state
    from recovery.recovery_tests.test_supervised_session import private_session
    from paper_execution.paper_files.paper_models import AggressiveTradeEvent
    from recovery.recovery_files import state_bridge as bridge
    work={}
    if args.profile_work:
        original_history,original_projection=bridge._history,bridge._restore_state
        def history(rows,*args,**kw):
            cursor=kw.get('_cursor')
            start=cursor['state'][0] if cursor else 0
            amount=len(rows)-start
            work['history_rows']=work.get('history_rows',0)+amount
            work['max_history_rows_per_call']=max(work.get('max_history_rows_per_call',0),amount)
            return original_history(rows,*args,**kw)
        def projection(state,genesis,history,*args,**kw):
            previous=kw.get('_verified_previous')
            amount=len(history)-(previous[1] if previous else 0)
            work['projected_cycles']=work.get('projected_cycles',0)+amount
            work['max_projected_cycles_per_checkpoint']=max(work.get('max_projected_cycles_per_checkpoint',0),amount)
            return original_projection(state,genesis,history,*args,**kw)
        bridge._history,bridge._restore_state=history,projection
    original_events=bench.synthetic_events
    if args.no_fills:
        def lifecycle_events(*args,**kwargs):
            return tuple(item for item in original_events(*args,**kwargs)
                         if not isinstance(getattr(item,'event',item),AggressiveTradeEvent))
        bench.synthetic_events=lifecycle_events
    # Load this harness's guard even when benchmarking the unmodified tree.
    import importlib.util
    spec = importlib.util.spec_from_file_location('fwd_offline_guard', Path(__file__).with_name('offline.py'))
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    offline_only = guard.offline_only
    original_init, original_halt = RecoveryCoordinator.initialize_fresh_session, RecoveryCoordinator.halt
    def initialize(owner, **kw):
        if args.incremental:
            kw['incremental_recovery'] = True
        return original_init(owner, **kw)
    reports = []
    def halt(owner):
        session = private_session(owner)
        if session.completed_cycles:
            inspection = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
            reports.append(asdict(reconcile_paper_state(inspection, session.paper)))
        return original_halt(owner)
    cases = [(args.profile, args.cycles-1)] if args.cycles else [(k,n) for k in bench.PROFILES for n in (0,1,2,10,25,50,100)]
    result = dict(python=sys.version, sqlite=sqlite3.sqlite_version, platform=platform.platform(),
                  incremental=args.incremental, stage_instrumented=args.instrument, cases={}, network='FORBIDDEN',
                  synthetic_trades='DISABLED_FOR_LIFECYCLE_STRESS' if args.no_fills else 'ORIGINAL_FIXTURE')
    for kind, horizon in cases:
        work.clear()
        reports.clear()
        start_wall, start_cpu = time.perf_counter(), time.process_time()
        with offline_only(), patch.object(RecoveryCoordinator,'initialize_fresh_session', initialize), \
                patch.object(RecoveryCoordinator,'halt',halt), patch.object(fresh_session,'uuid4',return_value=UUID(int=1)):
            sample = bench.trajectory(out / f'{kind}_{horizon}', kind, max_checkpoint=horizon,
                reconciliation_repeats=1, instrumented=args.instrument, trace_all=True)
        keys = ('completed_cycles','journal_records','counts','risk_reasons','accounting','orders_retained',
                'audit_entries','processed_fill_ids','normalized_final_state_sha256','normalized_journal_sha256',
                'quarantine_reason','clean_halt','quarantine','halt_denied','aborted_at_checkpoint','error','stopped_by_safety')
        witness = {key:sample.get(key) for key in keys}
        witness['reconciliation_sha256'] = hashlib.sha256(json.dumps(reports,sort_keys=True,default=str).encode()).hexdigest()
        cycles = sample['all_cycles']
        timings = [row['event_loop_blocking_ms'] for row in cycles]
        decile = max(1,len(timings)//10)
        def mean(values):
            return sum(values)/len(values) if values else None
        result['cases'][f'{kind}@{horizon}'] = dict(witness=witness, wall_seconds=time.perf_counter()-start_wall,
            cpu_seconds=time.process_time()-start_cpu, peak_rss_bytes=peak_working_set(),
            early_decile_ms=mean(timings[:decile]), late_decile_ms=mean(timings[-decile:]),
            p99_loop_block_ms=sorted(timings)[min(len(timings)-1,int(len(timings)*.99))] if timings else None,
            samples=sample['samples'],online_bridge_work=dict(work) if args.profile_work else None)
        print(f'{kind}@{horizon}: {sample["completed_cycles"]} completed',flush=True)
        (out/'RESULTS.json').write_text(json.dumps(result,sort_keys=True,indent=1,default=str)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
