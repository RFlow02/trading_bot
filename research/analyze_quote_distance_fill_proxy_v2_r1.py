"""Offline fixed-latency causal requote sensitivity v2-R1; no live execution."""

import argparse
from decimal import Decimal, InvalidOperation
from pathlib import Path

from research.research_files.quote_distance_fill_proxy_v2_r1 import (
    AnalyzerConfig, DISTANCES_BPS, REARM_DELAYS_MS, REQUOTE_LATENCIES_MS,
    analyze_events, load_capture, write_outputs,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--order-notional", type=float, choices=(10.0,), default=10)
    parser.add_argument("--distances-bps", nargs="+", type=int, default=DISTANCES_BPS)
    parser.add_argument("--rearm-delays-ms", nargs="+", type=int, default=REARM_DELAYS_MS)
    parser.add_argument("--requote-latencies-ms", nargs="+", type=int, default=REQUOTE_LATENCIES_MS)
    parser.add_argument("--tick-size", action="append", default=[], metavar="SYMBOL=VALUE")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    parser.add_argument("--output-ledger-jsonl", type=Path)
    args = parser.parse_args(argv)
    try:
        ticks = []
        for specification in args.tick_size:
            symbol, value = specification.split("=", 1)
            ticks.append((symbol, Decimal(value)))
        config = AnalyzerConfig(
            tuple(args.symbols), args.order_notional, tuple(args.distances_bps),
            tuple(args.rearm_delays_ms), tuple(ticks), tuple(args.requote_latencies_ms),
        )
        output_ledger = args.output_ledger_jsonl or args.output_json.with_suffix(".ledger.jsonl")
        outputs = [path.resolve() for path in (args.output_json, args.output_md, output_ledger)]
        if len(set(outputs)) != 3 or set(outputs) & {args.input.resolve(), args.summary.resolve()}:
            raise ValueError("output paths must be distinct and must not overwrite input evidence")
        events, validation, metadata = load_capture(args.input, args.summary, config)
        report, ledger = analyze_events(events, config, validation, metadata)
        write_outputs(report, ledger, args.output_json, args.output_md, output_ledger)
    except (ValueError, InvalidOperation, OSError) as error:
        parser.error(str(error))
    print(f"Offline v2-R1 complete: {len(ledger)} lifecycle journal rows")
    print(args.output_json.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
