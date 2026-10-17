"""Frozen mutation matrix of the multi-epoch Clock (B0 section 5, protocol section 5).

Each mutation is an isolated, exact source replacement applied in a SEPARATE clean
checkout (never the candidate worktree), followed by the named tests, then restored.
A mutation counts as detected only if a named test FAILS/ERRORS on its own assertion
path: syntax/import errors, or tests that do not even reach the mutated code, are
reported as INVALID. The unmutated baseline of every named test must pass first.

Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.mutations --checkout <clean checkout> --output <dir>
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

S = "recovery.recovery_tests."
SESSION, CARRY, GUARDS = S + "test_multi_epoch_session", S + "test_multi_epoch_carry", S + "test_multi_epoch_guards"
FORECAST, CACHE, SAFETY = S + "test_epoch_forecast", S + "test_multi_epoch_cache", S + "test_multi_epoch_barrier_safety"
FS, EJ, SB = "recovery/recovery_files/fresh_session.py", "recovery/recovery_files/epoch_journal.py", "recovery/recovery_files/state_bridge.py"

MUTATIONS = [
    dict(id="M01", invariant="install-before-COMMIT: the live Clock authority changes only through the verified replay",
         sites=[(FS, "            copy.deepcopy(cursor).on_transition(provisional,", "            cursor.on_transition(provisional,")],
         tests=[SESSION + ".RenewalTests"]),
    dict(id="M02", invariant="every barrier is validated on a cursor copy before its COMMIT",
         sites=[(FS, "            copy.deepcopy(cursor).on_transition(provisional,", "            (lambda *a, **k: None)(provisional,")],
         tests=[SESSION + ".BarrierRefusalTests"]),
    dict(id="M03", invariant="the first START of an epoch must carry the barrier completion proof",
         sites=[(EJ, "        if self.pending_barrier is None:\n            _require(barrier is None,",
                     "        if self.pending_barrier is None or barrier is None:\n            _require(barrier is None,")],
         tests=[SESSION + ".ReplayTamperingTests"]),
    dict(id="M04", invariant="no retry of a barrier after an error (ambiguous COMMIT)",
         sites=[("recovery/recovery_files/recovery_coordinator.py",
                 "            return self.__session.renew_clock_epoch(**arguments)\n        except BaseException as error:",
                 "            try:\n                return self.__session.renew_clock_epoch(**arguments)\n"
                 "            except FreshSessionError:\n                return self.__session.renew_clock_epoch(**arguments)\n"
                 "        except BaseException as error:")],
         tests=[SESSION + ".BarrierRefusalTests.test_late_completion_after_commit_is_terminal_and_the_successor_stays_persisted"]),
    dict(id="M05", invariant="START/FEEDBACK carry the epoch identity",
         sites=[("integration/integration_files/epoch_clock.py",
                 "        return dict(super().start_evidence(), epoch_index=self.epoch_index, epoch_id=self.epoch_id)",
                 "        return dict(super().start_evidence())")],
         tests=[SESSION + ".RenewalTests"]),
    dict(id="M06", invariant="an unknown control record is never ignored",
         sites=[(SB, '            _require(clock is not None, "unknown control record in a single-epoch session")',
                     "            if clock is None:\n                continue")],
         tests=[GUARDS + ".GuardTests.test_a_control_record_is_never_ignored_in_a_single_epoch_journal"]),
    dict(id="M07", invariant="local time is A0 for the whole session (no re-anchor at a barrier)",
         sites=[(EJ, "        view = EpochQualification(self.local, successor, identifier)\n        ready, deadline",
                     "        view = EpochQualification(replace(self.local, anchor=successor.qualification.anchor), successor, identifier)\n"
                     "        ready, deadline")],
         tests=[GUARDS + ".GuardTests.test_local_time_stays_a0_when_the_successor_anchor_projects_differently"]),
    dict(id="M08", invariant="the receipt upper bound uses the RECEIPT epoch, never the current one",
         sites=[(FS, "                upper = cursor.descriptor(index, identifier).exchange_interval(item.received.monotonic_after_ns)[1]",
                     "                upper = cursor.view.exchange_interval(item.received.monotonic_after_ns)[1]")],
         tests=[CARRY + ".DeferredBindingTests.test_receipt_upper_uses_the_receipt_epoch_even_when_the_successor_would_accept"]),
    dict(id="M09", invariant="a current MATCH is never reported as UNAVAILABLE",
         # v4 sessions use the bounded reconciliation; the legacy report path is unreachable from them.
         sites=[(FS, '        if status is ComparisonStatus.MATCH:\n            return signal(HealthState.OK, "CURRENT_RECONCILIATION_MATCH")',
                     '        if status is ComparisonStatus.MATCH:\n            return signal(HealthState.UNAVAILABLE, "RECONCILIATION_CANCEL_PENDING")')],
         tests=[CARRY + ".G3AcrossBarrierTests.test_pending_place_crosses_with_the_native_match_and_is_acknowledged_once_under_q1"]),
    dict(id="M10", invariant="no PLACE in a restricted G3 cycle",
         sites=[(FS, "clock=clock, cancel_only=pending_cancels,", "clock=clock, cancel_only=False,")],
         # Defense in depth: native Risk already vetoes PLACE, so only a simulated permissive Risk reaches it.
         tests=[CARRY + ".RestrictedCycleAfterBarrierTests"]),
    dict(id="M11", invariant="an expiring epoch skips; it never authorizes a cycle",
         sites=[(FS, "        if (decision.monotonic_after_ns + (profile.feedback_budget_ms + profile.expiry_margin_ms) * NS_PER_MS\n                > qualification.expires_monotonic_ns):",
                     "        if False and (decision.monotonic_after_ns + (profile.feedback_budget_ms + profile.expiry_margin_ms) * NS_PER_MS\n                > qualification.expires_monotonic_ns):")],
         tests=[GUARDS + ".GuardTests.test_an_epoch_too_close_to_expiry_skips_instead_of_running_a_cycle"]),
    dict(id="M12", invariant="the independent closure must fall inside both epoch intervals",
         sites=[(EJ, "            _require(closure[name] == interval and interval[0] <= server <= interval[1],",
                     "            _require(closure[name] == interval,")],
         tests=[SESSION + ".BarrierRefusalTests.test_candidate_and_campaign_faults_refuse_before_commit"]),
    dict(id="M13", invariant="bounded RAM: the epoch descriptor cache never grows with history",
         sites=[(EJ, "        while len(self.catalog) > EPOCH_CACHE_LIMIT:", "        while False:")],
         tests=[CACHE]),
    dict(id="M14", invariant="openings close sticky without the stop reserve (expiry, duration, capacity)",
         sites=[(FS, '            reserve = (policy["stop_reserve_ms"] + self.timed_profile.feedback_budget_ms) * NS_PER_MS',
                     "            reserve = 0")],
         tests=[SESSION + ".CapacityTests"]),
    dict(id="M15", invariant="a sealed clean halt binds the Clock chain (offline verification)",
         sites=[(FS, '    _require(data["version"] == 3 or (replay.clock == data["clock"] and',
                     '    _require(data["version"] == 3 or (True and')],
         tests=[FORECAST + ".CompletionTests.test_offline_clean_verifier_rejects_missing_late_or_false_clock_completion",
                SESSION + ".HaltAndSuccessionTests.test_offline_verification_binds_the_certified_clock_chain"]),
    dict(id="M16", invariant="an unknown container version is refused",
         sites=[("recovery/recovery_files/durable_journal.py",
                 "        if version not in ((SCHEMA_VERSION,), (INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,),",
                 "        if version not in ((SCHEMA_VERSION,), (INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,), (5,),"),
                ("recovery/recovery_files/durable_journal.py",
                 "        if version in ((INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,)):",
                 "        if version in ((INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,), (5,)):"),
                ("recovery/recovery_files/journal_index.py",
                 "INDEXED_SCHEMA_VERSIONS = (INDEXED_SCHEMA_VERSION, EPOCH_SCHEMA_VERSION, COMPRESSED_EPOCH_SCHEMA_VERSION)",
                 "INDEXED_SCHEMA_VERSIONS = (INDEXED_SCHEMA_VERSION, EPOCH_SCHEMA_VERSION, COMPRESSED_EPOCH_SCHEMA_VERSION, 5)")],
         tests=[GUARDS + ".GuardTests.test_an_unknown_container_version_is_refused_by_every_reader"]),
    dict(id="M17", invariant="a pending CANCEL crosses a barrier only under the exact G3 condition (deadline not exceeded)",
         sites=[(FS, '            and not {"CANCEL_PENDING_TIMEOUT", "CANCEL_PENDING_AGE_UNAVAILABLE"} & set(denied.reason_codes)\n            and source is not None',
                     "            and source is not None")],
         tests=[SAFETY + ".PendingBarrierAdversarialTests.test_expired_disabled_or_unavailable_cancel_age_cannot_renew"]),
]
INVALID = re.compile(r"SyntaxError|IndentationError|ImportError|ModuleNotFoundError|NameError: name '")


def run_tests(checkout, tests, python):
    started = time.perf_counter()
    result = subprocess.run([python, "-B", "-s", "-m", "unittest", *tests], cwd=checkout, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", env=dict(PYTHONHASHSEED="0", SYSTEMROOT=r"C:\Windows"))
    output = result.stdout + result.stderr
    failed = re.findall(r"^(FAIL|ERROR): (\S+) \((\S+)\)", output, re.M)
    ran = re.search(r"^Ran (\d+) tests?", output, re.M)
    return dict(exit=result.returncode, ran=int(ran.group(1)) if ran else 0, failed=[f"{k} {c}.{n}" for k, n, c in failed],
                seconds=round(time.perf_counter() - started, 2), invalid=bool(INVALID.search(output))), output


def apply(checkout, sites, occurrence="only"):
    originals = {}
    for name, old, new in sites:
        path = checkout / name
        text = originals.get(name) or path.read_bytes().decode("utf-8")
        originals.setdefault(name, text)
        current = path.read_bytes().decode("utf-8")
        if "\r\n" in current:  # a Windows checkout: sites are written with LF
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        count = current.count(old)
        if count == 0 or (count > 1 and occurrence == "only"):
            raise ValueError(f"mutation site in {name} occurs {count} times")
        index = current.rfind(old) if occurrence == "last" else current.find(old)
        path.write_bytes((current[:index] + new + current[index + len(old):]).encode("utf-8"))
    return originals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    checkout, out, python = Path(args.checkout).resolve(), Path(args.output).resolve(), sys.executable
    out.mkdir(parents=True, exist_ok=False)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout
    if dirty.strip():
        raise SystemExit("the mutation checkout must be clean")
    selected = [m for m in MUTATIONS if not args.only or m["id"] in args.only]
    rows = []
    for mutation in selected:
        baseline, log = run_tests(checkout, mutation["tests"], python)
        (out / f"{mutation['id']}_baseline.log").write_text(log, encoding="utf-8")
        row = dict(id=mutation["id"], invariant=mutation["invariant"], tests=mutation["tests"], baseline=baseline,
                   sites=[dict(file=f, old_sha256=hashlib.sha256(o.encode()).hexdigest()) for f, o, _ in mutation["sites"]])
        if baseline["exit"] or baseline["failed"]:
            row["verdict"] = "BASELINE_NOT_GREEN"
        else:
            originals = apply(checkout, mutation["sites"], mutation.get("occurrence", "only"))
            try:
                mutated, log = run_tests(checkout, mutation["tests"], python)
            finally:
                for name, text in originals.items():
                    (checkout / name).write_bytes(text.encode("utf-8"))
            (out / f"{mutation['id']}_mutated.log").write_text(log, encoding="utf-8")
            row["mutated"] = mutated
            row["verdict"] = ("INVALID_DETECTION" if mutated["invalid"] else
                              "DETECTED" if mutated["failed"] else "SURVIVED")
        rows.append(row)
        print(row["id"], row["verdict"], row.get("mutated", {}).get("failed", [])[:3], flush=True)
    restored = subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout
    summary = dict(schema="STARK_MEC_MUTATION_MATRIX_V1", head=head, python=sys.version, rows=rows,
                   checkout_clean_after=not restored.strip(),
                   counts={v: sum(r["verdict"] == v for r in rows) for v in
                           ("DETECTED", "SURVIVED", "INVALID_DETECTION", "BASELINE_NOT_GREEN")})
    (out / "MUTATION_MATRIX.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary["counts"]))
    if summary["counts"]["DETECTED"] != len(rows) or not summary["checkout_clean_after"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
