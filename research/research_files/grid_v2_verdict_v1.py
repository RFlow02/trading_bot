"""Verdict V1 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): the unmodified live G2 against a passive grid (no KAMA
anchor, per-lot targets or trend rule), holding 50% and cash, on 72 h windows started like a live run. Decisive once,
on fresh archive data only.

train: python -E -s -B -m research.research_files.grid_v2_verdict_v1 train --train DATASET_20261019 --output OUT.json
fresh: python -E -s -B -m research.research_files.grid_v2_verdict_v1 fresh --fresh ARCHIVE_DATASET --output OUT.json
"""
import argparse
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, median

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_analysis import sign_test
from research.research_files.grid_strategy_lab import load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES, metrics
from research.research_files.grid_v2_lab import (
    market_cache, run_g2, run_hold, run_passive_grid, trailing_notional, warmup_bars,
)

LIVE = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                trend_strength=2., hysteresis=0.)
G2, PASSIVE, HOLD = 'G2', 'PASSIVE', 'HOLD50'
THROUGHS = (0., 5.)
WINDOW_HOURS = 72
FRESH_START_MS = 1_793_491_200_000      # 2026-11-01 00:00 UTC, after this pre-registration was committed
FRESH_PERIODS = 5                       # 15 days: 2026-11-01 .. 2026-11-16
WINDOW_MS = WINDOW_HOURS*3_600_000


def outcomes(bars, minutes, start, end, through, cache):
    """G2, PASSIVE and HOLD50 traded from `start` (a fresh start, like a live run) to `end`."""
    head = bars[:end]
    return {G2: metrics(bars, run_g2(head, minutes, LIVE, through_bps=through, trade_from=start, cache=cache),
                        start, end, LIVE.start_base),
            PASSIVE: metrics(bars, run_passive_grid(head, minutes, start=LIVE.start_base, levels=LIVE.levels,
                                                    cap=LIVE.inventory_cap, k=LIVE.k, min_spacing=LIVE.min_spacing,
                                                    through_bps=through, trade_from=start, cache=cache),
                             start, end, LIVE.start_base),
            HOLD: metrics(bars, run_hold(head, minutes, LIVE.start_base, trade_from=start, cache=cache), start, end,
                          LIVE.start_base)}


def day_windows(bars, minutes):
    """TRAIN: consecutive WINDOW_HOURS windows from the first UTC day boundary after the warmup (as amendment A10)."""
    span = round(WINDOW_HOURS*60/minutes)
    first = next((i for i in range(warmup_bars(minutes), len(bars)) if bars[i].t % DAY_MS == 0), len(bars))
    return [(None, s, s + span) for s in range(first, len(bars) - span + 1, span)]


def fresh_windows(bars, minutes):
    """FRESH: the FRESH_PERIODS fixed periods from FRESH_START_MS; a period counts for a pair only if its bars are
    all present (no gap) and the warmup precedes it."""
    span, times, out = round(WINDOW_HOURS*60/minutes), [b.t for b in bars], []
    for p in range(FRESH_PERIODS):
        start = bisect_left(times, FRESH_START_MS + p*WINDOW_MS)
        end = start + span
        if start >= warmup_bars(minutes) and end <= len(bars) and bars[start].t == FRESH_START_MS + p*WINDOW_MS \
                and bars[end - 1].t == bars[start].t + (span - 1)*minutes*60_000:
            out.append((p, start, end))
    return out


def pair_windows(task):
    dataset, row, interval, fresh = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    cache = market_cache(bars, minutes)
    out = []
    for period, start, end in (fresh_windows if fresh else day_windows)(bars, minutes):
        if trailing_notional(bars, minutes, start) < MIN_NOTIONAL_24H:
            continue
        found = {through: outcomes(bars, minutes, start, end, through, cache) for through in THROUGHS}
        if all(all(o.values()) for o in found.values()):
            out.append(dict(coin=row['coin'], period=period, t=bars[start].t,
                            market=100*(bars[end - 1].c/bars[start - 1].c - 1),
                            **{f'{name}@{through:g}': o[name] for through, o in found.items() for name in o}))
    return out


