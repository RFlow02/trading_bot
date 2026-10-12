"""D1.4B-10 Gate E: cost of the execution diagnostics on the native offline fixture.

<dedicated runtime>\\python.exe -E -s -B -m recovery.recovery_benchmarks.benchmark_execution_diagnostics [--runs N]

The diagnostics add no fsync: they ride in the existing CYCLE row, after the owned
call has returned (outside D->route_end and D->feedback). Measured here:
- collection time per cycle (snapshot read, identity join, row building);
- CYCLE row bytes with and without the diagnostics field;
- append+fsync time of those same rows, with and without the field, on this disk.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import tempfile
from time import perf_counter_ns
import unittest

from recovery.recovery_files.trial_evidence import TrialEvidence, read_evidence
from recovery.recovery_tests.test_execution_observability import ExecutionObservabilityTests, sell


def _percentiles(values):
    values = sorted(values)
    pick = lambda q: values[min(len(values) - 1, int(q * len(values)))]
    return dict(n=len(values), p50=pick(0.5), p95=pick(0.95), p99=pick(0.99), max=values[-1], mean=statistics.fmean(values))


class _Bench(ExecutionObservabilityTests):
    def runTest(self):
        pass


def run(runs):
    collect_ms, rows = [], []
    for index in range(runs):
        bench = _Bench()
        bench.setUp()
        try:
            bench.boot()
            original = bench.trial._collect_diagnostics

            def timed(*args, _original=original):
                started = perf_counter_ns()
                try:
                    return _original(*args)
                finally:
                    collect_ms.append((perf_counter_ns() - started) / 1e6)
            bench.level = bench.stale_level
            bench.trial._collect_diagnostics = timed
            for _ in range(45):
                cycle = bench.owner.session_snapshot.completed_cycles if bench.trial.armed else -1
                from recovery.recovery_tests.test_supervised_session import private_session
                frontier = private_session(bench.owner).paper.current_time_ms
                bench.step(trades=(sell(f"u{cycle}", frontier + 50),) if cycle in (9, 10, 12) else ())
                if bench.trial.stop_reason:
                    break
            bench.trial.finish()
            rows += [r["payload"] for r in read_evidence(bench.evidence_path) if r["kind"] == "CYCLE"]
        finally:
            for cleanup in reversed(bench._cleanups):
                cleanup[0](*cleanup[1], **cleanup[2])
    sizes_with = [len(json.dumps(r, sort_keys=True, separators=(",", ":"))) for r in rows]
    stripped = [{k: v for k, v in r.items() if k != "execution_diagnostics"} for r in rows]
    sizes_without = [len(json.dumps(r, sort_keys=True, separators=(",", ":"))) for r in stripped]
    fsync = {}
    with tempfile.TemporaryDirectory(prefix="stark-b10-bench-") as directory:
        for name, payloads in (("with_diagnostics", rows), ("without_diagnostics", stripped)):
            evidence = TrialEvidence(Path(directory) / f"{name}.ndjson", max_bytes=1 << 28)
            times = []
            for payload in payloads * 3:
                started = perf_counter_ns()
                evidence.append("CYCLE", payload)
                times.append((perf_counter_ns() - started) / 1e6)
            evidence.close()
            fsync[name] = _percentiles(times)
    return dict(runs=runs, cycles=len(rows), collect_ms=_percentiles(collect_ms),
                row_bytes_with=_percentiles(sizes_with), row_bytes_without=_percentiles(sizes_without),
                append_fsync_ms=fsync, pid=os.getpid())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    print(json.dumps(run(args.runs), indent=1))


if __name__ == "__main__":
    unittest.TestCase.maxDiff = None
    main()
