"""Offline bar-level laboratory: the user's Pine KAMA grid versus STARK's Quote Engine on the same candles.

Pre-registered candidates (fixed before results were seen):
  S0  STARK baseline: the repository's generate_quotes (ER05-E1 config: 3 levels, k=2, step=2, 300 per side, no skew)
      on a synthetic BBO = previous close +/- half the pair's observed L2 spread; requotes every bar.
  P0  Pine FAITHFUL: the TradingView logic as written (levels from the same bar's close, touch fills, no fee).
  P1  Pine CAUSAL: same parameters, levels from the previous closed bar only, fill only when the bar trades through
      the level, maker fee on every fill, maker-only passivity against the previous close, 10-quote minimum order,
      and no same-bar sale of inventory bought in that bar (asks use the inventory held at the bar open).
  P2  P1 with the Pine ATR spacing option.
  Added before the full dataset was analysed (only a 3-coin 1h smoke had been run):
  S1  STARK's real Quote Engine with fee-aware percentage spacing: levels at 1%, 2%, 3% from mid (k = 100 bps / H),
      everything else as S0 - isolates the effect of spacing.
  U1  The user's manual practice, as described after the partial run (definition from the user, Pine defaults,
      no tuning): resting maker orders on every band all the time - free quote split equally over the bid bands
      below the KAMA anchor, held base split equally over the ask bands above it - re-distributed at each bar open.
  H1  Hybrid: Pine's KAMA-anchored bid ladder (10 lots of capital/10, causal, same costs) where every bought lot
      gets its own take-profit one spacing (1%) above its fill, instead of Pine's ladder of position/10 sales above
      the anchor - harvests noise around the anchor without waiting for a return above the mean.
Correction after registration (before the full dataset was analysed): in P1/P2 and H1 every resting order is
decided at the bar open and fills only change the state used from the next bar. The first version reset the Pine
counters, or freed an H1 level, inside the bar and could re-buy in that same bar: that assumes the high came
before the low and an instant re-placement, which is not known at the bar open. P0 keeps the TradingView order.
Every simulation starts with the same capital; S0 starts at its 50% base target, Pine with all quote (as in Pine).
Results are reported against holding the initial allocation, on an in-sample half and a later holdout half.
A bar model cannot see queue position or sub-bar adverse selection: absolute levels are optimistic for every
candidate alike; relative comparisons under the same fill model are the purpose.
"""
from dataclasses import dataclass
import json
import math
from pathlib import Path

from market_data.market_files.pine_kama import kama  # the production anchor's exact formula

MAKER_FEE = 0.0004       # Hyperliquid Spot tier 0 maker (official fee schedule)
MIN_NOTIONAL = 10.0      # MinTradeSpotNtl: 10 quote token
CAPITAL = 1000.0


@dataclass(frozen=True)
class Bar:
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float


def load_bars(dataset, pair_index, interval):
    dataset = Path(dataset)
    manifest = json.loads((dataset/'manifest.json').read_bytes())
    end_ms = manifest['summary']['end_ms']
    rows = json.loads((dataset/'candles'/f'{pair_index}_{interval}.json').read_bytes())
    bars = [Bar(r['t'], float(r['o']), float(r['h']), float(r['l']), float(r['c']), float(r['v']))
            for r in rows if r['T'] < end_ms]          # the open (incomplete) candle is never used
    if any(b.t >= a.t for a, b in zip(bars[1:], bars)) or any(not b.l <= min(b.o, b.c) <= max(b.o, b.c) <= b.h
                                                             for b in bars):
        raise ValueError('candles out of order or inconsistent')
    return bars


def atr(bars, period):
    """Pine ta.rma(ta.tr(true), n)."""
    out, value = [None]*len(bars), None
    for i, b in enumerate(bars):
        tr = b.h - b.l if i == 0 else max(b.h - b.l, abs(b.h - bars[i - 1].c), abs(b.l - bars[i - 1].c))
        value = tr if value is None else (value*(period - 1) + tr)/period
        out[i] = value if i >= period - 1 else None
    return out


