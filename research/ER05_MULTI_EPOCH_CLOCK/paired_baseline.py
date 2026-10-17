"""Q0-only paired baseline (protocol 6) with the storage state measured, not assumed.

On this host the journal fsync latency is bimodal (about 0.9 ms or 1.85 ms per flush, switching after
sustained writes; the CPU stays constant), and a run has 4-5 fsyncs per cycle, so whole runs shift by
about 5 ms per cycle. The multi-epoch (A) and Q0-only (B) runs are therefore interleaved ABBA, a short
fsync probe labels the storage state before and after every run, and two statistics are reported:
- CPU: p99 of the owning thread's CPU cycles per supervised call (storage-independent);
- wall: p99 of supervised_call_ms, compared only inside pairs whose runs saw the same storage state.
The increment criterion (<= 10%) is the same; nothing is dropped: every run and probe is in the report.

With --pace-ms and --cooldown-s the writing is made non-continuous (live cadence writes ~5 fsync/s; the
accelerated fixture ~250/s), so the drive stays in its fast mode and the wall statistic is evaluable.

Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.paired_baseline --output DIR --metadata FILE [--pairs 3]
       [--pace-ms 100 --cooldown-s 300]
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SLOW_FSYNC_MS = 1.4  # between the two observed modes (0.9 / 1.85 ms)


def probe(directory, count=300):
    path = directory / "fsync_probe.bin"
    latencies = []
    with path.open("wb") as stream:
        for _ in range(count):
            started = time.perf_counter_ns()
            stream.write(b"p" * 4096)
            stream.flush()
            os.fsync(stream.fileno())
            latencies.append((time.perf_counter_ns() - started) / 1e6)
    path.unlink()
    return round(statistics.median(latencies), 3)


def storage(before, after):
    """FAST or SLOW only when both probes agree; a switch during the run is MIXED (never matched)."""
    slow = (before >= SLOW_FSYNC_MS, after >= SLOW_FSYNC_MS)
    return "SLOW" if all(slow) else "FAST" if not any(slow) else "MIXED"


def p99(values):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(.99 * len(ordered)))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--pace-ms", type=int, default=0, help="fixture pacing: cycle period in real ms (0 = accelerated)")
    parser.add_argument("--cooldown-s", type=int, default=0, help="max idle wait for a FAST probe before each run")
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.is_relative_to(ROOT):
        raise SystemExit("evidence must live outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    order = [arm for n in range(args.pairs) for arm in (("A", "B") if n % 2 == 0 else ("B", "A"))]
    runs = []
    for number, arm in enumerate(order):
        name = f"run{number:02d}_{arm}"
        cooldown = 0
        before = probe(out)
        while before >= SLOW_FSYNC_MS and cooldown < args.cooldown_s:  # non-continuous writing: let the drive recover
            time.sleep(10)
            cooldown += 10
            before = probe(out)
        command = [sys.executable, "-B", "-s", "-m", "research.ER05_MULTI_EPOCH_CLOCK.offline_fixture", "--output",
                   str(out / name), "--metadata", args.metadata, "--duration", "1800", "--scenario", "flat",
                   "--progressive", "--trade-id-store", "--pace-ms", str(args.pace_ms)] + (["--q0-only"] if arm == "B" else [])
        with (out / f"{name}.log").open("w", encoding="utf-8") as stream:
            code = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                  env=dict(os.environ, PYTHONHASHSEED="0")).returncode
        after = probe(out)
        path = out / f"{name}_RESULT.json"  # written by the fixture next to its output directory
        result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        rows = result["rows"] if result else []
        runs.append(dict(name=name, arm=arm, exit=code, cooldown_s=cooldown, fsync_before_ms=before, fsync_after_ms=after,
                         storage=storage(before, after),
                         renewals=len(result["renewals"]) if result else None,
                         evidence=result["evidence"]["status"] if result else None,
                         replay=result["journal_report"]["L2"]["status"] if result else None,
                         wall_p99_ms=p99([r["supervised_call_ms"] for r in rows]) if rows else None,
                         cpu_p99_mcycles=p99([r["supervised_cpu_mcycles"] for r in rows]) if rows else None,
                         wall_p50_ms=statistics.median(r["supervised_call_ms"] for r in rows) if rows else None,
                         cpu_p50_mcycles=statistics.median(r["supervised_cpu_mcycles"] for r in rows) if rows else None))
        print(json.dumps(runs[-1]), flush=True)
    a = [r for r in runs if r["arm"] == "A"]
    b = [r for r in runs if r["arm"] == "B"]
    cpu = statistics.median(r["cpu_p99_mcycles"] for r in a) / statistics.median(r["cpu_p99_mcycles"] for r in b) - 1
    pairs = [(runs[2 * n], runs[2 * n + 1]) for n in range(args.pairs)]
    matched = [dict(pair=n, storage=x["storage"], increment=round(
        (x if x["arm"] == "A" else y)["wall_p99_ms"] / (y if y["arm"] == "B" else x)["wall_p99_ms"] - 1, 4))
        for n, (x, y) in enumerate(pairs) if x["storage"] == y["storage"] != "MIXED"]
    report = dict(order=order, pace_ms=args.pace_ms, cooldown_s=args.cooldown_s, runs=runs, cpu_p99_median_increment=round(cpu, 4),
                  cpu_criterion="PASS" if cpu <= 0.10 else "FAIL",
                  wall_matched_pairs=matched,
                  wall_criterion=("NOT_EVALUABLE_NO_MATCHED_PAIR" if not matched else
                                  "PASS" if statistics.median(m["increment"] for m in matched) <= 0.10 else "FAIL"),
                  all_runs_valid=all(r["exit"] == 0 and r["replay"] == "FINAL_REPLAY_VERIFIED" for r in runs))
    (out / "PAIRED_BASELINE.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "runs"}))


if __name__ == "__main__":
    main()
