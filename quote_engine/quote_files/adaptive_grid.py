"""G2 adaptive grid: volatility-scaled spacing, few levels, capped inventory, cost-aware or anchor asks.

Pure policy (docs/GRID_V2_ECONOMICS): one decision from the state at a bar open and closed-bar inputs only.
It addresses the three U1 problems: spacing scales with each coin's volatility instead of a fixed 1%, capital sits
on a few near levels instead of ten far ones, and inventory is capped, optionally seeded, and sold either per lot
above its own cost (LOT_TP) or on the anchor ladder (ANCHOR). Venue canonicalization stays at the OMS boundary.
"""
from dataclasses import dataclass
import math

from market_data.market_files.pine_kama import kama

ANCHORS = ('KAMA_MIN', 'CLOSE')
ASK_MODES = ('LOT_TP', 'ANCHOR')
TRENDS = ('NONE', 'PAUSE', 'WIDEN')      # docs/GRID_V2_ECONOMICS amendment A2
LOT_SIZING = ('FIXED', 'SPREAD', 'TAPER')   # amendments A4, A5
MIN_SPACING = 0.002        # 20 bp: 2.5x the 8 bp maker round trip
BUYBACK_KEY0 = 1000        # A8: buyback bids and the lots they buy use keys from here, never a ladder level


@dataclass(frozen=True)
class G2Config:
    anchor: str = 'KAMA_MIN'
    k: float = 1.0
    levels: int = 3
    asks: str = 'LOT_TP'
    inventory_cap: float = 1.0
    start_base: float = 0.0
    min_spacing: float = MIN_SPACING
    trend: str = 'NONE'
    trend_strength: float = 0.0
    hysteresis: float = 0.0          # amendment A3: fraction of the spacing a resting bid may drift before a replace
    lot_sizing: str = 'FIXED'        # A4: FIXED budget/N per level, SPREAD the room equally; A5: TAPER n..1 weights
    buyback: bool = False            # A8: buy each sale's notional back one spacing below the sale
    ask_trend_gain: float = 0.0      # A9: in rises each LOT_TP ask moves up by (min(max, 1 + gain*z) - 1) spacings
    ask_trend_max: float = 1.0

    def __post_init__(self):
        if self.anchor not in ANCHORS or self.asks not in ASK_MODES or self.trend not in TRENDS:
            raise ValueError('unknown anchor, ask mode or trend rule')
        if type(self.trend_strength) not in (int, float) or not math.isfinite(self.trend_strength) or not (
                self.trend_strength == 0 if self.trend == 'NONE' else
                self.trend_strength > 0 if self.trend == 'PAUSE' else self.trend_strength >= 1):
            raise ValueError('trend strength: 0 for NONE, > 0 for PAUSE (z threshold), >= 1 for WIDEN (max multiple)')
        if type(self.hysteresis) not in (int, float) or not 0 <= self.hysteresis < 1:
            raise ValueError('hysteresis must be a fraction of the spacing in [0, 1)')
        if self.lot_sizing not in LOT_SIZING:
            raise ValueError('unknown lot sizing')
        if type(self.buyback) is not bool or self.buyback and (self.asks != 'LOT_TP' or self.lot_sizing != 'FIXED'):
            raise ValueError('buyback is a flag for LOT_TP lots of FIXED size')
        if (type(self.ask_trend_gain) not in (int, float) or not math.isfinite(self.ask_trend_gain)
                or type(self.ask_trend_max) not in (int, float) or not math.isfinite(self.ask_trend_max)
                or self.ask_trend_gain < 0 or self.ask_trend_max < 1
                or (self.ask_trend_gain > 0) != (self.ask_trend_max > 1)
                or self.ask_trend_gain > 0 and self.asks != 'LOT_TP'):
            raise ValueError('ask trend: gain 0 and max 1 (off), or gain > 0 and max > 1 on LOT_TP asks')
        if type(self.levels) is not int or not 1 <= self.levels <= 20:
            raise ValueError('levels must be in [1, 20]')
        for name in ('k', 'inventory_cap', 'start_base', 'min_spacing'):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(name + ' must be finite and non-negative')
        if self.k <= 0 or self.min_spacing <= 0 or not 0 < self.inventory_cap <= 1 or self.start_base > self.inventory_cap:
            raise ValueError('positive spacing, cap in (0, 1] and a start within the cap required')

    @property
    def name(self):
        trend = '' if self.trend == 'NONE' else f'_{self.trend}{self.trend_strength:g}'
        hold = f'_H{self.hysteresis:g}' if self.hysteresis else ''
        sizing = '' if self.lot_sizing == 'FIXED' else f'_{self.lot_sizing}'
        sizing += '_BB' if self.buyback else ''
        sizing += f'_AW{self.ask_trend_gain:g}x{self.ask_trend_max:g}' if self.ask_trend_gain else ''
        return (f'G2_{self.anchor}_k{self.k:g}_N{self.levels}_{self.asks}_cap{self.inventory_cap:g}'
                f'_b{self.start_base:g}{trend}{hold}{sizing}')


