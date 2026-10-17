"""PROTOTYPE: container 4 vs container 7 on real files and latency (flat, churn, fills; storage-aware).

Per scenario, ABBA runs (A = container 4, B = container 7) of the offline fixture, 1800 cycles,
progressive verification and A4 store, paced (--pace-ms) with a cooldown until the SSD's fast
flush mode returns. For every run: lr_journal_storage (page_count, freelist_count, per-object
bytes, file and WAL bytes per cycle) and the latency: p99 of the owning thread's CPU cycles per
supervised call (storage-independent) and wall p99 compared on storage-matched pairs only.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_codec_bench --output DIR --metadata FILE
       [--scenarios flat churn fills --pairs 2 --pace-ms 100 --cooldown-s 300]
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_storage import measure
from research.ER05_MULTI_EPOCH_CLOCK.paired_baseline import SLOW_FSYNC_MS, p99, probe, storage

ROOT = Path(__file__).resolve().parents[2]
DICTIONARY = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--scenarios", nargs="*", default=("flat", "churn", "fills"))
    parser.add_argument("--pairs", type=int, default=2)
    parser.add_argument("--pace-ms", type=int, default=100)
    parser.add_argument("--cooldown-s", type=int, default=300)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = {}
    for scenario in args.scenarios:
        order = [arm for n in range(args.pairs) for arm in (("A", "B") if n % 2 == 0 else ("B", "A"))]
        runs = []
        for number, arm in enumerate(order):
            name = f"{scenario}_{number:02d}_{arm}"
            cooldown, before = 0, probe(out)
            while before >= SLOW_FSYNC_MS and cooldown < args.cooldown_s:
                time.sleep(10)
                cooldown += 10
                before = probe(out)
            command = [sys.executable, "-B", "-s", "-m", "research.ER05_MULTI_EPOCH_CLOCK.offline_fixture", "--output",
                       str(out / name), "--metadata", args.metadata, "--duration", "1800", "--scenario", scenario,
                       "--progressive", "--trade-id-store", "--pace-ms", str(args.pace_ms)] + (
                       ["--journal-dictionary", DICTIONARY] if arm == "B" else [])
            with (out / f"{name}.log").open("w", encoding="utf-8") as stream:
                code = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                      env=dict(os.environ, PYTHONHASHSEED="0")).returncode
            after = probe(out)
            result = json.loads((out / f"{name}_RESULT.json").read_text(encoding="utf-8"))
            rows = result["rows"]
            journal = next((out / name / "recovery").glob("session-*/journal.sqlite3"))
            runs.append(dict(name=name, arm=arm, container=4 if arm == "A" else 7, exit=code, cooldown_s=cooldown,
                             fsync_before_ms=before, fsync_after_ms=after, storage=storage(before, after),
                             halt=result["summary"]["halt"], evidence=result["evidence"]["status"],
                             replay=result["journal_report"]["L2"]["status"], renewals=len(result["renewals"]),
                             wall_p99_ms=p99([r["supervised_call_ms"] for r in rows]),
                             cpu_p99_mcycles=p99([r["supervised_cpu_mcycles"] for r in rows]),
                             cpu_p50_mcycles=statistics.median(r["supervised_cpu_mcycles"] for r in rows),
                             files=measure(journal)))
            print(json.dumps({k: v for k, v in runs[-1].items() if k != "files"} | dict(per_cycle=runs[-1]["files"]["per_cycle"])),
                  flush=True)
        a = [r for r in runs if r["arm"] == "A"]
        b = [r for r in runs if r["arm"] == "B"]
        pairs = [(runs[2 * n], runs[2 * n + 1]) for n in range(args.pairs)]
        matched = [round((y if y["arm"] == "B" else x)["wall_p99_ms"] / (x if x["arm"] == "A" else y)["wall_p99_ms"] - 1, 4)
                   for x, y in pairs if x["storage"] == y["storage"] != "MIXED"]
        report[scenario] = dict(
            runs=runs, file_bytes_per_cycle=dict(container4=[r["files"]["per_cycle"]["db_bytes"] for r in a],
                                                 container7=[r["files"]["per_cycle"]["db_bytes"] for r in b]),
            file_ratio=round(statistics.median(r["files"]["per_cycle"]["db_bytes"] for r in a)
                             / statistics.median(r["files"]["per_cycle"]["db_bytes"] for r in b), 2),
            cpu_p99_increment=round(statistics.median(r["cpu_p99_mcycles"] for r in b)
                                    / statistics.median(r["cpu_p99_mcycles"] for r in a) - 1, 4),
            wall_p99_increment_matched=matched,
            all_valid=all(r["exit"] == 0 and r["evidence"] == "QUALIFIED_EVIDENCE" and r["replay"] == "FINAL_REPLAY_VERIFIED"
                          for r in runs))
        (out / "CODEC_BENCH.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(json.dumps({scenario: {k: v for k, v in report[scenario].items() if k != "runs"}}), flush=True)


if __name__ == "__main__":
    main()
