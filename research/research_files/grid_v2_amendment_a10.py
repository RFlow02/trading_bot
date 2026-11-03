"""Amendment A10 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): protect the inventory in falls with a lower inventory
cap, judged on 72 h windows started like a live run.

screen:  python -B -s -m research.research_files.grid_v2_amendment_a10 screen --train DATASET_20261019 --output OUT.json
confirm: python -B -s -m research.research_files.grid_v2_amendment_a10 confirm --screen OUT.json --fresh ARCHIVE_DATASET --output OUT2.json
"""
import argparse
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean, median

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_analysis import sign_test
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES, metrics
from research.research_files.grid_v2_lab import market_cache, run_g2, trailing_notional, warmup_bars

LIVE = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=0.)
VARIANTS = (LIVE,) + tuple(replace(LIVE, inventory_cap=c) for c in (.7, .65, .6))
WINDOW_HOURS = 72
FALL = -3.                              # a window is a fall when the pair's close moved by at most this (%)
TOLERANCE = .05
MAX_SIGN_P = .10                        # two-sided
FRESH_START_MS = 1_793_318_400_000      # 2026-10-30 00:00 UTC, after this pre-registration was committed
FRESH_MIN_FALLS = 20


def windows(bars, minutes, from_ms=0):
    """Consecutive WINDOW_HOURS windows (start, end) from the first UTC day boundary at or after `from_ms` and the
    warmup; a trailing partial window is dropped."""
    span = round(WINDOW_HOURS*60/minutes)
    first = max(warmup_bars(minutes), bisect_left([b.t for b in bars], from_ms))
    first = next((i for i in range(first, len(bars)) if bars[i].t % DAY_MS == 0), len(bars))
    return [(s, s + span) for s in range(first, len(bars) - span + 1, span)]


def pair_windows(task):
    """Every variant on every liquid window of one pair: the market move (%) and the outcome of each variant."""
    dataset, row, interval, from_ms, configs = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    cache = market_cache(bars, minutes)
    out = []
    for start, end in windows(bars, minutes, from_ms):
        if trailing_notional(bars, minutes, start) < MIN_NOTIONAL_24H:
            continue
        outcomes = {c.name: metrics(bars, run_g2(bars[:end], minutes, c, trade_from=start, cache=cache), start, end,
                                    c.start_base) for c in configs}
        if all(outcomes.values()):
            out.append(dict(coin=row['coin'], t=bars[start].t, market=100*(bars[end - 1].c/bars[start - 1].c - 1),
                            **outcomes))
    return out


