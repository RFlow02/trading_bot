"""Descriptive capacity analysis: live G2 next-day outcomes by liquidity floor (TRAIN 15m and 5m). Decides nothing.

python -B -s -m research.research_files.grid_v2_capacity --train DATASET_20261019 --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, median

from research.research_files.grid_v2_experiment import TOP
from research.research_files.grid_v2_selection_s1 import pair_days

FLOORS = (2e5, 1e6, 2e6, 5e6, 10e6)
OUTCOMES = ('net', 'alpha', 'drawdown')


def by_floor(rows, floor):
    """All pair-days with trailing 24 h notional >= floor, and per day the top TOP of them by the cycles score."""
    pair_days_ = [v[d] for v in rows.values() for d in v if v[d]['notional'] >= floor]
    if not pair_days_:
        return None
    tops, pairs = [], set()
    for day in sorted(set().union(*rows.values())):
        eligible = sorted(((c, v[day]) for c, v in rows.items() if day in v and v[day]['notional'] >= floor),
                          key=lambda e: -e[1]['cycles'])
        pairs |= {c for c, _ in eligible}
        if eligible:
            top = [d for _, d in eligible[:TOP]]
            tops.append({k: mean(d[k] for d in top) for k in OUTCOMES})
    return dict(pair_days=len(pair_days_), pairs=len(pairs), days_with_pairs=len(tops),
                median_notional=median(d['notional'] for d in pair_days_),
                all_mean_alpha=mean(d['alpha'] for d in pair_days_), all_median_alpha=median(d['alpha'] for d in pair_days_),
                all_positive_share=sum(d['alpha'] > 0 for d in pair_days_)/len(pair_days_),
                all_mean_net=mean(d['net'] for d in pair_days_), all_mean_drawdown=mean(d['drawdown'] for d in pair_days_),
                top_mean_alpha=mean(t['alpha'] for t in tops), top_mean_net=mean(t['net'] for t in tops),
                top_mean_drawdown=mean(t['drawdown'] for t in tops))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    report = dict(analysis='CAPACITY_BY_LIQUIDITY_FLOOR', step='DESCRIPTIVE')
    with ProcessPoolExecutor(args.jobs) as pool:
        for interval in ('15m', '5m'):
            rows = dict(pool.map(pair_days, [(args.train, row, interval) for row in universe]))
            report[f'train{interval[:-1]}'] = {f'{floor:.0f}': by_floor(rows, floor) for floor in FLOORS}
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for name in ('train15', 'train5'):
        print(name.upper())
        for floor, r in report[name].items():
            if r is None:
                print(f'  >= {float(floor)/1e6:4.1f}M: no pair-days')
                continue
            print(f"  >= {float(floor)/1e6:4.1f}M: {r['pairs']:2} pairs {r['pair_days']:4} pair-days (median "
                  f"{r['median_notional']/1e6:.1f}M) | all alpha {r['all_mean_alpha']:+.2f} median "
                  f"{r['all_median_alpha']:+.2f} positive {r['all_positive_share']:.0%} net {r['all_mean_net']:+.2f} | "
                  f"top {TOP} by cycles alpha {r['top_mean_alpha']:+.2f} net {r['top_mean_net']:+.2f} drawdown "
                  f"{r['top_mean_drawdown']:.2f}")


if __name__ == '__main__':
    main()
