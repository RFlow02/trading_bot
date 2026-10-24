"""The pre-registered G2 experiment (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): rules 1-3, in order.

python -E -s -B -m research.research_files.grid_v2_experiment --train DATASET_20261019 --forward DATASET_FORWARD --output OUT.json
"""
import argparse
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
import math
from pathlib import Path
from statistics import mean, median

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_analysis import sign_test
from research.research_files.grid_strategy_lab import CAPITAL, load_bars, run_user_bands, summarize
from research.research_files.grid_v2_lab import (
    market_cache, run_g2, selection_score, trailing_notional, warmup_bars,
)

MINUTES = {'5m': 5, '15m': 15}
VARIANTS = tuple(G2Config(anchor=a, k=k, levels=n, asks=m, inventory_cap=c, start_base=b)
                 for a, k, n, m, c, b in product(('KAMA_MIN', 'CLOSE'), (.5, 1., 2.), (3, 6), ('LOT_TP', 'ANCHOR'),
                                                 (.5, 1.), (0., .5)))
DAY_MS = 86_400_000
MIN_NOTIONAL_24H = 200_000.
TOP = 3


def metrics(bars, result, start, end, base_fraction):
    m = summarize(bars, result, start, end, base_fraction)
    if m is None:
        return None
    days = (bars[end - 1].t - bars[start].t)/DAY_MS
    last = max(i for i in range(start, end) if result['curve'][i] is not None)
    total = result['curve'][last] - CAPITAL
    return dict(alpha=m['alpha_vs_average_exposure_pct'], net=m['return_pct'], drawdown=m['max_drawdown_pct'],
                exposure=m['average_exposure'], round_trips_per_day=result['cycles']/days if days and result['cycles'] is not None else None,
                realized_pct=None if result.get('realized') is None else 100*result['realized']/CAPITAL,
                unrealized_pct=None if result.get('realized') is None else 100*(total - result['realized'])/CAPITAL,
                bid_replacements_per_day=None if result.get('bid_replacements') is None or not days
                else result['bid_replacements']/days)


def evaluate_pair(task):
    """All variants and U1 on one pair, one window, the given through values."""
    dataset, row, interval, start_ms, throughs, configs, *rest = task
    min_hours = rest[0] if rest else 24            # shorter only for an explicitly descriptive window
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    start = max(warmup_bars(minutes), bisect_left([b.t for b in bars], start_ms))
    if len(bars) - start < round(min_hours*60/minutes):
        return row['coin'], None
    cache = market_cache(bars, minutes)
    out = {}
    for through in throughs:
        for config in configs:
            result = run_g2(bars, minutes, config, through_bps=through, trade_from=start, cache=cache)
            out[(config.name, through)] = metrics(bars, result, start, len(bars), config.start_base)
        u1 = run_user_bands(bars, minutes, through_bps=through, trade_from=start)
        out[('U1', through)] = metrics(bars, u1, start, len(bars), 0.)
    return row['coin'], {f'{name}@{through}': value for (name, through), value in out.items()}


def run_tasks(tasks, jobs):
    with ProcessPoolExecutor(jobs) as pool:
        return dict(pool.map(evaluate_pair, tasks))


def column(results, key, field='alpha'):
    return [r[key][field] for r in results.values() if r and r.get(key) and r[key][field] is not None]


def summary(results, key):
    alpha = column(results, key)
    if not alpha:
        return None
    rt = column(results, key, 'round_trips_per_day')
    return dict(pairs=len(alpha), median_alpha=median(alpha), mean_alpha=mean(alpha),
                positive_share=sum(a > 0 for a in alpha)/len(alpha), median_round_trips_per_day=median(rt) if rt else None,
                median_net=median(column(results, key, 'net')), median_drawdown=median(column(results, key, 'drawdown')),
                median_exposure=median(column(results, key, 'exposure')),
                median_realized=median(column(results, key, 'realized_pct') or [0.]),
                median_unrealized=median(column(results, key, 'unrealized_pct') or [0.]))


def paired(results, a, b):
    diffs = [r[a]['alpha'] - r[b]['alpha'] for r in results.values() if r and r.get(a) and r.get(b)]
    if not diffs:
        return None
    wins = sum(d > 0 for d in diffs)
    return dict(n=len(diffs), median_diff=median(diffs), a_better_share=wins/len(diffs), sign_test_p=sign_test(wins, len(diffs)))


def rule1(train):
    rows = []
    for config in VARIANTS:
        s0, s5 = summary(train, f'{config.name}@0.0'), summary(train, f'{config.name}@5.0')
        if s0 is None or s5 is None:
            continue
        eligible = s0['median_round_trips_per_day'] >= 1 and s5['median_alpha'] > 0
        rows.append(dict(variant=config.name, eligible=eligible, through0=s0, through5=s5,
                         order=(-s0['median_alpha'], config.levels, config.k)))
    rows.sort(key=lambda r: r['order'])
    chosen = next((r for r in rows if r['eligible']), None)
    for r in rows:
        r.pop('order')
    return chosen, rows


def day_rows(dataset, universe, interval, config):
    """Rule 2 inputs: per pair, per day boundary, trailing notional, trailing score and next-day alpha."""
    minutes, span = MINUTES[interval], round(1440/MINUTES[interval])
    out = {}
    for row in universe:
        bars = load_bars(dataset, row['pair_index'], interval)
        times, cache = [b.t for b in bars], market_cache(bars, minutes)
        out[row['coin']] = {}
        for end in range(warmup_bars(minutes) + 3*span, len(bars) - span + 1):
            if times[end] % DAY_MS:
                continue                            # UTC day boundaries: the same days for every pair
            day = times[end]
            score = selection_score(bars, minutes, config, end, cache=cache)
            result = run_g2(bars[:end + span], minutes, config, trade_from=end, cache=cache)
            m = metrics(bars, result, end, end + span, config.start_base)
            out[row['coin']][day] = dict(notional=trailing_notional(bars, minutes, end), score=score,
                                         alpha=None if m is None else m['alpha'])
    return out


