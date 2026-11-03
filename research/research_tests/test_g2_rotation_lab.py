"""G2-R lab: the stepped coin grid equals run_g2, liquidation and parking, the rotation plan, the portfolio
accounting and the decision rules."""
from datetime import datetime, timezone
import math
import unittest

from research.research_files import g2_rotation_lab as g2r
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_lab import TAKER_FEE, market_cache, run_g2

T0 = 1_790_006_400_000 - 1_790_006_400_000 % g2r.DAY


def wave(n, base=100., amplitude=.03, period=97, drift=0.):
    bars, prev = [], base
    for i in range(n):
        c = base*(1 + amplitude*math.sin(i/period*2*math.pi) + .01*math.sin(i/7) + drift*i)
        bars.append(Bar(T0 + i*g2r.BAR, prev, max(prev, c)*1.002, min(prev, c)*.998, c, 1e5))
        prev = c
    return bars


class CoinGridTests(unittest.TestCase):
    def test_a_grid_stepped_every_bar_reproduces_run_g2(self):
        bars = wave(900)
        cache = market_cache(bars, g2r.MINUTES)
        for through in (0., 5.):
            grid = g2r.CoinGrid(bars, cache, through_bps=through)
            grid.activate(1000., 400, slippage=0.)
            curve = []
            for i in range(400, len(bars)):
                grid.step(i)
                curve.append(grid.equity(bars[i].c))
            lab = run_g2(bars, g2r.MINUTES, g2r.CONFIG, through_bps=through, trade_from=400, cache=cache)
            self.assertGreater(lab['fills'], 10)
            self.assertEqual((grid.book.buys + grid.book.sells, grid.book.realized), (lab['fills'], lab['realized']))
            for mine, theirs in zip(curve, lab['curve'][400:]):
                self.assertAlmostEqual(mine, theirs, places=9)

    def test_liquidation_and_parking(self):
        bars = wave(900)
        cache = market_cache(bars, g2r.MINUTES)
        grid = g2r.CoinGrid(bars, cache)
        grid.activate(1000., 461)                                      # near a trough of the wave
        grid.step(461)
        seeded = grid.book.base
        self.assertAlmostEqual(seeded, 500*(1 - TAKER_FEE)/(bars[461].o*1.001))
        grid.park()
        for i in range(462, 700):
            grid.step(i)
        self.assertEqual(grid.book.buys, 1)                            # parked: no bid ever placed
        self.assertGreater(grid.book.sells, 0)                         # its seed lots still sell above cost
        held, quote = grid.book.base, grid.book.quote
        self.assertGreater(held, 0.)
        grid.liquidate(700)
        self.assertEqual((grid.book.base, grid.lots), (0., []))
        price = bars[700].o*(1 - g2r.SLIPPAGE)
        self.assertAlmostEqual(grid.book.quote, quote + held*price*(1 - TAKER_FEE))
        self.assertAlmostEqual(grid.taker_notional, 500 + held*price)