@dataclass(frozen=True)
class PineParams:
    num_orders: int = 10
    ch_percent: float = 1.0
    spacing: str = '%'
    atr_period: int = 3
    bid_offset: float = 1.0
    ask_offset: float = 1.0
    bid_step: float = 1.0
    ask_step: float = 1.0
    kama_fast_period: int = 20
    kama_slow_period: int = 75
    reference_minutes: int = 15
    general_offset: float = 0.0


class Book:
    """Quote/base cash with maker fee; every fill and fee is recorded."""
    def __init__(self, quote, base=0.):
        self.quote, self.base, self.fees, self.fills = quote, base, 0., 0

    def buy(self, notional, price, fee):
        self.quote -= notional
        self.base += notional*(1 - fee)/price
        self.fees += notional*fee
        self.fills += 1

    def sell(self, qty, price, fee):
        self.base -= qty
        self.quote += qty*price*(1 - fee)
        self.fees += qty*price*fee
        self.fills += 1

    def equity(self, price):
        return self.quote + self.base*price


def pine_levels(params, anchor, spacing):
    n = params.num_orders
    bids = [anchor - params.bid_offset*spacing - k*params.bid_step*spacing for k in range(n)]
    asks = [anchor + params.ask_offset*spacing + k*params.ask_step*spacing for k in range(n)]
    return bids, asks


def run_pine(bars, minutes, params=PineParams(), *, causal, capital=CAPITAL, fee=MAKER_FEE, through_bps=0.,
             trade_from=0, book=None):
    """The Pine state machine. causal=False reproduces TradingView; causal=True removes look-ahead and adds costs.

    Bars before `trade_from` only feed the indicators (Pine's `time >= lookBack` gate on every order condition)."""
    src = [b.c for b in bars]
    scale = params.reference_minutes/minutes
    p1, p2 = round(params.kama_fast_period*scale), round(params.kama_slow_period*scale)
    k1, k2 = kama(src, p1), kama(src, p2)
    atrs = atr(bars, params.atr_period)
    fee = fee if causal else 0.
    through = through_bps/10000 if causal else 0.
    book = book or Book(capital)
    bid_amount, qty_tp = capital/10, None
    resting = [None]*len(bars)
    bid_local = ask_local = 0
    ask_cooldown, cycles, cycle_bars = True, 0, []
    curve, bases = [], [None]*len(bars)
    for i, bar in enumerate(bars):
        j = i - 1 if causal else i        # bar whose close defines this bar's levels
        if j < 0 or k2[j] is None or atrs[j] is None or i < trade_from:
            curve.append(None)
            continue
        anchor = min(k1[j], k2[j])*(100 + params.general_offset)/100
        spacing = atrs[j] if params.spacing == 'ATR' else src[j]*params.ch_percent/100
        bids, asks = pine_levels(params, anchor, spacing)
        reference = src[j]                 # price at order placement (previous close when causal)
        available = book.quote             # bids are funded only by the quote held at the bar open
        if causal:
            funded, remaining = 0., available
            for k in range(bid_local, params.num_orders):
                if bid_amount and 0 < bids[k] < reference:
                    amount = min(bid_amount, remaining)
                    if amount < MIN_NOTIONAL:
                        break
                    funded, remaining = funded + amount, remaining - amount
            resting[i] = funded

        def bid_fills(k):
            price = bids[k]
            if price <= 0 or (causal and price >= reference):
                return False
            return bar.l < price*(1 - through) if causal else bar.l <= price

        def ask_fills(k):
            price = asks[k]
            if causal and price <= reference:
                return False
            return bar.h > price*(1 + through) if causal else bar.h >= price

        def run_asks():
            nonlocal ask_local, qty_tp, ask_cooldown, cycles, bid_local
            opening = book.base
            for k in range(params.num_orders):
                if ask_local != k or not ask_fills(k):
                    continue
                if k == 0:
                    if ask_cooldown:
                        break
                    qty_tp = book.base/10
                    cycles += 1
                    cycle_bars.append(i)
                qty = qty_tp
                if causal:
                    qty = min(qty, opening)
                    if qty*asks[k] < MIN_NOTIONAL:
                        break
                book.sell(qty, asks[k], fee)
                opening -= qty
                ask_local = k + 1
                if k == params.num_orders - 1:
                    if not causal:
                        # Pine sets positionSize := 0 after selling one qtyTP: any base bought during the ladder
                        # vanishes from its balance. Reproduced as written; the causal run keeps the residual.
                        book.base = 0.
                    ask_cooldown, qty_tp = True, None

        def run_bids():
            nonlocal bid_local, ask_cooldown, available
            for k in range(params.num_orders):
                if bid_local != k or bid_amount == 0 or not bid_fills(k):
                    continue
                amount = min(bid_amount, available) if causal else bid_amount
                if causal and amount < MIN_NOTIONAL:
                    break
                book.buy(amount, bids[k], fee)
                available -= amount
                bid_local = k + 1
                if k == 0:
                    ask_cooldown = False

        def resets():
            nonlocal bid_local, bid_amount, ask_local
            if (bar.h > asks[0]) if causal else (bar.h >= asks[0]):
                bid_local = 0
                bid_amount = book.quote/10 if book.quote/10 > capital/100 else 0  # Pine: minBidValue = 1% of 100
            if (bar.l < bids[0]) if causal else (bar.l <= bids[0]):
                ask_local = 0

        falling_through = i > 0 and src[i - 1] > anchor and src[i - 1] > src[i] and bar.l < anchor
        if causal:
            # Orders rest from the bar open: sales use the inventory held then, bids the ladder state then, and the
            # Pine counter resets only take effect from the next bar (no same-bar re-buy after a reset).
            run_asks(); run_bids(); resets()
        elif falling_through:
            run_asks(); resets(); run_bids()
        else:
            run_bids(); resets(); run_asks()
        curve.append(book.equity(bar.c))
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting if causal else None, fills=book.fills, fees=book.fees,
                cycles=cycles, cycle_bars=cycle_bars, final_base=book.base, final_quote=book.quote)


