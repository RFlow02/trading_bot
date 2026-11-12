"""Read-only Hyperliquid PUBLIC market data collector (no account, no key, no signing, no order).

Only POST https://api.hyperliquid.xyz/info with three request types is possible: spotMetaAndAssetCtxs, candleSnapshot
and l2Book. Requests are paced against the documented IP budget (1200 weight/minute; candleSnapshot 20 + 1 per 60
items, l2Book 2) at half of it. Every response is stored as received, hashed and listed in a manifest; candle pages
are merged with an exact-duplicate check at page boundaries and any conflicting duplicate is recorded, never resolved.
"""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import time
import urllib.request

INFO_URL = 'https://api.hyperliquid.xyz/info'
ALLOWED_TYPES = frozenset({'spotMetaAndAssetCtxs', 'candleSnapshot', 'l2Book', 'exchangeStatus'})
INTERVAL_MS = {'1m': 60_000, '5m': 300_000, '15m': 900_000, '1h': 3_600_000, '4h': 14_400_000, '1d': 86_400_000}
MAX_CANDLES = 5000          # "Only the most recent 5000 candles are available"
PAGE_ITEMS = 5000           # observed: one candleSnapshot response returns up to the 5000 available candles
WEIGHT_PER_MINUTE = 600     # half of the documented 1200


def request_weight(body, items=0):
    if body['type'] in ('l2Book', 'exchangeStatus'):
        return 2
    per = {'candleSnapshot': 60, 'fundingHistory': 20}.get(body['type'])
    return 20 + (math.ceil(items/per) if per else 0)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
            + '\n').encode('utf-8')


