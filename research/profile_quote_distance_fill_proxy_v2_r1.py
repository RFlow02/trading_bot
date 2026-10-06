"""Synthetic R1 memory/output benchmark; never reads real research captures.

Each mode runs in a fresh child process. Optional --baseline-source loads an
unchanged R1 source snapshot for the original full-materialization comparison.
Without it, in_memory uses the current compatibility API, explicitly labelled.
No RAM threshold is imposed on normal tests, and no economic parameter is tuned.
"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from research.research_files import quote_distance_fill_proxy_v2_r1 as r1


def synthetic_events(books_per_symbol=150, symbol_count=3):
    """Monotone drifting books, sparse partial fills, canonical receive ordering."""
    if books_per_symbol < 1 or not 1 <= symbol_count <= 25:
        raise ValueError("books_per_symbol must be positive; symbol_count must be 1..25")
    symbols = tuple(f"STRESS{index}/USDT" for index in range(symbol_count))
    events = []
    for index in range(books_per_symbol):
        for offset, symbol in enumerate(symbols):
            time = index * 25 + offset
            mid = 100 + index * .01
            events.append(r1.CaptureEvent(len(events) + 1, "MARKET_BOOK", symbol, time,
                                         (time + 1) * 1_000_000, time, 1, lineage=1,
                                         bid=mid - .5, ask=mid + .5))
            if index % 50 == 25:
                events.append(r1.CaptureEvent(len(events) + 1, "MARKET_TRADE", symbol, time,
                                             (time + 1) * 1_000_000, time, 1,
                                             side="SELL", price=mid - 1, quantity=.001))
    return symbols, events


def economic_digest(report):
    values = {key: report[key] for key in (
        "original_fill_proxy_audit", "trade_location_distribution", "trade_arrival_cadence",
        "crossing_opportunity_upper_bound", "stateful_queue_free_proxy",
    )}
    return hashlib.sha256(json.dumps(values, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()


def _baseline(source):
    spec = importlib.util.spec_from_file_location("r1_profile_baseline", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _worker(args):
    module = _baseline(args.baseline_source) if args.worker == "in_memory" and args.baseline_source else r1
    tracemalloc.start()
    symbols, events = synthetic_events(args.books_per_symbol, args.symbols)
    config = module.AnalyzerConfig(symbols)
    metadata = {"session_id": "synthetic-memory-stress"}
    with TemporaryDirectory(prefix="r1-memory-profile-") as folder:
        paths = [Path(folder) / name for name in ("report.json", "report.md", "journal.jsonl")]
        started = perf_counter()
        if args.worker == "in_memory":
            report, ledger = module.analyze_events(events, config, {}, metadata)
            module.write_outputs(report, ledger, *paths)
            lifecycle_count = len(ledger)
            fill_count = sum(row["event_type"] == "FILL" for row in ledger)
            persisted = lifecycle_count
        else:
            report = r1.analyze_events_to_outputs(events, config, {}, metadata, *paths, journal_mode=args.worker)
            lifecycle_count = report["journal"]["full_lifecycle_event_count"]
            fill_count = report["journal"]["fill_event_count"]
            persisted = report["journal"]["persisted_row_count"]
        elapsed = perf_counter() - started
        peak = tracemalloc.get_traced_memory()[1]
        # Hashing is a verification pass outside the measured analysis/write peak.
        tracemalloc.stop()
        result = {
            "mode": args.worker, "input_event_count": len(events),
            "scenario_count": len(report["stateful_queue_free_proxy"]["scenarios"]),
            "full_lifecycle_event_count": lifecycle_count, "fill_event_count": fill_count,
            "persisted_row_count": persisted,
            "peak_python_mib": peak / 2**20, "runtime_seconds_with_tracemalloc": elapsed,
            "journal_bytes": paths[2].stat().st_size if paths[2].exists() else 0,
            "report_json_bytes": paths[0].stat().st_size,
            "journal_sha256": r1.v1.sha256_file(paths[2]) if paths[2].exists() else None,
            "economics_sha256": economic_digest(report),
        }
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books-per-symbol", type=int, default=150)
    parser.add_argument("--symbols", type=int, default=3)
    parser.add_argument("--baseline-source", type=Path)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--worker", choices=("in_memory", "full", "fills", "none"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.books_per_symbol < 1 or not 1 <= args.symbols <= 25:
        parser.error("books-per-symbol must be positive; symbols must be 1..25")
    if args.worker:
        return _worker(args)
    results = []
    for mode in ("in_memory", "full", "fills", "none"):
        command = [sys.executable, "-B", "-m", "research.profile_quote_distance_fill_proxy_v2_r1",
                   "--books-per-symbol", str(args.books_per_symbol), "--symbols", str(args.symbols), "--worker", mode]
        if args.baseline_source:
            command.extend(("--baseline-source", str(args.baseline_source.resolve())))
        child = subprocess.run(command, check=True, capture_output=True, text=True)
        result = json.loads(child.stdout)
        results.append(result)
        print(f"{mode}: {result['peak_python_mib']:.2f} MiB; {result['runtime_seconds_with_tracemalloc']:.3f} s; "
              f"{result['persisted_row_count']} rows; {result['journal_bytes']} bytes", flush=True)
    if len({result["economics_sha256"] for result in results}) != 1:
        raise RuntimeError("economic metrics differ across benchmark modes")
    if results[0]["journal_sha256"] != results[1]["journal_sha256"]:
        raise RuntimeError("FULL streaming journal differs from materialized baseline")
    summary = {
        "workload": "synthetic drifting books with sparse partial fills; no real capture analysis",
        "books_per_symbol": args.books_per_symbol, "symbols": args.symbols,
        "baseline": "source snapshot" if args.baseline_source else "current in-memory compatibility API",
        "baseline_source_sha256": r1.v1.sha256_file(args.baseline_source) if args.baseline_source else None,
        "measurement": "fresh process per mode; peak traced Python allocations including input; analysis plus output runtime with tracemalloc",
        "economic_metrics_identical": True, "full_journal_bytes_identical": True, "results": results,
    }
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
