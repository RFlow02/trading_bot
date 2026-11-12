"""G5 premium crowding on Hyperliquid perps (docs/G5_CROWDING/PREREGISTRATION.md). Research only: no order.

python -B -s -m research.research_files.g5_crowding_lab --data G3_PERP_DATA --output OUT.json
"""
import argparse
from bisect import bisect_left
from collections import defaultdict
import json
import math
from pathlib import Path
import random
from statistics import mean

from research.research_files.g3_trend_data import UNIVERSE_SIZE
from research.research_files.g3_trend_lab import (CAPITAL, COSTS, DAY, HOLDOUT_DAYS, HOUR, Funding, daily_metrics,
                                                  integrity, load)

REBALANCE_DAYS = LOOKBACK_DAYS = 7
SIDE = 5                                    # longs and shorts per book
MIN_ENTRIES = 144                           # premium settlements required in a lookback
RANDOM_DRAWS, SEED = 1000, 0
TRAIN_P, HOLDOUT_P = .05, .10


def signal(entries, times, t):
    """Mean premium of the settlements in [t - LOOKBACK_DAYS, t), or None with fewer than MIN_ENTRIES."""
    i, j = bisect_left(times, t - LOOKBACK_DAYS*DAY), bisect_left(times, t)
    return mean(float(r['premium']) for r in entries[i:j]) if j - i >= MIN_ENTRIES else None


def book(signals):
    """{name: +1 long, -1 short}: the SIDE lowest signals long, the SIDE highest short; flat if a signal is missing."""
    if any(v is None for v in signals.values()):
        return {}
    ranked = sorted(signals, key=lambda name: (signals[name], name))
    return {**{name: 1 for name in ranked[:SIDE]}, **{name: -1 for name in ranked[-SIDE:]}}


def segments(start, end):
    return [(t, min(t + REBALANCE_DAYS*DAY, end)) for t in range(start, end, REBALANCE_DAYS*DAY)]


def unit(closes, funding, a, b):
    """A long of notional 1 set at the close before day `a` and held to the close of the day before `b`: its P&L by
    UTC day (marks at each close, funding paid at each settlement in (a, b]), its price growth and its funding."""
    base = closes[a - DAY]
    daily, mark, paid = {}, base, 0.
    for d in range(a, b, DAY):
        daily[d] = (closes[d] - mark)/base
        mark = closes[d]
    for h in range(a + HOUR, b + 1, HOUR):
        rate = funding.between(h - 1, h)[0]
        daily[(h - 1) - (h - 1) % DAY] -= rate
        paid += rate
    return daily, mark/base, paid


def run(segs, books, cache, cost):
    """Daily P&L of the books over the segments: positions reset to CAPITAL / (2 SIDE) at every rebalance, costs on
    the traded notional, the whole book closed at the end."""
    size = CAPITAL/(2*SIDE)
    pnl, held = defaultdict(float), {}
    turnover = funding = 0.
    for k, ((a, _), positions) in enumerate(zip(segs, books)):
        traded = sum(abs(positions.get(name, 0)*size - held.get(name, 0.)) for name in set(positions) | set(held))
        pnl[a] -= cost*traded
        turnover += traded
        held = {}
        for name, side in positions.items():
            daily, growth, paid = cache[k][name]
            for d, v in daily.items():
                pnl[d] += side*size*v
            held[name] = side*size*growth
            funding -= side*size*paid
    if segs:
        closing = sum(abs(v) for v in held.values())
        pnl[segs[-1][1] - DAY] -= cost*closing
        turnover += closing
    return pnl, turnover, funding


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.]*len(values)
    for r, i in enumerate(order):
        out[i] = float(r)
    return out


def rank_correlation(x, y):
    rx, ry = ranks(x), ranks(y)
    mx, my = mean(rx), mean(ry)
    sx = math.sqrt(sum((v - mx)**2 for v in rx))
    sy = math.sqrt(sum((v - my)**2 for v in ry))
    return sum((a - mx)*(b - my) for a, b in zip(rx, ry))/(sx*sy) if sx and sy else 0.


def random_p(segs, books, cache, names, start, end, cost, target, draws=RANDOM_DRAWS, seed=SEED):
    """One-sided p of the rule's net Sharpe against books of SIDE random longs and SIDE random shorts."""
    rng, hits = random.Random(seed), 0
    for _ in range(draws):
        drawn = []
        for positions in books:
            if not positions:
                drawn.append({})
                continue
            pick = rng.sample(names, 2*SIDE)
            drawn.append({**{name: 1 for name in pick[:SIDE]}, **{name: -1 for name in pick[SIDE:]}})
        hits += daily_metrics(run(segs, drawn, cache, cost)[0], start, end)['sharpe'] >= target
    return (1 + hits)/(1 + draws)


