"""Offline spot inventory feasibility v2-R2; frozen R1 timing and fill mechanics."""

import argparse
import os
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
import time

from research.research_files.quote_distance_fill_proxy_v2_r2 import (
    AnalyzerConfig, DISTANCES_BPS, JOURNAL_MODES, REARM_DELAYS_MS, REQUOTE_LATENCIES_MS,
    analyze_events_to_outputs, load_capture,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--capital-budget-usdt", required=True, metavar="VALUE",
                        help="positive finite Decimal; independent budget for each symbol/scenario")
    parser.add_argument("--order-notional", type=float, choices=(10.0,), default=10)
    parser.add_argument("--distances-bps", nargs="+", type=int, default=DISTANCES_BPS)
    parser.add_argument("--rearm-delays-ms", nargs="+", type=int, default=REARM_DELAYS_MS)
    parser.add_argument("--requote-latencies-ms", nargs="+", type=int, default=REQUOTE_LATENCIES_MS,
                        help="compatible DECISION_HOLDOFF name; execution latency = 0")
    parser.add_argument("--tick-size", action="append", default=[], metavar="SYMBOL=VALUE")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    parser.add_argument("--output-ledger-jsonl", type=Path)
    parser.add_argument("--journal-mode", choices=JOURNAL_MODES, default="full",
                        help="full: streaming forensic lifecycle; fills: recommended; none: report only")
    parser.add_argument("--profile-json", type=Path,
                        help="new separate aggregate timing/process-memory JSON; no tracing or economic changes")
    args = parser.parse_args(argv)
    if args.profile_json:
        started_wall, started_cpu = time.perf_counter(), time.process_time()
    try:
        # Invalid Decimal input must not leak flags into unrelated research.
        with localcontext():
            ticks = []
            for specification in args.tick_size:
                symbol, value = specification.split("=", 1)
                ticks.append((symbol, Decimal(value)))
            config = AnalyzerConfig(
                tuple(args.symbols), args.order_notional, tuple(args.distances_bps),
                tuple(args.rearm_delays_ms), tuple(ticks), tuple(args.requote_latencies_ms),
                capital_budget_usdt=Decimal(args.capital_budget_usdt),
            )
        output_ledger = args.output_ledger_jsonl or args.output_json.with_suffix(".ledger.jsonl")
        outputs = [path.resolve() for path in (args.output_json, args.output_md, output_ledger)]
        if len(set(outputs)) != 3 or set(outputs) & {args.input.resolve(), args.summary.resolve()}:
            raise ValueError("output paths must be distinct and must not overwrite input evidence")
        if args.profile_json:
            if args.profile_json.resolve() in set(outputs) | {args.input.resolve(), args.summary.resolve()} or os.path.lexists(args.profile_json):
                raise ValueError("profile path must be new and separate from capture/economic outputs")
            load_started = time.perf_counter()
        events, validation, metadata = load_capture(args.input, args.summary, config)
        if args.profile_json:
            analysis_started = time.perf_counter()
        report = analyze_events_to_outputs(events, config, validation, metadata,
                                          args.output_json, args.output_md, output_ledger,
                                          journal_mode=args.journal_mode)
        if args.profile_json:
            finished_wall, finished_cpu = time.perf_counter(), time.process_time()
            from research.research_files.r2_profiling import profile_report, write_profile
            profile = profile_report(config, events, validation, report, args.input,
                (args.output_json, args.output_md, output_ledger), wall=finished_wall-started_wall,
                cpu=finished_cpu-started_cpu, load_wall=analysis_started-load_started,
                analysis_wall=finished_wall-analysis_started)
            write_profile(args.profile_json, profile)
    except (ValueError, InvalidOperation, OSError) as error:
        parser.error(str(error))
    journal = report["journal"]
    print(f"Offline v2-R2 complete: {journal['fill_event_count']} queue-free spot-feasible fill events; "
          f"{journal['persisted_row_count']} persisted rows ({journal['mode']})")
    print(args.output_json.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