@dataclass(frozen=True)
class Lot:
    """Inventory bought on one bid level (level >= 1) or seeded at the start (level <= -1), sold whole at target."""
    level: int
    quantity: float
    target: float


def hourly_sigma(closes, minutes):
    """Std of overlapping 1h log returns over the trailing 24 h of the given closed closes; None if too short."""
    step, window = round(60/minutes), round(1440/minutes)
    if step < 1 or len(closes) < window + step:
        return None
    tail = closes[-(window + step):]
    returns = [math.log(tail[i]/tail[i - step]) for i in range(step, len(tail))]
    mean = sum(returns)/len(returns)
    return math.sqrt(sum((r - mean)**2 for r in returns)/(len(returns) - 1))


def trend_z(slow_now, slow_hour_ago, sigma):
    """1 h change of the slow KAMA in units of the hourly sigma (< 0 in declines); None without a usable scale."""
    if slow_now is None or slow_hour_ago is None or not sigma:
        return None
    return (slow_now - slow_hour_ago)/(slow_now*sigma)


def closed_g2_inputs(candles, known_at_ms, minutes=5, *, fast_period=20, slow_period=75, reference_minutes=15):
    """(KAMA_MIN anchor, hourly sigma, last close, trend z) from contiguous closed candles known at known_at_ms.

    The same computation as the experiment lab (Pine periods scaled to the chart, KAMA over the whole history
    given): the newest closed candle must be the one that closed at the last boundary, else the inputs are stale."""
    step = minutes*60_000
    if type(known_at_ms) is not int or known_at_ms <= 0:
        raise ValueError('decision time required')
    rows = {}
    for row in candles:
        if type(row) is not dict or type(row.get('t')) is not int or type(row.get('T')) is not int:
            raise ValueError('closed-candle time fields required')
        if row['t'] % step or row['T'] != row['t'] + step - 1:
            raise ValueError('candle alignment differs from the chart interval')
        if row['T'] >= known_at_ms:
            continue
        if row['t'] in rows and rows[row['t']] != row:
            raise ValueError('conflicting candle duplicate')
        rows[row['t']] = row
    ordered = [rows[t] for t in sorted(rows)]
    if not ordered or ordered[-1]['T'] != known_at_ms//step*step - 1:
        return None
    if any(b['t'] != a['t'] + step for a, b in zip(ordered, ordered[1:])):
        raise ValueError('candle gap')
    closes = [float(r['c']) for r in ordered]
    if any(not math.isfinite(c) or c <= 0 for c in closes):
        raise ValueError('positive finite closes required')
    scale = reference_minutes/minutes
    fast, slow = kama(closes, round(fast_period*scale)), kama(closes, round(slow_period*scale))
    sigma = hourly_sigma(closes, minutes)
    if slow[-1] is None or sigma is None:
        return None
    step = round(60/minutes)
    z = trend_z(slow[-1], slow[-1 - step], sigma) if len(slow) > step else None
    return min(fast[-1], slow[-1]), sigma, closes[-1], z


def grid_spacing(config, sigma):
    return None if sigma is None else max(config.min_spacing, config.k*sigma)


def seed_lots(config, quantity, price, spacing):
    """Start inventory as N lots with targets one to N spacings above the seed price."""
    n = config.levels
    return [Lot(-j, quantity/n, price*(1 + j*spacing)) for j in range(1, n + 1)]