def evaluate(closes, funding, entries, start, end, btc='BTC', draws=RANDOM_DRAWS):
    names = sorted(closes)
    times = {name: [r['time'] for r in entries[name]] for name in names}
    segs = segments(start, end)
    signals = [{name: signal(entries[name], times[name], a) for name in names} for a, _ in segs]
    books = [book(s) for s in signals]
    cache = [{name: unit(closes[name], funding[name], a, b) for name in names} for a, b in segs]
    out = {}
    for label, cost in COSTS.items():
        pnl, turnover, paid = run(segs, books, cache, cost)
        m = daily_metrics(pnl, start, end)
        days = range(start, end, DAY)
        moves = [(pnl.get(d, 0.)/CAPITAL, closes[btc][d]/closes[btc][d - DAY] - 1) for d in days]
        mv, mx = mean(v for v, _ in moves), mean(x for _, x in moves)
        variance = sum((x - mx)**2 for _, x in moves)
        m.update(turnover_capitals=turnover/CAPITAL, funding_pct=100*paid/CAPITAL,
                 costs_pct=100*cost*turnover/CAPITAL,
                 price_pct=m['total_return_pct'] - 100*paid/CAPITAL + 100*cost*turnover/CAPITAL,
                 beta_to_btc=sum((v - mv)*(x - mx) for v, x in moves)/variance if variance else None,
                 books=sum(bool(b) for b in books))
        if label == 'BASE':
            m['random_p'] = random_p(segs, books, cache, names, start, end, cost, m['sharpe'], draws)
        out[label] = m
    weekly = [rank_correlation([s[name] for name in names], [cache[k][name][1] - 1 - cache[k][name][2] for name in names])
              for k, s in enumerate(signals) if books[k]]
    out['mean_rank_correlation'] = mean(weekly) if weekly else None
    out['last_books'] = {str(segs[k][0]): books[k] for k in range(max(0, len(segs) - 3), len(segs))}
    return out


def passes(result, p_limit):
    return result['BASE']['sharpe'] > 0 and result['STRESS']['sharpe'] > 0 and result['BASE']['random_p'] <= p_limit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    summary, bars, entries = load(args.data)
    if len(summary['universe']) != UNIVERSE_SIZE:
        raise ValueError('the universe does not have the pre-registered size')
    start = summary['window_start_ms'] + (-summary['window_start_ms']) % DAY
    end = summary['end_ms'] - summary['end_ms'] % DAY
    split = end - HOLDOUT_DAYS*DAY
    funding = {name: Funding(e, start, end) for name, e in entries.items()}
    problems = integrity(summary, bars, funding, start, end)
    problems += [f'{name}: premium missing' for name, e in entries.items() if any(r.get('premium') is None for r in e)]
    if problems:
        raise ValueError('data integrity refuses the screen: ' + '; '.join(problems))
    closes = {name: {b.t: b.c for b in rows} for name, rows in bars['1d'].items()}
    report = dict(screen='G5_CROWDING', universe=summary['universe'], train=[start, split], holdout=[split, end],
                  costs=COSTS, train_result=evaluate(closes, funding, entries, start, split))
    report['train_passes'] = passes(report['train_result'], TRAIN_P)
    if report['train_passes']:
        report['holdout_result'] = evaluate(closes, funding, entries, split, end)
        report['holdout_passes'] = passes(report['holdout_result'], HOLDOUT_P)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show = lambda m: (f"Sharpe {m['sharpe']:+.2f} annual {m['annual_return_pct']:+.1f}% maxDD {m['max_drawdown_pct']:.1f}% "
                      f"price {m['price_pct']:+.1f}% funding {m['funding_pct']:+.1f}% costs {m['costs_pct']:.1f}% "
                      f"turnover {m['turnover_capitals']:.1f}x beta {m['beta_to_btc']:+.2f} books {m['books']}"
                      + (f" random p {m['random_p']:.3f}" if 'random_p' in m else ''))
    for period in ('train', 'holdout'):
        result = report.get(f'{period}_result')
        if result:
            for label in COSTS:
                print(f"{period.upper()} {label:6}: {show(result[label])}")
            print(f"{period.upper()} mean weekly rank correlation signal vs next week: "
                  f"{result['mean_rank_correlation']:+.3f}")
    if not report['train_passes']:
        print('G5 ELIMINATED ON TRAIN: the holdout is not read')
    else:
        print('G5 PASSES THE HOLDOUT: perp support and a Paper forward test are next' if report['holdout_passes']
              else 'G5 ELIMINATED ON THE HOLDOUT')


if __name__ == '__main__':
    main()
