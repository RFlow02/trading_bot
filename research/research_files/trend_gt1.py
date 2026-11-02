"""Grid + trend GT1 (docs/TREND_T1/PHASE2_PREREGISTRATION.md): half the live G2 grid and half the trend sleeve T1,
against half the grid and half cash. Research only: no order, no account.

screen: python -E -s -B -m research.research_files.trend_gt1 screen --train DATASET_20261019 --daily DAILY_PERP --output OUT.json
fresh:  python -E -s -B -m research.research_files.trend_gt1 fresh --fresh SPOT --daily DAILY_PERP_AFTER_11_16 \
            --train-universe DATASET_20261019/universe.json --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
from statistics import correlation

from research.research_files import trend_t1
from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_hedge_h1 import pair_days, rank_days
from research.research_files.grid_v2_verdict_v1 import LIVE
from research.research_files.grid_v2_verdict_v2 import DAYS, FIRST_DAY_MS, INTERVAL, steadiness, steady

GRID_SHARE = .5


def grid_days(dataset, jobs=6):
    """Every UTC day of the dataset that the live rule ranks -> the live G2 net (%), or None without 3 pairs."""
    universe = json.loads((Path(dataset)/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        tasks = [(Path(dataset), row, INTERVAL, None, None, LIVE) for row in universe]
        days = rank_days(dict(pool.map(pair_days, tasks)))
    return {day: entry['live']['net'] if 'live' in entry else None for day, entry in days.items()}


def trend_days(daily):
    """T1 as registered on its whole window -> day -> its daily net (%)."""
    market = trend_t1.load(daily)
    days = trend_t1.window(market)
    return dict(zip(days, (100*r for r in trend_t1.simulate(market, days)['returns'])))


def combine(grid, trend, days):
    """Per day the grid g (cash when None), T1 t, GT1 P and the control Q; every day must have a T1 net."""
    missing = [day for day in days if day not in trend]
    if missing:
        raise ValueError(f'T1 has no net for {len(missing)} of the days: collect daily perp data past them')
    g = [grid.get(day) or 0. for day in days]
    t = [trend[day] for day in days]
    return dict(g=g, t=t, P=[GRID_SHARE*a + (1 - GRID_SHARE)*b for a, b in zip(g, t)], Q=[GRID_SHARE*a for a in g],
                cash_days=sum(grid.get(day) is None for day in days))


def judge(series):
    p, q = steadiness(series['P']), steadiness(series['Q'])
    checks = dict(adds_return=p['total'] > q['total'], adds_no_drawdown=p['max_drawdown'] <= q['max_drawdown'])
    return dict(improves=all(checks.values()), checks=checks)


def describe(series, days):
    curves = {name: steadiness(series[name], series['cash_days'] if name != 't' else 0) for name in ('P', 'Q', 'g', 't')}
    for curve in curves.values():
        curve.pop('blocks')
    lost = [t for g, t in zip(series['g'], series['t']) if g < 0]
    windows = [series['P'][i:i + DAYS] for i in range(len(days) - DAYS + 1)]
    return dict(curves=curves, correlation_g_t=correlation(series['g'], series['t']),
                t1_on_grid_losing_days=dict(days=len(lost), sum=sum(lost)),
                v2_bar_on_P=dict(windows=len(windows), steady=sum(steady(steadiness(w)) for w in windows)),
                series={name: series[name] for name in ('g', 't', 'P', 'Q')})


def run(grid, trend, days):
    series = combine(grid, trend, days)
    return dict(first_day_ms=days[0], days=len(days), **judge(series), **describe(series, days))


def sha(path):
    return hashlib.sha256((Path(path)/'manifest.json').read_bytes()).hexdigest()


def check_fresh(spot, daily, universe, train_universe):
    """Decisive only on the V2 spot dataset (TRAIN universe, past 11-16) and daily perp data collected after it."""
    spot_end = json.loads((Path(spot)/'manifest.json').read_bytes())['summary']['end_ms']
    daily_end = json.loads((Path(daily)/'manifest.json').read_bytes())['summary']['end_ms']
    problems = []
    if [r['coin'] for r in universe] != [r['coin'] for r in train_universe]:
        problems.append('the spot universe is not the TRAIN universe')
    if spot_end < FIRST_DAY_MS + DAYS*DAY_MS:
        problems.append('the spot dataset ends before 2026-11-16 00:00 UTC')
    if daily_end < FIRST_DAY_MS + DAYS*DAY_MS:
        problems.append('the daily perp dataset ends before 2026-11-16 00:00 UTC')
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='step', required=True)
    screen = sub.add_parser('screen')
    screen.add_argument('--train', type=Path, required=True)
    fresh = sub.add_parser('fresh')
    fresh.add_argument('--fresh', type=Path, required=True)
    fresh.add_argument('--train-universe', type=Path, required=True)
    for step in (screen, fresh):
        step.add_argument('--daily', type=Path, required=True)
        step.add_argument('--output', type=Path, required=True)
        step.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    spot = args.train if args.step == 'screen' else args.fresh
    if args.step == 'fresh':
        problems = check_fresh(spot, args.daily, json.loads((spot/'universe.json').read_bytes()),
                               json.loads(args.train_universe.read_bytes()))
        if problems:
            raise SystemExit('not decisive: ' + '; '.join(problems))
    grid = grid_days(spot, args.jobs)
    days = sorted(grid) if args.step == 'screen' else [FIRST_DAY_MS + k*DAY_MS for k in range(DAYS)]
    result = dict(amendment='GT1', step='TRAIN_SCREEN' if args.step == 'screen' else 'FRESH_DECISIVE', live=LIVE.name,
                  grid_share=GRID_SHARE, spot=spot.name, spot_manifest_sha256=sha(spot), daily=args.daily.name,
                  daily_manifest_sha256=sha(args.daily), **run(grid, trend_days(args.daily), days))
    args.output.write_text(json.dumps(result, indent=1), encoding='utf-8')
    for name, curve in result['curves'].items():
        print(f"{name}: total {curve['total']:+.2f}% worst day {curve['worst_day']:+.2f}% drawdown "
              f"{curve['max_drawdown']:.2f}% positive days {curve['positive_days']}/{curve['days']}")
    print(f"correlation g/t {result['correlation_g_t']:+.3f}; checks {result['checks']}")
    print(f"GT1 {result['step']}: " + ('T1 improves the grid' if result['improves'] else 'T1 does NOT improve the grid'))


if __name__ == '__main__':
    main()
