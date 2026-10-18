"""Adversarial mutations of this change set, each applied to a private copy of the checkout.

python -E -s -B docs/ENGINEERING_OPTIMIZATION_V1/evidence/mutation_runner.py ROOT OUTPUT_JSON

Tests run through Stark's own collection (tools.suite_worker -> run_tests.module_suite), so function-style test
modules are collected exactly as by run_tests.py. Every mutation declares the target tests that must catch it.
Verdicts:
  KILLED            a target test was really executed and failed an assertion (unittest FAIL, or an ERROR whose
                    exception is an AssertionError or a pytest assertion outcome such as "Failed: DID NOT RAISE")
  KILLED_BY_EXCEPTION  a target test was executed and raised an unexpected exception in its body (reported apart)
  KILLED_WATCHDOG   the run hung: the watchdog stack shows a target test inside the mutated file
  SURVIVED          every target test was executed and passed
  INVALID           import/collection/fixture error, a target not collected or not executed, a hang outside
                    the mutated code, or an unmodified anchor: never counted as detection
The clean copy must collect and pass every target first (same harness). The checkout itself is never modified.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

WATCHDOG_SECONDS = 120
P = "research.research_tests.test_probed_discovery."
D = "research.research_tests.test_discovery_enrichment."
T = "tools.tools_tests.test_suite_runner."

MUTATIONS = [
    dict(name="probe_ignores_failures", file="research/research_files/probed_discovery.py",
         old="            if failures[symbol] is None:\n", new="            if True:\n",
         targets=[P + "ProbedRunnerTests.test_quiet_and_low_coverage_candidates_are_rejected_before_the_window"]),
    dict(name="probe_feeds_activity_recorder", file="research/research_files/probed_discovery.py",
         old="await observer(exchange, batch, diagnostics=current, on_market_state=None,",
         new="await observer(exchange, batch, diagnostics=current, on_market_state=on_market_state,",
         targets=[P + "ProbedRunnerTests.test_window_callback_once_and_probe_samples_never_reach_activity"]),
    dict(name="region_takes_first_not_most_observable", file="research/research_files/probed_discovery.py",
         old="best = max(passing, key=lambda s: (results[s][1], -queue.index(s)))", new="best = passing[0]",
         targets=[P + "ProbedRunnerTests.test_region_members_compete_on_observability_within_a_finite_budget"]),
    dict(name="probe_budget_unbounded", file="research/research_files/probed_discovery.py",
         old="while len(admitted) < target and pending and record[\"probed_candidates\"] < probe.max_probe_candidates:",
         new="while len(admitted) < target and pending:",
         targets=[P + "ProbedRunnerTests.test_probe_batches_and_budget_are_bounded"]),
    dict(name="feasibility_veto_ignored", file="research/research_files/probed_discovery.py",
         old="                if feasibility[\"both\"] < probe.min_post_fill_feasibility:", new="                if False:",
         targets=[P + "ProbedRunnerTests.test_trade_feasibility_vetoes_only_near_impossible_candidates"]),
    dict(name="trade_request_failure_hidden", file="research/research_files/probed_discovery.py",
         old="                trades = await exchange.fetch_trades(symbol, limit=probe.trade_sample_limit)\n",
         new="                try:\n                    trades = await exchange.fetch_trades(symbol, limit=probe.trade_sample_limit)\n"
             "                except Exception:\n                    trades = []\n",
         targets=[P + "ProbedRunnerTests.test_trade_request_failure_is_technical"]),
    dict(name="balanced_always_enriched", file="research/research_files/discovery_enrichment.py",
         old="    return policy == PROBED or", new="    return True or policy == PROBED or",
         targets=[D + "EnrichmentRunnerTests.test_balanced_without_options_is_untouched"]),
    dict(name="unstable_snapshot_kept", file="research/research_files/discovery_enrichment.py",
         old="                        reason = \"UNSTABLE_ACROSS_SNAPSHOTS\"", new="                        reason = None",
         targets=[D + "EnrichmentRunnerTests.test_snapshots_set_median_coordinates_and_exclude_unstable"]),
    dict(name="unknown_tags_pass_exclusion", file="research/research_files/discovery_enrichment.py",
         old="                reason = \"CONCEPT_PLATES_UNKNOWN\"", new="                reason = None",
         targets=[D + "EnrichmentRunnerTests.test_declared_vetoes_and_unknown_tags"]),
    dict(name="announcement_absence_marks_safe", file="research/research_files/listing_announcements.py",
         old="        row[\"announcements\"] = matches or []\n",
         new="        row[\"announcements\"] = matches or []\n        if not matches and isinstance(row.get(\"listing_risk\"), dict):\n"
             "            row[\"listing_risk\"][\"status\"] = \"SAFE\"\n",
         targets=[D + "AnnouncementTests.test_veto_only_and_unknown_never_becomes_safe"]),
    dict(name="poisson_tail_off_by_one", file="pair_selection/selector_files/discovery_features.py",
         old="    for n in range(k):", new="    for n in range(k - 1):",
         targets=[D + "FeatureTests.test_poisson_tail_is_exact"]),
    dict(name="runner_ignores_identity_mismatch", file="tools/run_suite.py",
         old="        if executed != set(ids):", new="        if False:",
         targets=[T + "MergeTests.test_every_identity_problem_is_reported",
                  T + "MergeTests.test_crash_mid_module_is_an_identity_problem_not_a_pass"]),
    dict(name="runner_ignores_missing_module", file="tools/run_suite.py",
         old="            problems.append(\"MODULE_NOT_RUN:\" + module)", new="            pass",
         targets=[T + "MergeTests.test_every_identity_problem_is_reported"]),
    dict(name="worker_subtest_failure_lost", file="tools/suite_worker.py",
         old="        if previous is not None and rank[previous[0]] >= rank[status]:", new="        if False:",
         targets=[T + "WorkerResultTests.test_a_later_skip_or_milder_failure_never_hides_a_worse_outcome"]),
    dict(name="fast_empty_selection_reported_green", file="tools/run_suite.py",
         old="nothing was run; this is not a qualification (exit 2)\")\n        return EXIT_NO_TESTS",
         new="nothing was run; this is not a qualification (exit 2)\")\n        return 0",
         targets=[T + "FastSelectionTests.test_main_never_reports_an_empty_selection_as_green"]),
    dict(name="fast_unsafe_changes_not_escalated", file="tools/run_suite.py",
         old="    if reasons:\n        return list(test_modules), dict(evidence, status=\"ESCALATED_TO_FULL\")",
         new="    if False:\n        return list(test_modules), dict(evidence, status=\"ESCALATED_TO_FULL\")",
         targets=[T + "FastSelectionTests.test_every_unsafe_change_escalates_to_the_whole_collection"]),
    dict(name="fast_dynamic_dependents_dropped", file="tools/run_suite.py",
         old="    if changed:  # a non-literal importer may load any changed module", new="    if False:",
         targets=[T + "FastSelectionTests.test_static_named_and_dynamic_dependents_are_selected"]),
    dict(name="fast_executed_nothing_reported_green", file="tools/run_suite.py",
         old="        print(\"NO_TESTS_EXECUTED: this is not a qualification (exit 2)\")\n        return EXIT_NO_TESTS",
         new="        print(\"NO_TESTS_EXECUTED: this is not a qualification (exit 2)\")\n        return 0",
         targets=[T + "FastSelectionTests.test_a_run_that_executes_nothing_is_not_green"]),
    dict(name="environment_pin_not_enforced", file="research/run_mexc_book_coverage_ab.py",
         old="        raise ValueError('environment differs from frozen pin')", new="        pass",
         targets=["research.research_tests.test_mexc_book_coverage_runner.test_frozen_environment_pin_is_enforced"]),
    dict(name="reconnect_environment_pin_not_enforced", file="research/run_mexc_reconnect_integrity.py",
         old="        raise ValueError('environment differs from frozen pin')", new="        pass",
         targets=["research.research_tests.test_mexc_reconnect_lifecycle.test_frozen_environment_pin_is_enforced"]),
]

BOOT = """import faulthandler, sys
trace = open(sys.argv[1], "w")
faulthandler.dump_traceback_later(float(sys.argv[2]), exit=True, file=trace)
sys.argv = ["suite_worker", "--modules", *sys.argv[4:], "--output", sys.argv[3]]
from tools.suite_worker import main
main()
"""


def copy_tree(root, target):
    shutil.copytree(root, target, ignore=shutil.ignore_patterns(".git", "__pycache__", "outputs", "ER05_E1_live_01",
                                                                "Claude outputs"))


def execute(tree, modules, python, scratch):
    """Run modules with the Stark collection under a watchdog; return rows, return code, watchdog trace."""
    stream, trace = scratch / "results.ndjson", scratch / "watchdog.txt"
    for path in (stream, trace):
        if path.exists():
            path.unlink()
    env = dict(os.environ, PYTHONHASHSEED="0")
    process = subprocess.run([python, "-B", "-s", "-c", BOOT, str(trace), str(WATCHDOG_SECONDS), str(stream), *modules],
                             cwd=tree, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=WATCHDOG_SECONDS + 120)
    rows = [json.loads(line) for line in stream.read_text(encoding="utf-8").splitlines()] if stream.exists() else []
    dumped = trace.read_text(encoding="utf-8", errors="replace") if trace.exists() else ""
    return rows, process.returncode, dumped


def failure_kind(row):
    if row["status"] == "FAIL":
        return "ASSERTION"
    lines = [line.strip() for line in (row["detail"] or "").strip().splitlines() if line.strip()]
    final = lines[-1] if lines else ""
    if final.startswith("AssertionError") or final.startswith("Failed:"):
        return "PYTEST_OR_ASSERTION_ERROR"
    return "EXCEPTION"


def classify(mutation, rows, code, dumped):
    collected = {i for r in rows if r["kind"] == "MODULE_START" for i in r["collected"]}
    status = {r["id"]: r for r in rows if r["kind"] == "TEST"}
    broken = [r["kind"] + ":" + str(r["id"]) for r in rows if r["kind"] in ("IMPORT_ERROR", "FIXTURE_ERROR")]
    targets = mutation["targets"]
    evidence = dict(collected_tests=len(collected), executed_tests=len(status), harness_errors=broken,
                    targets={t: (status[t]["status"] if t in status else "NOT_EXECUTED") for t in targets},
                    exit_code=code)
    if broken:
        return "INVALID", evidence | dict(reason="import/collection/fixture error is not a test verdict")
    missing = [t for t in targets if t not in collected]
    if missing:
        return "INVALID", evidence | dict(reason="target not collected: " + ", ".join(missing))
    finished = any(r["kind"] == "WORKER_END" for r in rows)
    if not finished:
        running = [i for r in rows if r["kind"] == "MODULE_START" for i in r["collected"] if i not in status]
        current = running[0] if running else None
        mutated = mutation["file"].replace("/", "\\")
        in_mutated_code = mutation["file"] in dumped.replace("\\", "/") or mutated in dumped
        evidence |= dict(watchdog_running_test=current, watchdog_stack_in_mutated_file=in_mutated_code,
                         watchdog_stack_tail=dumped.strip().splitlines()[:12])
        if current in targets and in_mutated_code:
            return "KILLED_WATCHDOG", evidence
        return "INVALID", evidence | dict(reason="hang or crash outside a target test in the mutated code")
    failed = [t for t in targets if status.get(t, {}).get("status") in ("FAIL", "ERROR")]
    if failed:
        evidence["target_failure_detail"] = {t: (status[t]["detail"] or "")[-600:] for t in failed}
        evidence["target_failure_kind"] = {t: failure_kind(status[t]) for t in failed}
        if any(kind != "EXCEPTION" for kind in evidence["target_failure_kind"].values()):
            return "KILLED", evidence
        return "KILLED_BY_EXCEPTION", evidence
    if any(t not in status for t in targets):
        return "INVALID", evidence | dict(reason="a collected target was not executed")
    return "SURVIVED", evidence


def test_module(test_id):
    """Module of a suite_worker id: module.Class.test (TestCase) or module.test (function-style)."""
    return test_id.rsplit(".", 2)[0] if test_id.split(".")[-2][:1].isupper() else test_id.rsplit(".", 1)[0]


def apply(tree, mutation):
    path = Path(tree) / mutation["file"]
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    count = text.count(mutation["old"])
    if count != 1:
        return f"anchor found {count} times"
    text = text.replace(mutation["old"], mutation["new"])
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    return None


def main():
    root, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    python = sys.executable
    results = []
    with tempfile.TemporaryDirectory(prefix="stark-mutations-") as tmp:
        tmp = Path(tmp)
        clean = tmp / "clean"
        copy_tree(root, clean)
        modules = sorted({test_module(t) for m in MUTATIONS for t in m["targets"]})
        rows, code, dumped = execute(clean, modules, python, tmp)
        status = {r["id"]: r["status"] for r in rows if r["kind"] == "TEST"}
        bad = {t: status.get(t, "NOT_EXECUTED") for m in MUTATIONS for t in m["targets"] if status.get(t) != "ok"}
        baseline = dict(modules=modules, executed_tests=len(status), exit_code=code, non_ok_targets=bad,
                        harness_errors=[r["id"] for r in rows if r["kind"] in ("IMPORT_ERROR", "FIXTURE_ERROR")])
        if bad or baseline["harness_errors"] or not any(r["kind"] == "WORKER_END" for r in rows):
            output.write_text(json.dumps(dict(schema="STARK_MUTATIONS_V2", baseline=baseline,
                                              verdict="BASELINE_NOT_GREEN"), indent=1) + "\n", encoding="utf-8")
            raise SystemExit(f"unmutated baseline is not green: {baseline}")
        for mutation in MUTATIONS:
            tree = tmp / mutation["name"]
            copy_tree(root, tree)
            problem = apply(tree, mutation)
            if problem:
                verdict, evidence = "INVALID", dict(reason=problem)
            else:
                target_modules = sorted({test_module(t) for t in mutation["targets"]})
                verdict, evidence = classify(mutation, *execute(tree, target_modules, python, tmp))
            results.append(dict(name=mutation["name"], file=mutation["file"], targets=mutation["targets"],
                                verdict=verdict, evidence=evidence))
            shutil.rmtree(tree)
            print(mutation["name"], verdict, flush=True)
    detected = sum(r["verdict"] in ("KILLED", "KILLED_WATCHDOG", "KILLED_BY_EXCEPTION") for r in results)
    summary = dict(schema="STARK_MUTATIONS_V2", harness="tools.suite_worker (run_tests.module_suite), watchdog "
                   f"{WATCHDOG_SECONDS} s", baseline=baseline, mutations=len(results), detected=detected,
                   by_verdict={v: sum(r["verdict"] == v for r in results)
                               for v in ("KILLED", "KILLED_WATCHDOG", "KILLED_BY_EXCEPTION", "SURVIVED", "INVALID")},
                   results=results)
    output.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"{detected}/{len(results)} detected; {summary['by_verdict']}")
    return 0 if detected == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
