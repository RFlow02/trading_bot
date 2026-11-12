"""Read-only Hyperliquid PUBLIC data for the G4-L1 listing study: no account, key, signing or order.

Every main-dex perp of `metaAndAssetCtxs`, delisted ones included: its 1d candles (all available) and the hourly
funding of its first FUNDING_DAYS days. `audit` then checks availability and integrity only; it computes no return.

python -B -s -m research.research_files.g4_listing_data --output OUT
python -B -s -m research.research_files.g4_listing_data --audit OUT
python -B -s -m research.research_files.g4_listing_data --candles OUT --listing-funding OUT2
python -B -s -m research.research_files.g4_listing_data --candles OUT --hedge-funding OUT3

The 1d candles of older perps start before Hyperliquid traded them (back to 2020), so the first candle is not a
listing. `collect_listing_funding` therefore anchors each perp on its first hourly funding settlement (trading on
Hyperliquid) and collects the funding of the FUNDING_DAYS days from there. `collect_hedge_funding` collects the
funding of the hedge leg (BTC) from HEDGE_FUNDING_START to the end of the candle collection.
"""
import argparse
from collections import Counter
import datetime
import hashlib
import json
from pathlib import Path
import time

from research.research_files.g3_trend_data import G3_TYPES
from research.research_files.hyperliquid_perp_data import funding
from research.research_files.hyperliquid_public_data import (HttpTransport, INFO_URL, Pacer, PublicInfoClient, candles,
                                                             encoded)

DAY, HOUR = 86_400_000, 3_600_000
FUNDING_DAYS = 61
HEDGE_COIN, HEDGE_FUNDING_START = 'BTC', 1_685_577_600_000     # 2023-06-01 UTC