def rule2(rows):
    days = sorted(set.intersection(*(set(v) for v in rows.values() if v)))
    by_rule = dict(score=[], volume=[], all=[])
    for day in days:
        eligible = [(c, v[day]) for c, v in rows.items() if day in v and v[day]['notional'] >= MIN_NOTIONAL_24H
                    and v[day]['score'] is not None and v[day]['alpha'] is not None]
        if len(eligible) < TOP:
            continue
        pick = lambda key: [d['alpha'] for _, d in sorted(eligible, key=lambda e: -e[1][key])[:TOP]]
        by_rule['score'].append(mean(pick('score')))
        by_rule['volume'].append(mean(pick('notional')))
        by_rule['all'].append(mean(d['alpha'] for _, d in eligible))
    result = {k: dict(days=len(v), mean_next_day_alpha=mean(v) if v else None) for k, v in by_rule.items()}
    result['adopt_score_rule'] = bool(by_rule['score']) and mean(by_rule['score']) > mean(by_rule['volume'])
    return result


def select_at(dataset, universe, interval, config, split_ms, rule):
    minutes = MINUTES[interval]
    ranked = []
    for row in universe:
        bars = load_bars(dataset, row['pair_index'], interval)
        end = bisect_left([b.t for b in bars], split_ms)
        notional = trailing_notional(bars, minutes, end)
        if notional < MIN_NOTIONAL_24H:
            continue
        score = selection_score(bars, minutes, config, end) if rule == 'score' else notional
        if score is not None:
            ranked.append((score, row['coin']))
    return [coin for _, coin in sorted(ranked, reverse=True)[:TOP]]


def forward_days(dataset, universe, split_ms):
    bars = load_bars(dataset, universe[0]['pair_index'], '5m')
    return (bars[-1].t - split_ms)/DAY_MS


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--forward', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=8)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    split_ms = json.loads((args.train/'manifest.json').read_bytes())['summary']['end_ms']
    report = dict(preregistration='docs/GRID_V2_ECONOMICS/PREREGISTRATION.md', split_ms=split_ms, variants=len(VARIANTS))

    # Rule 1: choose on TRAIN 5m (all pairs), through 0 and 5 bp.
    train = run_tasks([(args.train, row, '5m', 0, (0., 5.), VARIANTS) for row in universe], args.jobs)
    chosen, table = rule1(train)
    report['rule1'] = dict(chosen=chosen, u1_train=dict(through0=summary(train, 'U1@0.0'), through5=summary(train, 'U1@5.0')),
                           top10=table[:10], eligible=sum(r['eligible'] for r in table))
    if chosen is None:
        report['verdict'] = 'NO_ELIGIBLE_VARIANT_ON_TRAIN'
        args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
        print(json.dumps(report['rule1'], indent=1)[:3000])
        return
    config = next(c for c in VARIANTS if c.name == chosen['variant'])
    # Secondary, descriptive: the chosen variant and U1 on TRAIN 15m (52 days).
    train15 = run_tasks([(args.train, row, '15m', 0, (0., 5.), (config,)) for row in universe], args.jobs)
    report['train_15m'] = {k: summary(train15, k) for k in (f'{config.name}@0.0', f'{config.name}@5.0', 'U1@0.0', 'U1@5.0')}

    # Rule 2: selection on TRAIN 5m with the chosen variant.
    report['rule2'] = rule2(day_rows(args.train, universe, '5m', config))
    rule = 'score' if report['rule2']['adopt_score_rule'] else 'volume'

    # Rule 3: FORWARD HOLDOUT, once.
    forward = run_tasks([(args.forward, row, '5m', split_ms, (0., 5., 20.), (config,)) for row in universe], args.jobs)
    verdict = {}
    for through in (0., 5., 20.):
        g, u = f'{config.name}@{through}', f'U1@{through}'
        verdict[str(through)] = dict(g2=summary(forward, g), u1=summary(forward, u), g2_vs_u1=paired(forward, g, u))
    passed = all(verdict[t]['g2']['median_alpha'] > 0 and verdict[t]['g2_vs_u1']['a_better_share'] > .5
                 for t in ('0.0', '5.0'))
    selected = select_at(args.forward, universe, '5m', config, split_ms, rule)
    by_volume = select_at(args.forward, universe, '5m', config, split_ms, 'volume')
    portfolio = dict(rule=rule, selected=selected, volume_top=by_volume,
                     g2_selected=[forward[c][f'{config.name}@0.0'] for c in selected if forward.get(c)],
                     u1_volume_top=[forward[c]['U1@0.0'] for c in by_volume if forward.get(c)])
    report.update(forward=verdict, portfolio=portfolio, verdict='PASS' if passed else 'FAIL',
                  forward_days=forward_days(args.forward, universe, split_ms), per_pair_forward={c: {k: v for k, v in r.items()} for c, r in forward.items() if r})
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    print(json.dumps(dict(chosen=chosen['variant'], rule1_through0=chosen['through0'], rule2=report['rule2'],
                          forward={t: dict(g2=v['g2'], u1=v['u1'], paired=v['g2_vs_u1']) for t, v in verdict.items()},
                          portfolio={k: v for k, v in portfolio.items()}, verdict=report['verdict']), indent=1, default=str))


if __name__ == '__main__':
    main()
