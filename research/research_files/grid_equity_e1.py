"""Grid on equities E1 (docs/GRID_EQUITY_E1/PREREGISTRATION.md): verdict V1's G2, passive grid and HOLD50 on 1h
regular-session bars of US index ETFs, windows of 10 trading days. Decisive once, on the decisive universe.

collect: python -E -s -B -m research.research_files.grid_equity_e1 collect --output DATA_DIR
run:     python -E -s -B -m research.research_files.grid_equity_e1 run --data DATA_DIR --output OUT.json
"""
import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from statistics import mean
import time
import urllib.request

from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_experiment import metrics
from research.research_files.grid_v2_lab import market_cache, run_g2, run_hold, warmup_bars
from research.research_files.grid_v2_verdict_v1 import (
    G2, HOLD, LIVE, PASSIVE, THROUGHS, describe, g2_beats_passive, outcomes,
)

MINUTES = 60
DECISIVE = ('SPY', 'QQQ', 'IWM', 'DIA')
DESCRIPTIVE = ('AAPL', 'MSFT', 'NVDA', 'AMZN', 'GOOGL', 'META', 'AVGO', 'TSLA', 'BRK-B', 'JPM')
WINDOW_DAYS = 10
MIN_WINDOW_BARS = 60
URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1h&range=730d&includePrePost=false'


def nth_sunday(year, month, n):
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7*(n - 1))


def new_york(ms):
    """UTC epoch ms -> naive New York time, US daylight saving rules since 2007."""
    utc = datetime.fromtimestamp(ms/1000, timezone.utc).replace(tzinfo=None)
    start = datetime.combine(nth_sunday(utc.year, 3, 2), datetime.min.time()) + timedelta(hours=7)
    end = datetime.combine(nth_sunday(utc.year, 11, 1), datetime.min.time()) + timedelta(hours=6)
    return utc - timedelta(hours=4 if start <= utc < end else 5)


def parse_chart(payload):
    """Yahoo chart JSON -> Bars (t in ms); a bar with a missing field is dropped."""
    result = payload['chart']['result'][0]
    quote = result['indicators']['quote'][0]
    bars = []
    for i, ts in enumerate(result.get('timestamp') or []):
        values = [quote[key][i] for key in ('open', 'high', 'low', 'close', 'volume')]
        if None not in values:
            bars.append(Bar(ts*1000, *map(float, values)))
    return bars


def load(data, symbol):
    """The symbol's bars before the download day (New York date in the manifest)."""
    data = Path(data)
    manifest = json.loads((data/'manifest.json').read_bytes())
    day = date.fromisoformat(manifest['download_date_new_york'])
    return [b for b in parse_chart(json.loads((data/manifest['files'][symbol]['file']).read_bytes()))
            if new_york(b.t).date() < day]


def windows(bars):
    """(first day, start, end): consecutive WINDOW_DAYS trading days from the first day whose first bar index is at
    least the warmup; a short last window and a window under MIN_WINDOW_BARS bars are dropped."""
    days = []
    for i, bar in enumerate(bars):
        day = new_york(bar.t).date()
        if not days or days[-1][0] != day:
            days.append([day, i, i + 1])
        else:
            days[-1][2] = i + 1
    first = next((k for k, d in enumerate(days) if d[1] >= warmup_bars(MINUTES)), len(days))
    out = []
    for k in range(first, len(days) - WINDOW_DAYS + 1, WINDOW_DAYS):
        start, end = days[k][1], days[k + WINDOW_DAYS - 1][2]
        if end - start >= MIN_WINDOW_BARS:
            out.append((days[k][0].isoformat(), start, end))
    return out


def symbol_rows(symbol, bars):
    """V1's rows, one per window: G2, PASSIVE and HOLD50 at every through-fill."""
    cache = market_cache(bars, MINUTES)
    rows = []
    for period, start, end in windows(bars):
        found = {through: outcomes(bars, MINUTES, start, end, through, cache) for through in THROUGHS}
        if all(all(o.values()) for o in found.values()):
            rows.append(dict(coin=symbol, period=period, t=bars[start].t,
                             market=100*(bars[end - 1].c/bars[start - 1].c - 1),
                             **{f'{name}@{through:g}': o[name] for through, o in found.items() for name in o}))
    return rows


