"""Amendment A4 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): lot sizing FIXED vs SPREAD on the D1 policy, TRAIN only.

python -B -s -m research.research_files.grid_v2_amendment_a4 --train DATASET_20261019 --forward DATASET_FORWARD --output OUT.json --jobs 4
"""
import argparse
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary

VARIANTS = tuple(G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                          trend_strength=2., hysteresis=.25, lot_sizing=s) for s in ('FIXED', 'SPREAD'))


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
        rows.append(dict(variant=config.name, lot_sizing=config.lot_sizing, train5=summary(results['train5'], key0),
                         train5_through5=summary(results['train5'], key5), train15=summary(results['train15'], key0),
                         forward_descriptive=summary(results['forward5'], key0),
                         forward_vs_u1_descriptive=paired(results['forward5'], key0, 'U1@0.0')))
    fixed, spread = rows
    adopt = (spread['train5']['median_alpha'] > fixed['train5']['median_alpha']
             and spread['train15']['median_drawdown'] <= fixed['train15']['median_drawdown']
             and spread['train15']['mean_alpha'] >= 0 and spread['train5_through5']['median_alpha'] > 0)
    report = dict(amendment='A4', chosen=(spread if adopt else fixed)['variant'], adopt_spread=adopt, variants=rows,
                  paired_train5_spread_vs_fixed=paired(results['train5'], f"{VARIANTS[1].name}@0.0", f"{VARIANTS[0].name}@0.0"))
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for r in rows:
        t5, t15, f = r['train5'], r['train15'], r['forward_descriptive']
        print(f"{r['lot_sizing']:<7}| TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} dd {t5['median_drawdown']:.1f} "
              f"rt {t5['median_round_trips_per_day']:.2f} exp {t5['median_exposure']:.2f} | TRAIN15 alpha {t15['median_alpha']:+.2f} "
              f"mean {t15['mean_alpha']:+.2f} net {t15['median_net']:+.2f} dd {t15['median_drawdown']:.2f} | FWD alpha "
              f"{f['median_alpha']:+.2f} pos {f['positive_share']:.2f} net {f['median_net']:+.2f} dd {f['median_drawdown']:.1f}")
    print('paired TRAIN5 SPREAD vs FIXED', report['paired_train5_spread_vs_fixed'])
    print('CHOSEN', report['chosen'])


if __name__ == '__main__':
    main()
