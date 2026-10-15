"""Long-run Phase A: stdlib profiler over the UNCHANGED consolidation audit workload.

The workload is research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench.run,
called unmodified (same frozen E3B-4 policy, constructed events, native owners,
checkpoint v3, reconciliation observed every cycle, V2 diagnostics). This tool
only observes: it wraps owner functions with exclusive stage timers, records GC
pauses per stage, and at declared marks (between cycles, outside the timed
window) inventories containers, retained sizes, type counts and referrers, and
runs an independent restart probe on a byte copy of the journal in a fresh
process. Nothing here changes owner behaviour or the journal.

Constructed events are NOT market evidence. Evidence is written outside the
repository. No network, no live session, no dependency.
"""
import argparse
import cProfile
from collections import Counter, defaultdict
from dataclasses import asdict
import gc
import io
import json
import os
from pathlib import Path
import pstats
import shutil
import subprocess
import sys
import time
import tracemalloc
import types

from research.ER05_FWD01_ENGINEERING_CONSOLIDATION import audit_bench
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only

REPO = Path(__file__).resolve().parents[2]
SKIP = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType, types.MethodType,
        types.CodeType, types.FrameType, types.WrapperDescriptorType, types.MethodWrapperType,
        types.MethodDescriptorType, types.GetSetDescriptorType, types.MemberDescriptorType)
RESTART_PROBE = r'''
import json, sys, time, tracemalloc
sys.path.insert(0, sys.argv[1])
from recovery.recovery_files.durable_journal import DurableJournal, JournalRecord
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.state_bridge import restore_owners
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import memory
path, genesis, traced = sys.argv[2], JournalRecord(**json.loads(sys.argv[3])), sys.argv[4] == "1"
base = memory()
if traced:
    tracemalloc.start(1)
out = {}
t = time.perf_counter_ns()
with DurableJournal(path) as journal:
    records = journal.read_records()
out["read_records_ms"] = (time.perf_counter_ns() - t) / 1e6
out["records"] = len(records)
out["payload_bytes"] = sum(len(r.payload_json.encode()) for r in records)
del records
t = time.perf_counter_ns()
restored = restore_owners(path, risk_config(), verified_genesis=genesis)
out["restore_owners_ms"] = (time.perf_counter_ns() - t) / 1e6
del restored
t = time.perf_counter_ns()
inspection = inspect_recovery_history(path, risk_config(), verified_genesis=genesis)
out["inspect_recovery_history_ms"] = (time.perf_counter_ns() - t) / 1e6
del inspection
if traced:
    out["traced_peak_mib"] = tracemalloc.get_traced_memory()[1] / 2**20
rss, peak = memory()
out.update(base_rss_mib=base[0] / 2**20, end_rss_mib=rss / 2**20, process_peak_mib=peak / 2**20)
print(json.dumps(out))
'''


class Stages:
    """Exclusive per-stage wall time for the current cycle; GC pauses are their own stage."""

    def __init__(self):
        self.stack, self.cycle, self.gc_gen = [], defaultdict(float), Counter()
        self.gc_start = None

    def wrap(self, name, function):
        def wrapper(*args, **kwargs):
            frame = [perf(), 0]
            self.stack.append(frame)
            try:
                return function(*args, **kwargs)
            finally:
                self.stack.pop()
                elapsed = perf() - frame[0]
                self.cycle[name] += (elapsed - frame[1]) / 1e6
                if self.stack:
                    self.stack[-1][1] += elapsed
        wrapper.__wrapped__ = function
        return wrapper

    def gc_callback(self, phase, info):
        if phase == 'start':
            self.gc_start = perf()
        elif self.gc_start is not None:
            pause = perf() - self.gc_start
            self.gc_start = None
            self.cycle['gc'] += pause / 1e6
            self.cycle['gc_gen%d' % info['generation']] += pause / 1e6
            self.gc_gen[info['generation']] += 1
            if self.stack:
                self.stack[-1][1] += pause

    def drain(self):
        values, self.cycle = dict(self.cycle), defaultdict(float)
        return values


perf = time.perf_counter_ns


def retained(roots, seen):
    """sys.getsizeof over objects reachable from roots and not already seen."""
    size = count = 0
    stack = list(roots)
    while stack:
        item = stack.pop()
        key = id(item)
        if key in seen:
            continue
        seen.add(key)
        if isinstance(item, SKIP):
            continue
        size += sys.getsizeof(item)
        count += 1
        stack.extend(gc.get_referents(item))
    return size, count


