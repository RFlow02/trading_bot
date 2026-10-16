"""Long-run timed requalification: the native FWD-L timed fixture with checkpoint v4 + V3.

Reuses ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture (the G3 qualification fixture)
unchanged in its clock, wire, schedule, deadlines and guards. Variants:
  v3_V2  the frozen FWD_L_SAFETY_V1 plan as G3 ran it (regression of the default path);
  v3_V3  the same plan with diagnostics V3 (twin baseline for v4);
  v4_V3  the same plan with checkpoint v4 + diagnostics V3.
  v4_V3_P2  the approved FWD_L_SAFETY_V2 profile itself (checkpoint v4 + V3), no variant.
A variant changes only owner_inputs.checkpoint_version/execution_diagnostics of the
validated frozen plan; the frozen profile validator itself still pins checkpoint 3 and
its verdict on the variant is recorded, never bypassed silently.

Twins share one session identity (uuid patched) so evidence rows compare directly.
Post-run checks for every run: streaming L2 (accounting of every checkpoint against the
evidence row), halt certificate, successor verification (restart) or its refusal, and
for sealed halts the offline full verification. Accelerated offline fixtures: physical
perf_counter endpoints are measurements; synthetic clock endpoints exercise the guards.
"""
import argparse
from contextlib import closing
import copy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from unittest.mock import patch
from uuid import UUID

from accounting.accounting_files.accounting_models import FeeSchedule
from recovery.recovery_files import fresh_session
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files import streaming_replay
from recovery.recovery_files.durable_journal import fetch_record, read_only_journal_uri
from recovery.recovery_files.state_bridge import RecoveryIncompleteError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_files.trial_evidence import read_evidence
from research.run_mexc_recovery_shadow import risk_config
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION import timed_fixture
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import PROFILE, PROFILE_V2, canonical_diff, validate_profile
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import memory
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.run_mexc_supervised_paper import validate_paper_plan

REPO = Path(__file__).resolve().parents[2]
VARIANTS = {"v3_V2": (3, None), "v3_V3": (3, "V3"), "v4_V3": (4, "V3"), "v4_V3_P2": (4, "V3")}
PROFILE_OF = {"v4_V3_P2": PROFILE_V2}  # variants built by an approved profile, never by a storage variant
SESSION = UUID(int=7)
ACCOUNTING = ("base_quantity", "quote_quantity", "realized_pnl", "fees_paid_quote")


def storage_variant(version, diagnostics, record):
    """Return plan -> declared storage variant; record the diff and the frozen validator's verdict."""
    def variant(plan):
        changed = copy.deepcopy(plan)
        changed["owner_inputs"].update(checkpoint_version=version, execution_diagnostics=diagnostics)
        diff = canonical_diff(plan, changed)
        allowed = {"owner_inputs.checkpoint_version", "owner_inputs.execution_diagnostics"}
        if not {item["path"] for item in diff} <= allowed:
            raise ValueError("storage variant changes more than the declared storage keys")
        unprofiled = copy.deepcopy(changed)
        unprofiled["owner_inputs"].pop("safety_profile")
        validate_paper_plan(unprofiled)  # every non-profile runner check, including v4 => V3
        try:
            validate_profile(changed)
            verdict = "ACCEPTED"
        except ValueError as error:
            verdict = "REFUSED: " + str(error)
        record.update(diff=diff, frozen_profile_validator=verdict)
        return changed
    return variant


