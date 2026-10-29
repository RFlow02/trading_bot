"""Search M2 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): the highest mean daily net among M1's candidates with a
fraction of the capital in the grid (the rest in USDC), provided no 14 days lose more than 10% and it beats holding
the same coins with the same fraction. TRAIN chooses, fresh days decide.

train: python -E -s -B -m research.research_files.grid_v2_search_m2 train --train DATASET_20261019 --output OUT.json
fresh: python -E -s -B -m research.research_files.grid_v2_search_m2 fresh --search OUT.json --fresh SPOT \
           --train-universe DATASET_20261019/universe.json --output OUT2.json
"""
import argparse
import json
import math
from pathlib import Path
from statistics import mean

from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_search_m1 import (
    CONFIGS, LIVE, LIVE_TOP, THROUGHS, TOPS, collect, key, portfolio, stats,
)
from research.research_files.grid_v2_verdict_v2 import DAYS as FRESH_DAYS, FIRST_DAY_MS as FRESH_FIRST_DAY_MS

FRACTIONS = (.25, 1/3, .5, .75, 1.)
WINDOW_DAYS = 14
MAX_LOSS_PCT = -10.


def name(config, top, fraction):
    return f'{config.name}|top{top}|f{fraction:.2f}'


def worst_window(daily, days=WINDOW_DAYS):
    """The worst compounded net (%) over any `days` consecutive days; the whole series when it is shorter."""
    total = lambda part: 100*(math.prod(1 + d/100 for d in part) - 1)
    if len(daily) <= days:
        return total(daily)
    return min(total(daily[i:i + days]) for i in range(len(daily) - days + 1))


def evaluate(rows, days=None):
    """Every (config, top, fraction): stats and worst 14 days at through 0, mean daily net at 5 bp, and the hold of
    the same coins with the same fraction."""
    keys = tuple(key(c, th) for c in CONFIGS for th in THROUGHS)
    out = {}
    for top in TOPS:
        series = portfolio(rows, top, keys, days)
        for c in CONFIGS:
            for f in FRACTIONS:
                daily = [f*x for x in series[key(c, 0.)]]
                out[name(c, top, f)] = dict(stats(daily), worst_14_days=worst_window(daily),
                                            mean_daily_through5=f*mean(series[key(c, 5.)]),
                                            hold_mean_daily=f*mean(series['hold']), config=c.name, top=top,
                                            fraction=f)
    return out


def eligible(train15, train5):
    """No 14 days below -10% on TRAIN 15m nor over the 12 TRAIN 5m days; beats the hold of its coins on both;
    positive at 5 bp through-fill on 15m."""
    return (train15['worst_14_days'] >= MAX_LOSS_PCT and train5['worst_14_days'] >= MAX_LOSS_PCT
            and train15['mean_daily_through5'] > 0 and train15['mean_daily'] > train15['hold_mean_daily']
            and train5['mean_daily'] > train5['hold_mean_daily'])


def choose(train15, train5):
    order = list(train15)
    best = [(-train15[n]['mean_daily'], order.index(n), n) for n in order if eligible(train15[n], train5[n])]
    return min(best)[2] if best else None


def confirmed(chosen, live):
    """Fresh: mean daily net > 0, > the hold of its coins, > the live policy's, and no 14 days below -10%."""
    return (chosen['mean_daily'] > 0 and chosen['mean_daily'] > chosen['hold_mean_daily']
            and chosen['mean_daily'] > live['mean_daily'] and chosen['worst_14_days'] >= MAX_LOSS_PCT)


def show(label, s):
    print(f"{label:62} daily {s['mean_daily']:+.3f}% (t5 {s['mean_daily_through5']:+.3f}, hold "
          f"{s['hold_mean_daily']:+.3f}) total {s['total']:+.1f}% worst 14 d {s['worst_14_days']:+.1f}% "
          f"dd {s['max_drawdown']:.1f}% worst day {s['worst_day']:+.2f}%")


def train(args):
    report = dict(search='M2', step='TRAIN_CHOICE', candidates=len(CONFIGS)*len(TOPS)*len(FRACTIONS))
    for interval in ('15m', '5m'):
        report[interval] = evaluate(collect(args.train, interval, CONFIGS, None, args.jobs))
    report['chosen'] = choose(report['15m'], report['5m'])
    report['live'] = name(LIVE, LIVE_TOP, 1.)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    ok = [n for n in report['15m'] if eligible(report['15m'][n], report['5m'][n])]
    for n in sorted(ok, key=lambda n: -report['15m'][n]['mean_daily'])[:10]:
        show(n, report['15m'][n])
    show('LIVE ' + report['live'], report['15m'][report['live']])
    print(f"eligible {len(ok)} of {report['candidates']}; CHOSEN", report['chosen'] or 'NONE')


def fresh(args):
    chosen = json.loads(args.search.read_bytes())['chosen']
    if chosen is None:
        raise SystemExit('the search chose nothing: nothing to confirm')
    universe = json.loads((args.fresh/'universe.json').read_bytes())
    if [r['coin'] for r in universe] != [r['coin'] for r in json.loads(args.train_universe.read_bytes())]:
        raise SystemExit('not decisive: the spot universe is not the TRAIN universe')
    if json.loads((args.fresh/'manifest.json').read_bytes())['summary']['end_ms'] < FRESH_FIRST_DAY_MS + FRESH_DAYS*DAY_MS:
        raise SystemExit('not decisive: the spot dataset ends before 2026-11-16 00:00 UTC')
    days = [FRESH_FIRST_DAY_MS + k*DAY_MS for k in range(FRESH_DAYS)]
    report = evaluate(collect(args.fresh, '15m', CONFIGS, set(days), args.jobs), days)
    best, live = report[chosen], report[name(LIVE, LIVE_TOP, 1.)]
    out = dict(search='M2', step='FRESH_DECISIVE', chosen=chosen, chosen_result=best, live_result=live,
               confirmed=confirmed(best, live), all=report)
    args.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    show('CHOSEN ' + chosen, best)
    show('LIVE', live)
    print('M2 CONFIRMED' if out['confirmed'] else 'M2 NOT CONFIRMED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('train')
    first.add_argument('--train', type=Path, required=True)
    second = sub.add_parser('fresh')
    second.add_argument('--search', type=Path, required=True)
    second.add_argument('--fresh', type=Path, required=True)
    second.add_argument('--train-universe', type=Path, required=True)
    for p in (first, second):
        p.add_argument('--output', type=Path, required=True)
        p.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    (train if args.command == 'train' else fresh)(args)


if __name__ == '__main__':
    main()
