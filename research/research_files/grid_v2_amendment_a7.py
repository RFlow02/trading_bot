"""Amendment A7 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): VOL lot sizing vs FIXED on the live policy.

python -B -s -m research.research_files.grid_v2_amendment_a7 calibrate --train DATASET_20261019
python -B -s -m research.research_files.grid_v2_amendment_a7 screen --train DATASET_20261019 --output OUT.json
python -B -s -m research.research_files.grid_v2_amendment_a7 confirm --fresh DATASET --output OUT.json
"""
import argparse
import json
from pathlib import Path
from statistics import median

from quote_engine.quote_files.adaptive_grid import MIN_SPACING, G2Config
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import paired, run_tasks, summary
from research.research_files.grid_v2_lab import sigma_series, warmup_bars

FRESH_FROM_MS = 1792851607958          # end of the last fresh set: no decision or report has read later bars
FRESH_MIN_HOURS = 72
R = 0.007734662963440756             # `calibrate`: TRAIN 5m volatility only (136173 bars), before any VOL result


def live(**changes):
    return G2Config(k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                    trend_strength=2., hysteresis=.25, **changes)


def calibrate(train):
    """Median of max(20 bp, sigma_1h) over every TRAIN 5m bar of the universe from the first trading bar on."""
    spacings = []
    for row in json.loads((train/'universe.json').read_bytes()):
        bars = load_bars(train, row['pair_index'], '5m')
        sigmas = sigma_series([b.c for b in bars], 5)
        spacings += [max(MIN_SPACING, s) for s in sigmas[warmup_bars(5):] if s is not None]
    return median(spacings), len(spacings)


def variants():
    return live(), live(lot_sizing='VOL', vol_reference=R)


def rows(results, configs, throughs=True):
    out = {}
    for config in configs:
        key0 = f'{config.name}@0.0'
        out[config.lot_sizing] = dict(variant=config.name, alpha=summary(results, key0))
        if throughs:
            out[config.lot_sizing]['through5'] = summary(results, f'{config.name}@5.0')
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=('calibrate', 'screen', 'confirm'))
    parser.add_argument('--train', type=Path)
    parser.add_argument('--fresh', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    if args.step == 'calibrate':
        print('R = %r over %d bars' % calibrate(args.train))
        return
    fixed, vol = variants()
    if args.step == 'screen':
        universe = json.loads((args.train/'universe.json').read_bytes())
        windows = dict(train5='5m', train15='15m')
        results = {name: run_tasks([(args.train, row, interval, 0, (0., 5.), (fixed, vol)) for row in universe], args.jobs)
                   for name, interval in windows.items()}
        t5, t15 = rows(results['train5'], (fixed, vol)), rows(results['train15'], (fixed, vol), throughs=False)
        f5, v5, f15, v15 = t5['FIXED']['alpha'], t5['VOL']['alpha'], t15['FIXED']['alpha'], t15['VOL']['alpha']
        passes = (v5['median_alpha'] >= f5['median_alpha'] - .05 and v15['median_drawdown'] <= f15['median_drawdown'] - 1.
                  and v15['mean_alpha'] >= 0 and t5['VOL']['through5']['median_alpha'] > 0)
        report = dict(amendment='A7', step='screen', R=R, passes=passes, train5=t5, train15=t15,
                      paired_train5_vol_vs_fixed=paired(results['train5'], f'{vol.name}@0.0', f'{fixed.name}@0.0'),
                      paired_train15_vol_vs_fixed=paired(results['train15'], f'{vol.name}@0.0', f'{fixed.name}@0.0'))
        lines = [f"{name} | TRAIN5 alpha {a['median_alpha']:+.2f} net {a['median_net']:+.2f} dd {a['median_drawdown']:.2f} "
                 f"exp {a['median_exposure']:.2f} | TRAIN15 alpha {b['median_alpha']:+.2f} mean {b['mean_alpha']:+.2f} "
                 f"net {b['median_net']:+.2f} dd {b['median_drawdown']:.2f} exp {b['median_exposure']:.2f}"
                 for name, a, b in (('FIXED', f5, f15), ('VOL', v5, v15))]
        lines += [f"VOL through-5 TRAIN5 median alpha {t5['VOL']['through5']['median_alpha']:+.2f}",
                  f"paired TRAIN5 {report['paired_train5_vol_vs_fixed']}", f"paired TRAIN15 {report['paired_train15_vol_vs_fixed']}",
                  'SCREEN PASSED: fresh confirmation pending' if passes else 'SCREEN FAILED: FIXED stays']
    else:
        universe = json.loads((args.fresh/'universe.json').read_bytes())
        results = run_tasks([(args.fresh, row, '5m', FRESH_FROM_MS, (0.,), (fixed, vol), FRESH_MIN_HOURS)
                             for row in universe], args.jobs)
        fresh = rows(results, (fixed, vol), throughs=False)
        f, v = fresh['FIXED']['alpha'], fresh['VOL']['alpha']
        adopt = v['median_alpha'] >= f['median_alpha'] - .05 and v['median_drawdown'] <= f['median_drawdown']
        report = dict(amendment='A7', step='confirm', R=R, adopt=adopt, fresh=fresh,
                      paired_fresh_vol_vs_fixed=paired(results, f'{vol.name}@0.0', f'{fixed.name}@0.0'))
        lines = [f"{name} | FRESH alpha {a['median_alpha']:+.2f} pos {a['positive_share']:.2f} net {a['median_net']:+.2f} "
                 f"dd {a['median_drawdown']:.2f} pairs {a['pairs']}" for name, a in (('FIXED', f), ('VOL', v))]
        lines += [f"paired FRESH {report['paired_fresh_vol_vs_fixed']}", 'ADOPT VOL' if adopt else 'KEEP FIXED']
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