def run_quote_engine(bars, spread_bps, *, sz_decimals=2, capital=CAPITAL, fee=MAKER_FEE, through_bps=0.,
                     config=None, trade_from=0, book=None):
    """STARK baseline: the real generate_quotes each bar on previous close +/- half spread, real inventory."""
    from market_data.market_files.market_state import MarketState
    from oms.oms_files.hyperliquid_order_terms import price_quantum
    from quote_engine.quote_files.inventory import InventoryConfig, InventoryState
    from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig, generate_quotes
    config = config or QuoteConfig(3, 2., 2., 2., 2., 300., 300., 1., 1., 0.)
    inventory_config = InventoryConfig(.5, 0., 0., 1.)
    traded = next((i for i, b in enumerate(bars) if b.v > 0), None)
    if traded is None:                      # no trade at all in the window: nothing to quote against
        return dict(curve=[None]*len(bars), fills=0, fees=0., cycles=None, final_base=0., final_quote=capital)
    first = max(trade_from - 1, traded)
    book = book or Book(capital/2, capital/2/bars[first].c)
    through = through_bps/10000
    curve, bases, resting = [None]*len(bars), [None]*len(bars), [None]*len(bars)
    for i in range(first + 1, len(bars)):
        bar, mid = bars[i], bars[i - 1].c
        half = mid*spread_bps/20000
        state = MarketState('X', 0, 0, 0, 0, 0, 0, 0, mid - half, mid + half, 1., 1., 1e9, 1e9, 0., 0.)
        constraints = InstrumentConstraints(float(price_quantum(repr(mid), sz_decimals)), MIN_NOTIONAL)
        decision = generate_quotes(state, config, constraints, InventoryState('X', max(book.base, 0.),
                                                                          max(book.quote, 0.)), inventory_config)
        resting[i] = 0.
        if decision.should_quote:
            opening, available = book.base, book.quote          # both sides funded by the bar-open holdings
            resting[i] = sum(min(q.notional, available) for q in decision.bids)
            for q in decision.asks:
                if bar.h > q.price*(1 + through):
                    qty = min(q.notional/q.price, opening)
                    if qty*q.price >= MIN_NOTIONAL:
                        book.sell(qty, q.price, fee)
                        opening -= qty
            for q in decision.bids:
                amount = min(q.notional, available)
                if bar.l < q.price*(1 - through) and amount >= MIN_NOTIONAL:
                    book.buy(amount, q.price, fee)
                    available -= amount
        curve[i] = book.equity(bar.c)
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting, fills=book.fills, fees=book.fees, cycles=None,
                final_base=book.base, final_quote=book.quote)


