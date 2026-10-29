"""Search M1: the configuration grid, the fast next-day run, the daily portfolio and the choice rule."""
import math
import unittest

from research.research_files.grid_strategy_lab import CAPITAL, Bar
from research.research_files.grid_v2_lab import market_cache, run_g2, warmup_bars
from research.research_files.grid_v2_search_m1 import (
    CONFIGS, LIVE, choose, eligible, key, next_day, portfolio, stats,
)


class SearchM1Tests(unittest.TestCase):
    def test_the_grid_holds_144_distinct_configs_including_the_live_one(self):
        self.assertEqual(len(CONFIGS), 144)
        self.assertEqual(len({c.name for c in CONFIGS}), 144)
        self.assertIn(LIVE, CONFIGS)
        self.assertTrue(all(c.start_base <= c.inventory_cap and c.hysteresis == 0 for c in CONFIGS))

    def test_the_sliced_next_day_equals_the_full_run(self):
        bars, price = [], 100.
        for i in range(900):
            price *= 1 + .003*math.sin(i/5) - .0002
            bars.append(Bar(i*900_000, price, price*1.004, price*.996, price*(1 + .001*math.cos(i)), 1e5))
        cache, span = market_cache(bars, 15), 96
        end = warmup_bars(15) + 3*span + 7
        for config in (LIVE, CONFIGS[0], CONFIGS[-1]):
            full = run_g2(bars[:end + span], 15, config, trade_from=end, cache=cache)
            self.assertAlmostEqual(next_day(bars, 15, config, end, span, 0., cache),
                                   100*(full['curve'][end + span - 1]/CAPITAL - 1))

    def test_portfolio_takes_the_top_by_cycles_and_a_short_day_is_cash(self):
        k = key(LIVE, 0.)
        day = lambda cycles, net, hold=0., notional=1e6: dict(cycles=cycles, notional=notional, hold=hold, nets={k: net})
        rows = {'A': {1: day(3., 1., 2.), 2: day(1., 5.)}, 'B': {1: day(2., -1., 0.), 2: day(9., 7., notional=1.)},
                'C': {1: day(1., 9.)}}
        s = portfolio(rows, 2, (k,))
        self.assertEqual(s[k], [0., 0.])          # day 2 has one eligible pair only: cash
        self.assertEqual(s['hold'], [1., 0.])
        self.assertEqual(portfolio(rows, 1, (k,))[k], [1., 5.])

    def test_stats(self):
        s = stats([1., -2., 1.])
        self.assertAlmostEqual(s['total'], 100*(1.01*.98*1.01 - 1))
        self.assertAlmostEqual(s['max_drawdown'], 2.)
        self.assertEqual((s['worst_day'], s['positive_days']), (-2., 2))

    def test_the_choice_must_beat_holding_the_same_coins(self):
        r = lambda daily, t5, hold: dict(mean_daily=daily, mean_daily_through5=t5, hold_mean_daily=hold)
        self.assertTrue(eligible(r(.5, .1, .4), r(-.1, 0., -.2)))
        self.assertFalse(eligible(r(.5, .1, .6), r(-.1, 0., -.2)))     # below the hold on 15m
        self.assertFalse(eligible(r(.5, 0., .4), r(-.1, 0., -.2)))     # not positive at through 5
        self.assertFalse(eligible(r(.5, .1, .4), r(-.3, 0., -.2)))     # below the hold on 5m
        t15 = {'a': r(.5, .1, .4), 'b': r(.9, .1, 1.), 'c': r(.7, .1, .4)}
        t5 = {n: r(0., 0., -1.) for n in t15}
        self.assertEqual(choose(t15, t5), 'c')                          # b is higher but only holds the coins
        self.assertIsNone(choose({'b': t15['b']}, {'b': t5['b']}))


if __name__ == '__main__':
    unittest.main()
