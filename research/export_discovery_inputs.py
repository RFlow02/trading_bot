"""Export public MEXC evidence for explicit offline Discovery Manager imports."""

import argparse
import asyncio
from pathlib import Path

import ccxt

from research.research_files.discovery_input_export import export_universe, export_history
from research.research_files.discovery_state import encoded


def positive_days(value):
    try:
        days = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("history days must be a positive integer") from None
    if days <= 0:
        raise argparse.ArgumentTypeError("history days must be a positive integer")
    return days


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("universe", "history"):
        command = commands.add_parser(name)
        command.add_argument("--output", type=Path, required=True, help="new .json artifact; existing files are never overwritten")
        command.add_argument("--now", help="one ISO-8601 UTC snapshot boundary; defaults to acquisition start")
        if name == "history":
            source = command.add_mutually_exclusive_group(required=True)
            source.add_argument("--prescreen", type=Path, help="full saved pair_selection.json cohort")
            source.add_argument("--symbols", nargs="+", help="explicit unique spot symbols")
            command.add_argument("--universe-snapshot", type=Path, required=True)
            command.add_argument("--min-market-history-days", type=positive_days, required=True)
    return root


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.command == "universe":
            summary = asyncio.run(export_universe(args.output, args.now))
        else:
            summary = asyncio.run(export_history(args.output, args.universe_snapshot,
                args.min_market_history_days, args.now, prescreen=args.prescreen, symbols=args.symbols))
    except (ValueError, KeyError, TypeError, OSError, ccxt.BaseError) as error:
        cli.exit(2, f"export failed: {error}\n")
    print(encoded(summary).decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