def summarize(bars, result, start, end, initial_base_fraction):
    """Window metrics: return, return over holding the initial allocation, drawdown, fills and fees."""
    curve = result['curve']
    idx = [i for i in range(start, end) if curve[i] is not None]
    if len(idx) < 2:
        return None
    first, last = idx[0], idx[-1]
    e0, e1 = curve[first], curve[last]
    hold = e0*(1 - initial_base_fraction) + e0*initial_base_fraction*bars[last].c/bars[first].c
    peak, drawdown = e0, 0.
    for i in idx:
        peak = max(peak, curve[i])
        drawdown = max(drawdown, 1 - curve[i]/peak)
    # Two exposure-aware views:
    # - alpha_vs_average_exposure: return minus a constant hold at the strategy's average base exposure. A grid that
    #   buys dips and sells rallies (mean-reversion timing, "riding the noise") beats it; one that only carries
    #   market exposure does not.
    # - hedged_pnl: equity change minus the mark-to-market of the base held over each bar. It removes the timing gain
    #   too, so it only measures execution versus the bar close net of fees - not the noise harvest itself.
    bases = result.get('bases')
    hedged = exposure = None
    if bases is not None:
        hedged = sum(curve[b] - curve[a] - bases[a]*(bars[b].c - bars[a].c) for a, b in zip(idx, idx[1:]))
        exposure = sum(bases[i]*bars[i].c/curve[i] for i in idx)/len(idx)
    coin = 100*(bars[last].c/bars[first].c - 1)
    resting = result.get('resting')
    committed = final_exposure = None
    if bases is not None and resting is not None and all(resting[i] is not None for i in idx):
        # Capital actually at work: inventory value plus the bids funded and resting at the bar open.
        committed = sum((bases[i]*bars[i].c + resting[i])/curve[i] for i in idx)/len(idx)
    if bases is not None:
        final_exposure = bases[last]*bars[last].c/curve[last]
    return dict(return_pct=100*(e1/e0 - 1), excess_vs_hold_pct=100*(e1 - hold)/e0, max_drawdown_pct=100*drawdown,
                bars=len(idx), hedged_pnl_pct=None if hedged is None else 100*hedged/e0,
                average_exposure=exposure,
                alpha_vs_average_exposure_pct=None if exposure is None else 100*(e1/e0 - 1) - exposure*coin,
                average_committed=committed, final_exposure=final_exposure,
                alpha_per_committed_pct=(None if exposure is None or not committed
                                         else (100*(e1/e0 - 1) - exposure*coin)/committed))


