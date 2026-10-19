"""Run the pre-registered grid candidates on a frozen Hyperliquid public dataset; in-sample vs holdout.

python -B -s -m research.research_files.grid_strategy_analysis DATASET OUTPUT.json [--intervals 5m 15m 1m]

Each candidate starts with fresh capital at the start of each window (no inventory carried into the holdout). The
screener test reproduces the user's Pine screener on the last 72 hours of the in-sample window (Pine `lookBack`):
selected = balance >= +10% and 10 <= cycles <= 30; then compares the selected and unselected coins on the holdout.
"""
import argparse
from decimal import Decimal
import json
import math
from pathlib import Path
from statistics import mean, median

from research.research_files.grid_strategy_lab import (
    PineParams, load_bars, percentage_quote_config, run_hybrid, run_pine, run_quote_engine, run_user_bands,
    summarize,
)

MINUTES = {'1m': 1, '5m': 5, '15m': 15, '1h': 60}
CANDIDATES = ('S0_STARK_QE', 'S1_STARK_QE_PCT', 'P0_PINE_FAITHFUL', 'P1_PINE_CAUSAL', 'P2_PINE_CAUSAL_ATR',
              'U1_USER_BANDS', 'H1_HYBRID_LOT_TP')


def spread_bps(dataset, pair_index):
    book = json.loads((Path(dataset)/'l2'/f'{pair_index}.json').read_bytes())
    bid, ask = Decimal(book['levels'][0][0]['px']), Decimal(book['levels'][1][0]['px'])
    return float(10000*(ask - bid)/((ask + bid)/2))


MAKER_FEE_RATE = 0.0004   # Hyperliquid Spot tier 0; --maker-fee only for a declared diagnostic
THROUGH_BPS = 0.          # --through-bps: a resting order fills only if the bar trades this far through it


def run_candidate(name, bars, minutes, start, end, spread, sz_decimals):
    window, costs = bars[:end], dict(fee=MAKER_FEE_RATE, through_bps=THROUGH_BPS)
    if name == 'S0_STARK_QE':
        return run_quote_engine(window, spread, sz_decimals=sz_decimals, trade_from=start, **costs), .5
    if name == 'S1_STARK_QE_PCT':
        return run_quote_engine(window, spread, sz_decimals=sz_decimals, trade_from=start, **costs,
                                config=percentage_quote_config(spread)), .5
    if name == 'H1_HYBRID_LOT_TP':
        return run_hybrid(window, minutes, trade_from=start, **costs), 0.
    if name == 'U1_USER_BANDS':
        return run_user_bands(window, minutes, trade_from=start, **costs), 0.
    params = PineParams(spacing='ATR') if name == 'P2_PINE_CAUSAL_ATR' else PineParams()
    return run_pine(window, minutes, params, causal=name != 'P0_PINE_FAITHFUL', trade_from=start, **costs), 0.


def analyze_coin(dataset, row, interval):
    bars = load_bars(dataset, row['pair_index'], interval)
    minutes = MINUTES[interval]
    warm = round(PineParams().kama_slow_period*PineParams().reference_minutes/minutes) + 2
    if len(bars) - warm < 200:
        return None
    middle = warm + (len(bars) - warm)//2
    spread = spread_bps(dataset, row['pair_index'])
    out = dict(coin=row['coin'], base=row['base'], spread_bps=spread, bars=len(bars), windows={})
    for label, (start, end) in (('in_sample', (warm, middle)), ('holdout', (middle, len(bars)))):
        out['windows'][label] = {}
        for name in CANDIDATES:
            result, base_fraction = run_candidate(name, bars, minutes, start, end, spread, row['sz_decimals'])
            metrics = summarize(bars, result, start, end, base_fraction)
            if metrics is not None:
                metrics.update(fills=result['fills'], fees=result['fees'], cycles=result['cycles'])
            out['windows'][label][name] = metrics
        hold = 100*(bars[end - 1].c/bars[start].c - 1)
        out['windows'][label]['BUY_AND_HOLD'] = dict(return_pct=hold)
    lookback = round(72*60/minutes)
    screen = run_pine(bars[:middle], minutes, causal=False, trade_from=max(warm, middle - lookback))
    metrics = summarize(bars, screen, max(warm, middle - lookback), middle, 0.)
    out['screener'] = dict(balance_pct=metrics['return_pct'] if metrics else None, cycles=screen['cycles'],
                           selected=bool(metrics and metrics['return_pct'] >= 10 and 10 <= screen['cycles'] <= 30))
    return out


def aggregate(coins, label, name, key='return_pct'):
    values = [c['windows'][label][name][key] for c in coins
              if c['windows'][label].get(name) and c['windows'][label][name].get(key) is not None]
    if not values:
        return None
    return dict(n=len(values), median=median(values), mean=mean(values), positive_share=sum(v > 0 for v in values)/len(values),
                worst=min(values), best=max(values))


ALPHA_PAIRS = (('P0_PINE_FAITHFUL', 'P1_PINE_CAUSAL'), ('H1_HYBRID_LOT_TP', 'P1_PINE_CAUSAL'),
               ('U1_USER_BANDS', 'P1_PINE_CAUSAL'), ('S1_STARK_QE_PCT', 'S0_STARK_QE'))
PAIRS = (('H1_HYBRID_LOT_TP', 'P1_PINE_CAUSAL'), ('H1_HYBRID_LOT_TP', 'S1_STARK_QE_PCT'),
         ('U1_USER_BANDS', 'P1_PINE_CAUSAL'), ('H1_HYBRID_LOT_TP', 'U1_USER_BANDS'),
         ('S1_STARK_QE_PCT', 'S0_STARK_QE'), ('P0_PINE_FAITHFUL', 'P1_PINE_CAUSAL'))