class HttpTransport:
    def post(self, url, payload, timeout=30):
        if url != INFO_URL:
            raise ValueError('only the public Hyperliquid info endpoint is allowed')
        request = urllib.request.Request(url, data=payload, method='POST',
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()


class Pacer:
    """Sliding 60 s window of spent weight; sleeps before a request that would exceed the budget."""
    def __init__(self, budget=WEIGHT_PER_MINUTE, clock=time.monotonic, sleep=time.sleep):
        self.budget, self.clock, self.sleep, self.spent = budget, clock, sleep, []

    def wait(self, weight):
        while True:
            now = self.clock()
            self.spent = [(t, w) for t, w in self.spent if now - t < 60]
            if sum(w for _, w in self.spent) + weight <= self.budget:
                return
            self.sleep(max(.05, 60 - (now - self.spent[0][0])))

    def record(self, weight):
        self.spent.append((self.clock(), weight))


@dataclass
class PublicInfoClient:
    transport: object
    pacer: Pacer
    log: list
    allowed: frozenset = ALLOWED_TYPES

    def query(self, body, expected_items=0):
        if body.get('type') not in self.allowed:
            raise ValueError('request type is not an allowed public market-data query')
        payload = json.dumps(body, sort_keys=True, separators=(',', ':')).encode()
        weight = request_weight(body, expected_items)  # conservative estimate before; actual weight recorded after
        for attempt in range(4):
            self.pacer.wait(weight)
            started = time.time()
            try:
                status, raw = self.transport.post(INFO_URL, payload)
            except OSError as error:
                status, raw = None, repr(error).encode()
            value = json.loads(raw) if status == 200 else None
            spent = request_weight(body, len(value)) if isinstance(value, list) else weight
            self.pacer.record(spent)
            self.log.append(dict(request=body, status=status, bytes=len(raw), attempt=attempt, weight=spent,
                                 sha256=hashlib.sha256(raw).hexdigest(), wall_s=started))
            if status == 200:
                return value
            if status not in (None, 429, 500, 502, 503, 504):
                raise RuntimeError(f'public info request refused: HTTP {status}')
            self.pacer.sleep(2 ** attempt * 5)
        raise RuntimeError('public info request failed after retries')


def merge_pages(pages, interval_ms):
    """Ordered, de-duplicated candles; an identical boundary repeat is dropped, a conflicting one is reported."""
    merged, conflicts = {}, []
    for page in pages:
        for candle in page:
            t = candle['t']
            if type(t) is not int or t % interval_ms:
                raise ValueError('candle open time missing or not aligned to the interval')
            if t in merged and merged[t] != candle:
                conflicts.append(dict(t=t, first=merged[t], second=candle))
                continue
            merged[t] = candle
    return [merged[t] for t in sorted(merged)], conflicts


def candles(client, coin, interval, end_ms):
    step = INTERVAL_MS[interval]
    start = end_ms - MAX_CANDLES*step
    pages, cursor = [], start
    while cursor < end_ms:
        body = dict(type='candleSnapshot', req=dict(coin=coin, interval=interval, startTime=cursor, endTime=end_ms))
        page = client.query(body, PAGE_ITEMS)
        if not page:
            break
        pages.append(page)
        last = max(c['t'] for c in page)
        if last + step <= cursor:
            break
        cursor = last + step
    return merge_pages(pages, step)


def select_universe(meta_and_ctxs, *, quote='USDC', min_day_volume=20_000., limit=40):
    """USDC-quoted spot pairs by 24h notional volume; stable/stable and dead pairs excluded. Deterministic.

    Contexts are joined to pairs by their `coin` name, never by list position: the universe is sparse (pair index is
    not its position) while contexts are a longer array, so a positional join pairs prices with the wrong market."""
    meta, ctxs = meta_and_ctxs
    tokens = {t['index']: t for t in meta['tokens']}
    by_coin = {}
    for ctx in ctxs:
        if type(ctx.get('coin')) is not str or ctx['coin'] in by_coin:
            raise ValueError('asset context without a unique coin name')
        by_coin[ctx['coin']] = ctx
    if len({pair['name'] for pair in meta['universe']}) != len(meta['universe']):
        raise ValueError('duplicate spot pair name')
    rows = []
    for pair in meta['universe']:
        ctx = by_coin.get(pair['name'])
        if ctx is None:
            continue
        base, quoted = (tokens[i] for i in pair['tokens'])
        volume, mid = float(ctx.get('dayNtlVlm') or 0), ctx.get('midPx')
        if quoted['name'] != quote or mid is None or volume < min_day_volume:
            continue
        if base['name'] in ('USDT0', 'USDE', 'USDH', 'USDXL', 'FEUSD', 'USDHL', 'USOL', 'USR'):
            continue
        rows.append(dict(coin=pair['name'], pair_index=pair['index'], base=base['name'], base_token_id=base['tokenId'],
                         sz_decimals=base['szDecimals'], day_notional_volume=volume, mid=mid))
    return sorted(rows, key=lambda r: (-r['day_notional_volume'], r['pair_index']))[:limit]


def collect(output, *, transport=None, intervals=('1m', '15m', '1h'), limit=40, min_day_volume=20_000.,
            now_ms=None, pacer=None, frozen_universe=None):
    """frozen_universe: rows of an earlier universe.json; collects exactly those pairs (no volume reselection)."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    log = []
    client = PublicInfoClient(transport or HttpTransport(), pacer or Pacer(), log)
    end_ms = int(time.time()*1000) if now_ms is None else now_ms
    meta = client.query(dict(type='spotMetaAndAssetCtxs'))
    (output/'spot_meta_and_asset_ctxs.json').write_bytes(encoded(meta))
    if frozen_universe is None:
        universe = select_universe(meta, limit=limit, min_day_volume=min_day_volume)
    else:
        names = {pair['name'] for pair in meta[0]['universe']}
        universe = [row for row in frozen_universe if row['coin'] in names]
    (output/'universe.json').write_bytes(encoded(universe))
    summary = dict(end_ms=end_ms, intervals=list(intervals), coins={})
    for row in universe:
        coin = row['coin']
        book = client.query(dict(type='l2Book', coin=coin))
        entry = dict(l2_time=book.get('time') if isinstance(book, dict) else None)
        (output/'l2').mkdir(exist_ok=True)
        (output/'l2'/f"{row['pair_index']}.json").write_bytes(encoded(book))
        for interval in intervals:
            series, conflicts = candles(client, coin, interval, end_ms)
            (output/'candles').mkdir(exist_ok=True)
            (output/'candles'/f"{row['pair_index']}_{interval}.json").write_bytes(encoded(series))
            step = INTERVAL_MS[interval]
            gaps = sum((b['t'] - a['t'])//step - 1 for a, b in zip(series, series[1:]))
            entry[interval] = dict(count=len(series), first=series[0]['t'] if series else None,
                                   last=series[-1]['t'] if series else None, missing_bars=gaps,
                                   stale_to_end_bars=(end_ms - series[-1]['t'])//step - 1 if series else None,
                                   conflicts=conflicts)
        summary['coins'][coin] = entry
        (output/'requests.ndjson').write_bytes(b''.join(encoded(r) for r in log))
    files = sorted(p for p in output.rglob('*') if p.is_file())
    manifest = dict(schema='STARK_HYPERLIQUID_PUBLIC_DATA_V1', network='mainnet', endpoint=INFO_URL,
                    account=None, signing=False, orders=0, collector_sha256=hashlib.sha256(
                        Path(__file__).read_bytes()).hexdigest(), summary=summary, requests=len(log),
                    files={str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in files})
    (output/'manifest.json').write_bytes(encoded(manifest))
    return manifest


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit', type=int, default=40)
    parser.add_argument('--min-day-volume', type=float, default=20_000.)
    parser.add_argument('--intervals', nargs='+', default=['1m', '15m', '1h'], choices=sorted(INTERVAL_MS))
    parser.add_argument('--universe-from', type=Path, help='universe.json of an earlier dataset: same pairs, same order')
    args = parser.parse_args()
    frozen = json.loads(args.universe_from.read_bytes()) if args.universe_from else None
    result = collect(args.output, intervals=tuple(args.intervals), limit=args.limit,
                     min_day_volume=args.min_day_volume, frozen_universe=frozen)
    print(json.dumps(dict(requests=result['requests'], coins=len(result['summary']['coins'])), indent=1))
