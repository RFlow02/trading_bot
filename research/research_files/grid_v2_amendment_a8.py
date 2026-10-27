"""Amendment A8 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): buyback one spacing below each sale, TRAIN screen.

python -B -s -m research.research_files.grid_v2_amendment_a8 --train DATASET_20261019 --output OUT.json
The live confirmation is a counterfactual replay of unread live captures:
python -E -s -B -m research.run_hl_continuous_paper replay --capture RUN/capture --output DIR --g2 '{"buyback": true}'
"""
import argparse
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary


def live(**changes):
    return G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                    trend_strength=2., hysteresis=.25, **changes)


VARIANTS = (live(), live(buyback=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    results = {name: run_tasks([(args.train, row, interval, 0, (0., 5.), VARIANTS) for row in universe], args.jobs)
               for name, interval in (('train5', '5m'), ('train15', '15m'))}
    rows = {}
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        rows['BUYBACK' if config.buyback else 'BASE'] = dict(
            variant=config.name, train5=summary(results['train5'], key0), train5_through5=summary(results['train5'], key5),
            train15=summary(results['train15'], key0))
    base, bb = rows['BASE'], rows['BUYBACK']
    passes = (bb['train5']['median_alpha'] > base['train5']['median_alpha'] and bb['train15']['mean_alpha'] >= 0
              and bb['train15']['median_drawdown'] <= base['train15']['median_drawdown'] + 1.
              and bb['train5_through5']['median_alpha'] > 0
              and bb['train5']['median_round_trips_per_day'] > base['train5']['median_round_trips_per_day'])
    report = dict(amendment='A8', step='TRAIN_SCREEN', passes=passes, variants=rows,
                  paired_train5=paired(results['train5'], f'{VARIANTS[1].name}@0.0', f'{VARIANTS[0].name}@0.0'),
                  paired_train15=paired(results['train15'], f'{VARIANTS[1].name}@0.0', f'{VARIANTS[0].name}@0.0'))
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for name, r in rows.items():
        t5, t15 = r['train5'], r['train15']
        print(f"{name} | TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} dd {t5['median_drawdown']:.2f} "
              f"rt {t5['median_round_trips_per_day']:.2f} exp {t5['median_exposure']:.2f} | through5 "
              f"{r['train5_through5']['median_alpha']:+.2f} | TRAIN15 alpha {t15['median_alpha']:+.2f} "
              f"mean {t15['mean_alpha']:+.2f} net {t15['median_net']:+.2f} dd {t15['median_drawdown']:.2f}")
    print('paired TRAIN5 buyback vs base', report['paired_train5'])
    print('paired TRAIN15 buyback vs base', report['paired_train15'])
    print('SCREEN PASSED: live confirmation pending' if passes else 'SCREEN FAILED: the live policy stays')


if __name__ == '__main__':
    main()