def journal_bytes(path):
    return {suffix or 'db': (Path(str(path) + suffix).stat().st_size if Path(str(path) + suffix).exists() else 0)
            for suffix in ('', '-wal', '-shm')}


def run(out, profile, cycles, marks, profile_window, probe_python, restart_probe):
    out.mkdir(parents=True, exist_ok=False)
    from integration.integration_files import paper_closed_loop, paper_decision_cycle, risk_gate, risk_inputs_builder
    from oms.oms_files.order_store import OrderStore
    from paper_execution.paper_files.paper_exchange import PaperExchange
    from recovery.recovery_files import fresh_session, state_bridge, supervised_trial
    stages = Stages()
    captured = {}
    rows, mark_rows, profiles = [], {}, {}
    state = dict(cycle_start=None, profiler=None)

    patches = []

    def patch(owner, name, label, factory=None):
        original = getattr(owner, name)
        patches.append((owner, name, original))
        setattr(owner, name, factory(original) if factory else stages.wrap(label, original))

    def wrap_factory(label):
        def factory(original):
            def make(*args, **kwargs):
                return stages.wrap(label, original(*args, **kwargs))
            return make
        return factory

    patch(fresh_session, 'begin_recovery_cycle', 'journal_start')
    patch(fresh_session, 'record_state_checkpoint', 'checkpoint')
    patch(fresh_session, 'make_journal_before_route', None, wrap_factory('journal_prepared'))
    patch(fresh_session, 'make_journal_before_apply_feedback', None, wrap_factory('journal_feedback'))
    patch(paper_closed_loop, 'run_paper_decision_cycle', 'decision_other')
    patch(paper_closed_loop, 'run_paper_feedback_cycle', 'feedback_accounting')
    patch(risk_gate, 'build_risk_inputs', 'risk_inputs_other')
    patch(risk_inputs_builder, 'build_order_inputs', 'risk_order_inputs')
    patch(risk_gate, 'evaluate_risk', 'risk_engine')
    patch(paper_decision_cycle, 'run_oms_cycle', 'oms')
    patch(PaperExchange, 'advance_to', 'paper_advance')
    patch(OrderStore, 'rejected_since', 'oms_rejected_since')
    patch(supervised_trial, 'orders_digest', 'diag_orders_digest')
    patch(supervised_trial.SupervisedTrial, '_collect_diagnostics', 'diag_other')
    original_recon = fresh_session._FreshPaperSession._reconciliation_health
    original_private, original_memory = audit_bench.private_session, audit_bench.memory
    original_market_at = audit_bench.market_at

    def private_session(owner):
        captured['owner'] = owner
        captured['session'] = session = original_private(owner)
        return session

    def collect(self, *args, **kwargs):
        captured['diag'] = self
        return collect.inner(self, *args, **kwargs)
    collect.inner = supervised_trial.SupervisedTrial._collect_diagnostics
    supervised_trial.SupervisedTrial._collect_diagnostics = collect

    def market_at(*args, **kwargs):
        # Called at the top of every audit_bench iteration, BEFORE its loop timer:
        # mark inventories and profiler toggles never enter loop_ms.
        session = captured.get('session')
        if session is not None:
            completed = session.completed_cycles
            harness = stages.drain()  # harness-only calls after the previous row (e.g. its reject count)
            if rows and harness:
                rows[-1]['harness_after'] = harness
            if state['profiler'] is not None and completed in profiles:
                state['profiler'].disable()
                state['profiler'] = None
            if completed in marks and completed not in mark_rows:
                mark_rows[completed] = inventory(completed)
            if any(completed == mark - profile_window for mark in marks if mark - profile_window > 0):
                state['profiler'] = profiles[completed + profile_window] = cProfile.Profile()
                state['profiler'].enable()
        return original_market_at(*args, **kwargs)

    def reconciliation(self):
        state['cycle_start'] = perf()
        return stages.wrap('reconciliation', original_recon)(self)

    def memory():
        value = original_memory()
        if state['cycle_start'] is not None:
            session = captured['session']
            prefix = session.journal._verified_prefix
            rows.append(dict(cycle=session.completed_cycles - 1, full_cycle_ms=(perf() - state['cycle_start']) / 1e6,
                             profiled=state['profiler'] is not None, stages=stages.drain(),
                             working_set=len(prefix.state.working), rss_mib=value[0] / 2**20))
            state['cycle_start'] = None
        return value

    def inventory(completed):
        started = perf()
        session, diag = captured['session'], captured.get('diag')
        prefix = session.journal._verified_prefix
        proj, paper = prefix.state, session.paper
        recon = proj.recon
        sizes = dict(
            live_orders=len(session.store.orders_by_client_id), live_exchange_index=len(session.store.client_id_by_exchange_id),
            live_rejected=sum(map(len, session.store._rejected_ids.values())),
            live_active=sum(map(len, session.store._active_ids.values())), live_audit=session.audit.entry_count(),
            live_audit_latest_cancel=len(session.audit._latest_cancel), live_audit_latest_prepared=len(session.audit._latest_prepared),
            live_fills=len(session.fills),
            paper_orders=len(paper._orders_by_client_id), paper_rank=len(paper._order_rank),
            paper_active=len(paper._active_order_ids), paper_responses=len(paper._execution_responses),
            paper_maker_arrivals=len(paper._maker_arrivals), paper_unmodeled=len(paper._unmodeled),
            paper_seen_trade_ids=len(paper._seen_trade_ids), paper_empty_from_top=len(paper._empty_from_top_ms),
            paper_queue=len(paper.event_queue._events),
            proj_orders=len(proj.store.orders_by_client_id), proj_audit=proj.audit.entry_count(), proj_fills=len(proj.fills),
            proj_registry=len(proj.registry), proj_retired=len(proj.retired), proj_working=len(proj.working),
            proj_settled=len(proj.settled), recon_unsettled=len(recon.unsettled),
            recon_responses_by_id=sum(map(len, recon.responses_by_id.values())),
            recon_paper_by_id=sum(map(len, recon.paper_by_id.values())),
            recon_fills_by_id=sum(map(len, recon.fills_by_id.values())), recon_generated=len(recon.generated),
            recon_maker_rejected=len(recon.maker_rejected), prefix_record_ids=len(prefix.record_ids),
            prefix_retained=len(prefix.retained), diag_order_status=len(diag.order_status) if diag else None)
        roots = [('live_oms_store', [session.store]), ('live_audit', [session.audit]), ('live_fills', [session.fills]),
                 ('paper_exchange', [paper]), ('v3_projection_owners', [proj.store, proj.audit, proj.fills, proj.accounting]),
                 ('v3_registry_retired', [proj.registry, proj.retired, proj.working, proj.settled, proj.new_registry_ids]),
                 ('v3_reconciliation_state', [recon]), ('journal_prefix', [prefix]),
                 ('session_rest', [session]), ('diagnostics_v2', [diag.order_status] if diag else [])]
        seen = set()
        exclusive = {}
        for name, items in roots:
            size, count = retained(items, seen)
            exclusive[name] = dict(mib=size / 2**20, objects=count)
        standalone = {}
        for name, items in roots:
            if name == 'session_rest':
                continue
            size, count = retained(items, set())
            standalone[name] = dict(mib=size / 2**20, objects=count)
        types_count = Counter(type(o).__name__ for o in gc.get_objects())
        referrers = referrer_report(session, paper, proj, diag)
        result = dict(completed=completed, sizes=sizes, retained_exclusive=exclusive, retained_standalone=standalone,
                      gc_tracked_objects=sum(types_count.values()), gc_counts=gc.get_count(),
                      gc_generation_sizes=[len(gc.get_objects(generation=g)) for g in range(3)],
                      top_types=types_count.most_common(30), referrers=referrers,
                      journal_bytes=journal_bytes(session.path), rss_mib=original_memory()[0] / 2**20)
        if restart_probe:
            result['restart_probe'] = restart(session, completed)
        result['inventory_ms'] = (perf() - started) / 1e6
        return result

    def restart(session, completed):
        copy = out / f'journal_copy_{completed}'
        copy.mkdir()
        for suffix in ('', '-wal'):
            source = Path(str(session.path) + suffix)
            if source.exists():
                shutil.copyfile(source, copy / (source.name))
        target = copy / Path(session.path).name
        genesis = json.dumps(asdict(session.genesis))
        result = {}
        for traced in ('0', '1'):
            process = subprocess.run([probe_python, '-B', '-s', '-c', RESTART_PROBE, str(REPO), str(target), genesis, traced],
                                     capture_output=True, text=True, cwd=REPO, env=os.environ | {'PYTHONHASHSEED': '0'})
            result['traced' if traced == '1' else 'untraced'] = (json.loads(process.stdout.strip().splitlines()[-1])
                if process.returncode == 0 else dict(error=process.stderr[-2000:]))
        shutil.rmtree(copy)
        return result

    audit_bench.private_session, audit_bench.memory, audit_bench.market_at = private_session, memory, market_at
    fresh_session._FreshPaperSession._reconciliation_health = reconciliation
    gc.callbacks.append(stages.gc_callback)
    try:
        summary = audit_bench.run(out / 'bench', profile, cycles)
    finally:
        gc.callbacks.remove(stages.gc_callback)
        fresh_session._FreshPaperSession._reconciliation_health = original_recon
        supervised_trial.SupervisedTrial._collect_diagnostics = collect.inner
        audit_bench.private_session, audit_bench.memory, audit_bench.market_at = original_private, original_memory, original_market_at
        for owner, name, original in reversed(patches):
            setattr(owner, name, original)
    windows = {}
    for end, profiler in profiles.items():
        stats = pstats.Stats(profiler)
        buffer = io.StringIO()
        pstats.Stats(profiler, stream=buffer).sort_stats('tottime').print_stats(40)
        (out / f'cprofile_{end}_tottime.txt').write_text(buffer.getvalue(), encoding='utf-8')
        buffer = io.StringIO()
        pstats.Stats(profiler, stream=buffer).sort_stats('cumulative').print_stats(60)
        (out / f'cprofile_{end}_cumulative.txt').write_text(buffer.getvalue(), encoding='utf-8')
        top = sorted(stats.stats.items(), key=lambda item: -item[1][2])[:40]
        windows[end] = [dict(function=f'{Path(f).name}:{line}:{name}', calls=nc / profile_window,
                             tottime_ms=tt * 1000 / profile_window, cumtime_ms=ct * 1000 / profile_window)
                        for (f, line, name), (cc, nc, tt, ct, callers) in top]
    result = dict(schema='STARK_LONG_RUN_PHASE_A_PROFILE_V1', profile=profile, cycles=cycles, marks=sorted(marks),
                  profile_window=profile_window, bench=summary, rows=rows, marks_inventory=mark_rows,
                  cprofile_windows=windows, gc_collections=dict(stages.gc_gen))
    (out / 'LR_PROFILE.json').write_text(json.dumps(result, indent=1, sort_keys=True, default=str) + '\n', encoding='utf-8')
    return result


