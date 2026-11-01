"""G2-R: the G2 policy with coin rotation (docs/G2_ROTATION/PREREGISTRATION.md, PREREGISTRATION_R2.md). Research
only: no order.

python -B -s -m research.research_files.g2_rotation_lab --dataset HL_PUBLIC_5M_DATASET --output OUT.json
python -B -s -m research.research_files.g2_rotation_lab --r2 --dataset HL_PUBLIC_5M_DATASET --output OUT.json
python -B -s -m research.research_files.g2_rotation_lab --r2-seen --dataset G2_R_DATASET --output OUT.json
"""
import argparse
from bisect import bisect_left
from dataclasses import replace
import json
from pathlib import Path

from quote_engine.quote_files.adaptive_grid import (G2Config, Lot, desired_orders, grid_spacing, keep_resting,
                                                    seed_lots, trend_z)
from research.research_files.grid_strategy_lab import MAKER_FEE, MIN_NOTIONAL, load_bars
from research.research_files.grid_v2_lab import (TAKER_FEE, FifoBook, add_lot, market_cache, selection_score,
                                                 trailing_notional)

MINUTES, BAR, DAY = 5, 300_000, 86_400_000
CONFIG = G2Config(anchor='KAMA_MIN', k=1., levels=6, asks='LOT_TP', inventory_cap=.75, start_base=.5, trend='WIDEN',
                  trend_strength=2., hysteresis=0.)      # the live G2 with hysteresis 0 (bands follow the KAMA)
CAPITAL, K = 3000., 3
SLIPPAGE = .001                                          # on every taker trade: entry seeds and SELL exits
MIN_NOTIONAL_24H = 200_000.
SCORE_DAYS = 1
SPLIT = 1_792_800_000_000                                # 2026-10-24 00:00 UTC: TRAIN before, HOLDOUT from
PERIODS = dict(NONE=None, D24=DAY, H4=4*3_600_000)
VARIANTS = ('NONE', 'D24_SELL', 'D24_PARK', 'H4_SELL', 'H4_PARK')
THROUGH_BPS = (0., 5.)
NOSEED = replace(CONFIG, start_base=0.)                  # R2: an entering coin only places its bids
R2_VARIANTS = dict(LIVE=('NONE', CONFIG), NOSEED=('NONE', NOSEED), NOSEED_H4_PARK=('H4_PARK', NOSEED))
R2_START = SPLIT + 4*DAY                                 # 2026-10-28 00:00 UTC: the first day R2 can be judged on
R2_MIN_DAYS = 4


