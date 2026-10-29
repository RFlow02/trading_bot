"""Selection amendment S2 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): downside directional efficiency veto.

python -B -s -m research.research_files.grid_v2_selection_s2 --train DATASET_20261019 --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, quantiles

from quote_engine.quote_files.adaptive_grid import grid_spacing
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import MIN_NOTIONAL_24H, MINUTES, TOP
from research.research_files.grid_v2_lab import market_cache
from research.research_files.grid_v2_selection_s1 import LIVE, day_scores

HOURS = 24
WORST_DAYS = 5
OUTCOMES = ('net', 'alpha', 'drawdown')


def downside(bars, minutes, end, sigma):
    """(DDE, drop, spacing) from the 25 hourly closes before bar `end`; DDE None when not qualified."""
    step = 60//minutes
    if end - 1 - HOURS*step < 0:
        return None, None, None
    closes = [bars[end - 1 - h*step].c for h in range(HOURS, -1, -1)]
    path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
    spacing = grid_spacing(LIVE, sigma)
    fall = max(0., closes[0] - closes[-1])
    if not path or spacing is None:
        return None, fall/closes[0], spacing
    return fall/path, fall/closes[0], spacing


def pair_days(task):
    dataset, row, interval = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    sigma = market_cache(bars, minutes)['sigma']
    index = {b.t: i for i, b in enumerate(bars)}
    rows = day_scores(bars, minutes)
    for t, row_day in rows.items():
        end = index[t]
        row_day['dde'], row_day['drop'], row_day['spacing'] = downside(bars, minutes, end, sigma[end - 1])
    return row['coin'], rows


def eligible_days(rows):
    """Per UTC day: the eligible pairs (rule 2 notional) as (coin, day row), days with >= TOP eligible only."""
    out = {}
    for day in sorted(set().union(*rows.values())):
        eligible = [(coin, v[day]) for coin, v in rows.items() if day in v and v[day]['notional'] >= MIN_NOTIONAL_24H]
        if len(eligible) >= TOP:
            out[day] = eligible
    return out


def threshold(days):
    """T: the 90th percentile of the qualified DDE over the eligible pair-days."""
    values = [d['dde'] for eligible in days.values() for _, d in eligible if d['dde'] is not None]
    return quantiles(values, n=10, method='inclusive')[-1]


def vetoed(d, t):
    return d['dde'] is None or d['dde'] > t and d['drop'] > 2*d['spacing']


def portfolio(picked):
    """Per-slot mean over TOP slots; an empty slot is cash (0 on every outcome)."""
    return {k: sum(d[k] for _, d in picked)/TOP for k in OUTCOMES}


def compare(days, t):
    base, s2, vetoes, changed, cash, missed = {}, {}, 0, [], 0, []
    for day, eligible in days.items():
        ranked = sorted(eligible, key=lambda e: -e[1]['cycles'])
        kept = [e for e in ranked if not vetoed(e[1], t)]
        vetoes += len(ranked) - len(kept)
        missed += [d['net'] for _, d in ranked if vetoed(d, t)]
        top_base, top_s2 = ranked[:TOP], kept[:TOP]
        cash += TOP - len(top_s2)
        base[day], s2[day] = portfolio(top_base), portfolio(top_s2)
        if [c for c, _ in top_base] != [c for c, _ in top_s2]:
            changed.append(day)
    worst = lambda series: mean(sorted(v['net'] for v in series.values())[:WORST_DAYS])
    summary = lambda series: dict({f'mean_{k}': mean(v[k] for v in series.values()) for k in OUTCOMES},
                                  worst_days_mean_net=worst(series))
    return dict(days=len(days), base=summary(base), s2=summary(s2), vetoes=vetoes, days_changed=len(changed),
                cash_slots=cash, vetoed_mean_next_day_net=mean(missed) if missed else None,
                changed_days_s2_better=sum(s2[d]['net'] > base[d]['net'] for d in changed),
                changed_days_s2_worse=sum(s2[d]['net'] < base[d]['net'] for d in changed))


def passes(result, *, full=True):
    """The four pre-registered conditions (full) or, for TRAIN 5m, S2's mean net >= BASE's."""
    base, s2 = result['base'], result['s2']
    if not full:
        return s2['mean_net'] >= base['mean_net']
    return (s2['mean_net'] > base['mean_net'] and s2['worst_days_mean_net'] > base['worst_days_mean_net']
            and s2['mean_alpha'] >= base['mean_alpha'] - .05
            and result['changed_days_s2_better'] > result['changed_days_s2_worse'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    with ProcessPoolExecutor(args.jobs) as pool:
        days = {interval: eligible_days(dict(pool.map(pair_days, [(args.train, row, interval) for row in universe])))
                for interval in ('15m', '5m')}
    t = threshold(days['15m'])
    report = dict(amendment='S2', step='TRAIN_SCREEN_EXPLORATORY', threshold=t,
                  train15=compare(days['15m'], t), train5=compare(days['5m'], t))
    report['passes'] = passes(report['train15']) and passes(report['train5'], full=False)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f'T (p90 of hourly DDE, TRAIN 15m) = {t:.4f}')
    for name in ('train15', 'train5'):
        r = report[name]
        print(f"{name.upper()} ({r['days']} days) vetoes {r['vetoes']} days changed {r['days_changed']} cash slots "
              f"{r['cash_slots']} | changed days S2 better/worse {r['changed_days_s2_better']}/"
              f"{r['changed_days_s2_worse']} | vetoed pairs next-day net {r['vetoed_mean_next_day_net']}")
        for rule in ('base', 's2'):
            s = r[rule]
            print(f"  {rule:4} net {s['mean_net']:+.3f} alpha {s['mean_alpha']:+.3f} drawdown {s['mean_drawdown']:.3f} "
                  f"worst {WORST_DAYS} days {s['worst_days_mean_net']:+.3f}")
    print('SCREEN PASSED (exploratory): forward confirmation pending' if report['passes']
          else 'SCREEN FAILED: the live coin rule stays')


if __name__ == '__main__':
    main()
