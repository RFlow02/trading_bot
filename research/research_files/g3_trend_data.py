"""Read-only Hyperliquid PUBLIC perp data for G3 (docs/G3_TREND/PREREGISTRATION.md): no account, key, signing, order.

Universe: the UNIVERSE_SIZE main-dex perps with the largest 24 h notional at collection that are not delisted and
have every 4h candle of the window (the 5000 available ones, about 833 days): listed for the whole window. Per perp:
4h and 1d candles and the hourly funding from the window start.

python -B -s -m research.research_files.g3_trend_data --output OUT
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

from research.research_files.hyperliquid_perp_data import funding
from research.research_files.hyperliquid_public_data import (HttpTransport, INFO_URL, INTERVAL_MS, MAX_CANDLES, Pacer,
                                                             PublicInfoClient, candles, encoded)

G3_TYPES = frozenset({'metaAndAssetCtxs', 'candleSnapshot', 'fundingHistory'})
UNIVERSE_SIZE = 20


def ranked_perps(meta_and_ctxs):
    """Listed main-dex perps by 24 h notional, largest first (perp contexts are positional to the universe)."""
    meta, ctxs = meta_and_ctxs
    if len(meta['universe']) != len(ctxs):
        raise ValueError('perp contexts do not align with the perp universe')
    rows = [(asset['name'], float(ctx.get('dayNtlVlm') or 0)) for asset, ctx in zip(meta['universe'], ctxs)
            if not asset.get('isDelisted')]
    return [name for name, _ in sorted(rows, key=lambda r: (-r[1], r[0]))]


def collect(output, *, transport=None, now_ms=None, pacer=None, size=UNIVERSE_SIZE):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, G3_TYPES)
    end_ms = int(time.time()*1000) if now_ms is None else now_ms
    step = INTERVAL_MS['4h']
    window_start = end_ms - end_ms % step - (MAX_CANDLES - 1)*step     # first of the 5000 4h candles
    meta = client.query(dict(type='metaAndAssetCtxs'))
    (output/'meta_and_asset_ctxs.json').write_bytes(encoded(meta))
    summary = dict(end_ms=end_ms, window_start_ms=window_start, universe=[], rejected={}, perps={})
    for name in ranked_perps(meta):
        if len(summary['universe']) == size:
            break
        series4, conflicts4 = candles(client, name, '4h', end_ms)
        if not series4 or series4[0]['t'] > window_start:
            summary['rejected'][name] = 'not listed for the whole window'
            continue
        series1, conflicts1 = candles(client, name, '1d', end_ms)
        rates, funding_conflicts = funding(client, name, window_start, end_ms)
        for folder, data in (('candles_4h', series4), ('candles_1d', series1), ('funding', rates)):
            (output/folder).mkdir(exist_ok=True)
            (output/folder/f'{name}.json').write_bytes(encoded(data))
        summary['universe'].append(name)
        summary['perps'][name] = dict(
            candles_4h=len(series4), candles_1d=len(series1), first_1d=series1[0]['t'] if series1 else None,
            missing_4h=sum((b['t'] - a['t'])//step - 1 for a, b in zip(series4, series4[1:])),
            conflicts=len(conflicts4) + len(conflicts1), funding=len(rates), funding_conflicts=len(funding_conflicts))
        (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_G3_PERP_DATA_V1', network='mainnet', endpoint=INFO_URL, account=None,
                    signing=False, orders=0, collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    summary=summary, requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = collect(args.output)
    print(json.dumps(dict(requests=result['requests'], universe=result['summary']['universe'],
                          rejected=result['summary']['rejected']), indent=1))


if __name__ == '__main__':
    main()
