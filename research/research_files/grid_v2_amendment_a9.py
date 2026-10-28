"""Amendment A9 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): trend-aware asks, the mirror of A2 in rises.

screen:  python -B -s -m research.research_files.grid_v2_amendment_a9 screen --train DATASET_20261019 --forward DATASET_FORWARD --output OUT.json
confirm: python -B -s -m research.research_files.grid_v2_amendment_a9 confirm --screen OUT.json --fresh ARCHIVE_DATASET --output OUT2.json
A9b:     python -B -s -m research.research_files.grid_v2_amendment_a9 fresh --fresh ARCHIVE_DATASET --output OUT3.json
         (the fresh-only rule fixed after the failed screen: A9(2, 2) against the live policy, pair by pair)
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_v2_experiment import paired, run_tasks, summary

LIVE = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=0.)
VARIANTS = (LIVE,) + tuple(replace(LIVE, ask_trend_gain=g, ask_trend_max=m) for g, m in ((1., 2.), (2., 2.), (4., 3.)))
MAX_DRAWDOWN_15M = 12.
FRESH_START_MS = 1_793_232_000_000      # 2026-10-29 00:00 UTC, after this pre-registration was committed
FRESH_MIN_HOURS = 72
MAX_EXTRA_DRAWDOWN = 1.
A9B = VARIANTS[2]                       # A9(2, 2)
A9B_MAX_SIGN_P = .10                    # two-sided, i.e. one-sided 0.05 with more pairs better than worse


def eligible(t15, t5_through5):
    return t15['median_drawdown'] <= MAX_DRAWDOWN_15M and t15['mean_alpha'] >= 0 and t5_through5['median_alpha'] > 0


def choose(rows):
    """The A1/A2 rule over eligible variants, then A9's guard: the choice must beat LIVE on the TRAIN 5m median
    alpha and not lose on the TRAIN 15m median alpha; otherwise None (LIVE stays)."""
    candidates = [r for r in rows if r['eligible']]
    if not candidates:
        return None
    best = max(candidates, key=lambda r: r['train5']['median_alpha'])
    live = next(r for r in rows if r['variant'] == LIVE.name)
    if best['variant'] == LIVE.name or best['train5']['median_alpha'] <= live['train5']['median_alpha'] \
            or best['train15']['median_alpha'] < live['train15']['median_alpha']:
        return None
    return best['variant']


def confirmed(by_through, drawdowns):
    """Fresh data: the paired median alpha difference (chosen - LIVE) > 0 at through 0 and 5 bp, and the chosen
    median drawdown at most MAX_EXTRA_DRAWDOWN points above LIVE's."""
    return (all(p is not None and p['median_diff'] > 0 for p in by_through.values())
            and drawdowns['chosen'] <= drawdowns['live'] + MAX_EXTRA_DRAWDOWN)


def confirmed_b(by_through, drawdowns):
    """A9b: at through 0 the chosen variant beats LIVE on more than half of the pairs, with a paired median alpha
    difference > 0 and a two-sided sign test p <= A9B_MAX_SIGN_P; at through 5 the paired median difference is > 0;
    the chosen median drawdown is at most MAX_EXTRA_DRAWDOWN points above LIVE's."""
    at0, at5 = by_through[0.], by_through[5.]
    return (at0 is not None and at5 is not None and at0['median_diff'] > 0 and at0['a_better_share'] > .5
            and at0['sign_test_p'] <= A9B_MAX_SIGN_P and at5['median_diff'] > 0
            and drawdowns['chosen'] <= drawdowns['live'] + MAX_EXTRA_DRAWDOWN)


def fresh_results(dataset, config, jobs):
    """Paired results of `config` vs LIVE on the 5m candles after FRESH_START_MS (at least FRESH_MIN_HOURS)."""
    universe = json.loads((dataset/'universe.json').read_bytes())
    end = json.loads((dataset/'manifest.json').read_bytes())['summary']['end_ms']
    if end - FRESH_START_MS < FRESH_MIN_HOURS*3_600_000:
        raise SystemExit(f'fresh data must cover {FRESH_MIN_HOURS} h after 2026-10-29 00:00 UTC')
    results = run_tasks([(dataset, row, '5m', FRESH_START_MS, (0., 5.), (LIVE, config), FRESH_MIN_HOURS)
                         for row in universe], jobs)
    by_through = {t: paired(results, f'{config.name}@{t}', f'{LIVE.name}@{t}') for t in (0., 5.)}
    drawdowns = dict(chosen=summary(results, f'{config.name}@0.0')['median_drawdown'],
                     live=summary(results, f'{LIVE.name}@0.0')['median_drawdown'])
    return dict(fresh_start_ms=FRESH_START_MS, fresh_end_ms=end, paired=by_through, median_drawdown=drawdowns,
                chosen_summary=summary(results, f'{config.name}@0.0'),
                live_summary=summary(results, f'{LIVE.name}@0.0'))


