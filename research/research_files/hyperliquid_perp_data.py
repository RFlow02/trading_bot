"""Read-only Hyperliquid PUBLIC perp data for the hedge analysis H1 (no account, no key, no signing, no order).

Only meta (main-dex perp universe), candleSnapshot (1h) and fundingHistory through the paced public client. For each
spot pair of a frozen spot dataset, the candidate perps of `candidates` are collected; whether a candidate really
tracks the spot price is decided later, by research_files/grid_v2_hedge_h1.match, never here.

python -B -s -m research.research_files.hyperliquid_perp_data --spot DATASET_20261019 --output OUT
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

from research.research_files.hyperliquid_public_data import (HttpTransport, INFO_URL, INTERVAL_MS, Pacer,
                                                             PublicInfoClient, candles, encoded)

PERP_TYPES = frozenset({'meta', 'candleSnapshot', 'fundingHistory'})
ALIASES = {'UFART': 'FARTCOIN'}
FUNDING_PAGE = 500


def candidates(base):
    """Perp names that may track a spot base token: the name, without one bridge prefix (U, H, O), without a
    trailing digit suffix, and the explicit aliases. Proposals only: the price match decides."""
    names = [base]
    if len(base) > 1 and base[0] in 'UHO':
        names.append(base[1:])
    if base.rstrip('0123456789') not in ('', base):
        names.append(base.rstrip('0123456789'))
    if base in ALIASES:
        names.append(ALIASES[base])
    return list(dict.fromkeys(names))


def funding(client, coin, start_ms, end_ms):
    """Hourly funding entries in [start_ms, end_ms), paged by time; a conflicting duplicate is reported."""
    rows, conflicts, cursor = {}, [], start_ms
    while cursor < end_ms:
        page = client.query(dict(type='fundingHistory', coin=coin, startTime=cursor, endTime=end_ms), FUNDING_PAGE)
        page = [r for r in page if cursor <= r['time'] < end_ms]
        if not page:
            break
        for r in page:
            if r['time'] in rows and rows[r['time']] != r:
                conflicts.append(dict(time=r['time'], first=rows[r['time']], second=r))
            rows.setdefault(r['time'], r)
        cursor = max(r['time'] for r in page) + 1
    return [rows[t] for t in sorted(rows)], conflicts


def collect(output, spot, *, transport=None, now_ms=None, pacer=None):
    output, spot = Path(output), Path(spot)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, PERP_TYPES)
    end_ms = int(time.time()*1000) if now_ms is None else now_ms
    spot_manifest = json.loads((spot/'manifest.json').read_bytes())
    universe = json.loads((spot/'universe.json').read_bytes())
    first = min(json.loads((spot/'candles'/f"{row['pair_index']}_1h.json").read_bytes())[0]['t'] for row in universe)
    meta = client.query(dict(type='meta'))
    (output/'meta.json').write_bytes(encoded(meta))
    perps = {asset['name'] for asset in meta['universe']}
    mapping = {row['coin']: [name for name in candidates(row['base']) if name in perps] for row in universe}
    (output/'candidates.json').write_bytes(encoded(mapping))
    summary = dict(end_ms=end_ms, first_ms=first, spot_dataset=spot.name,
                   spot_manifest_sha256=hashlib.sha256((spot/'manifest.json').read_bytes()).hexdigest(),
                   spot_end_ms=spot_manifest['summary']['end_ms'], perps={})
    for name in sorted({n for names in mapping.values() for n in names}):
        series, conflicts = candles(client, name, '1h', end_ms)
        rates, funding_conflicts = funding(client, name, first, end_ms)
        (output/'candles').mkdir(exist_ok=True)
        (output/'funding').mkdir(exist_ok=True)
        (output/'candles'/f'{name}_1h.json').write_bytes(encoded(series))
        (output/'funding'/f'{name}.json').write_bytes(encoded(rates))
        summary['perps'][name] = dict(candles=len(series), first=series[0]['t'] if series else None,
                                      missing_bars=sum((b['t'] - a['t'])//INTERVAL_MS['1h'] - 1
                                                       for a, b in zip(series, series[1:])),
                                      candle_conflicts=conflicts, funding=len(rates),
                                      funding_conflicts=funding_conflicts)
        (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_PUBLIC_PERP_DATA_V1', network='mainnet', endpoint=INFO_URL,
                    account=None, signing=False, orders=0, collector_sha256=hashlib.sha256(
                        Path(__file__).read_bytes()).hexdigest(), summary=summary, requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spot', type=Path, required=True, help='the frozen spot dataset whose pairs are mapped')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = collect(args.output, args.spot)
    print(json.dumps(dict(requests=result['requests'], perps=sorted(result['summary']['perps'])), indent=1))


if __name__ == '__main__':
    main()
