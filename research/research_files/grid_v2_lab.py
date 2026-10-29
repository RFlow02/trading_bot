"""Causal bar simulation of the G2 policy (quote_engine/quote_files/adaptive_grid.py) with FIFO P&L attribution.

Same fill model as grid_strategy_lab's causal candidates: every resting order is decided at the bar open from bars
<= i-1; a bid at P fills only if low < P*(1 - through), an ask only if high > P*(1 + through); bids are funded by the
quote held at the open, asks sell only inventory held at the open; fills change the state from the next bar.
"""
from collections import deque
import math

from market_data.market_files.pine_kama import kama
from quote_engine.quote_files.adaptive_grid import (
    BUYBACK_KEY0, MIN_SPACING, Lot, add_buyback, desired_orders, grid_spacing, keep_resting, seed_lots, trend_z,
)
from research.research_files.grid_strategy_lab import CAPITAL, MAKER_FEE, MIN_NOTIONAL, PineParams

TAKER_FEE = 0.0007        # Hyperliquid Spot tier 0 taker: the optional start inventory is bought at the open


class FifoBook:
    """Quote/base with fees; realized P&L (cost includes the buy fee) by specific lot when a sale names its lot
    (LOT_TP), otherwise FIFO over anonymous purchases (ANCHOR)."""
    def __init__(self, quote):
        self.quote, self.base, self.fees, self.buys, self.sells, self.realized = quote, 0., 0., 0, 0, 0.
        self._lots = deque()            # anonymous (quantity, cost per unit)
        self._named = {}                # lot key -> (quantity, cost per unit)

    def buy(self, notional, price, fee, keys=()):
        """keys: split the purchase into equal named lots (one per key); none -> one anonymous FIFO lot."""
        quantity = notional*(1 - fee)/price
        self.quote -= notional
        self.base += quantity
        self.fees += notional*fee
        self.buys += 1
        for key in keys:                # a second purchase under one key (an A8 buyback refilled) joins its lot
            held, unit = self._named.get(key, (0., 0.))
            share = quantity/len(keys)
            self._named[key] = (held + share, (held*unit + share*notional/quantity)/(held + share))
        if not keys:
            self._lots.append([quantity, notional/quantity])
        return quantity

    def sell(self, quantity, price, fee, key=None):
        quantity = min(quantity, self.base)
        proceeds = quantity*price*(1 - fee)
        self.base -= quantity
        self.quote += proceeds
        self.fees += quantity*price*fee
        self.sells += 1
        if key is not None:
            held, unit = self._named.pop(key)
            self.realized += proceeds - quantity*unit
            return quantity
        cost, left = 0., quantity
        while left > 1e-15 and self._lots:
            lot = self._lots[0]
            used = min(left, lot[0])
            cost += used*lot[1]
            lot[0] -= used
            left -= used
            if lot[0] <= 1e-15:
                self._lots.popleft()
        self.realized += proceeds - cost
        return quantity

    def equity(self, price):
        return self.quote + self.base*price


def anchors(bars, minutes, anchor):
    closes = [b.c for b in bars]
    if anchor == 'CLOSE':
        return closes
    params = PineParams()
    scale = params.reference_minutes/minutes
    k1 = kama(closes, round(params.kama_fast_period*scale))
    k2 = kama(closes, round(params.kama_slow_period*scale))
    return [None if a is None or b is None else min(a, b) for a, b in zip(k1, k2)]


def sigma_series(closes, minutes):
    """hourly_sigma at every bar index in O(n): entry j uses closes[:j + 1] exactly as the live policy would."""
    step, window = round(60/minutes), round(1440/minutes)
    out = [None]*len(closes)
    total = squares = 0.
    returns = [None]*len(closes)
    for t in range(step, len(closes)):
        returns[t] = math.log(closes[t]/closes[t - step])
        total += returns[t]
        squares += returns[t]**2
        if t - window >= step:
            total -= returns[t - window]
            squares -= returns[t - window]**2
        if t + 1 >= window + step:
            mean = total/window
            out[t] = math.sqrt(max(0., squares - window*mean*mean)/(window - 1))
    return out


def market_cache(bars, minutes):
    closes = [b.c for b in bars]
    params = PineParams()
    slow = kama(closes, round(params.kama_slow_period*params.reference_minutes/minutes))
    return dict(KAMA_MIN=anchors(bars, minutes, 'KAMA_MIN'), CLOSE=closes, sigma=sigma_series(closes, minutes),
                KAMA_SLOW=slow)


