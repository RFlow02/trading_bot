"""Offline v2-R0 idealized causal requote baseline; no live execution imports."""

import argparse
from decimal import Decimal, InvalidOperation
from pathlib import Path

from research.research_files.quote_distance_fill_proxy_v2 import (
    AnalyzerConfig, DISTANCES_BPS, REARM_DELAYS_MS,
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
    parser.add_argument("--tick-size", action="append", default=[], metavar="SYMBOL=VALUE")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    parser.add_argument("--output-ledger-jsonl", type=Path)
    args = parser.parse_args(argv)
    ticks = []
    try:
        for specification in args.tick_size:
            symbol, value = specification.split("=", 1)
            ticks.append((symbol, Decimal(value)))
        config = AnalyzerConfig(
            tuple(args.symbols), args.order_notional,
            tuple(args.distances_bps), tuple(args.rearm_delays_ms), tuple(ticks),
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
    fill_count = sum(row["event_type"] == "FILL" for row in ledger)
    print(f"Offline v2-R0 complete: {fill_count} QUEUE_FREE_PLAUSIBLE_FILL records; {len(ledger)} journal rows")
    print(args.output_json.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