def keep_resting(config, desired_price, resting_price, spacing):
    """True while a resting bid is within hysteresis x spacing (relative) of its level's newly desired price."""
    return bool(config.hysteresis) and resting_price is not None and \
        abs(desired_price/resting_price - 1) < config.hysteresis*spacing


def add_buyback(config, buybacks, key, sale_price, notional, spacing):
    """A8: record a sale (key -> (price, notional), insertion-ordered) to buy back at sale_price x (1 - spacing);
    a later fill of the same sale adds notional at the first price. At most N are kept, the oldest dropped."""
    if key in buybacks:
        price, held = buybacks[key]
        buybacks[key] = (price, held + notional)
    else:
        buybacks[key] = (sale_price*(1 - spacing), notional)
    while len(buybacks) > config.levels:
        del buybacks[next(iter(buybacks))]


def desired_orders(config, *, anchor, reference, spacing, quote, base, lots, lot_notional, min_notional=10., trend=None,
                   buybacks=()):
    """Bids (level, price, notional) and asks (key, price, quantity) resting from this bar-open state.

    reference is the last closed price: bids stay below it and asks above it (maker-only). Bids are funded from the
    held quote, nearest level first, while inventory value plus funded bids stays within the cap of equity.
    trend (z, < 0 in declines) changes bids: PAUSE places none below -strength, WIDEN spaces them up to
    `strength` times wider. Lot targets never change; asks change only with A9 (ask_trend_gain > 0): in a rise
    (z > 0) every LOT_TP ask rests (min(ask_trend_max, 1 + gain*z) - 1) spacings above its lot's target, and
    rests while above the reference. buybacks (key, price, notional), A8 only: bids at their recorded prices,
    funded with the ladder nearest-first; WIDEN does not move them."""
    n = config.levels
    asks = []
    if config.asks == 'LOT_TP':
        lift = 0.
        if trend is not None and config.ask_trend_gain:
            lift = (min(config.ask_trend_max, 1 + config.ask_trend_gain*max(0., trend)) - 1)*spacing
        for lot in lots:
            price = lot.target*(1 + lift)
            if price > reference and lot.quantity*price >= min_notional:
                asks.append((lot.level, price, lot.quantity))
    else:
        share = base/n
        for j in range(1, n + 1):
            price = anchor*(1 + j*spacing)
            if price > reference and share*price >= min_notional:
                asks.append((j, price, share))
    # A lot below the venue minimum cannot be sold: it must not block its level, so a later fill there grows it.
    occupied = ({lot.level for lot in lots if lot.quantity*lot.target >= min_notional}
                if config.asks == 'LOT_TP' else set())
    bid_spacing = spacing
    if trend is not None and config.trend == 'PAUSE' and trend < -config.trend_strength:
        return [], asks
    if trend is not None and config.trend == 'WIDEN':
        bid_spacing = spacing*min(config.trend_strength, 1 + max(0., -trend))
    equity = quote + base*reference
    budget = min(quote, max(0., config.inventory_cap*equity - base*reference))
    bids = []
    levels = [(j, anchor*(1 - j*bid_spacing)) for j in range(1, n + 1) if j not in occupied]
    levels = [(j, price) for j, price in levels if 0 < price < reference]
    if config.lot_sizing == 'SPREAD' and levels:
        targets = [max(min_notional, budget/len(levels))]*len(levels)   # the room under the cap, equally
    elif config.lot_sizing == 'TAPER' and levels:
        weights = range(len(levels), 0, -1)                             # nearest level weighs most
        targets = [max(min_notional, budget*w/sum(weights)) for w in weights]
    else:
        targets = [lot_notional]*len(levels)
    candidates = list(zip(levels, targets))
    if config.buyback:
        candidates += [((key, price), notional) for key, price, notional in buybacks if 0 < price < reference]
        candidates.sort(key=lambda c: -c[0][1])
    for (j, price), target in candidates:
        amount = min(target, budget)
        if amount < min_notional:
            break
        bids.append((j, price, amount))
        budget -= amount
    return bids, asks
