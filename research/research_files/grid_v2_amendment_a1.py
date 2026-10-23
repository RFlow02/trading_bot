"""Amendment A1 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): inventory-cap compromise, decided on TRAIN only.

python -B -s -m research.research_files.grid_v2_amendment_a1 --train DATASET_20261019 --forward DATASET_FORWARD --output OUT.json
"""
import argparse
from itertools import product
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary

VARIANTS = tuple(G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=c, start_base=b)
                 for c, b in product((.5, .6, .75, 1.), (.25, .5)))
MAX_DRAWDOWN_15M = 12.


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--forward', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    split = json.loads((args.train/'manifest.json').read_bytes())['summary']['end_ms']
    windows = dict(train5=(args.train, '5m', 0), train15=(args.train, '15m', 0), forward5=(args.forward, '5m', split))
    results = {name: run_tasks([(data, row, interval, start, (0., 5.), VARIANTS) for row in universe], args.jobs)
               for name, (data, interval, start) in windows.items()}
    rows = []
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        t5, t5s, t15 = summary(results['train5'], key0), summary(results['train5'], key5), summary(results['train15'], key0)
        eligible = t15['median_drawdown'] <= MAX_DRAWDOWN_15M and t15['mean_alpha'] >= 0 and t5s['median_alpha'] > 0
        rows.append(dict(variant=config.name, cap=config.inventory_cap, start=config.start_base, eligible=eligible,
                         train5=t5, train5_through5=t5s, train15=t15,
                         forward_descriptive=summary(results['forward5'], key0),
                         forward_vs_u1_descriptive=paired(results['forward5'], key0, 'U1@0.0')))
    candidates = [r for r in rows if r['eligible']]
    chosen = max(candidates, key=lambda r: r['train5']['median_alpha'])['variant'] if candidates else \
        G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.5, start_base=.5).name
    report = dict(amendment='A1', rule=f'median TRAIN 15m drawdown <= {MAX_DRAWDOWN_15M}% and mean TRAIN 15m alpha >= 0;'
                  ' max median TRAIN 5m alpha; through-5 median alpha > 0', chosen=chosen, fallback=not candidates,
                  variants=rows)
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for r in rows:
        f, t5, t15 = r['forward_descriptive'], r['train5'], r['train15']
        print(f"{r['variant']:<42} elig={r['eligible']!s:<5} | TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} "
              f"dd {t5['median_drawdown']:.1f} rt {t5['median_round_trips_per_day']:.2f} | TRAIN15 alpha med {t15['median_alpha']:+.2f} "
              f"mean {t15['mean_alpha']:+.2f} net {t15['median_net']:+.2f} dd {t15['median_drawdown']:.1f} | FWD alpha "
              f"{f['median_alpha']:+.2f} pos {f['positive_share']:.2f} net {f['median_net']:+.2f} dd {f['median_drawdown']:.1f}")
    print('CHOSEN', chosen, 'fallback' if not candidates else '')


if __name__ == '__main__':
    main()
