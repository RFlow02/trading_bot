"""Selection amendment S3 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): directional efficiency veto in rises
(UP) or in either direction (BOTH), before the cycles ranking.

screen:  python -B -s -m research.research_files.grid_v2_selection_s3 screen --train DATASET_20261019 --output OUT.json
confirm: python -B -s -m research.research_files.grid_v2_selection_s3 confirm --screen OUT.json --fresh ARCHIVE_DATASET --output OUT2.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, quantiles

from quote_engine.quote_files.adaptive_grid import G2Config, grid_spacing
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import MINUTES, TOP
from research.research_files.grid_v2_lab import market_cache
from research.research_files.grid_v2_selection_s1 import day_scores
from research.research_files.grid_v2_selection_s2 import HOURS, OUTCOMES, WORST_DAYS, eligible_days, portfolio

LIVE = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=0.)
RULES = ('UP', 'BOTH')
FRESH_FIRST_DAY_MS = 1_793_232_000_000      # 2026-10-29 00:00 UTC, after this pre-registration was committed
FRESH_MIN_DAYS = 6


def directional(bars, minutes, end, sigma):
    """(efficiency, move) per rule from the 25 hourly closes before bar `end`, and the live spacing at end - 1.
    UP: max(0, rise)/path and the rise; BOTH: |change|/path and |change|; efficiency None when not qualified."""
    step = 60//minutes
    spacing = grid_spacing(LIVE, sigma)
    if end - 1 - HOURS*step < 0:
        return dict(UP=(None, None), BOTH=(None, None)), spacing
    closes = [bars[end - 1 - h*step].c for h in range(HOURS, -1, -1)]
    path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
    change = closes[-1] - closes[0]
    moves = dict(UP=max(0., change), BOTH=abs(change))
    qualified = path and spacing is not None
    return {rule: (move/path if qualified else None, move/closes[0]) for rule, move in moves.items()}, spacing


def pair_days(task):
    dataset, row, interval = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    sigma = market_cache(bars, minutes)['sigma']
    index = {b.t: i for i, b in enumerate(bars)}
    rows = day_scores(bars, minutes, LIVE)
    for t, day in rows.items():
        end = index[t]
        day['directional'], day['spacing'] = directional(bars, minutes, end, sigma[end - 1])
    return row['coin'], rows


def threshold(days, rule):
    """T: the 90th percentile of the qualified efficiency over the eligible pair-days."""
    values = [d['directional'][rule][0] for eligible in days.values() for _, d in eligible
              if d['directional'][rule][0] is not None]
    return quantiles(values, n=10, method='inclusive')[-1]


def vetoed(d, rule, t):
    efficiency, move = d['directional'][rule]
    return efficiency is None or efficiency > t and move > 2*d['spacing']


def compare(days, rule, t):
    base, s3, vetoes, changed, cash, missed = {}, {}, 0, [], 0, []
    for day, eligible in days.items():
        ranked = sorted(eligible, key=lambda e: -e[1]['cycles'])
        kept = [e for e in ranked if not vetoed(e[1], rule, t)]
        vetoes += len(ranked) - len(kept)
        missed += [d['net'] for _, d in ranked if vetoed(d, rule, t)]
        top_base, top_s3 = ranked[:TOP], kept[:TOP]
        cash += TOP - len(top_s3)
        base[day], s3[day] = portfolio(top_base), portfolio(top_s3)
        if [c for c, _ in top_base] != [c for c, _ in top_s3]:
            changed.append(day)
    worst = lambda series: mean(sorted(v['net'] for v in series.values())[:WORST_DAYS])
    summary = lambda series: dict({f'mean_{k}': mean(v[k] for v in series.values()) for k in OUTCOMES},
                                  worst_days_mean_net=worst(series))
    return dict(days=len(days), base=summary(base), s3=summary(s3), vetoes=vetoes, days_changed=len(changed),
                cash_slots=cash, vetoed_mean_next_day_net=mean(missed) if missed else None,
                changed_days_s3_better=sum(s3[d]['net'] > base[d]['net'] for d in changed),
                changed_days_s3_worse=sum(s3[d]['net'] < base[d]['net'] for d in changed))


def passes(result, *, full=True, worst=True):
    """The S2 conditions: full (TRAIN 15m), net only (TRAIN 5m), or full without the worst days (fresh)."""
    base, s3 = result['base'], result['s3']
    if not full:
        return s3['mean_net'] >= base['mean_net']
    return (s3['mean_net'] > base['mean_net'] and s3['mean_alpha'] >= base['mean_alpha'] - .05
            and (not worst or s3['worst_days_mean_net'] > base['worst_days_mean_net'])
            and result['changed_days_s3_better'] > result['changed_days_s3_worse'])


def choose(report):
    """The passing rule with the higher TRAIN 15m mean alpha, else None."""
    passing = [(report[rule]['train15']['s3']['mean_alpha'], rule) for rule in RULES
               if passes(report[rule]['train15']) and passes(report[rule]['train5'], full=False)]
    return max(passing)[1] if passing else None


def collect(dataset, intervals, jobs):
    universe = json.loads((dataset/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        return {interval: eligible_days(dict(pool.map(pair_days, [(dataset, row, interval) for row in universe])))
                for interval in intervals}


def show(name, r):
    print(f"  {name.upper()} ({r['days']} days) vetoes {r['vetoes']} days changed {r['days_changed']} cash slots "
          f"{r['cash_slots']} | changed days S3 better/worse {r['changed_days_s3_better']}/{r['changed_days_s3_worse']}"
          f" | vetoed pairs next-day net {r['vetoed_mean_next_day_net']}")
    for key in ('base', 's3'):
        s = r[key]
        print(f"    {key:4} net {s['mean_net']:+.3f} alpha {s['mean_alpha']:+.3f} drawdown {s['mean_drawdown']:.3f} "
              f"worst {WORST_DAYS} days {s['worst_days_mean_net']:+.3f}")


def screen(args):
    days = collect(args.train, ('15m', '5m'), args.jobs)
    report = dict(amendment='S3', step='TRAIN_SCREEN_EXPLORATORY', live=LIVE.name)
    for rule in RULES:
        t = threshold(days['15m'], rule)
        report[rule] = dict(threshold=t, train15=compare(days['15m'], rule, t), train5=compare(days['5m'], rule, t))
    report['chosen'] = choose(report)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for rule in RULES:
        print(f"{rule}: T (p90 of hourly efficiency, TRAIN 15m) = {report[rule]['threshold']:.4f}")
        for name in ('train15', 'train5'):
            show(name, report[rule][name])
    print(f"SCREEN PASSED by {report['chosen']}: fresh confirmation pending" if report['chosen']
          else 'SCREEN FAILED: the live coin rule stays')


def confirm(args):
    screened = json.loads(args.screen.read_bytes())
    rule = screened['chosen']
    if rule is None:
        raise SystemExit('the screen chose no rule: nothing to confirm')
    days = {d: v for d, v in collect(args.fresh, ('5m',), args.jobs)['5m'].items() if d >= FRESH_FIRST_DAY_MS}
    if len(days) < FRESH_MIN_DAYS:
        raise SystemExit(f'{FRESH_MIN_DAYS} decision days from 2026-10-29 required, {len(days)} available')
    result = compare(days, rule, screened[rule]['threshold'])
    report = dict(amendment='S3', step='FRESH_CONFIRMATION', rule=rule, threshold=screened[rule]['threshold'],
                  fresh5=result, confirmed=passes(result, worst=False))
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show('fresh5', result)
    print(f'CONFIRMED: the {rule} veto may join the live coin rule' if report['confirmed']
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