def show_fresh(report):
    for t, p in report['paired'].items():
        print(f"through {t:g}: pairs {p['n']} median diff {p['median_diff']:+.3f} chosen better {p['a_better_share']:.2f} "
              f"sign p {p['sign_test_p']:.3f}")
    d = report['median_drawdown']
    print(f"median drawdown chosen {d['chosen']:.2f} live {d['live']:.2f}")


def screen(args):
    universe = json.loads((args.train/'universe.json').read_bytes())
    split = json.loads((args.train/'manifest.json').read_bytes())['summary']['end_ms']
    windows = dict(train5=(args.train, '5m', 0), train15=(args.train, '15m', 0), forward5=(args.forward, '5m', split))
    results = {name: run_tasks([(data, row, interval, start, (0., 5.), VARIANTS) for row in universe], args.jobs)
               for name, (data, interval, start) in windows.items()}
    rows = []
    for config in VARIANTS:
        key0, key5 = f'{config.name}@0.0', f'{config.name}@5.0'
        t5, t5s, t15 = summary(results['train5'], key0), summary(results['train5'], key5), summary(results['train15'], key0)
        rows.append(dict(variant=config.name, eligible=eligible(t15, t5s), train5=t5, train5_through5=t5s, train15=t15,
                         train15_through5=summary(results['train15'], key5),
                         train5_vs_live=paired(results['train5'], key0, f'{LIVE.name}@0.0'),
                         forward_descriptive=summary(results['forward5'], key0),
                         forward_vs_live_descriptive=paired(results['forward5'], key0, f'{LIVE.name}@0.0')))
    chosen = choose(rows)
    report = dict(amendment='A9', step='TRAIN_SCREEN', live=LIVE.name, chosen=chosen, variants=rows,
                  rule=f'eligible: median TRAIN 15m drawdown <= {MAX_DRAWDOWN_15M}%, mean TRAIN 15m alpha >= 0, TRAIN 5m '
                       'through-5 median alpha > 0; max median TRAIN 5m alpha; must beat LIVE on TRAIN 5m median '
                       'alpha and not lose on TRAIN 15m median alpha')
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    for r in rows:
        f, t5, t15, v = r['forward_descriptive'], r['train5'], r['train15'], r['train5_vs_live']
        print(f"{r['variant']:<60} elig={r['eligible']!s:<5} | TRAIN5 alpha {t5['median_alpha']:+.2f} net {t5['median_net']:+.2f} "
              f"dd {t5['median_drawdown']:.1f} rt {t5['median_round_trips_per_day']:.2f} vs live {v['median_diff']:+.3f} "
              f"({v['a_better_share']:.2f}) | TRAIN15 alpha med {t15['median_alpha']:+.2f} mean {t15['mean_alpha']:+.2f} "
              f"dd {t15['median_drawdown']:.1f} | FWD alpha {f['median_alpha']:+.2f} net {f['median_net']:+.2f}")
    print('CHOSEN', chosen or 'NONE: the live policy stays')


def confirm(args):
    chosen = json.loads(args.screen.read_bytes())['chosen']
    if chosen is None:
        raise SystemExit('the screen chose no variant: nothing to confirm')
    config = next(c for c in VARIANTS if c.name == chosen)
    report = dict(amendment='A9', step='FRESH_CONFIRMATION', chosen=chosen, **fresh_results(args.fresh, config, args.jobs))
    report['confirmed'] = confirmed(report['paired'], report['median_drawdown'])
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    show_fresh(report)
    print('CONFIRMED: A9 may replace the live asks' if report['confirmed'] else 'NOT CONFIRMED: the live policy stays')


def fresh(args):
    report = dict(amendment='A9b', step='FRESH_ONLY_TEST', chosen=A9B.name, **fresh_results(args.fresh, A9B, args.jobs))
    report['confirmed'] = confirmed_b(report['paired'], report['median_drawdown'])
    args.output.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    show_fresh(report)
    print('A9b PASSES: A9(2, 2) may replace the live asks' if report['confirmed'] else 'A9b FAILS: the live policy stays')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('screen')
    first.add_argument('--train', type=Path, required=True)
    first.add_argument('--forward', type=Path, required=True)
    second = sub.add_parser('confirm')
    second.add_argument('--screen', type=Path, required=True)
    second.add_argument('--fresh', type=Path, required=True)
    third = sub.add_parser('fresh')
    third.add_argument('--fresh', type=Path, required=True)
    for p in (first, second, third):
        p.add_argument('--output', type=Path, required=True)
        p.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    dict(screen=screen, confirm=confirm, fresh=fresh)[args.command](args)


if __name__ == '__main__':
    main()
