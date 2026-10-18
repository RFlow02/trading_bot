"""Build MACHINE_REPORT.json: qualified SHA, benchmark summary and SHA-256 of every evidence artifact.

python -E -s -B docs/ENGINEERING_OPTIMIZATION_V1/evidence/build_machine_report.py EVIDENCE_DIR QUALIFIED_SHA OUTPUT_JSON
EVIDENCE_DIR is the external directory holding the raw runs (kept outside the repository because of its size).
"""
import hashlib
import json
from pathlib import Path
import statistics
import sys


def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def full_runs(evidence, prefix, compare_prefix, count, sha):
    runs = [load(evidence / f"{prefix}{r}" / "SUITE_REPORT.json") for r in range(1, count + 1)]
    compares = [load(evidence / f"{compare_prefix}{r}.json") for r in range(1, count + 1)]
    return dict(code_sha=sha, wall_seconds=[r["wall_seconds"] for r in runs], tests=[r["tests"] for r in runs],
                status_counts=[r["status_counts"] for r in runs], verdicts=[r.get("verdict") for r in runs],
                identity_problems=[r["identity_problems"] for r in runs],
                identical_to_sequential=[c["identical"] for c in compares],
                status_changed=[c["status_changed"] for c in compares])


def review_fix(evidence):
    """Verification of the review fixes: sequential reference, FULL runs per commit, FAST on a clean tree."""
    sequential = load(evidence / "review_fix_sequential.json")
    fast = load(evidence / "review_fix_fast_clean" / "SUITE_REPORT.json")
    return dict(
        sequential=dict(code_sha="378d5a3", wall_seconds=round(sequential["wall_seconds"], 2),
                        tests=sequential["tests_run"], failures=len(sequential["failures"]),
                        errors=len(sequential["errors"]), skipped=len(sequential["skipped"])),
        full_before_serial_rule=full_runs(evidence, "review_fix_full_", "compare_review_fix_", 2, "378d5a3"),
        full_after_serial_rule=full_runs(evidence, "review_fix2_full_", "compare_review_fix2_", 3, "edb7873"),
        fast_clean_tree=dict(verdict=fast["verdict"], tests=fast["tests"], selection=fast["selection"]),
        note="test code is identical in 378d5a3 and edb7873 (edb7873 changes only the serial list), so the "
             "378d5a3 sequential run is the reference for both")


def main():
    evidence, qualified, output = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    baseline_start = float((evidence / "baseline_original_run_tests.start").read_text())
    baseline_end = float((evidence / "baseline_original_run_tests.end").read_text())
    base_profile = load(evidence / "profile_base_sequential.json")
    final_profile = load(evidence / "final_profile_sequential.json")
    runs = [load(evidence / f"final_bench_full_{r}" / "SUITE_REPORT.json") for r in (1, 2, 3)]
    compares = [load(evidence / f"compare_final_seq_vs_full_{r}.json") for r in (1, 2, 3)]
    walls = [r["wall_seconds"] for r in runs]
    artifacts = {}
    for path in sorted(evidence.rglob("*")):
        relative = path.relative_to(evidence).as_posix()
        if path.is_file() and not relative.startswith(("base_tree/", "stress_tree/", "runner_tree/", "verify_tree/")):
            artifacts[relative] = dict(sha256=sha(path), bytes=path.stat().st_size)
    report = dict(
        schema="STARK_ENGINEERING_OPTIMIZATION_MACHINE_REPORT_V1", qualified_code_sha=qualified,
        base_sha="3d0059b39d35fe87808315cf25a825dddd46f876",
        runtime="stark_runtime/py3.14.7-sqlite3.54.0 (-B -s, PYTHONHASHSEED=0)",
        benchmark=dict(
            before=dict(command="python -B -s run_tests.py", tree="3d0059b clean",
                        wall_seconds=round(baseline_end - baseline_start, 2),
                        tests=base_profile["tests_run"], failures=len(base_profile["failures"]),
                        errors=len(base_profile["errors"]), skipped=len(base_profile["skipped"])),
            base_sequential_profile=dict(wall_seconds=round(base_profile["wall_seconds"], 2),
                                         cpu_seconds=round(base_profile["process_cpu_seconds"], 1),
                                         peak_working_set=base_profile["peak_working_set"]),
            final_sequential_profile=dict(wall_seconds=round(final_profile["wall_seconds"], 2),
                                          tests=final_profile["tests_run"], failures=len(final_profile["failures"]),
                                          errors=len(final_profile["errors"]), skipped=len(final_profile["skipped"]),
                                          cpu_seconds=round(final_profile["process_cpu_seconds"], 1),
                                          peak_working_set=final_profile["peak_working_set"]),
            after=dict(command="python -B -s -m tools.run_suite FULL", runs=len(runs), wall_seconds=walls,
                       median_wall_seconds=statistics.median(walls),
                       speedup_vs_before=round((baseline_end - baseline_start) / statistics.median(walls), 2),
                       tests=[r["tests"] for r in runs], status_counts=[r["status_counts"] for r in runs],
                       worker_cpu_seconds=[r["worker_cpu_seconds"] for r in runs],
                       max_worker_peak_working_set=[r["max_worker_peak_working_set"] for r in runs],
                       identity_problems=[r["identity_problems"] for r in runs],
                       identical_to_sequential=[c["identical"] for c in compares])),
        mutations=dict(current=load(evidence / "mutations_v2.json") | dict(results=None),
                       superseded_v1=dict(file="mutations.json (V1)", note="python -m unittest did not collect the "
                                          "function-style environment tests: 2 of the 16 'detected' ran no test")),
        review_fix=review_fix(evidence),
        differential=dict(base_sha256=sha(evidence / "differential_base.json"),
                          branch_sha256=sha(evidence / "differential_branch.json")),
        artifacts=artifacts)
    output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report["benchmark"], indent=1))


if __name__ == "__main__":
    main()