def continuous(bars):
    """Descriptive: one run from the first window to the end, G2 at through 0 against HOLD50 and a 100% hold."""
    spans = windows(bars)
    if not spans:
        return None
    start, end = spans[0][1], len(bars)
    cache = market_cache(bars, MINUTES)
    days = len({new_york(b.t).date() for b in bars[start:end]})
    out = dict(first_day=spans[0][0], trading_days=days, market=100*(bars[-1].c/bars[start - 1].c - 1))
    out[G2] = metrics(bars, run_g2(bars, MINUTES, LIVE, trade_from=start, cache=cache), start, end, LIVE.start_base)
    out[HOLD] = metrics(bars, run_hold(bars, MINUTES, LIVE.start_base, trade_from=start, cache=cache), start, end,
                        LIVE.start_base)
    out['HOLD100'] = metrics(bars, run_hold(bars, MINUTES, 1., trade_from=start, cache=cache), start, end, 1.)
    return out


def harvests(rows):
    """Q1: G2's mean alpha > 0 at through 0 and 5 bp, and its window means > 0 in more than half of the windows."""
    if not rows:
        return dict(passes=False, windows=0)
    periods = sorted({w['period'] for w in rows})
    by_period = [mean(w[f'{G2}@0']['alpha'] for w in rows if w['period'] == p) for p in periods]
    zero, five = mean(w[f'{G2}@0']['alpha'] for w in rows), mean(w[f'{G2}@5']['alpha'] for w in rows)
    positive = sum(a > 0 for a in by_period)
    return dict(passes=zero > 0 and five > 0 and positive > len(periods)/2, instrument_windows=len(rows),
                windows=len(periods), mean_alpha_0=zero, mean_alpha_5=five, windows_positive=positive,
                mean_net_0=mean(w[f'{G2}@0']['net'] for w in rows),
                mean_drawdown_0=mean(w[f'{G2}@0']['drawdown'] for w in rows),
                mean_round_trips_per_day_0=mean(w[f'{G2}@0']['round_trips_per_day'] for w in rows))


def group(data, symbols):
    rows, runs = [], {}
    for symbol in symbols:
        bars = load(data, symbol)
        rows += symbol_rows(symbol, bars)
        runs[symbol] = continuous(bars)
    comparisons = describe(rows)
    return dict(q1=harvests(rows), q2_g2_beats_passive=bool(rows) and g2_beats_passive(comparisons),
                comparisons=comparisons, continuous=runs, rows=rows)


def run(data):
    decisive = group(data, DECISIVE)
    return dict(protocol='docs/GRID_EQUITY_E1/PREREGISTRATION.md', policy=LIVE.name, minutes=MINUTES,
                verdict=dict(q1_harvests=decisive['q1']['passes'], q2_g2_beats_passive=decisive['q2_g2_beats_passive']),
                decisive=decisive, descriptive_survivorship_biased=group(data, DESCRIPTIVE))


def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def collect(output, *, symbols=DECISIVE + DESCRIPTIVE, transport=fetch, now_ms=None):
    """Download every symbol once into `output` (a new directory) with a SHA-256 manifest."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    now_ms = int(time.time()*1000) if now_ms is None else now_ms
    files = {}
    for symbol in symbols:
        raw = transport(URL.format(symbol=symbol))
        parse_chart(json.loads(raw))                    # refuse a payload that is not a chart before saving it
        name = f'{symbol}_1h.json'
        (output/name).write_bytes(raw)
        files[symbol] = dict(file=name, sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    manifest = dict(source=URL, download_ms=now_ms, download_date_new_york=new_york(now_ms).date().isoformat(),
                    files=files)
    (output/'manifest.json').write_text(json.dumps(manifest, indent=1))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('collect').add_argument('--output', required=True)
    runner = sub.add_parser('run')
    runner.add_argument('--data', required=True)
    runner.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    if args.command == 'collect':
        manifest = collect(args.output)
        print(f"collected {len(manifest['files'])} symbols, New York date {manifest['download_date_new_york']}")
        return
    report = run(args.data)
    Path(args.output).write_text(json.dumps(report, indent=1))
    d = report['decisive']
    print(json.dumps(dict(verdict=report['verdict'], q1=d['q1']), indent=1))


if __name__ == '__main__':
    main()
