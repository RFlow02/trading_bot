"""Anchored grid policy: passivity, lot bookkeeping, and exact fidelity to the researched H1 simulation."""
import math
import random
import unittest

from quote_engine.quote_files.anchored_grid import (
    AnchoredGridConfig, OpenLot, anchored_grid_orders, lot_from_fill,
)
from research.research_files.grid_strategy_lab import Bar, Book, MAKER_FEE, MIN_NOTIONAL, PineParams, kama, run_hybrid


def walk(n=1200, seed=11, start=100.):
    rng, price, bars = random.Random(seed), start, []
    for i in range(n):
        o = price
        price *= math.exp(rng.gauss(0, .004) + .002*math.sin(i/15))
        h, l = max(o, price)*(1 + abs(rng.gauss(0, .002))), min(o, price)*(1 - abs(rng.gauss(0, .002)))
        bars.append(Bar(i*300_000, o, h, l, price, 1.))
    return bars


class PolicyTests(unittest.TestCase):
    def test_ladder_is_passive_skips_occupied_levels_and_sells_each_lot_at_its_own_target(self):
        config = AnchoredGridConfig(num_levels=4)
        lots = (OpenLot(1, 2., 101.5),)
        decision = anchored_grid_orders(config, anchor=100., reference_price=100., best_bid=99.99, best_ask=100.01,
                                        open_lots=lots)
        self.assertEqual([o.level for o in decision.bids], [0, 2, 3])
        self.assertEqual([round(o.price, 6) for o in decision.bids], [99., 97., 96.])
        self.assertEqual([(o.level, o.price, o.quantity) for o in decision.asks], [(1, 101.5, 2.)])
        above = anchored_grid_orders(config, anchor=110., reference_price=100., best_bid=99.99, best_ask=100.01)
        self.assertTrue(all(o.price < 100. for o in above.bids))       # never at or through the market
        stuck = anchored_grid_orders(config, anchor=100., reference_price=102., best_bid=101.99, best_ask=102.01,
                                     open_lots=lots)
        self.assertEqual(stuck.asks, ())                               # never sold below its take-profit

    def test_lot_take_profit_is_fixed_at_entry(self):
        config = AnchoredGridConfig(take_profit_pct=1.)
        self.assertAlmostEqual(lot_from_fill(config, 3, 50., 1.9).take_profit_price, 50.5)

    def test_invalid_inputs(self):
        config = AnchoredGridConfig()
        for kwargs in (dict(anchor=True), dict(best_bid=float('nan')), dict(reference_price=0)):
            args = dict(anchor=100., reference_price=100., best_bid=99., best_ask=101.)
            args.update(kwargs)
            self.assertEqual(anchored_grid_orders(config, **args).reason, 'invalid_market_data')
        self.assertEqual(anchored_grid_orders(config, anchor=100., reference_price=100., best_bid=101.,
                                              best_ask=101.).reason, 'invalid_top_of_book')
        with self.assertRaises(ValueError):
            AnchoredGridConfig(lot_notional=5.)
        with self.assertRaises(ValueError):
            anchored_grid_orders(config, anchor=100., reference_price=100., best_bid=99., best_ask=101.,
                                 open_lots=(OpenLot(1, 1., 101.), OpenLot(1, 1., 102.)))


class AnchorTests(unittest.TestCase):
    def test_pine_anchor_is_the_min_of_both_kamas_on_closed_candles_only(self):
        from market_data.market_files.pine_kama import pine_anchor
        bars = walk()
        closes = [b.c for b in bars]
        k1, k2 = kama(closes[:600], 60), kama(closes[:600], 225)
        self.assertEqual(pine_anchor(closes[:600], 5), min(k1[-1], k2[-1])*(100 + 0.)/100)
        self.assertIsNone(pine_anchor(closes[:100], 5))           # slow KAMA still warming up
        self.assertAlmostEqual(pine_anchor(closes[:600], 5, general_offset=1.), min(k1[-1], k2[-1])*1.01)


class FidelityTests(unittest.TestCase):
    def test_policy_driven_loop_equals_the_researched_h1_simulation(self):
        bars = walk()
        params, config = PineParams(), AnchoredGridConfig()
        reference = run_hybrid(bars, 5, params)
        src = [b.c for b in bars]
        k1 = kama(src, round(params.kama_fast_period*params.reference_minutes/5))
        k2 = kama(src, round(params.kama_slow_period*params.reference_minutes/5))
        book, lots, curve = Book(1000.), {}, []
        for i, bar in enumerate(bars):
            j = i - 1
            if j < 0 or k2[j] is None:
                curve.append(None)
                continue
            anchor = min(k1[j], k2[j])*(100 + params.general_offset)/100   # Pine general_offset (0 here)
            decision = anchored_grid_orders(config, anchor=anchor, reference_price=src[j],
                                            best_bid=src[j]*(1 - 1e-12), best_ask=src[j]*(1 + 1e-12),
                                            open_lots=tuple(lots.values()))
            # Funding as the OMS does it: the bar-open quote, closest-to-touch bids first (the policy's order).
            funded, remaining = [], book.quote
            for order in decision.bids:
                amount = min(order.notional, remaining)
                if amount < MIN_NOTIONAL:
                    break
                funded.append((order, amount))
                remaining -= amount
            for order in decision.asks:
                if bar.h > order.price:
                    book.sell(order.quantity, order.price, MAKER_FEE)
                    del lots[order.level]
            for order, amount in funded:
                if bar.l < order.price:
                    before = book.base
                    book.buy(amount, order.price, MAKER_FEE)
                    lots[order.level] = lot_from_fill(config, order.level, order.price, book.base - before)
            curve.append(book.equity(bar.c))
        self.assertEqual(curve, reference['curve'])
        self.assertGreater(reference['cycles'], 10)


if __name__ == '__main__':
    unittest.main()