def collect(dataset, interval, from_ms, configs, jobs):
    universe = json.loads((dataset/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        return [w for rows in pool.map(pair_windows, [(dataset, row, interval, from_ms, configs) for row in universe])
                for w in rows]


def side(rows, name):
    """`name` against LIVE over `rows`, paired by window; None without windows."""
    if not rows:
        return None
    net = [w[name]['net'] - w[LIVE.name]['net'] for w in rows]
    wins = sum(d > 0 for d in net)
    worst = lambda key: mean(sorted(w[key]['net'] for w in rows)[:max(1, len(rows)//10)])
    return dict(windows=len(rows), mean_net_diff=mean(net), better_share=wins/len(rows),
                sign_test_p=sign_test(wins, len(rows)), median_alpha_diff=median(w[name]['alpha'] - w[LIVE.name]['alpha'] for w in rows),
                live_mean_net=mean(w[LIVE.name]['net'] for w in rows), mean_net=mean(w[name]['net'] for w in rows),
                live_mean_drawdown=mean(w[LIVE.name]['drawdown'] for w in rows),
                mean_drawdown=mean(w[name]['drawdown'] for w in rows),
                live_worst_decile_net=worst(LIVE.name), worst_decile_net=worst(name))


def compare(rows, name):
    return {'all': side(rows, name), 'falls': side([w for w in rows if w['market'] <= FALL], name)}


def keeps_the_rest(result):
    a = result['all']
    return a['mean_net_diff'] >= -TOLERANCE and a['median_alpha_diff'] >= -TOLERANCE


def passes_screen(train15, train5):
    """TRAIN 15m falls: mean net better, better on more than half, sign test p <= MAX_SIGN_P; TRAIN 5m falls: mean net
    better; on all windows of both, mean net and median alpha within TOLERANCE of LIVE."""
    f15, f5 = train15['falls'], train5['falls']
    return (f15 is not None and f5 is not None and f15['mean_net_diff'] > 0 and f15['better_share'] > .5
            and f15['sign_test_p'] <= MAX_SIGN_P and f5['mean_net_diff'] > 0
            and keeps_the_rest(train15) and keeps_the_rest(train5))


def passes_fresh(result):
    f = result['falls']
    return f['mean_net_diff'] > 0 and f['better_share'] > .5 and keeps_the_rest(result)


def choose(report):
    """The passing variant with the largest TRAIN 15m mean net gain in falls (a tie: the earlier variant), else None."""
    passing = [(-report[c.name]['train15']['falls']['mean_net_diff'], i, c.name) for i, c in enumerate(VARIANTS[1:])
               if report[c.name]['passed']]
    return min(passing)[2] if passing else None


def show(name, result):
    for key in ('all', 'falls'):
        s = result[key]
        if s is None:
            print(f'  {name} {key}: no windows')
            continue
        print(f"  {name} {key:5} windows {s['windows']:4} net live {s['live_mean_net']:+.3f} variant {s['mean_net']:+.3f} "
              f"diff {s['mean_net_diff']:+.3f} better {s['better_share']:.2f} p {s['sign_test_p']:.3f} "
              f"alpha diff {s['median_alpha_diff']:+.3f} dd {s['live_mean_drawdown']:.2f}->{s['mean_drawdown']:.2f} "
              f"worst decile {s['live_worst_decile_net']:+.2f}->{s['worst_decile_net']:+.2f}")


def screen(args):
    rows = {interval: collect(args.train, interval, 0, VARIANTS, args.jobs) for interval in ('15m', '5m')}
    report = dict(amendment='A10', step='TRAIN_SCREEN', live=LIVE.name, window_hours=WINDOW_HOURS, fall_pct=FALL)
    for config in VARIANTS[1:]:
        r = dict(train15=compare(rows['15m'], config.name), train5=compare(rows['5m'], config.name))
        r['passed'] = passes_screen(r['train15'], r['train5'])
        report[config.name] = r
    report['chosen'] = choose(report)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for config in VARIANTS[1:]:
        print(config.name, 'PASSED' if report[config.name]['passed'] else 'failed')
        for name in ('train15', 'train5'):
            show(name.upper(), report[config.name][name])
    print('CHOSEN', report['chosen'] or 'NONE: the live policy stays')


def confirm(args):
    chosen = json.loads(args.screen.read_bytes())['chosen']
    if chosen is None:
        raise SystemExit('the screen chose no variant: nothing to confirm')
    config = next(c for c in VARIANTS if c.name == chosen)
    rows = collect(args.fresh, '5m', FRESH_START_MS, (LIVE, config), args.jobs)
    falls = sum(w['market'] <= FALL for w in rows)
    if falls < FRESH_MIN_FALLS:
        raise SystemExit(f'{FRESH_MIN_FALLS} fall windows from 2026-10-30 required, {falls} available: not decisive')
    result = compare(rows, chosen)
    report = dict(amendment='A10', step='FRESH_CONFIRMATION', chosen=chosen, fresh_start_ms=FRESH_START_MS,
                  fresh5=result, confirmed=passes_fresh(result))
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show('FRESH5', result)
    print(f'CONFIRMED: {chosen} may replace the live policy' if report['confirmed']
          else 'NOT CONFIRMED: the live policy stays')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('screen')
    first.add_argument('--train', type=Path, required=True)
    second = sub.add_parser('confirm')
    second.add_argument('--screen', type=Path, required=True)
    second.add_argument('--fresh', type=Path, required=True)
    for p in (first, second):
        p.add_argument('--output', type=Path, required=True)
        p.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    (screen if args.command == 'screen' else confirm)(args)


if __name__ == '__main__':
    main()