def run_hybrid(bars, minutes, params=PineParams(), *, capital=CAPITAL, fee=MAKER_FEE, through_bps=0., trade_from=0,
               book=None, lot_notional=None):
    """H1: Pine KAMA-anchored bids; each lot sells at its own fill price * (1 + spacing). Causal, maker-only."""
    src = [b.c for b in bars]
    scale = params.reference_minutes/minutes
    k1 = kama(src, round(params.kama_fast_period*scale))
    k2 = kama(src, round(params.kama_slow_period*scale))
    through = through_bps/10000
    book = book or Book(capital)
    lot_notional = lot_notional or capital/params.num_orders
    resting = [None]*len(bars)
    lots = {}                       # level -> (qty, take-profit price)
    curve, cycles = [], 0
    bases = [None]*len(bars)
    for i, bar in enumerate(bars):
        j = i - 1
        if j < 0 or k2[j] is None or i < trade_from:
            curve.append(None)
            continue
        anchor = min(k1[j], k2[j])*(100 + params.general_offset)/100
        spacing = src[j]*params.ch_percent/100
        bids, _ = pine_levels(params, anchor, spacing)
        occupied = set(lots)                                         # levels holding a lot at the bar open
        funded, remaining = {}, book.quote                           # bids reserve the bar-open quote, top first
        for level, price in enumerate(bids):
            if level in occupied or price <= 0 or price >= src[j]:
                continue
            amount = min(lot_notional, remaining)
            if amount < MIN_NOTIONAL:
                break
            funded[level], remaining = amount, remaining - amount
        resting[i] = sum(funded.values())
        for level, (qty, target) in sorted(lots.items()):           # inventory held at the bar open only
            if target > src[j] and bar.h > target*(1 + through) and qty*target >= MIN_NOTIONAL:
                book.sell(qty, target, fee)
                del lots[level]
                cycles += 1
        for level, amount in funded.items():
            price = bids[level]
            if bar.l < price*(1 - through):
                before = book.base
                book.buy(amount, price, fee)
                lots[level] = (book.base - before, price*(1 + params.ch_percent/100))
        curve.append(book.equity(bar.c))
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting, fills=book.fills, fees=book.fees, cycles=cycles,
                final_base=book.base, final_quote=book.quote, open_lots=len(lots))


def percentage_quote_config(spread_bps, spacing_bps=100., levels=3, notional=300.):
    """S1: the same QuoteConfig family as S0 with k = step = spacing / half-spread, i.e. levels at j * spacing."""
    from quote_engine.quote_files.quote_engine import QuoteConfig
    k = spacing_bps/(spread_bps/2)
    return QuoteConfig(levels, k, k, k, k, notional, notional, 1., 1., 0.)


def run_user_bands(bars, minutes, params=PineParams(), *, capital=CAPITAL, fee=MAKER_FEE, through_bps=0., trade_from=0,
                   book=None):
    """U1: both sides always resting on the Pine bands; quote / N on each bid band, base / N on each ask band."""
    src = [b.c for b in bars]
    scale = params.reference_minutes/minutes
    k1 = kama(src, round(params.kama_fast_period*scale))
    k2 = kama(src, round(params.kama_slow_period*scale))
    through, n = through_bps/10000, params.num_orders
    book, curve = book or Book(capital), []
    bases, resting = [None]*len(bars), [None]*len(bars)
    for i, bar in enumerate(bars):
        j = i - 1
        if j < 0 or k2[j] is None or i < trade_from:
            curve.append(None)
            continue
        anchor = min(k1[j], k2[j])*(100 + params.general_offset)/100
        bids, asks = pine_levels(params, anchor, src[j]*params.ch_percent/100)
        quote_share, base_share = book.quote/n, book.base/n          # decided at the bar open
        resting[i] = quote_share*sum(0 < price < src[j] for price in bids) if quote_share >= MIN_NOTIONAL else 0.
        for price in asks:
            if price > src[j] and base_share*price >= MIN_NOTIONAL and bar.h > price*(1 + through):
                book.sell(base_share, price, fee)
        for price in bids:
            if 0 < price < src[j] and quote_share >= MIN_NOTIONAL and bar.l < price*(1 - through):
                book.buy(quote_share, price, fee)
        curve.append(book.equity(bar.c))
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting, fills=book.fills, fees=book.fees, cycles=None,
                final_base=book.base, final_quote=book.quote)
