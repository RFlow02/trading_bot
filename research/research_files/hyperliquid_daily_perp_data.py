"""Read-only Hyperliquid PUBLIC daily perp data for trend T1 (docs/TREND_T1/PREREGISTRATION.md): no account, no key,
no signing, no order. Only candleSnapshot (1d) and fundingHistory through the paced public client.

python -E -s -B -m research.research_files.hyperliquid_daily_perp_data --output OUT
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

from research.research_files.hyperliquid_perp_data import FUNDING_PAGE, funding
from research.research_files.hyperliquid_public_data import (HttpTransport, INFO_URL, MAX_CANDLES, PAGE_ITEMS, Pacer,
                                                             PublicInfoClient, encoded, merge_pages)

DAY_MS = 86_400_000
COINS = ('BTC', 'ETH')
TYPES = frozenset({'candleSnapshot', 'fundingHistory'})


def daily_candles(client, coin, end_ms):
    """Every closed 1d candle before end_ms that the venue still serves (it keeps the latest 5000)."""
    pages, cursor = [], end_ms - MAX_CANDLES*DAY_MS
    while cursor < end_ms:
        body = dict(type='candleSnapshot', req=dict(coin=coin, interval='1d', startTime=cursor, endTime=end_ms))
        page = client.query(body, PAGE_ITEMS)
        if not page:
            break
        pages.append(page)
        last = max(c['t'] for c in page)
        if last + DAY_MS <= cursor:
            break
        cursor = last + DAY_MS
    series, conflicts = merge_pages(pages, DAY_MS)
    return [c for c in series if c['t'] + DAY_MS <= end_ms], conflicts


def collect(output, *, coins=COINS, transport=None, now_ms=None, pacer=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log, TYPES)
    end_ms = int(time.time()*1000) if now_ms is None else now_ms
    end_ms -= end_ms % DAY_MS                                   # whole UTC days only
    (output/'candles').mkdir()
    (output/'funding').mkdir()
    summary = dict(end_ms=end_ms, perps={})
    for coin in coins:
        series, conflicts = daily_candles(client, coin, end_ms)
        rates, funding_conflicts = funding(client, coin, series[0]['t'], end_ms) if series else ([], [])
        (output/'candles'/f'{coin}_1d.json').write_bytes(encoded(series))
        (output/'funding'/f'{coin}.json').write_bytes(encoded(rates))
        summary['perps'][coin] = dict(candles=len(series), first=series[0]['t'] if series else None,
                                      missing_days=sum((b['t'] - a['t'])//DAY_MS - 1 for a, b in zip(series, series[1:])),
                                      candle_conflicts=conflicts, funding=len(rates),
                                      funding_conflicts=funding_conflicts)
    (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_PUBLIC_DAILY_PERP_DATA_V1', network='mainnet', endpoint=INFO_URL,
                    account=None, signing=False, orders=0, funding_page=FUNDING_PAGE, collector_sha256=hashlib.sha256(
                        Path(__file__).read_bytes()).hexdigest(), summary=summary, requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = collect(args.output)
    print(json.dumps(dict(requests=result['requests'], perps={c: dict(candles=p['candles'], first=p['first'],
                                                                     missing_days=p['missing_days'], funding=p['funding'])
                                                            for c, p in result['summary']['perps'].items()}), indent=1))


if __name__ == '__main__':
    main()