def streaming_l2(journal, evidence):
    """Streaming replay; the Accounting of every checkpoint must equal its CYCLE evidence row."""
    with closing(sqlite3.connect(read_only_journal_uri(journal), uri=True)) as connection:
        genesis = fetch_record(connection, 1)
    config = risk_config(json.loads(genesis.payload_json)["configuration"]["risk_config"])
    rows = {row["payload"]["cycle_id"]: row["payload"] for row in read_evidence(evidence) if row["kind"] == "CYCLE"}
    checked, missing, mismatched, original = [], [], [], streaming_replay._ReplayOwners.apply

    def apply(self, cycle, state, feedback_sequence):
        working = original(self, cycle, state, feedback_sequence)
        cycle_id, account = cycle[0]["cycle_id"], codec.accounting_payload(self.accounting)
        row = rows.get(cycle_id)
        if row is None:
            missing.append(cycle_id)
        elif any(Decimal(row["accounting"][name]) != Decimal(account[name]) for name in ACCOUNTING):
            mismatched.append(cycle_id)
        else:
            checked.append(cycle_id)
        return working
    started = time.perf_counter_ns()
    with patch.object(streaming_replay._ReplayOwners, "apply", apply):
        replay = replay_journal(journal, config, verified_genesis=genesis, allow_incomplete=True)
    replay_ms = (time.perf_counter_ns() - started) / 1e6
    status = "MISMATCH" if mismatched else "INCOMPLETE_CYCLE_EVIDENCE" if missing else "EXACT"
    return replay, genesis, config, dict(status=status, checkpoints=len(checked), missing=missing, mismatched=mismatched,
        replay_ms=replay_ms, cycles=replay.cycles, tail_records=len(replay.tail_records), indexed=replay.indexed,
        evictions=replay.evictions, max_resident_orders=replay.max_resident_orders, seal=replay.seal,
        accounting=codec.accounting_payload(replay.accounting_state), witness_sha256=replay.witness_sha256)


def verify_v4(*, out, owner, snapshot, plan, expected, verified, end):
    """v4 replacement of the fixture's L2 (whose long path reads full-history owners)."""
    from recovery.recovery_files import checkpoint_v3 as v3
    from recovery.recovery_tests.test_supervised_session import private_session
    session = private_session(owner)
    replay, _, _, l2 = streaming_l2(Path(snapshot.journal_path), out / "trial_evidence.ndjson")
    live = dict(orders={k: v3._order(o) for k, o in session.store.orders_by_client_id.items()},
                exchange_index=dict(session.store.client_id_by_exchange_id),
                accounting=codec.accounting_payload(session.accounting), risk=codec.session_payload(session.risk),
                fills=sorted(session.fills), audit_entries=session.audit.entry_count(),
                ids=[session.ids.prefix, session.ids.next_sequence], guard=session.guard.last_local_ms)
    replayed = dict(orders={k: v3._order(o) for k, o in replay.order_store.orders_by_client_id.items()},
                    exchange_index=dict(replay.order_store.client_id_by_exchange_id),
                    accounting=codec.accounting_payload(replay.accounting_state), risk=codec.session_payload(replay.risk_session),
                    fills=sorted(replay.processed_fill_ids), audit_entries=replay.audit_trail.entry_count(),
                    ids=[replay.id_generator.prefix, replay.id_generator.next_sequence], guard=replay.local_time_guard.last_local_ms)
    return dict(L1=verified, L2=l2, live_vs_replay=[d["path"] for d in canonical_diff(replayed, live)],
                L3="NOT_EXECUTED", L4="NOT_EXECUTED", valid_for_economics=False)


def post_checks(out, plan, result):
    """Streaming L2, halt certificate, successor verification or refusal, offline verification."""
    journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
    replay, genesis, config, l2 = streaming_l2(journal, out / "trial_evidence.ndjson")
    directory, root = journal.parent, journal.parent.parent
    certificate = directory / "clean_halt.json"
    data = json.loads(certificate.read_text(encoding="utf-8")) if certificate.exists() else None
    fees = FeeSchedule(**{k: Decimal(v) for k, v in plan["owner_inputs"]["fee_schedule"].items()})
    checks = dict(L2_streaming=l2, certificate_version=data and data["version"],
                  quarantine=(directory / "quarantine.json").exists())
    started = time.perf_counter_ns()
    try:
        fresh_session._verify_previous(root, config, replay.accounting_state, fees)
        checks["successor"] = "ACCEPTED"
    except fresh_session.FreshSessionError as error:
        checks["successor"] = "REFUSED: " + str(error)
    except Exception as error:  # the v2 replay path raises its own integrity errors
        checks["successor"] = f"REFUSED: {type(error).__name__}: {error}"
    checks["successor_verification_ms"] = (time.perf_counter_ns() - started) / 1e6
    if data and data["version"] == 3:
        started = time.perf_counter_ns()
        offline = fresh_session.verify_halted_session_offline(directory, config)
        checks["offline_verification"] = dict(status="VERIFIED", ms=(time.perf_counter_ns() - started) / 1e6,
                                              seal=offline.seal)
    return checks


