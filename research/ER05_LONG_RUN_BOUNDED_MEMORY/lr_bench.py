"""Long-run benchmark / soak harness: the consolidation audit workload with selectable modes.

Same constructed events, market path, frozen E3B-4 policy, native owners, WAL/FULL
journal and per-cycle reconciliation observation as
research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench.run (mode v3 + V2 reproduces
its counts; see lr_bench_equivalence in the qualification). Modes:

  --checkpoint-version 3|4   v3 (G2, every order kept) or v4 (long-run, physical retirement)
  --diagnostics V2|V3|NONE   supervised diagnostics after each cycle (V2: full digest)

Every --window cycles it records loop/owner/diagnostic percentiles, guard exceedances,
RSS, GC pauses per generation, resident versus historical sizes, journal bytes and the
journal-index lookups (ordinary CYCLE checks separately from the rare cold lookups).
Window bookkeeping runs between cycles, outside the loop timer. Restart probes replay a
byte copy of the journal in a fresh process. Constructed events are NOT market evidence.
"""
import argparse
from array import array
from collections import Counter
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
import gc
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

from accounting.accounting_files.accounting_models import FeeSchedule
from integration.integration_files.risk_session_state import start_risk_session
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, TopOfBookUpdate, PlaceArrivalPolicy
from quote_engine.quote_files.quote_engine import QuoteConfig
from quote_engine.quote_files.inventory import InventoryConfig
from recovery.recovery_files import durable_journal
from recovery.recovery_files.durable_journal import read_only_journal_uri
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3, orders_chain_start
from recovery.recovery_files.journal_seal import journal_seal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.supervised_trial import SupervisedTrial
from recovery.recovery_tests.test_supervised_session import initialize, private_session, market_at
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench import PROFILES
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import memory, quantiles
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from risk.risk_files.risk_models import ControlInputs

REPO = Path(__file__).resolve().parents[2]
PROBE = r'''
import json, sys, time
sys.path.insert(0, sys.argv[1])
from recovery.recovery_files.durable_journal import JournalRecord
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_files.state_bridge import restore_owners
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import memory
path, genesis, mode = sys.argv[2], JournalRecord(**json.loads(sys.argv[3])), sys.argv[4]
base = memory()
t = time.perf_counter_ns()
if mode == "streaming":
    result = replay_journal(path, risk_config(), verified_genesis=genesis)
    out = dict(cycles=result.cycles, resident_orders=len(result.order_store.orders_by_client_id),
               max_resident_orders=result.max_resident_orders, index_rows=result.index_rows, evictions=result.evictions,
               seal=result.seal)
elif mode == "sealed":  # D-LR-8: what a successor of a sealed clean halt re-verifies (bytes, no transitions)
    import sqlite3
    from contextlib import closing
    from recovery.recovery_files.durable_journal import read_only_journal_uri
    from recovery.recovery_files.journal_seal import journal_seal
    with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
        out = dict(seal=journal_seal(connection))
else:
    result = restore_owners(path, risk_config(), verified_genesis=genesis)
    out = dict(resident_orders=len(result.order_store.orders_by_client_id))
out["replay_ms"] = (time.perf_counter_ns() - t) / 1e6
rss, peak = memory()
out.update(mode=mode, base_rss_mib=base[0] / 2**20, end_rss_mib=rss / 2**20, process_peak_mib=peak / 2**20)
print(json.dumps(out))
'''


def _diagnostics(owner, schema):
    diagnostic = SupervisedTrial.__new__(SupervisedTrial)
    diagnostic.owner, diagnostic.unmodeled_seen, diagnostic.capture_first_sequence = owner, 0, None
    diagnostic.order_status, diagnostic.latency = {}, PaperLatencyConfig(150, 150, 150, 200)
    diagnostic.adapter = SimpleNamespace(constraints=SimpleNamespace(amount_step=.1))
    diagnostic.diagnostics, diagnostic.full_order_digest, diagnostic.diagnostics_fault = schema, False, None
    if schema == DIAGNOSTICS_SCHEMA_V3:
        owner.enable_paper_evidence()
        diagnostic.orders_chain = orders_chain_start(private_session(owner).session_id)
        diagnostic.orders_chain_index, diagnostic.active_orders = 0, set()
    return diagnostic


