"""Amendment A6 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): N = 3 vs N = 6 on the live policy, TRAIN only;
fresh data descriptive.

python -B -s -m research.research_files.grid_v2_amendment_a6 --train DATASET_20261019 --fresh DATASET_FRESH --fresh-from-ms MS --output OUT.json
"""
import argparse
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary

VARIANTS = tuple(G2Config(k=1., levels=n, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                          trend_strength=2., hysteresis=.25) for n in (6, 3))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--fresh', type=Path, required=True)
    parser.add_argument('--fresh-from-ms', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    windows = dict(train5=(args.train, '5m', 0, 24), train15=(args.train, '15m', 0, 24),
                   fresh5=(args.fresh, '5m', args.fresh_from_ms, 12))
    results = {name: run_tasks([(data, row, interval, start, (0., 5.), VARIANTS, hours) for row in universe], args.jobs)
               for name, (data, interval, start, hours) in windows.items()}
    rows = {}
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        rows[config.levels] = dict(variant=config.name, train5=summary(results['train5'], key0),
            train5_through5=summary(results['train5'], key5), train15=summary(results['train15'], key0),
            fresh_descriptive=summary(results['fresh5'], key0), fresh_vs_u1_descriptive=paired(results['fresh5'], key0, 'U1@0.0'))
    six, three = rows[6], rows[3]
    adopt = (three['train5']['median_alpha'] > six['train5']['median_alpha']
             and three['train15']['median_drawdown'] <= six['train15']['median_drawdown']
             and three['train15']['mean_alpha'] >= 0 and three['train5_through5']['median_alpha'] > 0)
    report = dict(amendment='A6', adopt_three_levels=adopt, chosen=(three if adopt else six)['variant'], variants=rows,
                  paired_train5_three_vs_six=paired(results['train5'], f'{VARIANTS[1].name}@0.0', f'{VARIANTS[0].name}@0.0'),
                  paired_fresh_three_vs_six=paired(results['fresh5'], f'{VARIANTS[1].name}@0.0', f'{VARIANTS[0].name}@0.0'))
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for n, r in rows.items():
        t5, t15, f = r['train5'], r['train15'], r['fresh_descriptive']
        print(f"N={n} | TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} dd {t5['median_drawdown']:.1f} "
              f"rt {t5['median_round_trips_per_day']:.2f} exp {t5['median_exposure']:.2f} | TRAIN15 alpha {t15['median_alpha']:+.2f} "
              f"mean {t15['mean_alpha']:+.2f} dd {t15['median_drawdown']:.2f} | FRESH alpha {f['median_alpha']:+.2f} "
              f"pos {f['positive_share']:.2f} net {f['median_net']:+.2f} dd {f['median_drawdown']:.2f}")
    print('paired TRAIN5 N3 vs N6', report['paired_train5_three_vs_six'])
    print('paired FRESH N3 vs N6', report['paired_fresh_three_vs_six'])
    print('ADOPT N=3' if adopt else 'KEEP N=6', report['chosen'])


if __name__ == '__main__':
    main()
