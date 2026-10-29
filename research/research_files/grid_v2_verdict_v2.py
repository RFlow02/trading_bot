"""Verdict V2 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): is the net of the live G2 with a daily short perp hedge
steady enough on fresh days? The operator's goal is a small, steadily growing net, not alpha. Decisive once.

python -E -s -B -m research.research_files.grid_v2_verdict_v2 --fresh SPOT_DATASET --perp PERP_DATASET \
    --train-universe DATASET_20261019/universe.json --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean

from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_hedge_h1 import HEDGE_LEVERAGE, pair_days, rank_days
from research.research_files.grid_v2_verdict_v1 import LIVE

INTERVAL = '15m'                        # 5000 bars reach the 3 trailing days and warmup of the first day
FIRST_DAY_MS = 1_793_491_200_000        # 2026-11-01 00:00 UTC, after this pre-registration was committed
DAYS = 15                               # decision days 2026-11-01 .. 2026-11-15
BLOCK_DAYS = 3
RULES = {'DAY': 1 + LIVE.inventory_cap/HEDGE_LEVERAGE,   # the account holds the grid capital plus the perp margin
         'unhedged': 1., 'live': 1.}
MIN_ANNUAL_PCT = 10.                    # mean daily account net x 365
MIN_POSITIVE_BLOCKS = 4                 # of DAYS / BLOCK_DAYS
MIN_WORST_DAY_PCT = -2.
MAX_DRAWDOWN_PCT = 3.
H1_MAPPING = Path(__file__).resolve().parents[2]/'docs'/'GRID_V2_ECONOMICS'/'evidence'/'hedge_h1_screen.json'


def account_series(days, rule):
    """Daily net of the account (% ) for each decision day; a day without the rule's three pairs is cash: 0."""
    margin = RULES[rule]
    return [days[t][rule]['net']/margin if rule in days.get(t, {}) else 0.
            for t in (FIRST_DAY_MS + k*DAY_MS for k in range(DAYS))]


def steadiness(series, cash_days=0):
    equity, peak, drawdown = 1., 1., 0.
    for net in series:
        equity *= 1 + net/100
        peak, drawdown = max(peak, equity), max(drawdown, 1 - equity/peak)
    blocks = [sum(series[i:i + BLOCK_DAYS]) for i in range(0, len(series), BLOCK_DAYS)]
    return dict(days=len(series), cash_days=cash_days, mean_daily=mean(series), annual=365*mean(series),
                total=100*(equity - 1), positive_days=sum(n > 0 for n in series), blocks=blocks,
                positive_blocks=sum(b > 0 for b in blocks), worst_day=min(series), max_drawdown=100*drawdown)


def steady(s):
    """The operator's bar: >= 10% a year on average, positive in at least 4 of 5 three-day blocks, no day below -2%,
    no drawdown of the daily account curve above 3%."""
    return (s['annual'] >= MIN_ANNUAL_PCT and s['positive_blocks'] >= MIN_POSITIVE_BLOCKS
            and s['worst_day'] >= MIN_WORST_DAY_PCT and s['max_drawdown'] <= MAX_DRAWDOWN_PCT)


def check_data(spot, perp, universe, train_universe):
    """Decisive only on a spot dataset of the TRAIN pairs reaching past the last day and a perp dataset after it."""
    spot_end = json.loads((spot/'manifest.json').read_bytes())['summary']['end_ms']
    perp_end = json.loads((perp/'manifest.json').read_bytes())['summary']['end_ms']
    problems = []
    if [r['coin'] for r in universe] != [r['coin'] for r in train_universe]:
        problems.append('the spot universe is not the TRAIN universe (collect it with --universe-from)')
    if spot_end < FIRST_DAY_MS + DAYS*DAY_MS:
        problems.append('the spot dataset ends before 2026-11-16 00:00 UTC')
    if perp_end < spot_end:
        problems.append('the perp dataset was not collected after the spot dataset')
    return problems


def report(days):
    out = {}
    for rule in RULES:
        series = account_series(days, rule)
        cash = sum(rule not in days.get(FIRST_DAY_MS + k*DAY_MS, {}) for k in range(DAYS))
        out[rule] = dict(steadiness(series, cash), series=series, steady=None)
        out[rule]['steady'] = steady(out[rule])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fresh', type=Path, required=True, help='spot dataset of the TRAIN universe')
    parser.add_argument('--perp', type=Path, required=True, help='perp dataset collected after it')
    parser.add_argument('--train-universe', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    universe = json.loads((args.fresh/'universe.json').read_bytes())
    problems = check_data(args.fresh, args.perp, universe, json.loads(args.train_universe.read_bytes()))
    if problems:
        raise SystemExit('not decisive: ' + '; '.join(problems))
    mapping = {c: m['perp'] for c, m in json.loads(H1_MAPPING.read_bytes())['mapping'].items()}   # frozen by H1
    with ProcessPoolExecutor(args.jobs) as pool:
        tasks = [(args.fresh, row, INTERVAL, args.perp, mapping[row['coin']], LIVE) for row in universe]
        days = rank_days(dict(pool.map(pair_days, tasks)))
    result = report(days)
    out = dict(verdict='V2', step='FRESH_DECISIVE', live=LIVE.name, first_day_ms=FIRST_DAY_MS, days=DAYS,
               thresholds=dict(annual=MIN_ANNUAL_PCT, positive_blocks=MIN_POSITIVE_BLOCKS,
                               worst_day=MIN_WORST_DAY_PCT, max_drawdown=MAX_DRAWDOWN_PCT),
               rules=result, steady=result['DAY']['steady'])
    args.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    for rule, s in result.items():
        print(f"{rule:9} annual {s['annual']:+.1f}% total {s['total']:+.2f}% positive days {s['positive_days']}/{DAYS} "
              f"blocks {s['positive_blocks']}/{len(s['blocks'])} worst day {s['worst_day']:+.2f}% "
              f"drawdown {s['max_drawdown']:.2f}% cash days {s['cash_days']} -> {'STEADY' if s['steady'] else 'no'}")
    print('V2: the hedged G2 meets the steadiness bar on fresh days' if out['steady'] else
          'V2: the hedged G2 does NOT meet the steadiness bar: stop criterion of V2 applies')


if __name__ == '__main__':
    main()