def _probe(out, session, label, mode):
    copy = out / f"probe_{label}"
    copy.mkdir()
    for suffix in ("", "-wal"):
        source = Path(str(session.path) + suffix)
        if source.exists():
            shutil.copyfile(source, copy / source.name)
    genesis = json.dumps(dict(sequence=session.genesis.sequence, session_id=session.genesis.session_id,
        record_id=session.genesis.record_id, event_type=session.genesis.event_type,
        correlation_id=session.genesis.correlation_id, payload_json=session.genesis.payload_json,
        schema_version=session.genesis.schema_version))
    process = subprocess.run([sys.executable, "-B", "-s", "-c", PROBE, str(REPO), str(copy / Path(session.path).name),
                              genesis, mode], capture_output=True, text=True, cwd=REPO)
    shutil.rmtree(copy)
    if process.returncode:
        return dict(mode=mode, error=process.stderr[-3000:])
    return json.loads(process.stdout.strip().splitlines()[-1])


def run(out, profile, cycles, version, schema, window, probe_every, probe_modes, progressive=False):
    out = Path(out).resolve()
    if out.is_relative_to(REPO):
        raise ValueError("raw evidence must be outside repository")
    out.mkdir(parents=True, exist_ok=False)
    raw = (REPO / "research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json").read_bytes()
    policy = json.loads(raw)["policy"]
    owner = RecoveryCoordinator()
    market = replace(market_at(1000), symbol="ETH/USDT")
    from integration.integration_tests.test_risk_paper_closed_loop import runtime
    account = replace(runtime()["accounting_state"], symbol="ETH/USDT", base_quantity=Decimal("0"),
                      quote_quantity=Decimal("1000"), average_cost=None)
    risk = start_risk_session(account, market, risk_config(), runtime()["risk_session"].latch)
    initialize(owner, out / "domain", market_state=market, accounting_state=account,
        risk_session=risk, quote_config=QuoteConfig(**policy["quote"]), inventory_config=InventoryConfig(**policy["inventory"]),
        fee_schedule=FeeSchedule(Decimal("0"), Decimal(".002")), latency_config=PaperLatencyConfig(150, 150, 150, 200),
        place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED,
        incremental_recovery=True, checkpoint_version=version)
    session = private_session(owner)
    diagnostic = None if schema == "NONE" else _diagnostics(owner, schema)
    lookups, lookup_ns = Counter(), Counter()
    original_lookup = durable_journal.index_lookup

    def counted(connection, kind, key, **kwargs):
        started = time.perf_counter_ns()
        try:
            return original_lookup(connection, kind, key, **kwargs)
        finally:
            lookups[kind] += 1
            lookup_ns[kind] += time.perf_counter_ns() - started
    durable_journal.index_lookup = counted
    loop, owner_ms, diag_ms, verify_ms = array("d"), array("d"), array("d"), array("d")
    gc_pauses, gc_start = [], [None]

    def callback(phase, info):
        if phase == "start":
            gc_start[0] = time.perf_counter_ns()
        elif gc_start[0] is not None:
            gc_pauses.append((len(loop), info["generation"], (time.perf_counter_ns() - gc_start[0]) / 1e6))
            gc_start[0] = None
    gc.callbacks.append(callback)
    counts, reasons, windows, probes, health_causes = Counter(), Counter(), [], [], Counter()
    error, wall, cpu = None, time.perf_counter(), time.process_time()

    def snapshot_window(first, last):
        part = slice(first, last)
        values = loop[part]
        pauses = [p for p in gc_pauses if first <= p[0] < last]
        prefix = session.journal._verified_prefix
        owners = prefix.state if prefix is not None else None
        rss, peak = memory()
        journal = {suffix or "db": (Path(str(session.path) + suffix).stat().st_size
                                    if Path(str(session.path) + suffix).exists() else 0) for suffix in ("", "-wal")}
        windows.append(dict(first=first, last=last - 1, loop_ms=quantiles(values), owner_ms=quantiles(owner_ms[part]),
            diagnostic_ms=quantiles(diag_ms[part]) if diagnostic is not None else None,
            over_65=sum(v > 65 for v in values), over_120=sum(v > 120 for v in values), over_250=sum(v > 250 for v in values),
            rss_mib=rss / 2**20, peak_rss_mib=peak / 2**20,
            gc={g: dict(count=sum(p[1] == g for p in pauses), max_ms=max([p[2] for p in pauses if p[1] == g], default=0.),
                        total_ms=sum(p[2] for p in pauses if p[1] == g)) for g in (0, 1, 2)},
            gc_tracked_objects=len(gc.get_objects()),
            resident=dict(oms_orders=len(session.store.orders_by_client_id), audit_entries=len(session.audit._entries),
                          paper_orders=len(session.paper._orders_by_client_id),
                          paper_responses=len(session.paper._execution_responses), fills=len(session.fills),
                          paper_trade_ids=len(session.paper._seen_trade_ids),
                          working_set=len(owners.working) if owners is not None else None,
                          projection_orders=len(owners.store.orders_by_client_id) if owners is not None else None,
                          recon_paper_by_id=sum(map(len, owners.recon.paper_by_id.values())) if owners is not None else None,
                          prefix_record_ids=len(prefix.record_ids) if prefix is not None else None),
            history=dict(orders=session.ids.next_sequence - 1, audit_entries=session.audit.entry_count(),
                         fills=owners.fill_count if owners is not None else None,
                         rejected=sum(map(len, session.store._rejected_ids.values())),
                         paper_responses=session.paper.execution_response_count(),
                         evictions=getattr(owners, "evictions", None)),
            journal_bytes=journal, index_lookups=dict(lookups), index_lookup_ms={k: v / 1e6 for k, v in lookup_ns.items()}))
        lookups.clear()
        lookup_ns.clear()
    try:
        for index in range(cycles):
            if owner.state is not RecoveryState.RUNNING:
                break
            if index and index % window == 0:
                snapshot_window(index - window, index)
            if probe_every and index and index % probe_every == 0:
                for mode in probe_modes:
                    probes.append(dict(cycle=index, **_probe(out, session, f"{index}_{mode}", mode)))
            now = session.paper.current_time_ms
            shift = .20 if index % 4 >= 2 and profile != "pending_orders" else 0.
            market = replace(market_at(now), symbol="ETH/USDT", best_bid=99.95 + shift, best_ask=100.05 + shift)
            events = []
            target = now + (50 if profile == "pending_orders" else 1000)
            if index:
                reject = profile == "maker_reject" or (profile == "combined" and index % 11 == 0)
                events.append(TopOfBookUpdate("ETH/USDT", 98.95 if reject else market.best_bid,
                                              99. if reject else market.best_ask, now + 1))
                if profile in ("partial_fills", "full_fills", "fill_cancel_race", "combined"):
                    quantity = .1 if profile == "partial_fills" or (profile in ("combined", "fill_cancel_race") and index % 2) else 10.
                    events += [AggressiveTradeEvent("ETH/USDT", "SELL", 99., quantity, now + 175, f"s-{index}"),
                               AggressiveTradeEvent("ETH/USDT", "BUY", 101., quantity, now + 180, f"b-{index}")]
            t = time.perf_counter_ns()
            try:
                health = session._reconciliation_health()
                result = owner.run_cycle(market_state=market, risk_control=ControlInputs(profile == "risk_rejection" and index == 10),
                    decision_processed_at_ms=now, feedback_processed_at_ms=target, target_exchange_ms=target,
                    market_events=tuple(events))
            except Exception as exc:
                error = dict(type=type(exc).__name__, message=str(exc), cycle=index)
                break
            owner_done = time.perf_counter_ns()
            if diagnostic is not None:
                value = SupervisedTrial._execution_diagnostics(diagnostic, (), SimpleNamespace(deferred_events=()))
                if value.get("status") != "RECORDED":
                    error = dict(type="DIAGNOSTIC", message=value.get("fault") or value.get("status"), cycle=index)
                    break
            done = time.perf_counter_ns()
            loop.append((done - t) / 1e6)
            owner_ms.append((owner_done - t) / 1e6)
            diag_ms.append((done - owner_done) / 1e6)
            if progressive:  # D-LR-9: between cycles, outside the measured loop
                owner.advance_verification()
                verify_ms.append((time.perf_counter_ns() - done) / 1e6)
            health_causes[health.cause] += 1
            decision = result.decision_result.risk_result.risk_decision
            reasons.update(decision.reason_codes)
            counts["RISK_" + decision.action.name] += 1
            counts.update(p.command.command_type.value for p in result.decision_result.oms_result.prepared_commands)
            for response in result.feedback_result.remapped_responses:
                counts[response.response_type.value] += 1
                if response.reason:
                    counts["reason:" + response.reason] += 1
        if len(loop) % window:
            snapshot_window(len(loop) - len(loop) % window, len(loop))
        elif loop:
            snapshot_window(len(loop) - window, len(loop))
    finally:
        gc.callbacks.remove(callback)
        durable_journal.index_lookup = original_lookup
    halt_verification = None
    if progressive and owner.state is RecoveryState.RUNNING and session._verifier is not None:
        # The halt's D-LR-9 work, measured in place: finish the tail, close, re-read every byte.
        started = time.perf_counter_ns()
        verifier, session._verifier = session._verifier, None
        verifier.advance()
        replay = verifier.finish()
        with closing(sqlite3.connect(read_only_journal_uri(session.path), uri=True)) as connection:
            seal_ok = journal_seal(connection) == replay.seal
        halt_verification = dict(ms=(time.perf_counter_ns() - started) / 1e6, seal_matches=seal_ok, seal=replay.seal,
            witness_matches_live=replay.witness_sha256 == session.journal._verified_prefix.state.witness_sha256,
            cycles=replay.cycles)
    halt_started = time.perf_counter_ns()
    halt_error = None
    if owner.state is RecoveryState.RUNNING:
        try:
            owner.halt()
        except Exception as exc:
            halt_error = f"{type(exc).__name__}: {exc}"
    halt_ms = (time.perf_counter_ns() - halt_started) / 1e6
    quarantine = (Path(session.path).parent / "quarantine.json").exists()
    final_probes = [dict(cycle=len(loop), **_probe(out, session, f"final_{mode}", mode)) for mode in probe_modes]
    session._close()
    result = dict(schema="STARK_LONG_RUN_BENCH_V1", profile=profile, requested=cycles, completed=session.completed_cycles,
        checkpoint_version=version, diagnostics=schema, window=window, error=error, counts=dict(counts), risk_reasons=dict(reasons),
        health_causes=dict(health_causes), loop_ms=quantiles(loop) if loop else None,
        exceedances={str(b): sum(v > b for v in loop) for b in (65, 120, 250)},
        wall_s=time.perf_counter() - wall, cpu_s=time.process_time() - cpu, halt_ms=halt_ms, halt_error=halt_error,
        quarantine_marker=quarantine, windows=windows, probes=probes, final_probes=final_probes,
        gc_totals={g: dict(count=sum(p[1] == g for p in gc_pauses), max_ms=max([p[2] for p in gc_pauses if p[1] == g], default=0.))
                   for g in (0, 1, 2)},
        progressive_verification=progressive, verify_ms=quantiles(verify_ms) if verify_ms else None,
        verify_total_s=sum(verify_ms) / 1000, halt_verification=halt_verification,
        frozen_policy_sha256=hashlib.sha256(raw).hexdigest(), workload="CONSTRUCTED_OFFLINE_E3B4_NOT_MARKET_EVIDENCE",
        timed_deadlines="NOT_EVALUATED_UNTIMED", journal=str(session.path))
    (out / "BENCH.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--profile", choices=PROFILES, default="combined")
    parser.add_argument("--cycles", type=int, required=True)
    parser.add_argument("--checkpoint-version", type=int, choices=(3, 4), required=True)
    parser.add_argument("--diagnostics", choices=("V2", "V3", "NONE"), required=True)
    parser.add_argument("--window", type=int, default=1000)
    parser.add_argument("--probe-every", type=int, default=0)
    parser.add_argument("--probe-modes", nargs="*", default=["streaming"], choices=("streaming", "full", "sealed"))
    parser.add_argument("--progressive-verification", action="store_true")
    args = parser.parse_args()
    schema = dict(V2=DIAGNOSTICS_SCHEMA, V3=DIAGNOSTICS_SCHEMA_V3, NONE="NONE")[args.diagnostics]
    with offline_only():
        result = run(args.output, args.profile, args.cycles, args.checkpoint_version, schema, args.window,
                     args.probe_every, args.probe_modes, progressive=args.progressive_verification)
    print(json.dumps({k: result[k] for k in ("completed", "error", "loop_ms", "exceedances", "halt_ms", "halt_error",
                                            "wall_s", "final_probes", "verify_ms", "halt_verification")}))


if __name__ == "__main__":
    main()
