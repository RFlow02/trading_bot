"""G2 adaptive grid: volatility-scaled spacing, few levels, capped inventory, cost-aware or anchor asks.

Pure policy (docs/GRID_V2_ECONOMICS): one decision from the state at a bar open and closed-bar inputs only.
It addresses the three U1 problems: spacing scales with each coin's volatility instead of a fixed 1%, capital sits
on a few near levels instead of ten far ones, and inventory is capped, optionally seeded, and sold either per lot
above its own cost (LOT_TP) or on the anchor ladder (ANCHOR). Venue canonicalization stays at the OMS boundary.
"""
from dataclasses import dataclass
import math

ANCHORS = ('KAMA_MIN', 'CLOSE')
ASK_MODES = ('LOT_TP', 'ANCHOR')
MIN_SPACING = 0.002        # 20 bp: 2.5x the 8 bp maker round trip


@dataclass(frozen=True)
class G2Config:
    anchor: str = 'KAMA_MIN'
    k: float = 1.0
    levels: int = 3
    asks: str = 'LOT_TP'
    inventory_cap: float = 1.0
    start_base: float = 0.0
    min_spacing: float = MIN_SPACING

    def __post_init__(self):
        if self.anchor not in ANCHORS or self.asks not in ASK_MODES:
            raise ValueError('unknown anchor or ask mode')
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
        return (f'G2_{self.anchor}_k{self.k:g}_N{self.levels}_{self.asks}_cap{self.inventory_cap:g}'
                f'_b{self.start_base:g}')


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


def grid_spacing(config, sigma):
    return None if sigma is None else max(config.min_spacing, config.k*sigma)


def seed_lots(config, quantity, price, spacing):
    """Start inventory as N lots with targets one to N spacings above the seed price."""
    n = config.levels
    return [Lot(-j, quantity/n, price*(1 + j*spacing)) for j in range(1, n + 1)]


def desired_orders(config, *, anchor, reference, spacing, quote, base, lots, lot_notional, min_notional=10.):
    """Bids (level, price, notional) and asks (key, price, quantity) resting from this bar-open state.

    reference is the last closed price: bids stay below it and asks above it (maker-only). Bids are funded from the
    held quote, nearest level first, while inventory value plus funded bids stays within the cap of equity."""
    n = config.levels
    asks = []
    if config.asks == 'LOT_TP':
        for lot in lots:
            if lot.target > reference and lot.quantity*lot.target >= min_notional:
                asks.append((lot.level, lot.target, lot.quantity))
    else:
        share = base/n
        for j in range(1, n + 1):
            price = anchor*(1 + j*spacing)
            if price > reference and share*price >= min_notional:
                asks.append((j, price, share))
    occupied = {lot.level for lot in lots} if config.asks == 'LOT_TP' else set()
    equity = quote + base*reference
    budget = min(quote, max(0., config.inventory_cap*equity - base*reference))
    bids = []
    for j in range(1, n + 1):
        if j in occupied:
            continue
        price = anchor*(1 - j*spacing)
        if not 0 < price < reference:
            continue
        amount = min(lot_notional, budget)
        if amount < min_notional:
            break
        bids.append((j, price, amount))
        budget -= amount
    return bids, asks
