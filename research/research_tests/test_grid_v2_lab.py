"""G2 bar simulation: causality, FIFO attribution, cap and the O(n) volatility series."""
import math
import random
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config, hourly_sigma
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_lab import (
    FifoBook, add_lot, market_cache, run_g2, selection_score, sigma_series, warmup_bars,
)


def walk(n=1500, seed=3, wiggle=.004):
    rng, price, bars = random.Random(seed), 100., []
    for i in range(n):
        o = price
        price *= math.exp(rng.gauss(0, wiggle))
        h, l = max(o, price)*(1 + abs(rng.gauss(0, wiggle/2))), min(o, price)*(1 - abs(rng.gauss(0, wiggle/2)))
        bars.append(Bar(i*300_000, o, h, l, price, 10.))
    return bars


class GridV2LabTests(unittest.TestCase):
    def test_sigma_series_equals_the_policy_function(self):
        closes = [b.c for b in walk(700)]
        series = sigma_series(closes, 5)
        for j in (298, 299, 300, 450, 699):
            expected = hourly_sigma(closes[:j + 1], 5)
            if expected is None:
                self.assertIsNone(series[j])
            else:
                self.assertAlmostEqual(series[j], expected, places=12)

    def test_future_bars_never_change_the_past(self):
        bars = walk()
        start = warmup_bars(5)
        for config in (G2Config(), G2Config(asks='ANCHOR', anchor='CLOSE', start_base=.5)):
            full = run_g2(bars, 5, config, trade_from=start)
            altered = bars[:1000] + [Bar(b.t, b.o*2, b.h*2, b.l*2, b.c*2, b.v) for b in bars[1000:]]
            cut = run_g2(altered, 5, config, trade_from=start)
            self.assertEqual(full['curve'][:1000], cut['curve'][:1000])

    def test_hysteresis_reduces_replacements_and_stays_causal(self):
        bars, start = walk(seed=5), warmup_bars(5)
        plain = run_g2(bars, 5, G2Config(levels=3), trade_from=start)
        held = run_g2(bars, 5, G2Config(levels=3, hysteresis=.5), trade_from=start)
        self.assertLess(held['bid_replacements'], plain['bid_replacements'])
        altered = bars[:1000] + [Bar(b.t, b.o*2, b.h*2, b.l*2, b.c*2, b.v) for b in bars[1000:]]
        cut = run_g2(altered, 5, G2Config(levels=3, hysteresis=.5), trade_from=start)
        self.assertEqual(held['curve'][:1000], cut['curve'][:1000])

    def test_buyback_adds_round_trips_and_stays_causal(self):
        bars, start = walk(seed=11), warmup_bars(5)
        base = G2Config(levels=6, inventory_cap=.75, start_base=.5)
        plain = run_g2(bars, 5, base, trade_from=start)
        bought_back = run_g2(bars, 5, G2Config(levels=6, inventory_cap=.75, start_base=.5, buyback=True), trade_from=start)
        self.assertGreater(bought_back['cycles'], plain['cycles'])
        altered = bars[:1000] + [Bar(b.t, b.o*2, b.h*2, b.l*2, b.c*2, b.v) for b in bars[1000:]]
        cut = run_g2(altered, 5, G2Config(levels=6, inventory_cap=.75, start_base=.5, buyback=True), trade_from=start)
        self.assertEqual(bought_back['curve'][:1000], cut['curve'][:1000])

    def test_a_buyback_bought_in_two_fills_is_one_lot(self):
        """A8 TRAIN screen, first run: a buyback funded in two bars bought twice under one key; the second purchase
        replaced the first in the book and the lot list held two entries, and the second sale raised KeyError."""
        from quote_engine.quote_files.adaptive_grid import Lot
        book = FifoBook(1000.)
        first = book.buy(100., 100., 0., keys=(1119,))
        second = book.buy(50., 98., 0., keys=(1119,))
        book.sell(first + second, 101., 0., key=1119)
        self.assertAlmostEqual(book.realized, (first + second)*101 - 150.)
        lots = add_lot(add_lot([Lot(-1, 1., 105.)], Lot(1119, first, 101.)), Lot(1119, second, 99.))
        self.assertEqual([lot.level for lot in lots], [-1, 1119])
        self.assertAlmostEqual(lots[1].quantity, first + second)
        self.assertAlmostEqual(lots[1].target, (first*101 + second*99)/(first + second))

    def test_fifo_realized_profit_and_fees(self):
        book = FifoBook(1000.)
        quantity = book.buy(100., 100., .0004)
        book.sell(quantity, 101., .0004)
        self.assertAlmostEqual(book.realized, quantity*101*(1 - .0004) - 100.)
        self.assertAlmostEqual(book.equity(50.), 1000. + book.realized)

    def test_cap_bounds_inventory_and_round_trips_realize_profit(self):
        bars, start = walk(seed=8), warmup_bars(5)
        for cap in (.5, 1.):
            config = G2Config(levels=3, inventory_cap=cap)
            result = run_g2(bars, 5, config, trade_from=start)
            exposures = [b*bar.c/c for b, bar, c in zip(result['bases'], bars, result['curve']) if c is not None]
            # The cap binds at the bar open; one bar's fills may add at most one more lot.
            self.assertLessEqual(max(exposures), cap + 1/3 + .02)
            self.assertGreater(result['cycles'], 0)
        tp = run_g2(bars, 5, G2Config(levels=3), trade_from=start)
        self.assertGreater(tp['realized'], 0)                     # every LOT_TP sale is above its own cost

    def test_selection_score_uses_only_bars_before_the_end(self):
        bars = walk(1500)
        cache = market_cache(bars, 5)
        score = selection_score(bars, 5, G2Config(), 1400, cache=cache)
        changed = bars[:1400] + [Bar(b.t, b.o*3, b.h*3, b.l*3, b.c*3, b.v) for b in bars[1400:]]
        self.assertEqual(score, selection_score(changed, 5, G2Config(), 1400))
        self.assertIsNone(selection_score(bars, 5, G2Config(), 500))


class LiveParityTests(unittest.TestCase):
    def test_live_inputs_equal_the_lab_series_on_the_same_candles(self):
        from quote_engine.quote_files.adaptive_grid import closed_g2_inputs
        bars = walk(900)
        candles = [dict(t=b.t, T=b.t + 299_999, c=repr(b.c)) for b in bars]
        cache = market_cache(bars, 5)
        for j in (600, 899):
            anchor, sigma, close, z = closed_g2_inputs(candles[:j + 1], candles[j]['T'] + 1)
            slow = cache['KAMA_SLOW']
            self.assertAlmostEqual(z, (slow[j] - slow[j - 12])/(slow[j]*cache['sigma'][j]), places=9)
            self.assertAlmostEqual(anchor, cache['KAMA_MIN'][j], places=9)
            self.assertAlmostEqual(sigma, cache['sigma'][j], places=12)
            self.assertEqual(close, bars[j].c)
        self.assertIsNone(closed_g2_inputs(candles, candles[-1]['T'] + 300_001))   # the newest close is missing


if __name__ == '__main__':
    unittest.main()
