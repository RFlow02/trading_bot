"""Search M2: the fraction scaling, the worst 14 days, the loss bound and the choice and confirmation rules."""
import math
import unittest

from research.research_files.grid_v2_search_m1 import CONFIGS, LIVE, key
from research.research_files.grid_v2_search_m2 import (
    FRACTIONS, MAX_LOSS_PCT, choose, confirmed, eligible, evaluate, name, worst_window,
)


def r(daily=.5, t5=.1, hold=0., worst=-5.):
    return dict(mean_daily=daily, mean_daily_through5=t5, hold_mean_daily=hold, worst_14_days=worst)


class SearchM2Tests(unittest.TestCase):
    def test_worst_window_compounds_14_days_or_the_whole_shorter_series(self):
        daily = [1.]*10 + [-2.]*14 + [1.]*5
        self.assertAlmostEqual(worst_window(daily), 100*(.98**14 - 1))
        self.assertAlmostEqual(worst_window([-1.]*12), 100*(.99**12 - 1))

    def test_a_fraction_scales_every_day_and_the_hold(self):
        k0, k5 = key(LIVE, 0.), key(LIVE, 5.)
        nets = {key(c, th): 0. for c in CONFIGS for th in (0., 5.)}
        rows = {'A': {d: dict(cycles=1., notional=1e6, hold=2., nets=dict(nets, **{k0: 4., k5: 3.})) for d in (1, 2)}}
        out = evaluate(rows)
        full, third = out[name(LIVE, 1, 1.)], out[name(LIVE, 1, FRACTIONS[1])]
        self.assertAlmostEqual(full['mean_daily'], 4.)
        self.assertAlmostEqual(third['mean_daily'], 4/3)
        self.assertAlmostEqual(third['mean_daily_through5'], 1.)
        self.assertAlmostEqual(third['hold_mean_daily'], 2/3)
        self.assertAlmostEqual(third['worst_14_days'], 100*((1 + 4/300)**2 - 1))
        self.assertEqual(len(out), len(CONFIGS)*3*len(FRACTIONS))

    def test_the_loss_bound_and_the_hold_decide_eligibility(self):
        self.assertTrue(eligible(r(), r(daily=-.1, hold=-.2)))
        self.assertTrue(eligible(r(worst=MAX_LOSS_PCT), r(daily=-.1, hold=-.2, worst=MAX_LOSS_PCT)))
        self.assertFalse(eligible(r(worst=-10.01), r(daily=-.1, hold=-.2)))
        self.assertFalse(eligible(r(), r(daily=-.1, hold=-.2, worst=-10.01)))
        self.assertFalse(eligible(r(hold=.6), r(daily=-.1, hold=-.2)))
        self.assertFalse(eligible(r(t5=0.), r(daily=-.1, hold=-.2)))

    def test_choice_takes_the_highest_eligible_daily_net(self):
        t15 = {'a': r(daily=.3), 'b': r(daily=.9, worst=-20.), 'c': r(daily=.6)}
        t5 = {n: r(daily=0., hold=-1.) for n in t15}
        self.assertEqual(choose(t15, t5), 'c')
        self.assertIsNone(choose({'b': t15['b']}, {'b': t5['b']}))

    def test_fresh_confirmation(self):
        live = r(daily=.2)
        self.assertTrue(confirmed(r(daily=.3, hold=.1), live))
        self.assertFalse(confirmed(r(daily=.3, hold=.1, worst=-11.), live))
        self.assertFalse(confirmed(r(daily=.15, hold=.1), live))
        self.assertFalse(confirmed(r(daily=.3, hold=.4), live))
        self.assertFalse(confirmed(r(daily=-.1, hold=-.5), r(daily=-.3)))


if __name__ == '__main__':
    unittest.main()