def single(args):
    out = Path(args.output).resolve()
    metadata = json.loads(Path(args.metadata).read_bytes())
    metadata = metadata.get("markets", metadata).get("ETH/USDT", metadata)
    version, diagnostics = VARIANTS[args.variant]
    record = {}
    profile = PROFILE_OF.get(args.variant, PROFILE)
    variant = (None if args.variant == "v3_V2" or args.variant in PROFILE_OF
               else storage_variant(version, diagnostics, record))
    verifier = verify_v4 if version == 4 else None
    wall = time.time()
    with offline_only(), patch.object(fresh_session, "uuid4", return_value=SESSION):
        result = timed_fixture.run(out, metadata, duration=args.duration, scenario=args.scenario, limit=args.limit,
                                   variant=variant, verifier=verifier, profile=profile,
                                   progressive=args.progressive)
    plan = json.loads((out / "plan.json").read_bytes())
    if args.variant in PROFILE_OF:
        validate_profile(plan)  # the profile's own validator accepts the executed plan
        record.update(profile=profile, frozen_profile_validator="ACCEPTED")
    post = post_checks(out, plan, result)
    post.update(variant=args.variant, storage_variant=record, wall_start_s=wall, wall_end_s=time.time(),
                end_rss_mib=memory()[0] / 2**20, peak_rss_mib=memory()[1] / 2**20)
    (out.parent / (out.name + "_POST.json")).write_text(json.dumps(post, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps(dict(scenario=args.scenario, variant=args.variant, stop=result["summary"].get("stop_reason"),
        halt=result["summary"].get("halt"), cycles=result["summary"].get("completed_cycles"),
        violations={k: v for k, v in result["violations"].items() if v}, loop_ms=result["loop_ms"],
        L2=post["L2_streaming"]["status"], successor=post["successor"], certificate=post["certificate_version"])))


# -- comparisons ------------------------------------------------------------------------------------
DECLARED_ROW_DIFFERENCES = {
    "durations_ms.owner_call": "physical perf_counter duration of the owner call",
    "checkpoint.sha256": "checkpoint record bytes: version/fingerprint/prefix fields differ by design (v3 vs v4)",
    "journal_sha256.:checkpoint": "same checkpoint record bytes",
    "journal_path": "header: run directory",
    "checkpoint_version": "header: declared storage version",
    "safety_profile": "header: declared profile (V1 twin against the FWD_L_SAFETY_V2 candidate)",
    "state_json_sha256": "TRIAL_END session snapshot: v4 working set + chains once history is cut (D-LR-4)",
}


def compare_twins(left, right):
    """Evidence rows of two runs with one session identity: payload differences by path."""
    a = list(read_evidence(Path(left) / "trial_evidence.ndjson"))
    b = list(read_evidence(Path(right) / "trial_evidence.ndjson"))
    paths, undeclared = {}, []
    for index, (x, y) in enumerate(zip(a, b)):
        if x["kind"] != y["kind"]:
            undeclared.append(dict(index=index, path="kind", left=x["kind"], right=y["kind"]))
            continue
        for item in canonical_diff(x["payload"], y["payload"]):
            paths[item["path"]] = paths.get(item["path"], 0) + 1
            if item["path"] not in DECLARED_ROW_DIFFERENCES:
                undeclared.append(dict(index=index, kind=x["kind"], **item))
    return dict(rows=(len(a), len(b)), kinds_equal=[r["kind"] for r in a] == [r["kind"] for r in b],
                differing_paths=paths, undeclared=undeclared[:50], undeclared_count=len(undeclared),
                verdict="EQUIVALENT" if len(a) == len(b) and not undeclared else "DIFFERENT")


SUMMARY_FIELDS = ("stop_reason", "halt", "completed_cycles", "drain", "quarantine", "preflights", "armed", "skips")
RESULT_FIELDS = ("native_response_counts", "restricted_cycles", "restricted_place_intents", "opening_cycles_observed",
                 "ack_age_ms", "cancel_age_ms", "skipped_slots")


def outcome(result):
    summary = result["summary"]
    adapter = {k: v for k, v in summary.get("adapter", {}).items()}
    return dict({k: summary.get(k) for k in SUMMARY_FIELDS}, adapter=adapter, **{k: result.get(k) for k in RESULT_FIELDS})


# -- crash cuts on v4 (record and index rows share each COMMIT) ------------------------------------
CUT = """import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1],isolation_level=None)
c.execute('PRAGMA journal_mode=WAL')
c.execute('PRAGMA synchronous=FULL')
c.execute('PRAGMA wal_autocheckpoint=0')
c.execute('BEGIN IMMEDIATE')
cut=int(sys.argv[2])
c.execute('DELETE FROM journal_records WHERE sequence>?',(cut,))
if c.execute("SELECT name FROM sqlite_master WHERE name='journal_index'").fetchone():
    c.execute('DELETE FROM journal_index WHERE sequence>?',(cut,))
c.execute('COMMIT')
os._exit(73)
"""


def crash_cuts(journals, output):
    """Derived copies cut at a COMMIT boundary, then process death; v3 and v4 twins compared."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    cases = []
    for cycles, tail in [(n, 0) for n in (1, 101, 999, 1500, 1800)] + [(1500, n) for n in (1, 2, 3)]:
        replays = {}
        for name, source in journals.items():
            path = output / f"{name}_cycles_{cycles}_tail_{tail}.sqlite3"
            with closing(sqlite3.connect(read_only_journal_uri(source), uri=True)) as src, closing(sqlite3.connect(path)) as copy_:
                src.backup(copy_)
            crashed = subprocess.run([sys.executable, "-B", "-I", "-c", CUT, str(path), str(1 + 4 * cycles + tail)])
            if crashed.returncode != 73 or not Path(str(path) + "-wal").exists():
                raise AssertionError("declared WAL crash boundary was not produced")
            with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
                genesis = fetch_record(connection, 1)
            config = risk_config(json.loads(genesis.payload_json)["configuration"]["risk_config"])
            loose = replay_journal(path, config, verified_genesis=genesis, allow_incomplete=True)
            try:
                replay_journal(path, config, verified_genesis=genesis)
                strict = "COMPLETE"
            except RecoveryIncompleteError:
                strict = "INCOMPLETE_REFUSED"
            replays[name] = dict(cycles=loose.cycles, tail_records=len(loose.tail_records), strict=strict,
                                 witness_sha256=loose.witness_sha256, indexed=loose.indexed,
                                 accounting=codec.accounting_payload(loose.accounting_state))
        values = list(replays.values())
        ok = (all(v["cycles"] == cycles and v["tail_records"] == tail and
                  v["strict"] == ("COMPLETE" if tail == 0 else "INCOMPLETE_REFUSED") for v in values)
              and all(v["witness_sha256"] == values[0]["witness_sha256"] and v["accounting"] == values[0]["accounting"]
                      for v in values))
        cases.append(dict(cycles=cycles, tail=tail, replays=replays, status="PASS" if ok else "FAIL"))
    (output / "RESULTS.json").write_text(json.dumps(dict(cases=cases, sources={k: str(v) for k, v in journals.items()}),
                                                    indent=1) + "\n", encoding="utf-8")
    return cases


# -- campaign ---------------------------------------------------------------------------------------
NOMINAL = ("flat", "churn", "fills")
FAULTS = ("route_fault", "feedback_fault", "completion_fault", "late", "expiry")


def campaign(args):
    out = Path(args.output).resolve()
    if out.is_relative_to(REPO):
        raise ValueError("raw evidence must be outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    metadata = out / "market_metadata.json"
    shutil.copyfile(args.metadata, metadata)
    stop = out / "HOST.stop"
    host = subprocess.Popen([sys.executable, "-B", "-s", str(Path(__file__).with_name("lr_host.py")),
                             "--output", str(out / "HOST.ndjson"), "--stop-file", str(stop)])
    environment = dict(os.environ, PYTHONHASHSEED="0")
    runs, candidate = [], args.candidate

    def run(name, scenario, variant, duration, load=0):
        busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(load)]
        started = time.time()
        try:
            process = subprocess.run([sys.executable, "-B", "-s", "-m", "research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_timed",
                "single", "--output", str(out / name), "--metadata", str(metadata), "--scenario", scenario,
                "--variant", variant, "--duration", str(duration)], cwd=REPO, env=environment,
                capture_output=True, text=True)
        finally:
            for worker in busy:
                worker.kill()
        (out / (name + ".log")).write_text(process.stdout + process.stderr, encoding="utf-8")
        runs.append(dict(name=name, scenario=scenario, variant=variant, duration=duration, concurrent_busy_processes=load,
                         exit=process.returncode, wall_start_s=started, wall_end_s=time.time()))
        print(name, process.returncode, process.stdout.strip()[-400:], flush=True)

    try:
        for scenario in NOMINAL + FAULTS:
            for variant in ("v3_V2", "v3_V3", candidate):
                run(f"{scenario}_{variant}", scenario, variant, 20 if scenario in ("churn", "fills") else 1800)
        for scenario in ("churn", "fills"):
            for variant in ("v3_V3", candidate):
                run(f"{scenario}1800_{variant}", scenario, variant, 1800)
        for repeat in (2, 3):
            run(f"flat_{candidate}_r{repeat}", "flat", candidate, 1800)
        run(f"flat_{candidate}_contended", "flat", candidate, 1800, load=max(1, (os.cpu_count() or 2) // 2))
        journals = {variant: next((out / f"flat_{variant}" / "recovery").glob("session-*/journal.sqlite3"))
                    for variant in ("v3_V3", candidate)}
        crash = crash_cuts(journals, out / "crash_cuts")
    finally:
        stop.write_text("stop", encoding="utf-8")
        host.wait(timeout=120)
    twins = {}
    for name in [f"{s}" for s in NOMINAL + FAULTS] + ["churn1800", "fills1800"]:
        if (out / f"{name}_v3_V3").exists() and (out / f"{name}_{candidate}").exists():
            twins[name] = compare_twins(out / f"{name}_v3_V3", out / f"{name}_{candidate}")
    (out / "RUNS.json").write_text(json.dumps(dict(runs=runs, twins=twins, crash=crash, candidate=candidate), indent=1) + "\n",
                                   encoding="utf-8")


# -- committed summary ------------------------------------------------------------------------------
G3_ARCHIVE = Path("C:/Users/flavi/Documents/Python/Progetti/stark_evidence/fwd01_g3_reconciliation_veto_20261016/campaign")
NOMINAL_RUNS = ("flat", "churn", "fills", "churn1800", "fills1800", "late")


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _quantiles(values):
    values = sorted(values)
    if not values:
        return None
    pick = lambda q: values[min(len(values) - 1, int(q * len(values)))]
    return dict(n=len(values), mean=sum(values) / len(values), p50=pick(.5), p99=pick(.99), max=values[-1])


def _host(rows, start, end):
    part = [r for r in rows if start <= r["wall_s"] <= end and r.get("cpu_busy") is not None]
    tops = {}
    for row in part:
        for item in row.get("top_processes", ()):
            tops[item["name"]] = tops.get(item["name"], 0.) + item["cpu_s"]
    return dict(samples=len(part), cpu_busy=_quantiles([r["cpu_busy"] for r in part]),
                memory_load_pct_max=max((r["memory_load_pct"] for r in part), default=None),
                top_cpu_s=dict(sorted(tops.items(), key=lambda kv: -kv[1])[:8]))


KNOWN_PIN_PROBLEMS = {  # the eight historical Windows source-pin problems, by identity (G3 baseline)
    "test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop",
    "test_failed_trials_retained_without_replacement_exactly_two_rounds",
    "test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator",
    "test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial",
    "test_repeated_deep_error_has_precedence_over_coverage_evidence",
    "test_smoke_runs_exactly_two_fresh_instances_not_evidence",
    "test_source_pins_checked_before_exchange_factory",
    "test_config_rejects_changed_source_and_hidden_snapshot_retries"}


def _soak(out, failures):
    """The 100k untimed soak repeated with the host sampler; windows aligned to host samples."""
    from research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_summarize import bench_summary
    path = out / "soak_v4_V3_combined_100000" / "BENCH.json"
    if not path.exists():
        failures.append("soak: missing")
        return None
    data, host = json.loads(path.read_bytes()), [json.loads(line) for line in
        (out / "soak_HOST.ndjson").read_text(encoding="utf-8").splitlines() if line]
    windows = data["windows"]
    probes = {p["cycle"]: p["replay_ms"] / 1000 for p in data["probes"]}
    loop_s = sum(w["loop_ms"]["mean"] * (w["last"] - w["first"] + 1) for w in windows) / 1000
    other = (data["wall_s"] - loop_s - sum(p["replay_ms"] / 1000 for p in data["probes"] + data["final_probes"])) / data["completed"]
    at, aligned = host[0]["wall_s"] - 1, []
    for w in windows:
        at += probes.get(w["first"], 0.)
        end = at + (w["last"] - w["first"] + 1) * (w["loop_ms"]["mean"] / 1000 + other)
        part = [r["cpu_busy"] for r in host if at <= r["wall_s"] <= end and r.get("cpu_busy") is not None]
        aligned.append(dict(first=w["first"], loop_mean_ms=w["loop_ms"]["mean"], loop_p99_ms=w["loop_ms"]["p99"],
                            host_cpu_busy_mean=sum(part) / len(part) if part else None))
        at = end
    first, last = windows[:5], windows[-5:]
    change = {k: sum(w["loop_ms"][k] for w in last) / sum(w["loop_ms"][k] for w in first) - 1 for k in ("p50", "p95", "p99")}
    resident = max(w["resident"]["oms_orders"] for w in windows)
    trade_ids = max(w["resident"]["paper_trade_ids"] for w in windows)
    if data["completed"] != 100000 or data["error"] or data["exceedances"]["65"]:
        failures.append("soak: incomplete, error or cycles over 65 ms")
    if any(abs(v) > .2 for v in change.values()):
        failures.append("soak: ordinary latency grows more than 20 % between first and last windows")
    if resident > 12 or trade_ids:
        failures.append("soak: resident orders or trade IDs not bounded")
    return dict(bench_summary(path), first_last_change=change, max_resident_orders=resident, max_paper_trade_ids=trade_ids,
                rss_mib=dict(first=windows[0]["rss_mib"], last=windows[-1]["rss_mib"]), windows_vs_host=aligned,
                host=_host(host, 0, float("inf")), estimated_other_ms_per_cycle=other * 1000)


def _regression(out, failures):
    """Suite (only the eight known pin problems), 28 trajectories, 42 legacy scenarios."""
    log = (out / "full_suite.log").read_text(encoding="utf-8", errors="replace")
    problems = {line.split("(", 1)[1].rstrip(")").strip() for line in log.splitlines()
                if line.startswith(("FAIL:", "ERROR:")) and "(" in line}
    ran = [line for line in log.splitlines() if line.startswith("Ran ")]
    if problems != KNOWN_PIN_PROBLEMS:
        failures.append("suite: problems differ from the eight known pin problems")
    differential = json.loads((out / "differential28.log").read_text(encoding="utf-8").strip().splitlines()[-1])
    legacy = json.loads((out / "legacy42.log").read_text(encoding="utf-8").strip().splitlines()[-1])
    if differential != dict(cases=28, verdicts=["EQUIVALENT"]):
        failures.append("differential: not 28/28 EQUIVALENT")
    if not legacy.get("identical_outcomes") or legacy.get("scenarios") != 42:
        failures.append("legacy42: outcomes differ")
    return dict(suite=dict(ran=ran[-1] if ran else None, problems=sorted(problems), only_known_pin_problems=problems == KNOWN_PIN_PROBLEMS,
                           log_sha256=_sha256(out / "full_suite.log")), differential=differential, legacy42=legacy)


def summarize(args):
    out = Path(args.raw)
    runs = json.loads((out / "RUNS.json").read_bytes())
    candidate = runs.get("candidate", "v4_V3")
    host = [json.loads(line) for line in (out / "HOST.ndjson").read_text(encoding="utf-8").splitlines() if line]
    result_runs, failures = {}, []
    extra = []  # like-for-like reruns of G3's limited `late` case, run outside the campaign loop
    for path in sorted(out.glob("*_limit20_POST.json")):
        post = json.loads(path.read_bytes())
        name = path.name[:-len("_POST.json")]
        extra.append(dict(name=name, scenario="late", variant=post["variant"], duration=1800, limit=20,
                          concurrent_busy_processes=0, exit=0, wall_start_s=post["wall_start_s"], wall_end_s=post["wall_end_s"]))
    for run in runs["runs"] + extra:
        name = run["name"]
        result = json.loads((out / f"{name}_RESULT.json").read_bytes())
        post = json.loads((out / f"{name}_POST.json").read_bytes())
        rows = result["rows"]
        nominal = run["scenario"] in ("flat", "churn", "fills") or name.startswith(("churn1800", "fills1800"))
        violations = {k: v for k, v in result["violations"].items() if v}
        entry = dict(run, result_sha256=_sha256(out / f"{name}_RESULT.json"), post_sha256=_sha256(out / f"{name}_POST.json"),
            outcome=outcome(result), violations=violations, metrics=result["metrics"], loop_ms=result["loop_ms"],
            preflight_blocking_ms=result["preflight_blocking_ms"], native_finish_ms=result["native_finish_ms"],
            checkpoint_versions=result["checkpoint_versions"], L1=result["evidence"]["status"],
            fixture_L2=(result["journal_report"].get("L2") or {}).get("status") if isinstance(result["journal_report"].get("L2"), dict)
                else result["journal_report"].get("L2"),
            live_vs_replay=result["journal_report"].get("live_vs_replay"),
            rss_mib=dict(first=rows[0]["rss_mib"], last=rows[-1]["rss_mib"], max=max(r["rss_mib"] for r in rows)) if rows else None,
            peak_rss_mib=result["peak_rss_mib"], wall_s=result["wall_s"], cpu_s=result["cpu_s"],
            post={k: post[k] for k in ("L2_streaming", "certificate_version", "quarantine", "successor",
                                        "successor_verification_ms", "offline_verification", "storage_variant") if k in post},
            host=_host(host, run["wall_start_s"], run["wall_end_s"]))
        # Criteria: nominal runs meet every physical deadline; every run's evidence is qualified and replays.
        if run["exit"]:
            failures.append(name + ": exit " + str(run["exit"]))
        if nominal and violations:
            failures.append(name + ": deadline violations " + json.dumps(violations))
        if entry["L1"] != "QUALIFIED_EVIDENCE":
            failures.append(name + ": L1 " + str(entry["L1"]))
        if post["L2_streaming"]["status"] not in ("EXACT", "INCOMPLETE_CYCLE_EVIDENCE") or post["L2_streaming"]["mismatched"]:
            failures.append(name + ": L2 " + post["L2_streaming"]["status"])
        if post["L2_streaming"]["status"] == "INCOMPLETE_CYCLE_EVIDENCE" and run["scenario"] != "completion_fault":
            failures.append(name + ": incomplete evidence outside the completion fault")
        clean = result["summary"].get("halt") == "CLEAN"
        if clean != (post["successor"] == "ACCEPTED"):
            failures.append(name + ": successor " + post["successor"])
        if clean and run["variant"] == candidate and (post["certificate_version"] != 3 or
                                                   post.get("offline_verification", {}).get("status") != "VERIFIED"):
            failures.append(name + ": sealed halt or offline verification missing")
        # A cycle that fails before its checkpoint leaves live owners ahead of the journal by
        # design (fail-stop, no rollback, quarantine): live == replay is required at cycle boundaries.
        if run["variant"] == candidate and entry["live_vs_replay"] and result["summary"].get("stop_reason") != "CYCLE_FAILED":
            failures.append(name + ": live differs from replay " + str(entry["live_vs_replay"]))
        result_runs[name] = entry
    for name, twin in runs["twins"].items():
        if twin["verdict"] != "EQUIVALENT":
            failures.append("twin " + name + ": " + twin["verdict"])
        if outcome(json.loads((out / f"{name}_v3_V3_RESULT.json").read_bytes())) != outcome(json.loads((out / f"{name}_{candidate}_RESULT.json").read_bytes())):
            failures.append("twin " + name + ": native outcome differs")
    for case in runs["crash"]:
        if case["status"] != "PASS":
            failures.append(f"crash cut {case['cycles']}/{case['tail']}: FAIL")
    regression = {}
    for scenario in NOMINAL + FAULTS:
        archived = G3_ARCHIVE / f"fwd_{scenario}_RESULT.json"
        # G3 ran `late` with --limit 20; the like-for-like rerun is late_v3_V2_limit20.
        mine = out / (f"{scenario}_v3_V2_limit20_RESULT.json" if scenario == "late" else f"{scenario}_v3_V2_RESULT.json")
        if archived.exists() and mine.exists():
            ours, theirs = outcome(json.loads(mine.read_bytes())), outcome(json.loads(archived.read_bytes()))
            if ours != theirs:
                failures.append("G3 regression " + scenario + ": native outcome differs from the archive")
            regression[scenario] = dict(identical=ours == theirs, compared=mine.name, differences=canonical_diff(theirs, ours)[:10],
                                        archived_sha256=_sha256(archived),
                                        archived_duration_limit=json.loads(archived.read_bytes())["summary"].get("completed_cycles"))
    soak = (dict(status="NOT_APPLICABLE", reason=args.soak_not_applicable) if args.soak_not_applicable
            else _soak(out, failures))
    checks = _regression(out, failures)
    summary = dict(schema="STARK_LONG_RUN_TIMED_SUMMARY_V1", raw=str(out), runs=result_runs, twins=runs["twins"],
                   crash=runs["crash"], g3_regression=regression, soak=soak, regression=checks,
                   criteria_failures=failures, host_overall=_host(host, 0, float("inf")))
    Path(args.output).write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps(dict(criteria_failures=failures, regression={k: v["identical"] for k, v in regression.items()})))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("single")
    one.add_argument("--output", required=True)
    one.add_argument("--metadata", required=True)
    one.add_argument("--scenario", required=True, choices=NOMINAL + FAULTS)
    one.add_argument("--variant", required=True, choices=tuple(VARIANTS))
    one.add_argument("--duration", type=int, default=1800)
    one.add_argument("--limit", type=int)
    one.add_argument("--progressive", action="store_true", help="D-LR-9 verification between cycles (v4 only)")
    every = sub.add_parser("campaign")
    every.add_argument("--output", required=True)
    every.add_argument("--metadata", required=True)
    every.add_argument("--candidate", choices=("v4_V3", "v4_V3_P2"), default="v4_V3")
    report = sub.add_parser("summarize")
    report.add_argument("--raw", required=True)
    report.add_argument("--output", required=True)
    report.add_argument("--soak-not-applicable", help="declared reason when the untimed soak is outside this campaign")
    args = parser.parse_args()
    dict(single=single, campaign=campaign, summarize=summarize)[args.command](args)


if __name__ == "__main__":
    main()