class CoinGrid:
    """One coin's G2 state, stepped bar by bar exactly as grid_v2_lab.run_g2; inactive (parked) it places no bids
    and only its lots' own asks rest."""
    def __init__(self, bars, cache, *, config=CONFIG, through_bps=0., fee=MAKER_FEE):
        self.bars, self.cache, self.config, self.fee = bars, cache, config, fee
        self.through = through_bps/10000
        self.closes = [b.c for b in bars]
        self.book, self.lots, self.resting = FifoBook(0.), [], {}
        self.lot_notional, self.seed_notional, self.slippage, self.active = 0., 0., 0., False
        self.taker_notional = 0.

    def activate(self, quote, i, slippage=SLIPPAGE):
        """Adds quote; lot notional = equity at the open of bar i / levels; without lots, the start fraction of that
        equity is bought at the first step."""
        self.book.quote += quote
        equity = self.book.quote + self.book.base*self.bars[i].o
        self.lot_notional = equity/self.config.levels
        self.seed_notional = 0. if self.lots else equity*self.config.start_base
        self.slippage, self.active = slippage, True

    def park(self):
        self.active, self.resting, self.seed_notional = False, {}, 0.

    def take_quote(self):
        quote, self.book.quote = self.book.quote, 0.
        return quote

    def liquidate(self, i, slippage=SLIPPAGE):
        """Every lot sold at the open of bar i, taker fee and slippage."""
        price = self.bars[i].o*(1 - slippage)
        for lot in self.lots:
            self.taker_notional += lot.quantity*price
            self.book.sell(lot.quantity, price, TAKER_FEE, key=lot.level)
        if self.book.base > 1e-12:
            self.taker_notional += self.book.base*price
            self.book.sell(self.book.base, price, TAKER_FEE)
        self.lots = []
        self.park()

    def equity(self, price):
        return self.book.equity(price)

    def step(self, i):
        config, bar, j = self.config, self.bars[i], i - 1
        anchor = self.cache[config.anchor][j] if j >= 0 else None
        if anchor is None:
            return
        sigmas, slow = self.cache['sigma'], self.cache['KAMA_SLOW']
        spacing = grid_spacing(config, sigmas[j])
        if spacing is None:
            return
        reference, step = self.closes[j], round(60/MINUTES)
        if self.active and self.seed_notional:
            price = bar.o*(1 + self.slippage)
            self.taker_notional += self.seed_notional
            quantity = self.book.buy(self.seed_notional, price, TAKER_FEE,
                                     keys=tuple(range(-1, -config.levels - 1, -1)))
            self.lots = seed_lots(config, quantity, price, spacing)
            self.seed_notional = 0.
        z = trend_z(slow[j], slow[j - step], sigmas[j]) if j >= step else None
        bids, asks = desired_orders(config, anchor=anchor, reference=reference, spacing=spacing, quote=self.book.quote,
                                    base=self.book.base, lots=self.lots, lot_notional=self.lot_notional,
                                    min_notional=MIN_NOTIONAL, trend=z)
        held = []
        for level, price, amount in (bids if self.active else []):
            if keep_resting(config, price, self.resting.get(level), spacing) and self.resting[level] < reference:
                price = self.resting[level]
            held.append((level, price, amount))
        bids, self.resting = held, {level: price for level, price, _ in held}
        sold = set()
        for key, price, quantity in asks:
            if bar.h > price*(1 + self.through):
                self.book.sell(quantity, price, self.fee, key=key)
                sold.add(key)
        if sold:
            self.lots = [lot for lot in self.lots if lot.level not in sold]
        for level, price, amount in bids:
            if bar.l < price*(1 - self.through):
                quantity = self.book.buy(amount, price, self.fee, keys=(level,))
                self.lots = add_lot(self.lots, Lot(level, quantity, price*(1 + spacing)))


def plan(active, scores, k=K):
    """(leaving, entering): the k best scored coins are selected and an active coin among them keeps its slot;
    entering coins take free slots first, then replace leaving coins, the worst scored first."""
    ranked = sorted((c for c, s in scores.items() if s is not None), key=lambda c: (-scores[c], c))[:k]
    entering = [c for c in ranked if c not in active]
    leaving = sorted((c for c in active if c not in ranked),
                     key=lambda c: (scores.get(c) is not None, scores.get(c) or 0., c))
    return leaving[:max(0, len(entering) - (k - len(active)))], entering


def score_table(data, times):
    """At each rotation time: the coin's trailing 24 h policy round-trip profit, None if not eligible."""
    table = {}
    for t in times:
        row = {}
        for coin, d in data.items():
            end = bisect_left(d['times'], t)
            ok = end < len(d['times']) and trailing_notional(d['bars'], MINUTES, end) >= MIN_NOTIONAL_24H
            row[coin] = selection_score(d['bars'], MINUTES, CONFIG, end, days=SCORE_DAYS, cache=d['cache']) \
                if ok else None
        table[t] = row
    return table


def rotation_times(variant, start, end):
    period = PERIODS[variant.split('_')[0]]
    return [start] if period is None else list(range(start, end, period))


def portfolio_alpha(net_pct, exposures, coin_returns_pct):
    """Net return minus a constant hold of each coin at the strategy's average exposure to it."""
    return net_pct - sum(exposures[c]*coin_returns_pct[c] for c in exposures)


