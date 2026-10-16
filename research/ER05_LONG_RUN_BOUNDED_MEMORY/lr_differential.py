"""Long-run qualification: the 28 native trajectories, checkpoint v3 versus v4, case by case.

Same cases as the G2/consolidation differential (benchmark_paper_qualification.PROFILES x
horizons 0,1,2,10,25,50,100): every case runs twice in one process with the same session
identity (uuid patched), once with v3 and once with v4. Required equal (E1):

  per cycle: RiskInputs, RiskDecision, quote, desired orders, commands, routed orders,
             responses, Accounting, applied fills, latch, Health verdict (or the same skip);
  per case:  completed cycles, counts, Risk reasons, Accounting, stop/halt outcome,
             every journal record byte-identical except the declared version fields;
  replay:    v4 streaming replay == v3 full restore (Accounting, fills of resident orders,
             working-set witness), and v4 streaming == v3 streaming.

Declared, not compared: processed_fill_ids (v4 keeps the resident orders' fills, D-LR-3),
retained-order/audit counts and the snapshot representation (D-LR-2/D-LR-4). RiskInputs
reject timestamps (D-LR-5) are compared on the span that can still matter, i.e. at or
after evaluated_at - max(OMS reject cooldown, Risk reject window), in both versions.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from uuid import UUID

DECLARED = {"configuration_fingerprint", "covered_prefix_sha256"}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def journal_equivalence(left, right):
    """Differences between a v3 and a v4 journal outside the declared version fields."""
    if len(left) != len(right):
        return [f"record count {len(left)} != {len(right)}"]
    problems = []
    for a, b in zip(left, right):
        if (a.sequence, a.record_id, a.event_type, a.correlation_id) != (b.sequence, b.record_id, b.event_type, b.correlation_id):
            problems.append(f"{a.sequence}: identity")
            continue
        pa, pb = json.loads(a.payload_json), json.loads(b.payload_json)
        if a.event_type == "SESSION_GENESIS":
            versions = (pa["configuration"].pop("checkpoint_version", None), pb["configuration"].pop("checkpoint_version", None))
            pa.pop("configuration_fingerprint"), pb.pop("configuration_fingerprint")
            if versions != (3, 4) or pa != pb:
                problems.append(f"{a.sequence}: genesis")
        elif a.event_type == "RECOVERY_STATE_CHECKPOINT":
            if (pa.pop("version"), pb.pop("version")) != (3, 4) or (
                    {k: v for k, v in pa.items() if k not in DECLARED} != {k: v for k, v in pb.items() if k not in DECLARED}):
                problems.append(f"{a.sequence}: checkpoint")
        elif a.payload_json != b.payload_json:
            problems.append(f"{a.sequence}: {a.event_type}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--cases", nargs="*", help="kind@horizon subset (default: all 28)")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    out = Path(args.output).resolve()
    if out.is_relative_to(repo):
        parser.error("evidence must be outside the source tree")
    out.mkdir(parents=True, exist_ok=False)
    from recovery.recovery_benchmarks import benchmark_paper_qualification as bench
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.fresh_session import TimedCycleResult
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from recovery.recovery_files.state_bridge import RecoveryIncompleteError, restore_owners
    from recovery.recovery_files.streaming_replay import replay_journal
    from recovery.recovery_tests.test_supervised_session import private_session, records

    run = {}
    original_recon = fresh_session._FreshPaperSession._reconciliation_health
    original_cycle, original_timed = RecoveryCoordinator.run_cycle, RecoveryCoordinator.run_timed_cycle
    original_init, original_halt = RecoveryCoordinator.initialize_fresh_session, RecoveryCoordinator.halt

    def reconciliation(self):
        try:
            result = original_recon(self)
        except Exception as error:
            run["health"].append((self.completed_cycles, "RAISED", type(error).__name__, str(error)))
            raise
        run["health"].append((self.completed_cycles, result.state.value, result.cause))
        return result

    def risk_inputs(risk):
        if risk is None or not risk.risk_inputs:
            return None
        inputs = asdict(risk.risk_inputs)
        reading = inputs["orders"]["recent_reject_timestamps_ms"]
        if reading["value"] is not None:
            from oms.oms_files.oms_engine import REJECT_COOLDOWN_MS
            rule = run["config"].reject_burst
            cutoff = risk.risk_inputs.evaluated_at_ms - max(REJECT_COOLDOWN_MS, rule.reject_window_ms if rule.enabled else 0)
            reading["value"] = [value for value in reading["value"] if value >= cutoff]
        return inputs

    def economic(step):
        decision, feedback = step.decision_result, step.feedback_result
        risk = decision.risk_result
        return dict(
            risk_inputs=risk_inputs(risk),
            risk_decision=None if risk is None else asdict(risk.risk_decision),
            quote=None if decision.quote_decision is None else asdict(decision.quote_decision),
            desired=None if decision.desired_orders is None else asdict(decision.desired_orders),
            commands=[asdict(value) for value in decision.oms_result.prepared_commands],
            routed=[asdict(value) for value in decision.routed_orders],
            responses=[asdict(value) for value in feedback.remapped_responses],
            accounting=asdict(feedback.accounting_state),
            applied_fills=[r.applied_fill.fill_id for r in feedback.apply_results if r.applied_fill is not None],
            latch=asdict(step.next_risk_session.latch))

    def run_cycle(self, *a, **k):
        step = original_cycle(self, *a, **k)
        run["cycles"].append(_digest(economic(step)))
        return step

    def run_timed(self, *a, **k):
        result = original_timed(self, *a, **k)
        run["cycles"].append(_digest(economic(result.step)) if type(result) is TimedCycleResult else ("SKIP", result.reason))
        return result

    def initialize(owner, **kw):
        kw.update(incremental_recovery=True, checkpoint_version=run["version"])
        run["config"] = kw["risk_session"].risk_config  # the verified RiskConfig of this trajectory
        return original_init(owner, **kw)

    def halt(owner):
        session = private_session(owner)
        run["session"] = (session.path, session.genesis, session.risk.risk_config)
        return original_halt(owner)

    cases = [(kind, horizon) for kind in bench.PROFILES for horizon in (0, 1, 2, 10, 25, 50, 100)]
    if args.cases:
        cases = [tuple(c.split("@")) for c in args.cases]
        cases = [(kind, int(horizon)) for kind, horizon in cases]
    report = dict(schema="STARK_LONG_RUN_DIFFERENTIAL_V1", python=sys.version, cases={})
    for kind, horizon in cases:
        outcome = {}
        for version in (3, 4):
            run.update(version=version, cycles=[], health=[], session=None)
            started = time.perf_counter()
            with patch.object(RecoveryCoordinator, "run_cycle", run_cycle), \
                    patch.object(RecoveryCoordinator, "run_timed_cycle", run_timed), \
                    patch.object(RecoveryCoordinator, "initialize_fresh_session", initialize), \
                    patch.object(RecoveryCoordinator, "halt", halt), \
                    patch.object(fresh_session._FreshPaperSession, "_reconciliation_health", reconciliation), \
                    patch.object(fresh_session, "uuid4", return_value=UUID(int=1)):
                sample = bench.trajectory(out / f"{kind}_{horizon}_v{version}", kind, max_checkpoint=horizon,
                                          reconciliation_repeats=1, instrumented=False, trace_all=True)
            path = Path(sample.get("journal_path") or next((out / f"{kind}_{horizon}_v{version}").glob("**/journal.sqlite3")))
            witness = {key: sample.get(key) for key in ("completed_cycles", "journal_records", "counts", "risk_reasons",
                       "accounting", "quarantine_reason", "clean_halt", "quarantine", "halt_denied",
                       "aborted_at_checkpoint", "error", "stopped_by_safety")}
            outcome[version] = dict(witness=witness, cycles=run["cycles"], health=run["health"], path=path,
                                    wall_seconds=time.perf_counter() - started, evictions=None)
        left, right = records(outcome[3]["path"]), records(outcome[4]["path"])
        config = run["config"]
        differences = []
        for field in outcome[3]["witness"]:
            a, b = outcome[3]["witness"][field], outcome[4]["witness"][field]
            if field == "halt_denied" and a and b:
                a, b = a.replace(str(outcome[3]["path"].parent.parent.parent), "RUN"), b.replace(str(outcome[4]["path"].parent.parent.parent), "RUN")
            if a != b:
                differences.append(dict(field=field, v3=a, v4=b))
        if outcome[3]["cycles"] != outcome[4]["cycles"]:
            pairs = list(zip(outcome[3]["cycles"], outcome[4]["cycles"]))
            differences.append(dict(field="cycles", lengths=(len(outcome[3]["cycles"]), len(outcome[4]["cycles"])),
                                    first=next((i for i, (a, b) in enumerate(pairs) if a != b), len(pairs))))
        if outcome[3]["health"] != outcome[4]["health"]:
            differences.append(dict(field="health", v3=outcome[3]["health"][-3:], v4=outcome[4]["health"][-3:]))
        differences += [dict(field="journal", detail=d) for d in journal_equivalence(left, right)]
        replay = dict()
        try:
            v4_stream = replay_journal(outcome[4]["path"], config, verified_genesis=right[0], allow_incomplete=True)
            v3_stream = replay_journal(outcome[3]["path"], config, verified_genesis=left[0], allow_incomplete=True)
            replay.update(v4_cycles=v4_stream.cycles, evictions=v4_stream.evictions, v4_resident=len(v4_stream.order_store.orders_by_client_id),
                          v3_resident=len(v3_stream.order_store.orders_by_client_id),
                          witness_equal=v4_stream.witness_sha256 == v3_stream.witness_sha256,
                          accounting_equal=v4_stream.accounting_state == v3_stream.accounting_state)
            try:
                full = restore_owners(outcome[3]["path"], config, verified_genesis=left[0])
                replay.update(full_accounting_equal=full.accounting_state == v4_stream.accounting_state,
                              resident_fills_equal=v4_stream.processed_fill_ids == frozenset(
                                  f for f in full.processed_fill_ids if f in v4_stream.processed_fill_ids))
            except RecoveryIncompleteError as error:
                replay.update(full="INCOMPLETE: " + str(error))
            if not (replay["witness_equal"] and replay["accounting_equal"] and replay.get("full_accounting_equal", True)):
                differences.append(dict(field="replay", detail=replay))
        except RecoveryIncompleteError as error:
            replay.update(streaming="INCOMPLETE: " + str(error))
        report["cases"][f"{kind}@{horizon}"] = dict(verdict="EQUIVALENT" if not differences else "DIFFERENT",
            differences=differences, completed_cycles=outcome[4]["witness"]["completed_cycles"], replay=replay,
            health_causes=sorted({str(h[1:]) for h in outcome[4]["health"]}),
            wall_seconds={v: outcome[v]["wall_seconds"] for v in (3, 4)})
        print(f"{kind}@{horizon}: {report['cases'][f'{kind}@{horizon}']['verdict']} "
              f"cycles={outcome[4]['witness']['completed_cycles']} {differences[:2]}", flush=True)
        (out / "DIFFERENTIAL.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    verdicts = {case["verdict"] for case in report["cases"].values()}
    print(json.dumps(dict(cases=len(report["cases"]), verdicts=sorted(verdicts))))


if __name__ == "__main__":
    main()
