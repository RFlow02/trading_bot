"""Anchored grid policy (research candidate H1): KAMA-anchored bid ladder, one take-profit per filled lot.

Pure and stateless like the Quote Engine. The caller supplies the anchor (Pine KAMA from closed candles, computed
outside, like sigma), the reference price at decision time and the open lots (from the fill ledger); the policy
returns the desired book:
- bids: level k at anchor - (bid_offset + k*bid_step) * spacing, spacing = reference * spacing_pct / 100, for every
  level that holds no lot, strictly below the reference and the best ask (passive), one lot notional each;
- asks: one per open lot at its own take-profit (entry * (1 + take_profit_pct / 100)), only while that price is
  above the reference and the best bid (passive); a lot is never sold below its take-profit.
Because each take-profit is fixed at the lot's entry, resting asks do not move with every tick (low churn); the
bid ladder moves with the slow anchor. Long-only spot inventory: nothing is sold that was not bought by the grid.

Research evidence and limits: docs/STRATEGY_PINE_VS_STARK/REPORT.md. Opt-in only: no runner uses it by default.
"""
from dataclasses import dataclass

from common.numbers import is_finite_number


@dataclass(frozen=True)
class AnchoredGridConfig:
    num_levels: int = 10
    spacing_pct: float = 1.0
    bid_offset: float = 1.0
    bid_step: float = 1.0
    take_profit_pct: float = 1.0
    lot_notional: float = 100.0
    minimum_notional: float = 10.0

    def __post_init__(self):
        if type(self.num_levels) is not int or not 1 <= self.num_levels <= 50:
            raise ValueError('num_levels must be an integer in [1, 50]')
        for name in ('spacing_pct', 'bid_step', 'take_profit_pct', 'lot_notional'):
            value = getattr(self, name)
            if not is_finite_number(value) or value <= 0:
                raise ValueError(f'{name} must be finite and positive')
        for name in ('bid_offset', 'minimum_notional'):
            value = getattr(self, name)
            if not is_finite_number(value) or value < 0:
                raise ValueError(f'{name} must be finite and nonnegative')
        if self.lot_notional < self.minimum_notional:
            raise ValueError('lot_notional must reach the minimum order notional')


@dataclass(frozen=True)
class OpenLot:
    level: int
    quantity: float
    take_profit_price: float

    def __post_init__(self):
        if type(self.level) is not int or self.level < 0:
            raise ValueError('lot level must be a nonnegative integer')
        for name in ('quantity', 'take_profit_price'):
            value = getattr(self, name)
            if not is_finite_number(value) or value <= 0:
                raise ValueError(f'lot {name} must be finite and positive')


@dataclass(frozen=True)
class GridOrder:
    side: str
    level: int
    price: float
    notional: float | None = None   # BID: quote to spend
    quantity: float | None = None   # ASK: base to sell (the whole lot)


@dataclass(frozen=True)
class AnchoredGridDecision:
    bids: tuple
    asks: tuple
    reason: str


def lot_from_fill(config, level, fill_price, base_received):
    """The lot opened by a BID fill: its own take-profit, fixed at the entry price."""
    return OpenLot(level, base_received, fill_price*(1 + config.take_profit_pct/100))


def anchored_grid_orders(config, *, anchor, reference_price, best_bid, best_ask, open_lots=()):
    for name, value in (('anchor', anchor), ('reference_price', reference_price), ('best_bid', best_bid),
                        ('best_ask', best_ask)):
        if not is_finite_number(value) or value <= 0:
            return AnchoredGridDecision((), (), 'invalid_market_data')
    if not best_bid < best_ask:
        return AnchoredGridDecision((), (), 'invalid_top_of_book')
    lots = tuple(open_lots)
    if any(not isinstance(lot, OpenLot) for lot in lots) or len({lot.level for lot in lots}) != len(lots):
        raise ValueError('open lots must be OpenLot objects with distinct levels')
    spacing = reference_price*config.spacing_pct/100
    occupied = {lot.level for lot in lots}
    bids = []
    for level in range(config.num_levels):
        price = anchor - config.bid_offset*spacing - level*config.bid_step*spacing
        if level in occupied or price <= 0 or price >= reference_price or price >= best_ask:
            continue
        bids.append(GridOrder('BID', level, price, notional=config.lot_notional))
    asks = []
    for lot in sorted(lots, key=lambda l: (l.take_profit_price, l.level)):
        target = lot.take_profit_price
        if target <= reference_price or target <= best_bid or lot.quantity*target < config.minimum_notional:
            continue
        asks.append(GridOrder('ASK', lot.level, target, quantity=lot.quantity))
    return AnchoredGridDecision(tuple(bids), tuple(asks), 'quote_generated' if bids or asks else 'no_eligible_level')
