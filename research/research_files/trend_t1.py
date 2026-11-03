"""Trend T1 (docs/TREND_T1/PREREGISTRATION.md): a daily long/short time-series momentum sleeve on BTC and ETH perps.

Research only: no order, no account. Daily simulation on public 1d perp candles and hourly funding.

python -E -s -B -m research.research_files.trend_t1 --data DAILY_PERP_DATASET --output OUT.json
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from math import log, prod, sqrt
from pathlib import Path
from statistics import correlation, mean, stdev

from research.research_files.grid_v2_hedge_h1 import HOUR, PERP_TAKER_FEE
from research.research_files.hyperliquid_daily_perp_data import COINS, DAY_MS

CAPITAL = 10_000.
LOOKBACKS = (20, 60, 120)
VOL_DAYS = 30
VOL_TARGET = .30
WARMUP_DAYS = 150
BAND = .10
SLIPPAGE = .0002
MIN_SHARPE = .5
LEAST_SEEN_MS = 1_780_272_000_000       # 2026-06-01 00:00 UTC


def sign(x):
    return (x > 0) - (x < 0)


def load(dataset, coins=COINS):
    """coin -> dict(candles={day: (open, close)} of the days with trades, rates={hour: rate})."""
    market = {}
    for coin in coins:
        rows = json.loads((Path(dataset)/'candles'/f'{coin}_1d.json').read_bytes())
        rates = {}
        for r in json.loads((Path(dataset)/'funding'/f'{coin}.json').read_bytes()):
            rates.setdefault(r['time'] - r['time'] % HOUR, float(r['fundingRate']))
        # Amendment A1: a candle without trades is no market (the venue serves such candles before 2023-02-26)
        market[coin] = dict(candles={r['t']: (float(r['o']), float(r['c'])) for r in rows if r['n'] > 0}, rates=rates)
    return market


def window(market):
    """Every day from the first with WARMUP_DAYS closes of each coin before it to the last closed day of all coins."""
    first = max(sorted(m['candles'])[WARMUP_DAYS] for m in market.values())
    last = min(max(m['candles']) for m in market.values())
    return list(range(first, last + DAY_MS, DAY_MS))


def closes(candles, last):
    """day -> the last close at or before it, from the first candle to `last`."""
    grid, close = {}, None
    for day in range(min(candles), last + DAY_MS, DAY_MS):
        close = candles[day][1] if day in candles else close
        grid[day] = close
    return grid


def target_weight(grid, day, lookbacks=LOOKBACKS, scaled=True):
    """w_t at the close of `day`: the mean sign of the lookback returns, scaled to VOL_TARGET and capped at 1."""
    s = sum(sign(grid[day]/grid[day - n*DAY_MS] - 1) for n in lookbacks)/len(lookbacks)
    if not scaled:
        return s
    path = [grid[day - k*DAY_MS] for k in range(VOL_DAYS, -1, -1)]
    sigma = stdev(log(b/a) for a, b in zip(path, path[1:]))*sqrt(365)
    return s*(1. if sigma <= VOL_TARGET else VOL_TARGET/sigma)


def simulate(market, days, *, lookbacks=LOOKBACKS, cost=1., scaled=True):
    """The sleeve from cash at the close before days[0]: per day the equity, its return and the attributions."""
    grids = {coin: closes(m['candles'], days[-1]) for coin, m in market.items()}
    rate = (PERP_TAKER_FEE + SLIPPAGE)*cost
    equity, qty = CAPITAL, dict.fromkeys(market, 0.)
    out = dict(equity=[], returns=[], long=0., short=0., fees=0., funding=0., trades=0, missing_days=0)

    def book(q, amount):
        out['long' if q > 0 else 'short'] += amount if q else 0.

    for day in days:
        before, previous = equity, day - DAY_MS
        for coin, m in market.items():
            q, last_close = qty[coin], grids[coin][previous]
            day_rates = sum(m['rates'].get(day + h*HOUR, 0.) for h in range(24))
            if day not in m['candles']:                  # no trade; marked at the last close
                out['missing_days'] += 1
                pay = q*last_close*day_rates
                book(q, -pay)
                out['funding'] -= pay
                equity -= pay
                continue
            o, c = m['candles'][day]
            gap = q*(o - last_close)
            book(q, gap)
            equity += gap
            if previous in m['candles']:                 # the target of a missing day is never traded
                target, held = target_weight(grids[coin], previous, lookbacks, scaled)*before/2, q*o
                if sign(target) != sign(held) or abs(target - held) > BAND*before/2:
                    fee = abs(target - held)*rate
                    out['fees'] += fee
                    out['trades'] += 1
                    equity -= fee
                    q = qty[coin] = target/o
            pay = q*o*day_rates
            move = q*(c - o) - pay
            book(q, move)
            out['funding'] -= pay
            equity += move
        out['equity'].append(equity)
        out['returns'].append(equity/before - 1)
    return out


def hold(market, days):
    """Daily returns of BTC + ETH 50/50 bought at the first open with the same costs and held (no funding)."""
    first, rate = days[0], PERP_TAKER_FEE + SLIPPAGE
    grids = {coin: closes(m['candles'], days[-1]) for coin, m in market.items()}
    units = {coin: CAPITAL/2*(1 - rate)/m['candles'][first][0] for coin, m in market.items()}
    values = [CAPITAL] + [sum(units[coin]*grids[coin][day] for coin in market) for day in days]
    return [b/a - 1 for a, b in zip(values, values[1:])]


def month(day):
    return datetime.fromtimestamp(day/1000, timezone.utc).strftime('%Y-%m')


def compound(returns):
    return prod(1 + r for r in returns) - 1


def sharpe(returns):
    deviation = stdev(returns) if len(returns) > 1 else 0.
    return mean(returns)/deviation*sqrt(365) if deviation else None


def metrics(returns, days):
    curve, peak, drawdown, longest, run = [], 1., 0., 0, 0
    for r in returns:
        curve.append((curve[-1] if curve else 1.)*(1 + r))
        peak = max(peak, curve[-1])
        drawdown = max(drawdown, 1 - curve[-1]/peak)
        run = 0 if curve[-1] >= peak else run + 1
        longest = max(longest, run)
    months = {}
    for day, r in zip(days, returns):
        months.setdefault(month(day), []).append(r)
    by_month = [compound(rs) for rs in months.values()]
    total = compound(returns)
    return dict(days=len(returns), total=total, annual=(1 + total)**(365/len(returns)) - 1,
                volatility=(stdev(returns) if len(returns) > 1 else 0.)*sqrt(365), sharpe=sharpe(returns),
                max_drawdown=drawdown, longest_drawdown_days=longest, worst_day=min(returns),
                positive_months=f'{sum(m > 0 for m in by_month)}/{len(by_month)}')


def verdict(returns):
    half = len(returns)//2
    checks = dict(sharpe_at_least_min=(sharpe(returns) or 0.) >= MIN_SHARPE,
                  total_positive=compound(returns) > 0, first_half_positive=compound(returns[:half]) > 0,
                  second_half_positive=compound(returns[half:]) > 0)
    return dict(passes=all(checks.values()), checks=checks, first_half=compound(returns[:half]),
                second_half=compound(returns[half:]))


def screen(market):
    days = window(market)
    run = simulate(market, days)
    base = hold(market, days)
    down_days = [r for r, b in zip(run['returns'], base) if b < 0]
    months = {}
    for day, r, b in zip(days, run['returns'], base):
        months.setdefault(month(day), ([], []))
        months[month(day)][0].append(r)
        months[month(day)][1].append(b)
    down_months = {m: compound(rs) for m, (rs, bs) in months.items() if compound(bs) < 0}
    recent = [i for i, day in enumerate(days) if day >= LEAST_SEEN_MS]
    variants = {**{f'lookback_{n}_only': dict(lookbacks=(n,)) for n in LOOKBACKS},
                'costs_x2': dict(cost=2.), 'no_volatility_scaling': dict(scaled=False)}
    return dict(
        window=dict(first_ms=days[0], last_ms=days[-1], days=len(days), missing_days=run['missing_days']),
        verdict=verdict(run['returns']),
        t1=dict(metrics(run['returns'], days), long=run['long']/CAPITAL, short=run['short']/CAPITAL,
                fees_and_slippage=run['fees']/CAPITAL, funding=run['funding']/CAPITAL, trades=run['trades']),
        hold_50_50=metrics(base, days), correlation_with_hold=correlation(run['returns'], base),
        t1_on_hold_down_days=dict(days=len(down_days), compound=compound(down_days)),
        t1_on_hold_down_months=down_months,
        least_seen_from_2026_06_01=metrics([run['returns'][i] for i in recent], [days[i] for i in recent])
        if len(recent) > 1 else None,
        descriptive_variants={name: metrics(simulate(market, days, **change)['returns'], days)
                              for name, change in variants.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = dict(schema='STARK_TREND_T1_SCREEN_V1', dataset=args.data.name,
                  manifest_sha256=hashlib.sha256((args.data/'manifest.json').read_bytes()).hexdigest(),
                  **screen(load(args.data)))
    args.output.write_text(json.dumps(result, indent=1), encoding='utf-8')
    print(json.dumps(dict(window=result['window'], verdict=result['verdict'],
                          t1={k: result['t1'][k] for k in ('total', 'annual', 'sharpe', 'max_drawdown')}), indent=1))


if __name__ == '__main__':
    main()