def warmup_bars(minutes):
    """Bars needed before the first decision: KAMA 75 (15m-equivalent) and 24 h + 1 h of closes."""
    return max(round(PineParams().kama_slow_period*PineParams().reference_minutes/minutes), round(1500/minutes)) + 2


def add_lot(lots, lot):
    """A purchase under a key that already holds a lot (an A8 buyback bought in two fills) joins it at the
    quantity-weighted target, as the live session does; any other key appends."""
    prior = next((held for held in lots if held.level == lot.level), None)
    if prior is None:
        return lots + [lot]
    total = prior.quantity + lot.quantity
    joined = Lot(lot.level, total, (prior.quantity*prior.target + lot.quantity*lot.target)/total)
    return [joined if held is prior else held for held in lots]


def run_g2(bars, minutes, config, *, capital=CAPITAL, fee=MAKER_FEE, through_bps=0., trade_from=0, cache=None):
    """Simulate one window. trade_from: first trading bar (earlier bars only warm the indicators)."""
    closes = [b.c for b in bars]
    cache = cache or market_cache(bars, minutes)
    anchor_series, sigmas, slow = cache[config.anchor], cache['sigma'], cache['KAMA_SLOW']
    step = round(60/minutes)
    through = through_bps/10000
    book, lots = FifoBook(capital), []
    lot_notional = capital/config.levels
    curve, bases, resting_notional = [None]*len(bars), [None]*len(bars), [None]*len(bars)
    seeded = config.start_base == 0
    resting, replacements = {}, 0                    # bid level -> price resting since an earlier bar (A3)
    buybacks, next_buyback = {}, BUYBACK_KEY0        # A8
    for i, bar in enumerate(bars):
        j = i - 1
        if j < 0 or i < trade_from or anchor_series[j] is None:
            continue
        spacing = grid_spacing(config, sigmas[j])
        if spacing is None:
            continue
        reference = closes[j]
        if not seeded:                                   # start inventory, bought once at the first trading open
            tp = config.asks == 'LOT_TP'
            quantity = book.buy(capital*config.start_base, bar.o, TAKER_FEE,
                                keys=tuple(range(-1, -config.levels - 1, -1)) if tp else ())
            if tp:
                lots = seed_lots(config, quantity, bar.o, spacing)
            seeded = True
        z = trend_z(slow[j], slow[j - step], sigmas[j]) if j >= step else None
        bids, asks = desired_orders(config, anchor=anchor_series[j], reference=reference, spacing=spacing,
                                    quote=book.quote, base=book.base, lots=lots, lot_notional=lot_notional,
                                    min_notional=MIN_NOTIONAL, trend=z,
                                    buybacks=[(k, p, n) for k, (p, n) in buybacks.items()])
        held = []
        for level, price, amount in bids:
            if keep_resting(config, price, resting.get(level), spacing) and resting[level] < reference:
                price = resting[level]
            elif level in resting:
                replacements += 1
            held.append((level, price, amount))
        bids, resting = held, {level: price for level, price, _ in held}
        resting_notional[i] = sum(amount for _, _, amount in bids)
        sold = set()
        for key, price, quantity in asks:                # inventory held at the bar open only
            if bar.h > price*(1 + through):
                book.sell(quantity, price, fee, key=key if config.asks == 'LOT_TP' else None)
                sold.add(key)
                if config.buyback:
                    add_buyback(config, buybacks, next_buyback, price, quantity*price, spacing)
                    next_buyback += 1
        if config.asks == 'LOT_TP' and sold:
            lots = [lot for lot in lots if lot.level not in sold]
        for level, price, amount in bids:
            if bar.l < price*(1 - through):
                quantity = book.buy(amount, price, fee, keys=(level,) if config.asks == 'LOT_TP' else ())
                if config.asks == 'LOT_TP':
                    lots = add_lot(lots, Lot(level, quantity, price*(1 + spacing)))
                if level in buybacks:                    # A8: what this bid bought leaves the buyback
                    left = buybacks[level][1] - amount
                    if left < MIN_NOTIONAL:
                        del buybacks[level]
                    else:
                        buybacks[level] = (buybacks[level][0], left)
        curve[i] = book.equity(bar.c)
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting_notional, fills=book.buys + book.sells, fees=book.fees,
                cycles=book.sells, realized=book.realized, final_base=book.base, final_quote=book.quote,
                open_lots=len(lots), bid_replacements=replacements)