def run_portfolio(data, scores, variant, start, end, through_bps=0., config=CONFIG):
    exit_mode = variant.split('_')[1] if '_' in variant else None
    timeline = list(range(start, end, BAR))
    rotations = set(rotation_times(variant, start, end))
    index = {coin: {t: i for i, t in enumerate(d['times'])} for coin, d in data.items()}
    grids, retired, active, cash = {}, [], [], CAPITAL
    last = {}
    exposure_sum, curve, events = {}, [], []

    def bar_at(coin, t):
        return min(bisect_left(data[coin]['times'], t), len(data[coin]['times']) - 1)

    for t in timeline:
        if t in rotations:
            leaving, entering = plan(active, scores[t])
            pools = []
            for coin in leaving:
                grid, i = grids[coin], bar_at(coin, t)
                if exit_mode == 'SELL':
                    grid.liquidate(i)
                    retired.append(grids.pop(coin))
                else:
                    grid.park()
                pools.append(grid.take_quote())
                active.remove(coin)
                events.append(dict(t=t, leave=coin))
            free = K - len(active) - len(pools)
            for n, coin in enumerate(entering):
                if n < free:
                    quote, cash = cash/(free - n), cash - cash/(free - n)
                else:
                    quote = pools[n - free]
                grid = grids.get(coin) or CoinGrid(data[coin]['bars'], data[coin]['cache'], config=config,
                                                   through_bps=through_bps)
                grids[coin] = grid
                i = bar_at(coin, t)
                last.setdefault(coin, data[coin]['bars'][max(0, i - 1)].c)
                grid.activate(quote, i)
                active.append(coin)
                events.append(dict(t=t, enter=coin))
            idle = sum(grids[c].take_quote() for c in grids if c not in active)
            for coin in active:
                grids[coin].book.quote += idle/len(active)
        for coin, grid in grids.items():
            i = index[coin].get(t)
            if i is not None:
                grid.step(i)
                last[coin] = data[coin]['bars'][i].c
        equity = cash + sum(grid.equity(last[c]) for c, grid in grids.items())
        curve.append(equity)
        for coin, grid in grids.items():
            exposure_sum[coin] = exposure_sum.get(coin, 0.) + grid.book.base*last[coin]/equity
    exposures = {coin: s/len(timeline) for coin, s in exposure_sum.items()}
    coin_returns = {}
    for coin in exposures:
        times, bars = data[coin]['times'], data[coin]['bars']
        a, b = bisect_left(times, start), bisect_left(times, end)
        coin_returns[coin] = 100*(bars[b - 1].c/bars[max(0, a - 1)].c - 1)
    peak, drawdown = CAPITAL, 0.
    for e in curve:
        peak, drawdown = max(peak, e), max(drawdown, 1 - e/peak)
    net = 100*(curve[-1]/CAPITAL - 1)
    every = list(grids.values()) + retired
    return dict(variant=variant, through_bps=through_bps, net_pct=net,
                alpha_pct=portfolio_alpha(net, exposures, coin_returns), max_drawdown_pct=100*drawdown,
                rotations=sum('leave' in e for e in events), coins=sorted(exposures),
                realized=sum(g.book.realized for g in every), fills=sum(g.book.buys + g.book.sells for g in every),
                fees=sum(g.book.fees for g in every), taker_notional=sum(g.taker_notional for g in every),
                exposures=exposures, coin_returns_pct=coin_returns, events=events)


def choose(train):
    """The rotation variant with alpha > 0 at both throughs and the highest alpha at through 0, if above NONE."""
    ok = [v for v in VARIANTS[1:] if all(train[v][f'{t:g}']['alpha_pct'] > 0 for t in THROUGH_BPS)]
    if not ok:
        return None
    best = max(ok, key=lambda v: train[v]['0']['alpha_pct'])
    return best if train[best]['0']['alpha_pct'] > train['NONE']['0']['alpha_pct'] else None


def holdout_passes(hold, chosen):
    return (all(hold[chosen][f'{t:g}']['alpha_pct'] > 0 for t in THROUGH_BPS)
            and hold[chosen]['0']['alpha_pct'] > hold['NONE']['0']['alpha_pct'])


def evaluate_r2(data, start, end):
    scores = score_table(data, rotation_times('H4_PARK', start, end))
    return {name: {f'{t:g}': run_portfolio(data, scores, variant, start, end, t, config)
                   for t in THROUGH_BPS} for name, (variant, config) in R2_VARIANTS.items()}


def r2_passes(results):
    alpha = lambda name, t='0': results[name][t]['alpha_pct']
    return (all(alpha('NOSEED_H4_PARK', f'{t:g}') > 0 for t in THROUGH_BPS)
            and alpha('NOSEED_H4_PARK') > max(alpha('LIVE'), alpha('NOSEED')))


