"""G3 directional trend screen on Hyperliquid perps (docs/G3_TREND/PREREGISTRATION.md). Research only: no order.

python -B -s -m research.research_files.g3_trend_lab --data G3_PERP_DATA --output OUT.json
"""
import argparse
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
from statistics import mean, pstdev

from research.research_files.g3_trend_data import UNIVERSE_SIZE
from research.research_files.grid_strategy_lab import Bar, atr

HOUR, DAY = 3_600_000, 86_400_000
CAPITAL = 1000.
ATR_PERIOD, STOP_ATR, TRAIL_ATR = 14, 2., 3.
COSTS = dict(BASE=.00075, STRESS=.0015)    # per side: taker 4.5 bp + slippage 3 bp, and twice that
HOLDOUT_DAYS = 240
RANDOM_DRAWS, SEED = 1000, 0
TRAIN_P, HOLDOUT_P = .05, .10


@dataclass(frozen=True)
class Horizon:
    name: str
    interval: str
    channel: int


HORIZONS = (Horizon('H1D', '4h', 6), Horizon('H7D', '1d', 7), Horizon('H30D', '1d', 30))
STEP = {'4h': 4*HOUR, '1d': DAY}


class Funding:
    """Hourly funding of one perp as prefix sums: the sum of the rates settled in (a, b], and the missing hours."""
    def __init__(self, entries):
        rates = {}
        for r in entries:
            rates.setdefault(r['time'] - r['time'] % HOUR, float(r['fundingRate']))
        self.first = min(rates) if rates else 0
        last = max(rates) if rates else -HOUR
        self.sums, self.missing = [0.], [0]
        for t in range(self.first, last + HOUR, HOUR):
            self.sums.append(self.sums[-1] + rates.get(t, 0.))
            self.missing.append(self.missing[-1] + (t not in rates))

    def _index(self, t):
        """Number of settlement hours <= t that the series covers."""
        return min(max(0, (t - self.first)//HOUR + 1), len(self.sums) - 1)

    def between(self, a, b):
        i, j = self._index(a), self._index(b)
        return self.sums[j] - self.sums[i], self.missing[j] - self.missing[i]


def simulate(bars, horizon, start_ms, end_ms, cost, funding, slot):
    """One perp, one period: trades and the P&L by UTC day (events of signal bars inside [start_ms, end_ms))."""
    step, channel = STEP[horizon.interval], horizon.channel
    ranges = atr(bars, ATR_PERIOD)
    pnl, trades = defaultdict(float), []
    pos, pending = None, None

    def close(i, price, t, intrabar):
        nonlocal pos
        side, qty = pos['side'], pos['qty']
        pnl[t - t % DAY] += side*qty*(price - pos['mark']) - cost*qty*price
        paid, missing = funding.between(pos['t'], t)
        notional = qty*pos['entry']
        for h in range(pos['t'] - pos['t'] % HOUR + HOUR, t + 1, HOUR):           # settlements in (entry, exit]
            single, _ = funding.between(h - 1, h)
            pnl[h - h % DAY] -= side*single*notional
        trades.append(dict(side=side, entry_i=pos['i'], held=i - pos['i'] + intrabar, entry=pos['entry'], exit=price,
                           net=side*(price/pos['entry'] - 1) - 2*cost - side*paid, funding=-side*paid,
                           missing_funding=missing))
        pos = None

    for i, bar in enumerate(bars):
        if pending is not None:
            if pos is not None:
                close(i, bar.o, bar.t, 0)
            pos = dict(side=pending, qty=slot/bar.o, entry=bar.o, mark=bar.o, best=None, i=i, t=bar.t,
                       stop=bar.o - pending*STOP_ATR*ranges[i - 1])
            pnl[bar.t - bar.t % DAY] -= cost*slot
            pending = None
        if pos is not None:
            side, stop = pos['side'], pos['stop']
            if (side > 0 and bar.l <= stop) or (side < 0 and bar.h >= stop):
                close(i, min(bar.o, stop) if side > 0 else max(bar.o, stop), bar.t, 1)
        if pos is not None:
            pnl[bar.t - bar.t % DAY] += pos['side']*pos['qty']*(bar.c - pos['mark'])
            pos['mark'] = bar.c
            best = bar.c if pos['best'] is None else (max if pos['side'] > 0 else min)(pos['best'], bar.c)
            pos['best'] = best
            trail = best - pos['side']*TRAIL_ATR*ranges[i]
            pos['stop'] = max(pos['stop'], trail) if pos['side'] > 0 else min(pos['stop'], trail)
        last = i + 1 == len(bars) or bars[i + 1].t >= end_ms
        if pos is not None and last and bar.t >= start_ms:
            close(i, bar.c, bar.t + step - 1, 1)                     # period end: closed at the last close
            continue
        if bar.t < start_ms or last or i < channel or ranges[i] is None:
            continue
        window = bars[i - channel:i]
        signal = 1 if bar.c > max(b.h for b in window) else -1 if bar.c < min(b.l for b in window) else 0
        if signal and (pos is None or signal == -pos['side']):
            pending = signal
    return trades, pnl


def daily_metrics(pnl, start_ms, end_ms):
    days = range(start_ms - start_ms % DAY + (DAY if start_ms % DAY else 0), end_ms, DAY)
    returns = [pnl.get(d, 0.)/CAPITAL for d in days]
    equity, peak, drawdown = 1., 1., 0.
    for r in returns:
        equity += r
        peak, drawdown = max(peak, equity), max(drawdown, peak - equity)
    sd = pstdev(returns) if len(returns) > 1 else 0.
    return dict(days=len(returns), sharpe=mean(returns)/sd*math.sqrt(365) if sd else 0.,
                annual_return_pct=100*mean(returns)*365 if returns else 0., max_drawdown_pct=100*drawdown,
                total_return_pct=100*sum(returns))


def random_p(trades_by_perp, bars_by_perp, funding_by_perp, start_ms, end_ms, cost, draws=RANDOM_DRAWS, seed=SEED):
    """One-sided p of the strategy's mean net per trade against the same trades at random entries."""
    observed = [t['net'] for trades in trades_by_perp.values() for t in trades]
    if not observed:
        return None
    target = mean(observed)
    rng, hits = random.Random(seed), 0
    plans = []
    for name, trades in sorted(trades_by_perp.items()):
        bars = bars_by_perp[name]
        lo = bisect_left([b.t for b in bars], start_ms)
        hi = bisect_left([b.t for b in bars], end_ms)                # entries and exits are opens inside the period
        plans += [(bars, funding_by_perp[name], lo, hi, t['side'], max(1, t['held'])) for t in trades]
    for _ in range(draws):
        total = 0.
        for bars, funding, lo, hi, side, held in plans:
            held = min(held, hi - lo - 1)
            e = rng.randrange(lo, hi - held)
            paid, _ = funding.between(bars[e].t, bars[e + held].t)
            total += side*(bars[e + held].o/bars[e].o - 1) - 2*cost - side*paid
        hits += total/len(plans) >= target
    return (1 + hits)/(1 + draws)


def evaluate(horizon, bars_by_perp, funding_by_perp, start_ms, end_ms):
    slot = CAPITAL/UNIVERSE_SIZE
    out = {}
    for label, cost in COSTS.items():
        trades_by_perp, pnl = {}, defaultdict(float)
        for name in sorted(bars_by_perp):
            trades, daily = simulate(bars_by_perp[name], horizon, start_ms, end_ms, cost, funding_by_perp[name], slot)
            trades_by_perp[name] = trades
            for d, v in daily.items():
                if start_ms - start_ms % DAY <= d < end_ms:
                    pnl[d] += v
        trades = [t for ts in trades_by_perp.values() for t in ts]
        m = daily_metrics(pnl, start_ms, end_ms)
        m.update(trades=len(trades), mean_net_per_trade_pct=100*mean(t['net'] for t in trades) if trades else None,
                 win_rate=sum(t['net'] > 0 for t in trades)/len(trades) if trades else None,
                 funding_pct_of_capital=100*sum(t['funding']*slot for t in trades)/CAPITAL,
                 missing_funding_hours=sum(t['missing_funding'] for t in trades),
                 random_p=random_p(trades_by_perp, bars_by_perp, funding_by_perp, start_ms, end_ms, cost))
        out[label] = m
    return out


def buy_hold(daily_by_perp, start_ms, end_ms, cost=COSTS['BASE']):
    slot, pnl = CAPITAL/UNIVERSE_SIZE, defaultdict(float)
    for bars in daily_by_perp.values():
        held = [b for b in bars if start_ms <= b.t < end_ms]
        if not held:
            continue
        qty, mark = slot/held[0].o, held[0].o
        pnl[held[0].t] -= cost*slot
        for b in held:
            pnl[b.t] += qty*(b.c - mark)
            mark = b.c
        pnl[held[-1].t] -= cost*qty*mark
    return daily_metrics(pnl, start_ms, end_ms)


def qualifies(result):
    return result['BASE']['sharpe'] > 0 and result['STRESS']['sharpe'] > 0 and result['BASE']['random_p'] is not None \
        and result['BASE']['random_p'] <= TRAIN_P


def choose(train):
    """The qualifying horizon with the highest BASE net Sharpe on TRAIN, or None (G3 eliminated on TRAIN)."""
    passing = [(r['BASE']['sharpe'], name) for name, r in train.items() if qualifies(r)]
    return max(passing)[1] if passing else None


def holdout_passes(result, hold):
    return (result['BASE']['sharpe'] > 0 and result['STRESS']['sharpe'] > 0 and result['BASE']['random_p'] is not None
            and result['BASE']['random_p'] <= HOLDOUT_P and result['BASE']['sharpe'] >= hold['sharpe'])


def carry(funding_entries, start_ms, end_ms):
    rates = [float(r['fundingRate']) for r in funding_entries if start_ms <= r['time'] < end_ms]
    if not rates:
        return None
    return dict(hours=len(rates), annualized_pct=100*mean(rates)*24*365, positive_share=sum(r > 0 for r in rates)/len(rates))


def load(data):
    manifest = json.loads((data/'manifest.json').read_bytes())
    end_ms = manifest['summary']['end_ms']
    bars, funding = {'4h': {}, '1d': {}}, {}
    for name in manifest['summary']['universe']:
        for interval in bars:
            rows = json.loads((data/f'candles_{interval}'/f'{name}.json').read_bytes())
            bars[interval][name] = [Bar(r['t'], float(r['o']), float(r['h']), float(r['l']), float(r['c']), float(r['v']))
                                    for r in rows if r['T'] < end_ms]
        funding[name] = json.loads((data/'funding'/f'{name}.json').read_bytes())
    return manifest['summary'], bars, funding


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    summary, bars, entries = load(args.data)
    if len(summary['universe']) != UNIVERSE_SIZE:
        raise ValueError('the universe does not have the pre-registered size')
    funding = {name: Funding(e) for name, e in entries.items()}
    start, end = summary['window_start_ms'], summary['end_ms']
    split = end - end % DAY - HOLDOUT_DAYS*DAY
    report = dict(screen='G3_TREND', universe=summary['universe'], train=[start, split], holdout=[split, end],
                  costs=COSTS, buy_hold=dict(train=buy_hold(bars['1d'], start, split)), train_results={})
    for horizon in HORIZONS:
        report['train_results'][horizon.name] = evaluate(horizon, bars[horizon.interval], funding, start, split)
    report['chosen'] = choose(report['train_results'])
    if report['chosen']:
        horizon = next(h for h in HORIZONS if h.name == report['chosen'])
        report['buy_hold']['holdout'] = buy_hold(bars['1d'], split, end)
        report['holdout_result'] = evaluate(horizon, bars[horizon.interval], funding, split, end)
        report['passes'] = holdout_passes(report['holdout_result'], report['buy_hold']['holdout'])
    report['funding_carry'] = {period: {name: carry(e, a, b) for name, e in entries.items()}
                               for period, (a, b) in (('train', (start, split)), ('holdout', (split, end)))}
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show = lambda m: (f"Sharpe {m['sharpe']:+.2f} annual {m['annual_return_pct']:+.1f}% maxDD {m['max_drawdown_pct']:.1f}%"
                      + (f" trades {m['trades']} per-trade {m['mean_net_per_trade_pct']:+.2f}% win {m['win_rate']:.0%} "
                         f"funding {m['funding_pct_of_capital']:+.1f}% random p {m['random_p']:.3f}"
                         if m.get('trades') else ''))
    print(f"TRAIN buy-hold: {show(report['buy_hold']['train'])}")
    for name, r in report['train_results'].items():
        for label in COSTS:
            print(f"TRAIN {name:4} {label:6}: {show(r[label])}")
    if not report['chosen']:
        print('G3 ELIMINATED ON TRAIN: no horizon qualifies; the holdout is not read')
    else:
        print(f"CHOSEN {report['chosen']}; HOLDOUT buy-hold: {show(report['buy_hold']['holdout'])}")
        for label in COSTS:
            print(f"HOLDOUT {report['chosen']} {label}: {show(report['holdout_result'][label])}")
        print('G3 PASSES THE HOLDOUT: perp support and a Paper forward test are next' if report['passes']
              else 'G3 ELIMINATED ON THE HOLDOUT')
    for period, rows in report['funding_carry'].items():
        valid = [r for r in rows.values() if r]
        print(f"funding carry {period}: universe mean {mean(r['annualized_pct'] for r in valid):+.1f}%/yr, positive "
              f"hours {mean(r['positive_share'] for r in valid):.0%}")


if __name__ == '__main__':
    main()
