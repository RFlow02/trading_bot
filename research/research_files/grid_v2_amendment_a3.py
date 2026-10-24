"""Amendment A3 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): bid hysteresis, decided on TRAIN only (non-inferiority).

python -B -s -m research.research_files.grid_v2_amendment_a3 --train DATASET_20261019 --forward DATASET_FORWARD --output OUT.json --jobs 4
"""
import argparse
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary
from statistics import median

HYSTERESIS = (0., .25, .5)
VARIANTS = tuple(G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                          trend_strength=2., hysteresis=h) for h in HYSTERESIS)
MARGIN = .05
MAX_DRAWDOWN_15M = 12.


def replacements(results, key):
    values = [r[key]['bid_replacements_per_day'] for r in results.values()
              if r and r.get(key) and r[key].get('bid_replacements_per_day') is not None]
    return median(values) if values else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--forward', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    split = json.loads((args.train/'manifest.json').read_bytes())['summary']['end_ms']
    windows = dict(train5=(args.train, '5m', 0), train15=(args.train, '15m', 0), forward5=(args.forward, '5m', split))
    results = {name: run_tasks([(data, row, interval, start, (0., 5.), VARIANTS) for row in universe], args.jobs)
               for name, (data, interval, start) in windows.items()}
    rows = []
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        rows.append(dict(variant=config.name, hysteresis=config.hysteresis,
                         train5=summary(results['train5'], key0), train5_through5=summary(results['train5'], key5),
                         train15=summary(results['train15'], key0),
                         replacements_per_day_train5=replacements(results['train5'], key0),
                         forward_descriptive=summary(results['forward5'], key0),
                         forward_replacements_per_day=replacements(results['forward5'], key0),
                         forward_vs_u1_descriptive=paired(results['forward5'], key0, 'U1@0.0')))
    base = rows[0]['train5']['median_alpha']
    for r in rows:
        r['eligible'] = (r['train5']['median_alpha'] >= base - MARGIN and r['train15']['median_drawdown'] <= MAX_DRAWDOWN_15M
                         and r['train15']['mean_alpha'] >= 0 and r['train5_through5']['median_alpha'] > 0)
    chosen = max((r for r in rows if r['eligible']), key=lambda r: r['hysteresis'], default=rows[0])['variant']
    report = dict(amendment='A3', rule=f'largest h with TRAIN 5m median alpha >= h0 - {MARGIN} pp, TRAIN 15m drawdown <= '
                  f'{MAX_DRAWDOWN_15M}%, TRAIN 15m mean alpha >= 0, through-5 alpha > 0', chosen=chosen, variants=rows)
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for r in rows:
        t5, t15, f = r['train5'], r['train15'], r['forward_descriptive']
        print(f"h={r['hysteresis']:<4} elig={r['eligible']!s:<5} | TRAIN5 alpha {t5['median_alpha']:+.2f} dd {t5['median_drawdown']:.1f} "
              f"rt {t5['median_round_trips_per_day']:.2f} replacements/day {r['replacements_per_day_train5']:.1f} | TRAIN15 alpha "
              f"{t15['median_alpha']:+.2f} mean {t15['mean_alpha']:+.2f} dd {t15['median_drawdown']:.2f} | FWD alpha {f['median_alpha']:+.2f} "
              f"pos {f['positive_share']:.2f} replacements/day {r['forward_replacements_per_day']:.1f}")
    print('CHOSEN', chosen)


if __name__ == '__main__':
    main()