def run_traced(out, profile, cycles, marks):
    """tracemalloc growth attribution between marks (separate process; timings not comparable)."""
    out.mkdir(parents=True, exist_ok=False)
    from recovery.recovery_files import fresh_session
    original_recon = fresh_session._FreshPaperSession._reconciliation_health
    snapshots, diffs = {}, {}

    def reconciliation(self):
        completed = self.completed_cycles
        if completed in marks and completed not in snapshots:
            gc.collect()
            snapshots[completed] = tracemalloc.take_snapshot().filter_traces((
                tracemalloc.Filter(False, tracemalloc.__file__),))
            ordered = sorted(snapshots)
            if len(ordered) > 1:
                previous = snapshots[ordered[-2]]
                for key in ('lineno', 'filename'):
                    stats = snapshots[completed].compare_to(previous, key)[:40]
                    diffs[f'{ordered[-2]}->{completed}:{key}'] = [dict(where=str(s.traceback), size_diff_mib=s.size_diff / 2**20,
                        count_diff=s.count_diff, size_mib=s.size / 2**20) for s in stats]
                del snapshots[ordered[-2]]
        return original_recon(self)

    fresh_session._FreshPaperSession._reconciliation_health = reconciliation
    tracemalloc.start(1)
    try:
        summary = audit_bench.run(out / 'bench', profile, cycles)
    finally:
        tracemalloc.stop()
        fresh_session._FreshPaperSession._reconciliation_health = original_recon
    result = dict(schema='STARK_LONG_RUN_PHASE_A_TRACEMALLOC_V1', profile=profile, cycles=cycles, marks=sorted(marks),
                  bench=summary, growth=diffs)
    (out / 'LR_TRACEMALLOC.json').write_text(json.dumps(result, indent=1, sort_keys=True, default=str) + '\n', encoding='utf-8')
    return result


