"""Manual finite OHLCV acquisition or offline analysis; no autonomous data run."""
import argparse
import asyncio
import json
from pathlib import Path

from .analyze import analyze_bundle
from .collector import collect
from .protocol import canonical, load_universe, plan_requests, validate_config, verify, window


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ('check', 'live', 'analyze', 'verify'):
        mode.add_argument('--' + name, action='store_true')
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument('--screening', type=Path)
    sources.add_argument('--universe', type=Path, help='explicit frozen universe with provenance if complete screening absent')
    parser.add_argument('--metadata', type=Path, help='saved ER05-E1 snapshot; no new quotes')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--input', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.verify:
            if not args.input: parser.error('--verify requires --input')
            manifest = verify(args.input)
            print(canonical(dict(status='HASHES_VERIFIED', files=len(manifest['files']))), end='')
            return 0
        if args.analyze:
            if not args.input or not args.output: parser.error('--analyze requires --input and new --output')
            result = analyze_bundle(args.input, args.output)
            print(canonical(dict(status='DESCRIPTIVE_ANALYSIS_WRITTEN', rows=len(result['rows']), output=str(args.output))), end='')
            return 0
        if not args.config or not (args.screening or args.universe): parser.error('--check/--live require --config and --screening or --universe')
        config = validate_config(json.loads(args.config.read_text(encoding='utf-8')))
        universe = load_universe(args.screening or args.universe, config, explicit=bool(args.universe), metadata_path=args.metadata)
        plan = plan_requests(universe, config)
        needed = len(plan) + int(len(universe['markets']) != len(universe['symbols']))
        if args.check:
            print(canonical(dict(status='CONFIG_VALID_OFFLINE', symbols=universe['symbols'], planned_requests=needed,
                                 budget_sufficient=needed <= config['max_requests'], windows={t: window(config, t) for t in config['timeframes']})), end='')
            return 0 if needed <= config['max_requests'] else 2
        if not args.output: parser.error('--live requires a new --output directory')
        print(canonical(dict(status='MANUAL_PUBLIC_OHLCV_STARTING', cutoff=config['cutoff_utc'], planned_requests=needed)), end='', flush=True)
        result = asyncio.run(collect(config, universe, args.output))
        print(canonical(result), end='')
        return 130 if result['status'] == 'INTERRUPTED' else 0 if result['status'] == 'ACQUIRED' else 2
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(f'ER05-E2B failed: {error}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
