"""Same real workload for R1-F and R1-F.1; ONE fresh process per sample.

Windows-only measurement of PeakWorkingSetSize (GetProcessMemoryInfo), sampled
after restoration and full owner equality, before result aggregation. Includes
Python/imports/SQLite/live and restored owners; excludes other processes and
the kernel file cache. Instrumented methods still call the real implementations.
Native SQLite COMMIT is timed separately from append validation/serialization.
Payload bytes read count decoded API data, not physical disk traffic.

From a repository root:
    python -B recovery/recovery_benchmarks/benchmark_state_bridge.py . --cycles 40 --optimized
Omit --optimized and point at fd8f245 to reproduce the original v1 baseline.
Repeat in three independent processes at 40, 80 and 160. For comparison use
sequential repetitions at 40/80 and three concurrent processes at 160 on BOTH
versions. No runtime threshold is a correctness assertion.
"""
import argparse, ctypes, json, math, platform, sqlite3, statistics, subprocess, sys, tempfile, time
from contextlib import ExitStack, closing
from pathlib import Path

def peak_working_set():
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
            'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.argtypes = []
    process.restype = wintypes.HANDLE
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    assert query(process(), ctypes.byref(counters), counters.cb)
    return counters.PeakWorkingSetSize

def sample(repository, count, optimized):
    sys.path.insert(0, str(repository))
    from dataclasses import replace
    from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config, step, carry, schedule, fill_events
    from recovery.recovery_tests.test_state_bridge import genesis, begin, checkpoint, state
    from recovery.recovery_files import state_bridge as bridge, state_codec as codec
    from recovery.recovery_files.durable_journal import DurableJournal
    from recovery.recovery_files.feedback_batch_journal import make_journal_before_apply_feedback
    from recovery.recovery_files.prepared_batch_journal import make_journal_before_route
    metrics = dict(read_calls=0, records_read=0, payload_bytes_read=0, history_calls=0,
                   prefix_calls=0, prefix_records_hashed=0, projection_calls=0)
    phase = 'setup'
    appends = {}
    sql_commits = {}
    original_connect = sqlite3.connect
    class TimedConnection(sqlite3.Connection):
        def execute(connection, sql, *args, **kwargs):
            if sql != 'COMMIT':
                return super().execute(sql, *args, **kwargs)
            start = time.perf_counter_ns()
            try:
                return super().execute(sql, *args, **kwargs)
            finally:
                sql_commits.setdefault(phase, []).append((time.perf_counter_ns() - start) / 1e6)
    def connect(*args, **kwargs):
        return original_connect(*args, **dict(kwargs, factory=TimedConnection))
    sqlite3.connect = connect
    original_read = DurableJournal._read_checked
    def read(*args, **kwargs):
        result = original_read(*args, **kwargs)
        metrics['read_calls'] += 1
        metrics['records_read'] += len(result)
        metrics['payload_bytes_read'] += sum(len(item.payload_json) for item in result)
        return result
    DurableJournal._read_checked = staticmethod(read)
    for name, counter in (('_history', 'history_calls'), ('_prefix_digest', 'prefix_calls'), ('_restore_state', 'projection_calls')):
        original = getattr(bridge, name)
        def wrapper(*args, _original=original, _counter=counter, **kwargs):
            metrics[_counter] += 1
            if _counter == 'prefix_calls':
                metrics['prefix_records_hashed'] += len(args[0])
            elif _counter == 'history_calls' and hasattr(bridge, '_PrefixDigest'):
                metrics['prefix_records_hashed'] += len(args[0])
            return _original(*args, **kwargs)
        setattr(bridge, name, wrapper)
    original_append = DurableJournal.append
    def append(journal, **kwargs):
        start = time.perf_counter_ns()
        try:
            return original_append(journal, **kwargs)
        finally:
            appends.setdefault((phase, kwargs['event_type']), []).append((time.perf_counter_ns() - start) / 1e6)
    DurableJournal.append = append
    begin_ms, checkpoint_ms, recovery_ms, engine_ms = [], [], [], []
    with tempfile.TemporaryDirectory(prefix='stark-r1f1-bench-') as directory, ExitStack() as stack:
        path = Path(directory) / 'journal.sqlite3'
        journal = stack.enter_context(DurableJournal(path))
        values = runtime()
        reference = genesis(journal, values)
        started = time.perf_counter()
        cpu_started = time.process_time()
        for index in range(count):
            phase = 'begin'
            start = time.perf_counter_ns()
            begin(journal, reference, index)
            begin_ms.append((time.perf_counter_ns() - start) / 1e6)
            phase = 'engine'
            offset = 2.0 * ((index // 6) % 2)
            values['market_state'] = replace(values['market_state'], best_bid=99.95 + offset, best_ask=100.05 + offset)
            if index == 0:
                schedule(values, fill_events())
            if index > 0 and index % 20 == 10:
                active = values['order_store'].active_orders('BTC/USDT')
                if active:
                    order = active[0]
                    at = values['paper_exchange'].current_time_ms + 15
                    from paper_execution.paper_files.paper_models import BookLevelUpdate, AggressiveTradeEvent
                    schedule(values, (BookLevelUpdate(order.symbol, order.side, order.price, 0.0, at - 1),
                        AggressiveTradeEvent(order.symbol, 'SELL' if order.side == 'BID' else 'BUY',
                            order.price - 1 if order.side == 'BID' else order.price + 1, 0.1, at, f'trade-bench-{index}')))
            hook_ms = []
            def timed_hook(callback):
                def observe(*args, **kwargs):
                    start = time.perf_counter_ns()
                    try:
                        return callback(*args, **kwargs)
                    finally:
                        hook_ms.append((time.perf_counter_ns() - start) / 1e6)
                return observe
            setup_start = time.perf_counter_ns()
            before_route = timed_hook(make_journal_before_route(journal, session_id=reference.session_id,
                    batch_id=f'intent-{index}', decision_id=f'decision-{index}', decision_processed_at_ms=5000 + 2 * index),
            )
            before_feedback = timed_hook(make_journal_before_apply_feedback(journal, session_id=reference.session_id,
                    feedback_batch_id=f'feedback-{index}', observing_cycle_id=f'decision-{index}', feedback_processed_at_ms=5001 + 2 * index))
            setup_ms = (time.perf_counter_ns() - setup_start) / 1e6
            start = time.perf_counter_ns()
            result = step(values, index=index, target=1040 + 40 * index, kill=index >= count - 3,
                          before_route=before_route, before_apply_feedback=before_feedback)
            values = carry(values, result)
            engine_ms.append((time.perf_counter_ns() - start) / 1e6)
            phase = 'checkpoint'
            start = time.perf_counter_ns()
            if not optimized:
                checkpoint(journal, reference, values, result, index)
            else:
                bridge.record_state_checkpoint(journal, session_config(), verified_genesis=reference,
                    checkpoint_id=f'checkpoint-{index}', completed_step=result, payload_version=2,
                    **{name: values[name] for name in ('order_store', 'audit_trail', 'accounting_state', 'processed_fill_ids',
                                                     'risk_session', 'id_generator', 'local_time_guard')})
            checkpoint_ms.append((time.perf_counter_ns() - start) / 1e6)
            engine_ms[-1] -= sum(hook_ms)
            recovery_ms.append(begin_ms[-1] + checkpoint_ms[-1] + setup_ms + sum(hook_ms))
            if (index + 1) % 40 == 0:
                print(json.dumps(dict(progress_cycles=index+1, total_cycles=count,
                    elapsed_s=round(time.perf_counter()-started, 3))), file=sys.stderr, flush=True)
        elapsed = time.perf_counter() - started
        cycle_cpu_s = time.process_time() - cpu_started
        journal.close()
        before_restore = dict(metrics)
        phase = 'restore'
        cpu_restore_start = time.process_time()
        start = time.perf_counter_ns()
        restored = bridge.restore_owners(path, session_config(), verified_genesis=reference)
        restore_ms = (time.perf_counter_ns() - start) / 1e6
        restore_cpu_ms = 1000 * (time.process_time() - cpu_restore_start)
        from recovery.recovery_tests.test_state_bridge import restored_state
        assert state(values) == restored_state(restored)
        peak_bytes = peak_working_set()
        with closing(sqlite3.connect(path)) as database:
            records = database.execute('SELECT event_type, payload_json FROM journal_records ORDER BY sequence').fetchall()
        checkpoints = [len(payload.encode('utf-8')) for kind, payload in records if kind == 'RECOVERY_STATE_CHECKPOINT']
        audit = [codec.audit_payload(entry) for entry in values['audit_trail'].entries()]
        state_payload = state(values)
        size = lambda value: len(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('utf-8'))
        audit_types = {}
        for entry in values['audit_trail'].entries():
            name = entry.event_type.value
            if entry.plan is not None:
                name += ':' + entry.plan.status.value
            audit_types[name] = audit_types.get(name, 0) + 1
        total_bytes = sum(len(payload.encode('utf-8')) for _, payload in records)
        commits = appends[('checkpoint', 'RECOVERY_STATE_CHECKPOINT')]
        result = dict(benchmark_version=2, cycles=count, optimized=optimized, elapsed_s=elapsed,
            cycle_cpu_s=cycle_cpu_s, restore_cpu_ms=restore_cpu_ms, sqlite_bytes=path.stat().st_size,
            record_payload_bytes=total_bytes, bytes_per_cycle=total_bytes/count,
            checkpoint_mean_bytes=statistics.mean(checkpoints), checkpoint_max_bytes=max(checkpoints),
            audit_bytes=size(audit), audit_entries=len(audit), audit_types=audit_types,
            orders_bytes=size(state_payload['orders']), indices_bytes=size(state_payload['exchange_index']),
            fill_registry_bytes=size([codec._response(value) for value in restored.fill_responses]),
            orders_count=len(state_payload['orders']), fills_count=len(restored.fill_responses),
            recovery_mean_ms=statistics.mean(recovery_ms), recovery_p95_ms=sorted(recovery_ms)[math.ceil(.95*count)-1],
            begin_mean_ms=statistics.mean(begin_ms), checkpoint_mean_ms=statistics.mean(checkpoint_ms),
            checkpoint_validation_mean_ms=statistics.mean([total-commit for total,commit in zip(checkpoint_ms, commits)]),
            checkpoint_append_commit_mean_ms=statistics.mean(commits), engine_mean_ms=statistics.mean(engine_ms),
            checkpoint_sqlite_commit_mean_ms=statistics.mean(sql_commits['checkpoint']),
            restore_ms=restore_ms, peak_working_set_bytes=peak_bytes, work_during_cycles=before_restore,
            work_including_restore=metrics, owner_digest=codec.digest(state_payload), python=sys.version.split()[0],
            sqlite_version=sqlite3.sqlite_version, platform=platform.platform())
        return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('repository', type=Path)
    parser.add_argument('--cycles', type=int, required=True)
    parser.add_argument('--optimized', action='store_true')
    arguments = parser.parse_args()
    print(json.dumps(sample(arguments.repository.resolve(), arguments.cycles, arguments.optimized), sort_keys=True), flush=True)