def load(dataset):
    dataset = Path(dataset)
    universe = json.loads((dataset/'universe.json').read_bytes())
    data = {}
    for row in universe:
        bars = load_bars(dataset, row['pair_index'], '5m')
        if bars:
            data[row['coin']] = dict(bars=bars, times=[b.t for b in bars], cache=market_cache(bars, MINUTES))
    end_ms = json.loads((dataset/'manifest.json').read_bytes())['summary']['end_ms']
    return data, end_ms - end_ms % BAR


def evaluate(data, variants, start, end):
    times = sorted({t for v in variants for t in rotation_times(v, start, end)})
    scores = score_table(data, times)
    return {v: {f'{t:g}': run_portfolio(data, scores, v, start, end, t) for t in THROUGH_BPS} for v in variants}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--r2', action='store_true', help='the R2 decision on days from 2026-10-28')
    mode.add_argument('--r2-seen', action='store_true', help='R2 on the already-seen G2-R windows, descriptive')
    args = parser.parse_args(argv)
    data, end = load(args.dataset)
    if args.r2 or args.r2_seen:
        return main_r2(args, data, end)
    first = min(d['times'][0] for d in data.values())
    start = first - first % DAY + 3*DAY                  # the first day boundary with 2 whole days of history
    report = dict(study='G2_ROTATION', coins=sorted(data), train=[start, SPLIT], holdout=[SPLIT, end],
                  train_results=evaluate(data, VARIANTS, start, SPLIT))
    report['chosen'] = choose(report['train_results'])
    if report['chosen']:
        report['holdout_results'] = evaluate(data, ('NONE', report['chosen']), SPLIT, end)
        report['passes'] = holdout_passes(report['holdout_results'], report['chosen'])
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    show = lambda r: (f"alpha {r['alpha_pct']:+.2f}% net {r['net_pct']:+.2f}% DD {r['max_drawdown_pct']:.1f}% "
                      f"rotations {r['rotations']} coins {len(r['coins'])} realized {r['realized']:+.1f} "
                      f"taker {r['taker_notional']:.0f} fills {r['fills']}")
    for period in ('train', 'holdout'):
        for v, rows in report.get(f'{period}_results', {}).items():
            for t, r in rows.items():
                print(f"{period.upper():7} {v:9} through {t}: {show(r)}")
    if not report['chosen']:
        print('ROTATION REJECTED ON TRAIN: the live G2 stays; the holdout is not read')
    else:
        print(f"CHOSEN {report['chosen']}: " + ('PASSES THE HOLDOUT: a forward confirmation is next'
                                               if report['passes'] else 'FAILS THE HOLDOUT: the live G2 stays'))


def main_r2(args, data, end):
    show = lambda r: (f"alpha {r['alpha_pct']:+.2f}% net {r['net_pct']:+.2f}% DD {r['max_drawdown_pct']:.1f}% "
                      f"rotations {r['rotations']} realized {r['realized']:+.1f} taker {r['taker_notional']:.0f}")
    if args.r2:
        if end - R2_START < R2_MIN_DAYS*DAY:
            raise ValueError(f'the R2 window needs {R2_MIN_DAYS} days from 2026-10-28: no verdict on this collection')
        windows = dict(R2=(R2_START, end))
    else:
        first = min(d['times'][0] for d in data.values())
        windows = dict(SEEN_TRAIN=(first - first % DAY + 3*DAY, SPLIT), SEEN_HOLDOUT=(SPLIT, end))
    report = dict(study='G2_ROTATION_R2', seen=args.r2_seen, coins=sorted(data),
                  windows={name: dict(window=list(w), results=evaluate_r2(data, *w)) for name, w in windows.items()})
    if args.r2:
        report['passes'] = r2_passes(report['windows']['R2']['results'])
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for name, w in report['windows'].items():
        for variant, rows in w['results'].items():
            for t, r in rows.items():
                print(f"{name:12} {variant:14} through {t}: {show(r)}")
    if args.r2:
        print('R2 PASSES: a second forward window is next' if report['passes'] else 'R2 FAILS: rotation closed for G2')


if __name__ == '__main__':
    main()