def rebalance_notional(target, quote, base, price):
    """Quote notional to buy (> 0) or sell (< 0) at `price` so that base value / equity becomes `target`."""
    return target*(quote + base*price) - base*price


def passive_target(level, *, start, levels, cap):
    """Target base share of equity at grid level `level` (0 = the start price): `start`, 1/levels less per level up,
    1/levels more per level down, within [0, cap]."""
    return min(cap, max(0., start - level/levels))


def run_passive_grid(bars, minutes, *, start=.5, levels=6, cap=.75, k=1., min_spacing=MIN_SPACING, capital=CAPITAL,
                     fee=MAKER_FEE, through_bps=0., trade_from=0, cache=None):
    """Passive grid, the benchmark of verdict V1: G2's start, lot scale, cap, spacing and fills without its KAMA
    anchor, per-lot targets or trend rule. It buys `start` of the capital at the first trading open (taker, like the
    G2 start); levels are fixed at P0 * (1 + s0)^n, P0 that open and s0 = max(min_spacing, k * hourly sigma) at it.
    At each bar open, with the reference between levels n and n + 1, one maker bid rests at level n and one maker ask
    at level n + 1, each sized so that the base share of equity at its own price becomes passive_target of its level
    (10 USDC minimum). Same fill model as run_g2."""
    closes = [b.c for b in bars]
    sigmas = (cache or market_cache(bars, minutes))['sigma']
    through = through_bps/10000
    book, origin, step = FifoBook(capital), None, None
    curve, bases, resting_notional = [None]*len(bars), [None]*len(bars), [None]*len(bars)
    target = lambda n: passive_target(n, start=start, levels=levels, cap=cap)
    for i, bar in enumerate(bars):
        j = i - 1
        if j < 0 or i < trade_from or sigmas[j] is None:
            continue
        reference = closes[j]
        if origin is None:
            book.buy(capital*start, bar.o, TAKER_FEE)
            origin, step = bar.o, math.log(1 + max(min_spacing, k*sigmas[j]))
        n = math.floor(math.log(reference/origin)/step)
        bid, ask = origin*math.exp(n*step), origin*math.exp((n + 1)*step)
        buy = rebalance_notional(target(n), book.quote, book.base, bid)
        sell = -rebalance_notional(target(n + 1), book.quote, book.base, ask)/ask
        buy = buy if bid < reference and MIN_NOTIONAL <= buy <= book.quote else None
        sell = sell if sell*ask >= MIN_NOTIONAL and sell <= book.base else None
        resting_notional[i] = buy or 0.
        if sell and bar.h > ask*(1 + through):           # inventory held at the bar open
            book.sell(sell, ask, fee)
        if buy and bar.l < bid*(1 - through):            # quote held at the bar open
            book.buy(buy, bid, fee)
        curve[i] = book.equity(bar.c)
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting_notional, fills=book.buys + book.sells, fees=book.fees,
                cycles=book.sells, realized=book.realized, final_base=book.base, final_quote=book.quote)


def run_hold(bars, minutes, target, *, capital=CAPITAL, trade_from=0, cache=None):
    """Buy `target` of the capital at the first trading open (taker, like the G2 start) and hold it."""
    sigmas = (cache or market_cache(bars, minutes))['sigma']
    book = None
    curve, bases = [None]*len(bars), [None]*len(bars)
    for i, bar in enumerate(bars):
        if i < 1 or i < trade_from or sigmas[i - 1] is None:
            continue
        if book is None:
            book = FifoBook(capital)
            book.buy(capital*target, bar.o, TAKER_FEE)
        curve[i] = book.equity(bar.c)
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=[0.]*len(bars), fills=1, fees=None if book is None else book.fees,
                cycles=0, realized=None)


def selection_score(bars, minutes, config, end, days=3, *, cache=None):
    """Realized round-trip profit per day of the policy over the `days` before bar `end` (closed bars only)."""
    span = round(days*1440/minutes)
    if end - span < warmup_bars(minutes):
        return None
    result = run_g2(bars[:end], minutes, config, trade_from=end - span, cache=cache)
    return result['realized']/days


def trailing_notional(bars, minutes, end):
    """Quote notional of the 24 h of closed bars before `end` (base volume * close)."""
    span = round(1440/minutes)
    return sum(b.v*b.c for b in bars[max(0, end - span):end])