def sign_test(wins, n):
    """Two-sided exact binomial p-value under p=1/2 (coins are not independent: market-wide moves correlate them)."""
    if n == 0:
        return None
    k = min(wins, n - wins)
    return min(1., 2*sum(math.comb(n, i) for i in range(k + 1))/2**n)


def paired(coins, label, a, b, key='return_pct'):
    diffs = [c['windows'][label][a][key] - c['windows'][label][b][key] for c in coins
             if c['windows'][label].get(a) and c['windows'][label].get(b)]
    if not diffs:
        return None
    wins = sum(d > 0 for d in diffs)
    return dict(n=len(diffs), median_diff_pct=median(diffs), mean_diff_pct=mean(diffs), a_better_share=wins/len(diffs),
                sign_test_p=sign_test(wins, len(diffs)))


def analyze(dataset, intervals=('5m', '15m', '1m')):
    universe = json.loads((Path(dataset)/'universe.json').read_bytes())
    report = dict(dataset=str(dataset), candidates=list(CANDIDATES), fee_maker=MAKER_FEE_RATE, through_bps=THROUGH_BPS,
                  intervals={})
    for interval in intervals:
        coins = [c for c in (analyze_coin(dataset, row, interval) for row in universe) if c is not None]
        summary = {}
        for label in ('in_sample', 'holdout'):
            summary[label] = {name: dict(return_pct=aggregate(coins, label, name),
                                         excess_vs_hold_pct=aggregate(coins, label, name, 'excess_vs_hold_pct'),
                                         max_drawdown_pct=aggregate(coins, label, name, 'max_drawdown_pct'),
                                         hedged_pnl_pct=aggregate(coins, label, name, 'hedged_pnl_pct'),
                                         average_exposure=aggregate(coins, label, name, 'average_exposure'),
                                         alpha_pct=aggregate(coins, label, name, 'alpha_vs_average_exposure_pct'),
                                         average_committed=aggregate(coins, label, name, 'average_committed'),
                                         alpha_per_committed_pct=aggregate(coins, label, name, 'alpha_per_committed_pct'),
                                         final_exposure=aggregate(coins, label, name, 'final_exposure'))
                              for name in CANDIDATES}
            summary[label]['BUY_AND_HOLD'] = dict(return_pct=aggregate(coins, label, 'BUY_AND_HOLD'))
            gaps = [c['windows'][label]['P0_PINE_FAITHFUL']['return_pct'] - c['windows'][label]['P1_PINE_CAUSAL']['return_pct']
                    for c in coins if c['windows'][label]['P0_PINE_FAITHFUL'] and c['windows'][label]['P1_PINE_CAUSAL']]
            summary[label]['faithful_minus_causal_pct'] = dict(median=median(gaps), mean=mean(gaps)) if gaps else None
            summary[label]['paired'] = {f'{a}_vs_{b}': paired(coins, label, a, b) for a, b in PAIRS}
            summary[label]['paired_alpha'] = {f'{a}_vs_{b}': paired(coins, label, a, b, 'alpha_vs_average_exposure_pct')
                                              for a, b in ALPHA_PAIRS}
        selected = [c for c in coins if c['screener']['selected']]
        rest = [c for c in coins if not c['screener']['selected']]
        summary['screener'] = dict(
            selected=[c['coin'] for c in selected],
            holdout_P1_selected=aggregate(selected, 'holdout', 'P1_PINE_CAUSAL'),
            holdout_P1_unselected=aggregate(rest, 'holdout', 'P1_PINE_CAUSAL'),
            holdout_P0_selected=aggregate(selected, 'holdout', 'P0_PINE_FAITHFUL'))
        report['intervals'][interval] = dict(coins=coins, summary=summary)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--intervals', nargs='+', default=['5m', '15m', '1m'])
    parser.add_argument('--maker-fee', type=float, default=MAKER_FEE_RATE)
    parser.add_argument('--through-bps', type=float, default=THROUGH_BPS)
    args = parser.parse_args()
    globals()['MAKER_FEE_RATE'] = args.maker_fee
    globals()['THROUGH_BPS'] = args.through_bps
    report = analyze(args.dataset, tuple(args.intervals))
    args.output.write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    for interval, data in report['intervals'].items():
        print('==', interval, 'coins', len(data['coins']))
        for label in ('in_sample', 'holdout'):
            for name in CANDIDATES + ('BUY_AND_HOLD',):
                r = data['summary'][label][name]['return_pct']
                e = data['summary'][label][name].get('excess_vs_hold_pct')
                if r:
                    h = data['summary'][label][name].get('alpha_pct')
                    x = data['summary'][label][name].get('average_exposure')
                    print(f"  {label:9} {name:20} median {r['median']:7.2f}% mean {r['mean']:7.2f}% "
                          f"pos {r['positive_share']:.2f}" + (f" | excess med {e['median']:6.2f}%" if e else '')
                          + (f" | alpha med {h['median']:6.2f}% mean {h['mean']:6.2f}% pos {h['positive_share']:.2f} exp {x['median']:.2f}"
                             if h and x else ''))
            print('  ', label, 'faithful-causal', data['summary'][label]['faithful_minus_causal_pct'])
            for key, row in list(data['summary'][label]['paired'].items()) + [
                    ('ALPHA ' + k, v) for k, v in data['summary'][label]['paired_alpha'].items()]:
                if row:
                    print(f"     {key:40} median diff {row['median_diff_pct']:6.2f}% "
                          f"better {row['a_better_share']:.2f} p {row['sign_test_p']:.3g} n {row['n']}")
        print('  screener', json.dumps(data['summary']['screener'])[:600])


if __name__ == '__main__':
    main()