def collect(output, *, transport=None, now_ms=None, pacer=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, G3_TYPES)
    end_ms = int(time.time()*1000) if now_ms is None else now_ms
    meta = client.query(dict(type='metaAndAssetCtxs'))
    (output/'meta_and_asset_ctxs.json').write_bytes(encoded(meta))
    summary = dict(end_ms=end_ms, perps={})
    for name in [asset['name'] for asset in meta[0]['universe']]:
        series, conflicts = candles(client, name, '1d', end_ms)
        rates, funding_conflicts = ([], []) if not series else funding(
            client, name, series[0]['t'], min(end_ms, series[0]['t'] + FUNDING_DAYS*DAY))
        for folder, data in (('candles_1d', series), ('funding', rates)):
            (output/folder).mkdir(exist_ok=True)
            (output/folder/f'{name}.json').write_bytes(encoded(data))
        summary['perps'][name] = dict(candles=len(series), candle_conflicts=len(conflicts), funding=len(rates),
                                      funding_conflicts=len(funding_conflicts))
        (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_G4_LISTING_DATA_V1', network='mainnet', endpoint=INFO_URL, account=None,
                    signing=False, orders=0, collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    summary=summary, requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def collect_listing_funding(output, candle_data, *, transport=None, pacer=None):
    """First funding settlement of every perp of `candle_data` and its funding over the next FUNDING_DAYS days."""
    output, candle_data = Path(output), Path(candle_data)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, G3_TYPES)
    source = json.loads((candle_data/'manifest.json').read_bytes())
    end_ms = source['summary']['end_ms']
    summary = dict(end_ms=end_ms, candle_data=candle_data.name,
                   candle_manifest_sha256=hashlib.sha256((candle_data/'manifest.json').read_bytes()).hexdigest(),
                   perps={})
    (output/'funding').mkdir()
    for name in source['summary']['perps']:
        probe = client.query(dict(type='fundingHistory', coin=name, startTime=0, endTime=end_ms), 500)
        first = min((r['time'] for r in probe), default=None)
        rates, conflicts = ([], []) if first is None else funding(client, name, first, min(end_ms,
                                                                                            first + FUNDING_DAYS*DAY))
        (output/'funding'/f'{name}.json').write_bytes(encoded(rates))
        summary['perps'][name] = dict(first_funding=first, funding=len(rates), funding_conflicts=len(conflicts))
        (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_G4_LISTING_FUNDING_V1', network='mainnet', endpoint=INFO_URL,
                    account=None, signing=False, orders=0,
                    collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), summary=summary,
                    requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def collect_hedge_funding(output, candle_data, *, transport=None, pacer=None):
    output, candle_data = Path(output), Path(candle_data)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, G3_TYPES)
    end_ms = json.loads((candle_data/'manifest.json').read_bytes())['summary']['end_ms']
    rates, conflicts = funding(client, HEDGE_COIN, HEDGE_FUNDING_START, end_ms)
    (output/'funding').mkdir()
    (output/'funding'/f'{HEDGE_COIN}.json').write_bytes(encoded(rates))
    (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    summary = dict(end_ms=end_ms, start_ms=HEDGE_FUNDING_START, candle_data=candle_data.name,
                   candle_manifest_sha256=hashlib.sha256((candle_data/'manifest.json').read_bytes()).hexdigest(),
                   perps={HEDGE_COIN: dict(funding=len(rates), funding_conflicts=len(conflicts))})
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_G4_HEDGE_FUNDING_V1', network='mainnet', endpoint=INFO_URL,
                    account=None, signing=False, orders=0,
                    collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), summary=summary,
                    requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def audit_perp(asset, series, rates, end_ms):
    """Availability and integrity of one perp: no price change is computed."""
    row = dict(name=asset['name'], delisted=bool(asset.get('isDelisted')), only_isolated=bool(asset.get('onlyIsolated')),
               candles=len(series))
    if not series:
        return row
    first, last = series[0]['t'], series[-1]['t']
    hours = range(first + (-first) % HOUR, min(end_ms, first + FUNDING_DAYS*DAY), HOUR)
    present = {r['time'] - r['time'] % HOUR for r in rates}
    row.update(first_day=first, last_day=last, gaps=sum((b['t'] - a['t'])//DAY - 1 for a, b in zip(series, series[1:])),
               first_funding=rates[0]['time'] if rates else None,
               missing_funding_hours=sum(h not in present for h in hours),
               funding_starts_with_candles=bool(rates) and abs(rates[0]['time'] - first) <= DAY)
    return row


def audit(data):
    data = Path(data)
    manifest = json.loads((data/'manifest.json').read_bytes())
    end_ms = manifest['summary']['end_ms']
    universe = json.loads((data/'meta_and_asset_ctxs.json').read_bytes())[0]['universe']
    rows = [audit_perp(a, json.loads((data/'candles_1d'/f"{a['name']}.json").read_bytes()),
                       json.loads((data/'funding'/f"{a['name']}.json").read_bytes()), end_ms) for a in universe]
    day = lambda ms: datetime.datetime.fromtimestamp(ms/1000, datetime.UTC).date().isoformat()
    with_data = [r for r in rows if r['candles']]
    firsts = Counter(day(r['first_day']) for r in with_data)
    quarters = Counter(f"{day(r['first_day'])[:4]}Q{(int(day(r['first_day'])[5:7]) + 2)//3}" for r in with_data)
    return dict(perps=len(rows), delisted=sum(r['delisted'] for r in rows), without_candles=[r['name'] for r in rows
                                                                                             if not r['candles']],
                delisted_with_candles=sum(r['delisted'] and r['candles'] > 0 for r in rows),
                with_gaps={r['name']: r['gaps'] for r in with_data if r['gaps']},
                funding_not_starting_with_candles=[r['name'] for r in with_data if not r['funding_starts_with_candles']],
                missing_funding_hours={r['name']: r['missing_funding_hours'] for r in with_data
                                       if r['missing_funding_hours']},
                most_common_first_days=firsts.most_common(5), first_days_by_quarter=dict(sorted(quarters.items())),
                conflicts={n: p for n, p in manifest['summary']['perps'].items()
                           if p['candle_conflicts'] or p['funding_conflicts']},
                rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output', type=Path)
    group.add_argument('--audit', type=Path)
    group.add_argument('--candles', type=Path, help='a collected candle dataset; with --listing-funding OUT2')
    parser.add_argument('--listing-funding', type=Path)
    parser.add_argument('--hedge-funding', type=Path)
    args = parser.parse_args(argv)
    if args.candles:
        result = (collect_hedge_funding(args.hedge_funding, args.candles) if args.hedge_funding
                  else collect_listing_funding(args.listing_funding, args.candles))
        print(json.dumps(dict(requests=result['requests'], perps=len(result['summary']['perps'])), indent=1))
        return
    if args.output:
        result = collect(args.output)
        print(json.dumps(dict(requests=result['requests'], perps=len(result['summary']['perps'])), indent=1))
        return
    report = audit(args.audit)
    print(json.dumps({k: v for k, v in report.items() if k != 'rows'}, indent=1))


if __name__ == '__main__':
    main()
