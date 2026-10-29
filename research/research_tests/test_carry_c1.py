"""Carry C1: funding accrual, hedged price moves, costs, forced exits, TOP5 selection and the screen rule."""
import unittest

from research.research_files.carry_c1 import (
    CAPITAL, LEVERAGE, TRAILING_DAYS, choose, run, screen_pass, targets,
)
from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_hedge_h1 import HOUR, PERP_TAKER_FEE
from research.research_files.grid_v2_lab import TAKER_FEE

DAYS = TRAILING_DAYS + 4
FIRST = (TRAILING_DAYS + 1)*DAY_MS


def coin(price=lambda t: 100., rate=1e-5, perp_high=None, basis=0.):
    hours = range(0, DAYS*DAY_MS, HOUR)
    spot = {t: (price(t), price(t + HOUR)) for t in hours}
    perp = {t: (price(t)*(1 + basis), (perp_high or (lambda t: price(t)*(1 + basis)))(t), price(t + HOUR)*(1 + basis))
            for t in hours}
    return dict(spot=spot, perp=perp, rates={t: (rate(t) if callable(rate) else rate) for t in hours})


class CarryC1Tests(unittest.TestCase):
    def test_flat_prices_earn_the_funding_on_the_spot_notional_less_both_legs_fees(self):
        rate = 1e-5
        r = run({'A': coin(rate=rate), 'B': coin(rate=rate)}, FIRST, 3, 'ALL')
        notional = CAPITAL/(1 + 1/LEVERAGE)
        funding = notional*rate*(3*24 - 1)       # no settlement at the first open: nothing was held before it
        fees = 2*notional*(TAKER_FEE + PERP_TAKER_FEE)
        self.assertAlmostEqual(r['funding_pct'], 100*funding/CAPITAL)
        self.assertAlmostEqual(r['fees_pct'], 100*fees/CAPITAL)
        total = 1.
        for d in r['daily']:
            total *= 1 + d/100
        self.assertAlmostEqual(100*(total - 1), 100*(funding - fees)/CAPITAL)
        self.assertEqual(r['coins_at_start'], 2)

    def test_a_move_shared_by_spot_and_perp_cancels(self):
        trend = lambda t: 100.*(1 + .01*t/DAY_MS)    # +1% a day on both legs: only the fees remain
        moving = run({'A': coin(trend, rate=0.)}, FIRST, 3, 'ALL')
        total = 1.
        for d in moving['daily']:
            total *= 1 + d/100
        self.assertAlmostEqual(100*(total - 1), -moving['fees_pct'])
        self.assertLess(min(moving['daily']), 0)

    def test_negative_funding_is_paid(self):
        self.assertLess(run({'A': coin(rate=-1e-5)}, FIRST, 3, 'ALL')['funding_pct'], 0)

    def test_a_squeeze_closes_both_legs_at_the_perp_high(self):
        squeeze = FIRST + DAY_MS + 5*HOUR
        high = lambda t: 141. if t == squeeze else 100.
        r = run({'A': coin(rate=0., perp_high=high)}, FIRST, 3, 'ALL')
        self.assertEqual(r['forced_exits'], 1)
        self.assertLess(r['daily'][1], -10)      # the short lost 41% of its notional at the high

    def test_top5_takes_the_highest_positive_trailing_funding(self):
        market = {f'C{i}': coin(rate=i*1e-6) for i in range(-2, 7)}
        self.assertEqual(targets(market, FIRST, 'TOP5', None), ['C6', 'C5', 'C4', 'C3', 'C2'])
        market = {'N': coin(rate=-1e-6), 'Z': coin(rate=0.), 'P': coin(rate=1e-6)}
        self.assertEqual(targets(market, FIRST, 'TOP5', None), ['P'])

    def test_a_pair_without_trailing_data_is_not_tradable(self):
        short = coin()
        short['rates'] = {t: v for t, v in short['rates'].items() if t >= FIRST - DAY_MS}
        self.assertEqual(targets({'S': short, 'P': coin()}, FIRST, 'TOP5', None), ['P'])

    def test_screen_rule_and_choice(self):
        good = dict(annual=10., window_share=.75)
        self.assertTrue(screen_pass(good))
        self.assertFalse(screen_pass(dict(good, annual=9.9)))
        self.assertFalse(screen_pass(dict(good, window_share=.74)))
        results = {'ALL': dict(passed=True, window_share=.8), 'TOP5': dict(passed=True, window_share=.8)}
        self.assertEqual(choose(results), 'ALL')
        results['TOP5']['window_share'] = .9
        self.assertEqual(choose(results), 'TOP5')
        self.assertIsNone(choose({'ALL': dict(passed=False, window_share=1.), 'TOP5': dict(passed=False, window_share=1.)}))


if __name__ == '__main__':
    unittest.main()
