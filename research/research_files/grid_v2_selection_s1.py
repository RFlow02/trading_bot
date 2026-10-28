"""Selection amendment S1 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): rank pairs by the trailing total result.

python -B -s -m research.research_files.grid_v2_selection_s1 --train DATASET_20261019 --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES, TOP, metrics
from research.research_files.grid_v2_lab import market_cache, run_g2, trailing_notional, warmup_bars

LIVE = G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=.25)
TRAILING_DAYS = 3
SCORES = ('cycles', 'total', 'total_dd')
VARIANTS = ('total', 'total_dd')


def pair_days(task):
    dataset, row, interval = task
    return row['coin'], day_scores(load_bars(dataset, row['pair_index'], interval), MINUTES[interval])


def day_scores(bars, minutes, config=LIVE, curves=False):
    """Per UTC day boundary: notional, the three trailing scores and the next-day outcome of `config`; with
    `curves`, also the next-day equity by bar time."""
    span = round(1440/minutes)
    cache = market_cache(bars, minutes)
    out = {}
    for end in range(warmup_bars(minutes) + TRAILING_DAYS*span, len(bars) - span + 1):
        if bars[end].t % DAY_MS:
            continue
        start = end - TRAILING_DAYS*span
        past = run_g2(bars[:end], minutes, config, trade_from=start, cache=cache)
        trail = metrics(bars, past, start, end, config.start_base)
        following = run_g2(bars[:end + span], minutes, config, trade_from=end, cache=cache)
        nxt = metrics(bars, following, end, end + span, config.start_base)
        if trail is None or nxt is None:
            continue
        out[bars[end].t] = dict(notional=trailing_notional(bars, minutes, end), cycles=past['realized']/TRAILING_DAYS,
                                total=trail['net'], total_dd=trail['net'] - trail['drawdown'],
                                net=nxt['net'], alpha=nxt['alpha'], drawdown=nxt['drawdown'])
        if curves:
            out[bars[end].t]['curve'] = {bars[i].t: following['curve'][i] for i in range(end, end + span)
                                         if following['curve'][i] is not None}
    return out


def rank_days(rows):
    """Per day with >= TOP eligible pairs: the next-day mean outcome of each rule's top TOP and of all eligible."""
    days = sorted(set().union(*rows.values()))
    out = {}
    for day in days:
        eligible = [v[day] for v in rows.values() if day in v and v[day]['notional'] >= MIN_NOTIONAL_24H]
        if len(eligible) < TOP:
            continue
        outcome = lambda picked: {k: mean(d[k] for d in picked) for k in ('net', 'alpha', 'drawdown')}
        out[day] = {key: outcome(sorted(eligible, key=lambda d: -d[key])[:TOP]) for key in SCORES + ('notional',)}
        out[day]['all'] = outcome(eligible)
    return out


def summarize_rules(days):
    rules = SCORES + ('notional', 'all')
    table = {rule: {f'mean_{k}': mean(d[rule][k] for d in days.values()) if days else None
                    for k in ('net', 'alpha', 'drawdown')} for rule in rules}
    for rule in VARIANTS:
        diffs = [d[rule]['net'] - d['cycles']['net'] for d in days.values()]
        table[rule]['days_net_better_than_cycles'] = sum(x > 0 for x in diffs)
        table[rule]['days_net_worse_than_cycles'] = sum(x < 0 for x in diffs)
    return dict(days=len(days), rules=table)


def screen(train15, train5):
    """The pre-registered S1 screen: the passing variant with the higher TRAIN 15m mean net, else None."""
    base15, base5 = train15['rules']['cycles'], train5['rules']['cycles']
    passing = []
    for rule in VARIANTS:
        r15, r5 = train15['rules'][rule], train5['rules'][rule]
        if (r15['mean_net'] > base15['mean_net'] and r15['mean_alpha'] >= base15['mean_alpha'] - .05
                and r15['days_net_better_than_cycles'] > r15['days_net_worse_than_cycles']
                and r5['mean_net'] > base5['mean_net']):
            passing.append((r15['mean_net'], rule))
    return max(passing)[1] if passing else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    report = dict(amendment='S1', step='TRAIN_SCREEN')
    with ProcessPoolExecutor(args.jobs) as pool:
        for interval in ('15m', '5m'):
            rows = dict(pool.map(pair_days, [(args.train, row, interval) for row in universe]))
            report[f'train{interval[:-1]}'] = summarize_rules(rank_days(rows))
    report['chosen'] = screen(report['train15'], report['train5'])
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for name in ('train15', 'train5'):
        print(f"{name.upper()} ({report[name]['days']} days)")
        for rule, r in report[name]['rules'].items():
            extra = (f" | days better/worse than cycles {r['days_net_better_than_cycles']}/"
                     f"{r['days_net_worse_than_cycles']}" if rule in VARIANTS else '')
            print(f"  {rule:9} next-day net {r['mean_net']:+.3f} alpha {r['mean_alpha']:+.3f} "
                  f"drawdown {r['mean_drawdown']:.3f}{extra}")
    print(f"SCREEN PASSED by {report['chosen']}: forward confirmation pending" if report['chosen']
          else 'SCREEN FAILED: the live coin rule stays')


if __name__ == '__main__':
    main()