def referrer_report(session, paper, proj, diag):
    """Who holds sample historical objects (gc.get_referrers, named by container identity)."""
    recon = proj.recon
    named = {}

    def name(container, label):
        named[id(container)] = label
    name(session.store.orders_by_client_id, 'live.store.orders_by_client_id')
    name(proj.store.orders_by_client_id, 'v3.projection.store.orders_by_client_id')
    name(session.audit._entries, 'live.audit.entries')
    name(proj.audit._entries, 'v3.projection.audit.entries')
    name(paper._orders_by_client_id, 'paper.orders_by_client_id')
    name(paper._execution_responses, 'paper.execution_responses')
    name(paper._maker_arrivals, 'paper.maker_arrivals')
    name(proj.registry, 'v3.registry')
    name(proj.retired, 'v3.retired')
    for label, mapping in (('recon.responses_by_id', recon.responses_by_id), ('recon.paper_by_id', recon.paper_by_id),
                           ('recon.fills_by_id', recon.fills_by_id), ('recon.generated_by_id', recon.generated_by_id)):
        name(mapping, label)
        for value in mapping.values():
            name(value, label + '[*]')
    if diag is not None:
        name(diag.order_status, 'diag.order_status')
    for key, value in proj.registry.items():
        name(value, 'v3.registry[*]')

    def holders(item, depth=2):
        found = []
        for ref in gc.get_referrers(item):
            if isinstance(ref, types.FrameType) or ref is samples:
                continue
            label = named.get(id(ref))
            if label is None and depth > 1 and isinstance(ref, (tuple, list, dict)) and len(ref) < 64:
                inner = holders(ref, depth - 1)
                label = f'{type(ref).__name__}<-' + ('|'.join(sorted(set(inner))) if inner else 'unnamed')
            found.append(label or type(ref).__name__)
        return found
    samples = []
    report = {}
    first_order = next(iter(session.store.orders_by_client_id.values()), None)
    if first_order is not None:
        samples.append(first_order)
        report['oldest_live_oms_order'] = dict(client_order_id=first_order.client_order_id,
            status=first_order.status.value, retired=first_order.client_order_id in proj.retired,
            holders=Counter(holders(first_order)))
    first_paper = next(iter(paper._orders_by_client_id.values()), None)
    if first_paper is not None:
        samples.append(first_paper)
        report['oldest_paper_order'] = dict(client_order_id=first_paper.client_order_id, status=first_paper.status.value,
                                            holders=Counter(holders(first_paper)))
    if len(paper._execution_responses):
        response = paper._execution_responses[0]
        samples.append(response)
        report['oldest_paper_response'] = dict(type=response.response_type.value, holders=Counter(holders(response)))
    if session.audit.entry_count():
        entry = session.audit._entries[0]
        samples.append(entry)
        report['oldest_live_audit_entry'] = dict(holders=Counter(holders(entry)))
        if entry.execution_response is not None:
            report['oldest_audit_response'] = dict(holders=Counter(holders(entry.execution_response)))
    return {key: dict(value, holders=dict(value['holders'])) for key, value in report.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--profile', choices=audit_bench.PROFILES, default='diagnostics')
    parser.add_argument('--cycles', type=int, required=True)
    parser.add_argument('--marks', type=int, nargs='+', required=True)
    parser.add_argument('--profile-window', type=int, default=50)
    parser.add_argument('--tracemalloc', action='store_true')
    parser.add_argument('--no-restart-probe', action='store_true')
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.is_relative_to(REPO):
        parser.error('evidence must be outside the repository')
    with offline_only():
        if args.tracemalloc:
            result = run_traced(out, args.profile, args.cycles, set(args.marks))
            print(json.dumps(dict(bench=result['bench'])))
        else:
            result = run(out, args.profile, args.cycles, set(args.marks), args.profile_window, sys.executable,
                         not args.no_restart_probe)
            print(json.dumps(dict(bench=result['bench'], marks={k: dict(rss=v['rss_mib'], sizes=v['sizes'])
                                                                for k, v in result['marks_inventory'].items()})))


if __name__ == '__main__':
    main()
