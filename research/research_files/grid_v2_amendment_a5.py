"""Amendment A5 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): TAPER lot sizing, decided on TRAIN only; fresh data
reported for FIXED, SPREAD and TAPER (descriptive).

python -B -s -m research.research_files.grid_v2_amendment_a5 --train DATASET_20261019 --fresh DATASET_FRESH --fresh-from-ms MS --output OUT.json
"""
import argparse
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary

VARIANTS = tuple(G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                          trend_strength=2., hysteresis=.25, lot_sizing=s) for s in ('FIXED', 'SPREAD', 'TAPER'))
MARGIN, MAX_DRAWDOWN_15M = .05, 11.3


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--fresh', type=Path, required=True)
    parser.add_argument('--fresh-from-ms', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    # The fresh set holds ~19 h: its descriptive window may be 12 h long (TRAIN windows keep the 24 h minimum).
    windows = dict(train5=(args.train, '5m', 0, 24), train15=(args.train, '15m', 0, 24),
                   fresh5=(args.fresh, '5m', args.fresh_from_ms, 12))
    results = {name: run_tasks([(data, row, interval, start, (0., 5.), VARIANTS, hours) for row in universe], args.jobs)
               for name, (data, interval, start, hours) in windows.items()}
    rows = {}
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        rows[config.lot_sizing] = dict(variant=config.name, train5=summary(results['train5'], key0),
            train5_through5=summary(results['train5'], key5), train15=summary(results['train15'], key0),
            fresh_descriptive=summary(results['fresh5'], key0), fresh_through5_descriptive=summary(results['fresh5'], key5),
            fresh_vs_u1_descriptive=paired(results['fresh5'], key0, 'U1@0.0'))
    fixed, taper = rows['FIXED'], rows['TAPER']
    adopt = (taper['train5']['median_alpha'] >= fixed['train5']['median_alpha'] - MARGIN
             and taper['train15']['median_drawdown'] <= MAX_DRAWDOWN_15M and taper['train15']['mean_alpha'] >= 0
             and taper['train5_through5']['median_alpha'] > 0)
    names = {s: f'{VARIANTS[i].name}@0.0' for i, s in enumerate(rows)}
    report = dict(amendment='A5', adopt_taper=adopt, chosen=(taper if adopt else fixed)['variant'], variants=rows,
                  paired_train5_taper_vs_fixed=paired(results['train5'], names['TAPER'], names['FIXED']),
                  paired_fresh_taper_vs_fixed=paired(results['fresh5'], names['TAPER'], names['FIXED']))
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for sizing, r in rows.items():
        t5, t15, f = r['train5'], r['train15'], r['fresh_descriptive']
        print(f"{sizing:<7}| TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} dd {t5['median_drawdown']:.1f} "
              f"| TRAIN15 alpha {t15['median_alpha']:+.2f} mean {t15['mean_alpha']:+.2f} dd {t15['median_drawdown']:.2f} "
              f"| FRESH alpha {f['median_alpha']:+.2f} mean {f['mean_alpha']:+.2f} pos {f['positive_share']:.2f} net {f['median_net']:+.2f} "
              f"dd {f['median_drawdown']:.2f} pairs {f['pairs']}")
    print('paired TRAIN5 TAPER vs FIXED', report['paired_train5_taper_vs_fixed'])
    print('paired FRESH TAPER vs FIXED', report['paired_fresh_taper_vs_fixed'])
    print('ADOPT TAPER' if adopt else 'KEEP FIXED', report['chosen'])


if __name__ == '__main__':
    main()