class RotationTests(unittest.TestCase):
    def test_plan_keeps_selected_coins_and_replaces_the_worst(self):
        scores = dict(A=5., B=4., C=3., D=2., E=None)
        self.assertEqual(g2r.plan([], scores), ([], ['A', 'B', 'C']))
        self.assertEqual(g2r.plan(['A', 'D', 'E'], scores), (['E', 'D'], ['B', 'C']))
        self.assertEqual(g2r.plan(['A', 'B', 'C'], scores), ([], []))
        self.assertEqual(g2r.plan(['D'], dict(A=1., D=None)), ([], ['A']))      # a free slot first

    def test_portfolio_rotation_accounting(self):
        data = {}
        for name, amplitude in (('X', .03), ('Y', .02), ('Z', .01), ('W', .04)):
            bars = wave(1300, amplitude=amplitude)
            data[name] = dict(bars=bars, times=[b.t for b in bars], cache=market_cache(bars, g2r.MINUTES))
        start, end = T0 + 700*g2r.BAR, T0 + 1300*g2r.BAR
        flip = start + 4*3_600_000
        scores = {t: (dict(X=3., Y=2., Z=1., W=0.) if t < flip else dict(W=4., Y=3., X=2., Z=None))
                  for t in g2r.rotation_times('H4_SELL', start, end)}
        none = g2r.run_portfolio(data, scores, 'NONE', start, end)
        self.assertEqual((none['rotations'], none['coins']), (0, ['X', 'Y', 'Z']))
        sell = g2r.run_portfolio(data, scores, 'H4_SELL', start, end)
        park = g2r.run_portfolio(data, scores, 'H4_PARK', start, end)
        for result in (sell, park):
            self.assertEqual(result['rotations'], 1)                       # Z leaves for W once
            self.assertEqual(result['coins'], ['W', 'X', 'Y', 'Z'])
        self.assertGreater(sell['taker_notional'], park['taker_notional'])  # SELL pays the exit at taker
        net = none['net_pct']
        self.assertAlmostEqual(none['alpha_pct'], g2r.portfolio_alpha(net, none['exposures'], none['coin_returns_pct']))
        self.assertAlmostEqual(g2r.portfolio_alpha(2., dict(A=.5, B=.25), dict(A=4., B=-8.)), 2.)


    def test_without_the_entry_purchase_an_entering_coin_only_bids(self):
        data = {}
        for name, amplitude in (('X', .03), ('Y', .02), ('Z', .01)):
            bars = wave(1300, amplitude=amplitude)
            data[name] = dict(bars=bars, times=[b.t for b in bars], cache=market_cache(bars, g2r.MINUTES))
        start, end = T0 + 700*g2r.BAR, T0 + 1300*g2r.BAR
        scores = {start: dict(X=3., Y=2., Z=1.)}
        live = g2r.run_portfolio(data, scores, 'NONE', start, end)
        noseed = g2r.run_portfolio(data, scores, 'NONE', start, end, config=g2r.NOSEED)
        self.assertAlmostEqual(live['taker_notional'], 1500.)
        self.assertEqual(noseed['taker_notional'], 0.)
        self.assertGreater(noseed['fills'], 0)


class DecisionTests(unittest.TestCase):
    def test_the_r2_window_opens_on_the_preregistered_day(self):
        self.assertEqual(datetime.fromtimestamp(g2r.SPLIT/1000, timezone.utc), datetime(2026, 10, 24, tzinfo=timezone.utc))
        self.assertEqual(datetime.fromtimestamp(g2r.R2_START/1000, timezone.utc), datetime(2026, 10, 28, tzinfo=timezone.utc))

    def test_choice_and_holdout(self):
        r = lambda a0, a5: {'0': dict(alpha_pct=a0), '5': dict(alpha_pct=a5)}
        train = dict(NONE=r(1., .5), D24_SELL=r(2., .1), D24_PARK=r(3., -.1), H4_SELL=r(1.5, .5), H4_PARK=r(-1, 1))
        self.assertEqual(g2r.choose(train), 'D24_SELL')
        self.assertIsNone(g2r.choose(dict(train, NONE=r(2.5, 1.))))
        self.assertTrue(g2r.holdout_passes(dict(NONE=r(.1, 0), D24_SELL=r(.2, .1)), 'D24_SELL'))
        self.assertFalse(g2r.holdout_passes(dict(NONE=r(.3, 0), D24_SELL=r(.2, .1)), 'D24_SELL'))
        self.assertTrue(g2r.r2_passes(dict(LIVE=r(.1, 0), NOSEED=r(.2, 0), NOSEED_H4_PARK=r(.3, .01))))
        self.assertFalse(g2r.r2_passes(dict(LIVE=r(.4, 0), NOSEED=r(.2, 0), NOSEED_H4_PARK=r(.3, .01))))
        self.assertFalse(g2r.r2_passes(dict(LIVE=r(.1, 0), NOSEED=r(.2, 0), NOSEED_H4_PARK=r(.3, -.01))))


if __name__ == '__main__':
    unittest.main()
