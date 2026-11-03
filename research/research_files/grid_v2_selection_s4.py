"""Selection amendment S4 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): skip a pair that moves with one already
chosen, walking the cycles ranking.

screen:  python -B -s -m research.research_files.grid_v2_selection_s4 screen --train DATASET_20261019 --output OUT.json
confirm: python -B -s -m research.research_files.grid_v2_selection_s4 confirm --screen OUT.json --fresh ARCHIVE_DATASET --output OUT2.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from math import log
from pathlib import Path
from statistics import StatisticsError, correlation, mean

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import CAPITAL, load_bars
from research.research_files.grid_v2_experiment import MINUTES, TOP
from research.research_files.grid_v2_selection_s1 import day_scores
from research.research_files.grid_v2_selection_s2 import OUTCOMES, WORST_DAYS, eligible_days, portfolio

LIVE = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=0.)
LIMITS = (.5, .7)
FRESH_FIRST_DAY_MS = 1_793_232_000_000      # 2026-10-29 00:00 UTC, after this pre-registration was committed
FRESH_MIN_DAYS = 6
TOLERANCE = .05


def returns(bars, minutes, end):
    """Bar log returns of the 24 h before bar `end`, by bar time."""
    span = round(1440/minutes)
    return {bars[i].t: log(bars[i].c/bars[i - 1].c) for i in range(max(1, end - span), end)}


def pair_correlation(a, b):
    """Pearson correlation on the common bar times; None with under half a day of common returns or no variance."""
    common = sorted(set(a) & set(b))
    if 2*len(common) < max(len(a), len(b)):
        return None
    try:
        return correlation([a[t] for t in common], [b[t] for t in common])
    except StatisticsError:
        return None


def pair_days(task):
    dataset, row, interval = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    index = {b.t: i for i, b in enumerate(bars)}
    rows = day_scores(bars, minutes, LIVE, curves=True)
    for t, day in rows.items():
        day['returns'] = returns(bars, minutes, index[t])
    return row['coin'], rows


def admits(candidate, admitted, limit):
    for other in admitted:
        c = pair_correlation(candidate[1]['returns'], other[1]['returns'])
        if c is None or c > limit:
            return False
    return True


def pick(ranked, limit):
    picked = []
    for entry in ranked:
        if len(picked) < TOP and admits(entry, picked, limit):
            picked.append(entry)
    return picked


def portfolio_drawdown(picked):
    """Max drawdown (%) of the summed next-day equity of the TOP slots; a cash slot stays at its capital."""
    times = sorted(set().union(*(d['curve'] for _, d in picked)))
    last = [CAPITAL]*len(picked)
    peak, worst = CAPITAL*TOP, 0.
    for t in times:
        for k, (_, d) in enumerate(picked):
            last[k] = d['curve'].get(t, last[k])
        equity = sum(last) + CAPITAL*(TOP - len(picked))
        peak = max(peak, equity)
        worst = max(worst, (peak - equity)/peak*100)
    return worst


def mean_correlation(picked):
    values = [pair_correlation(a[1]['returns'], b[1]['returns']) for a, b in combinations(picked, 2)]
    values = [v for v in values if v is not None]
    return mean(values) if values else None


def compare(days, limit):
    base, s4, changed, cash = {}, {}, [], 0
    for day, eligible in days.items():
        ranked = sorted(eligible, key=lambda e: -e[1]['cycles'])
        top_base, top_s4 = ranked[:TOP], pick(ranked, limit)
        cash += TOP - len(top_s4)
        for series, picked in ((base, top_base), (s4, top_s4)):
            series[day] = dict(portfolio(picked), portfolio_drawdown=portfolio_drawdown(picked),
                               correlation=mean_correlation(picked))
        if [c for c, _ in top_base] != [c for c, _ in top_s4]:
            changed.append(day)
    worst = lambda series: mean(sorted(v['net'] for v in series.values())[:WORST_DAYS])
    known = lambda values: mean(values) if values else None

    def summary(series):
        return dict({f'mean_{k}': mean(v[k] for v in series.values()) for k in OUTCOMES + ('portfolio_drawdown',)},
                    worst_days_mean_net=worst(series),
                    mean_correlation=known([v['correlation'] for v in series.values() if v['correlation'] is not None]))
    return dict(days=len(days), base=summary(base), s4=summary(s4), days_changed=len(changed), cash_slots=cash,
                changed_days_s4_better=sum(s4[d]['net'] > base[d]['net'] for d in changed),
                changed_days_s4_worse=sum(s4[d]['net'] < base[d]['net'] for d in changed))


def passes(result, step):
    """The pre-registered conditions: 'train15', 'train5' or 'fresh'."""
    base, s4 = result['base'], result['s4']
    net = s4['mean_net'] >= base['mean_net'] - TOLERANCE
    alpha = s4['mean_alpha'] >= base['mean_alpha'] - TOLERANCE
    lower = s4['mean_portfolio_drawdown'] < base['mean_portfolio_drawdown']
    if step == 'train5':
        return s4['mean_portfolio_drawdown'] <= base['mean_portfolio_drawdown'] and net
    if step == 'fresh':
        return lower and net and alpha
    return lower and net and alpha and s4['worst_days_mean_net'] >= base['worst_days_mean_net']


def choose(report):
    """The passing limit with the lower TRAIN 15m mean portfolio drawdown (a tie: the higher limit), else None."""
    passing = [(report[str(c)]['train15']['s4']['mean_portfolio_drawdown'], -c, c) for c in LIMITS
               if passes(report[str(c)]['train15'], 'train15') and passes(report[str(c)]['train5'], 'train5')]
    return min(passing)[2] if passing else None


def collect(dataset, intervals, jobs):
    universe = json.loads((dataset/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        return {interval: eligible_days(dict(pool.map(pair_days, [(dataset, row, interval) for row in universe])))
                for interval in intervals}


def show(name, r):
    print(f"  {name.upper()} ({r['days']} days) days changed {r['days_changed']} cash slots {r['cash_slots']} | "
          f"changed days S4 better/worse {r['changed_days_s4_better']}/{r['changed_days_s4_worse']}")
    for key in ('base', 's4'):
        s = r[key]
        print(f"    {key:4} net {s['mean_net']:+.3f} alpha {s['mean_alpha']:+.3f} "
              f"pair drawdown {s['mean_drawdown']:.3f} portfolio drawdown {s['mean_portfolio_drawdown']:.3f} "
              f"worst {WORST_DAYS} days {s['worst_days_mean_net']:+.3f} correlation {s['mean_correlation']}")


def screen(args):
    days = collect(args.train, ('15m', '5m'), args.jobs)
    report = dict(amendment='S4', step='TRAIN_SCREEN_EXPLORATORY', live=LIVE.name)
    for c in LIMITS:
        report[str(c)] = dict(train15=compare(days['15m'], c), train5=compare(days['5m'], c))
    report['chosen'] = choose(report)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for c in LIMITS:
        print(f'C = {c}')
        for name in ('train15', 'train5'):
            show(name, report[str(c)][name])
    print(f"SCREEN PASSED with C = {report['chosen']}: fresh confirmation pending" if report['chosen'] is not None
          else 'SCREEN FAILED: the live coin rule stays')


def confirm(args):
    screened = json.loads(args.screen.read_bytes())
    limit = screened['chosen']
    if limit is None:
        raise SystemExit('the screen chose no limit: nothing to confirm')
    days = {d: v for d, v in collect(args.fresh, ('5m',), args.jobs)['5m'].items() if d >= FRESH_FIRST_DAY_MS}
    if len(days) < FRESH_MIN_DAYS:
        raise SystemExit(f'{FRESH_MIN_DAYS} decision days from 2026-10-29 required, {len(days)} available')
    result = compare(days, limit)
    report = dict(amendment='S4', step='FRESH_CONFIRMATION', limit=limit, fresh5=result,
                  confirmed=passes(result, 'fresh'))
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show('fresh5', result)
    print(f'CONFIRMED: the correlation limit {limit} may join the live coin rule' if report['confirmed']
          else 'NOT CONFIRMED: the live coin rule stays')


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