def collect(dataset, interval, fresh, jobs):
    universe = json.loads((dataset/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        return [w for rows in pool.map(pair_windows, [(dataset, row, interval, fresh) for row in universe])
                for w in rows]


def versus(rows, through, other):
    """G2 against `other` at `through`, paired by pair-window; None without windows."""
    if not rows:
        return None
    g, o = f'{G2}@{through:g}', f'{other}@{through:g}'
    alpha = [w[g]['alpha'] - w[o]['alpha'] for w in rows]
    net = [w[g]['net'] - w[o]['net'] for w in rows]
    wins = sum(d > 0 for d in alpha)
    periods = sorted({w['period'] for w in rows if w['period'] is not None})
    by_period = [mean(w[g]['alpha'] - w[o]['alpha'] for w in rows if w['period'] == p) for p in periods]
    return dict(windows=len(rows), mean_alpha_diff=mean(alpha), median_alpha_diff=median(alpha),
                better_share=wins/len(rows), sign_test_p=sign_test(wins, len(rows)),
                periods=len(periods), periods_better=sum(d > 0 for d in by_period), period_alpha_diff=by_period,
                mean_net_diff=mean(net), g2_mean_net=mean(w[g]['net'] for w in rows),
                other_mean_net=mean(w[o]['net'] for w in rows), g2_mean_alpha=mean(w[g]['alpha'] for w in rows),
                other_mean_alpha=mean(w[o]['alpha'] for w in rows),
                g2_mean_drawdown=mean(w[g]['drawdown'] for w in rows),
                other_mean_drawdown=mean(w[o]['drawdown'] for w in rows),
                g2_mean_exposure=mean(w[g]['exposure'] for w in rows),
                other_mean_exposure=mean(w[o]['exposure'] for w in rows))


def describe(rows):
    """Every comparison the verdict reports: G2 against PASSIVE (decisive) and HOLD50; cash is 0 net and 0 alpha."""
    return {f'vs_{other}@{through:g}': versus(rows, through, other) for other in (PASSIVE, HOLD) for through in THROUGHS}


def g2_beats_passive(report):
    """Decisive: G2's alpha above PASSIVE's on the mean and on more than half of the pair-windows at through 0, on the
    mean at through 5 bp, and on the mean of more than half of the periods at through 0."""
    zero, five = report[f'vs_{PASSIVE}@0'], report[f'vs_{PASSIVE}@5']
    return (zero is not None and five is not None and zero['mean_alpha_diff'] > 0 and zero['better_share'] > .5
            and five['mean_alpha_diff'] > 0 and zero['periods_better'] > zero['periods']/2)


def show(report):
    for key, s in report.items():
        if s is None:
            print(f'  {key}: no windows')
            continue
        print(f"  {key:12} windows {s['windows']:4} alpha G2 {s['g2_mean_alpha']:+.3f} other {s['other_mean_alpha']:+.3f} "
              f"diff {s['mean_alpha_diff']:+.3f} better {s['better_share']:.2f} p {s['sign_test_p']:.3f} | net G2 "
              f"{s['g2_mean_net']:+.3f} other {s['other_mean_net']:+.3f} | dd {s['g2_mean_drawdown']:.2f} / "
              f"{s['other_mean_drawdown']:.2f} | exposure {s['g2_mean_exposure']:.2f} / {s['other_mean_exposure']:.2f}"
              + (f" | periods better {s['periods_better']}/{s['periods']}" if s['periods'] else ''))


def train(args):
    report = dict(verdict='V1', step='TRAIN_DESCRIPTIVE', live=LIVE.name, window_hours=WINDOW_HOURS)
    for interval in ('15m', '5m'):
        report[interval] = describe(collect(args.train, interval, False, args.jobs))
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for interval in ('15m', '5m'):
        print('TRAIN', interval, '(descriptive, decides nothing)')
        show(report[interval])


def fresh(args):
    rows = collect(args.fresh, '5m', True, args.jobs)
    covered = {w['period'] for w in rows}
    if covered != set(range(FRESH_PERIODS)):
        raise SystemExit(f'periods {sorted(covered)} of {FRESH_PERIODS} from 2026-11-01 covered: not decisive, '
                         'wait for a later archive dataset')
    report = describe(rows)
    passed = g2_beats_passive(report)
    out = dict(verdict='V1', step='FRESH_DECISIVE', live=LIVE.name, fresh_start_ms=FRESH_START_MS,
               periods=FRESH_PERIODS, windows=rows, report=report, g2_beats_passive=passed)
    args.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    show(report)
    print('G2 BEATS THE PASSIVE GRID: its machinery adds measured value' if passed else
          'G2 DOES NOT BEAT THE PASSIVE GRID: stop criterion of V1 applies')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('train')
    first.add_argument('--train', type=Path, required=True)
    second = sub.add_parser('fresh')
    second.add_argument('--fresh', type=Path, required=True)
    for p in (first, second):
        p.add_argument('--output', type=Path, required=True)
        p.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    (train if args.command == 'train' else fresh)(args)


if __name__ == '__main__':
    main()
