"""Adversarial mutations of this change set, each applied to a private copy of the checkout.

python -E -s -B docs/ENGINEERING_OPTIMIZATION_V1/evidence/mutation_runner.py ROOT OUTPUT_JSON
A mutation is DETECTED when its declared test modules fail on the mutated copy while they pass on the
unmutated copy. The checkout itself is never modified.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

MUTATIONS = [
    dict(name="probe_ignores_failures", file="research/research_files/probed_discovery.py",
         old="            if failures[symbol] is None:\n", new="            if True:\n",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="probe_feeds_activity_recorder", file="research/research_files/probed_discovery.py",
         old="await observer(exchange, batch, diagnostics=current, on_market_state=None,",
         new="await observer(exchange, batch, diagnostics=current, on_market_state=on_market_state,",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="region_takes_first_not_most_observable", file="research/research_files/probed_discovery.py",
         old="best = max(passing, key=lambda s: (results[s][1], -queue.index(s)))", new="best = passing[0]",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="probe_budget_unbounded", file="research/research_files/probed_discovery.py",
         old="while len(admitted) < target and pending and record[\"probed_candidates\"] < probe.max_probe_candidates:",
         new="while len(admitted) < target and pending:",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="feasibility_veto_ignored", file="research/research_files/probed_discovery.py",
         old="                if feasibility[\"both\"] < probe.min_post_fill_feasibility:",
         new="                if False:",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="trade_request_failure_hidden", file="research/research_files/probed_discovery.py",
         old="                trades = await exchange.fetch_trades(symbol, limit=probe.trade_sample_limit)\n",
         new="                try:\n                    trades = await exchange.fetch_trades(symbol, limit=probe.trade_sample_limit)\n"
             "                except Exception:\n                    trades = []\n",
         tests=["research.research_tests.test_probed_discovery"]),
    dict(name="balanced_always_enriched", file="research/research_files/discovery_enrichment.py",
         old="    return policy == PROBED or", new="    return True or policy == PROBED or",
         tests=["research.research_tests.test_discovery_enrichment"]),
    dict(name="unstable_snapshot_kept", file="research/research_files/discovery_enrichment.py",
         old="                        reason = \"UNSTABLE_ACROSS_SNAPSHOTS\"", new="                        reason = None",
         tests=["research.research_tests.test_discovery_enrichment"]),
    dict(name="unknown_tags_pass_exclusion", file="research/research_files/discovery_enrichment.py",
         old="                reason = \"CONCEPT_PLATES_UNKNOWN\"", new="                reason = None",
         tests=["research.research_tests.test_discovery_enrichment"]),
    dict(name="announcement_absence_marks_safe", file="research/research_files/listing_announcements.py",
         old="        row[\"announcements\"] = matches or []\n",
         new="        row[\"announcements\"] = matches or []\n        if not matches and isinstance(row.get(\"listing_risk\"), dict):\n"
             "            row[\"listing_risk\"][\"status\"] = \"SAFE\"\n",
         tests=["research.research_tests.test_discovery_enrichment"]),
    dict(name="poisson_tail_off_by_one", file="pair_selection/selector_files/discovery_features.py",
         old="    for n in range(k):", new="    for n in range(k - 1):",
         tests=["research.research_tests.test_discovery_enrichment"]),
    dict(name="runner_ignores_identity_mismatch", file="tools/run_suite.py",
         old="        if executed != set(ids):", new="        if False:",
         tests=["tools.tools_tests.test_suite_runner"]),
    dict(name="runner_ignores_missing_module", file="tools/run_suite.py",
         old="            problems.append(\"MODULE_NOT_RUN:\" + module)", new="            pass",
         tests=["tools.tools_tests.test_suite_runner"]),
    dict(name="worker_subtest_failure_lost", file="tools/suite_worker.py",
         old="        if previous is not None and rank[previous[0]] >= rank[status]:",
         new="        if False:",
         tests=["tools.tools_tests.test_suite_runner"]),
    dict(name="environment_pin_not_enforced", file="research/run_mexc_book_coverage_ab.py",
         old="        raise ValueError('environment differs from frozen pin')", new="        pass",
         tests=["research.research_tests.test_mexc_book_coverage_runner"]),
    dict(name="reconnect_environment_pin_not_enforced", file="research/run_mexc_reconnect_integrity.py",
         old="        raise ValueError('environment differs from frozen pin')", new="        pass",
         tests=["research.research_tests.test_mexc_reconnect_lifecycle"]),
]


def copy_tree(root, target):
    shutil.copytree(root, target, ignore=shutil.ignore_patterns(".git", "__pycache__", "outputs", "ER05_E1_live_01",
                                                                "Claude outputs"))


def run(tree, modules, python):
    env = dict(os.environ, PYTHONHASHSEED="0")
    try:
        process = subprocess.run([python, "-B", "-s", "-m", "unittest", *modules], cwd=tree, env=env,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:  # a hang (e.g. an unbounded loop) is a failing test run, never a pass
        return "TIMEOUT", ["no result within 300 s"]
    tail = process.stderr.strip().splitlines()[-3:]
    return process.returncode, tail


def apply(tree, mutation):
    path = Path(tree) / mutation["file"]
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if text.count(mutation["old"]) != 1:
        raise ValueError(f"{mutation['name']}: anchor found {text.count(mutation['old'])} times")
    text = text.replace(mutation["old"], mutation["new"])
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def main():
    root, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    python = sys.executable
    results = []
    with tempfile.TemporaryDirectory(prefix="stark-mutations-") as tmp:
        clean = Path(tmp) / "clean"
        copy_tree(root, clean)
        modules = sorted({m for mutation in MUTATIONS for m in mutation["tests"]})
        baseline = run(clean, modules, python)
        if baseline[0] != 0:
            raise SystemExit(f"unmutated baseline is not green: {baseline}")
        for mutation in MUTATIONS:
            tree = Path(tmp) / mutation["name"]
            copy_tree(root, tree)
            apply(tree, mutation)
            code, tail = run(tree, mutation["tests"], python)
            results.append(dict(name=mutation["name"], file=mutation["file"], tests=mutation["tests"],
                                exit_code=code, detected=code != 0, tail=tail))
            shutil.rmtree(tree)
            print(mutation["name"], "DETECTED" if code else "SURVIVED", flush=True)
    summary = dict(schema="STARK_MUTATIONS_V1", baseline_exit_code=baseline[0], mutations=len(results),
                   detected=sum(r["detected"] for r in results), results=results)
    output.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"{summary['detected']}/{summary['mutations']} detected")
    return 0 if summary["detected"] == summary["mutations"] else 1


if __name__ == "__main__":
    sys.exit(main())
