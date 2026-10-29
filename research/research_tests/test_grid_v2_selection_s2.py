"""Selection amendment S2: hourly DDE, the veto, replacement by the next ranked pair, cash slots and the screen."""
import unittest

from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_selection_s2 import compare, downside, passes, threshold, vetoed


def bars_from(closes):
    return [Bar(i*300_000, c, c, c, c, 1.) for i, c in enumerate(closes)]


def day(cycles, net, dde=.1, drop=.1, spacing=.01, alpha=0., drawdown=0.):
    return dict(cycles=cycles, net=net, alpha=alpha, drawdown=drawdown, dde=dde, drop=drop, spacing=spacing)


class SelectionS2Tests(unittest.TestCase):
    def test_dde_uses_the_hourly_closes_before_the_decision_bar(self):
        hourly = [100. - h for h in range(25)]                   # a straight fall of 24 over 24 hours
        closes = [c for c in hourly for _ in range(12)]
        bars = bars_from(closes + [1., 1000.])                   # bars at and after `end` must not matter
        end = len(closes)
        dde, drop, spacing = downside(bars, 5, end, .001)
        self.assertEqual((dde, drop, spacing), (1., 24/100, .002))                       # spacing floor 20 bp
        bumpy = [100., 101.] * 12 + [100.]                       # no net fall: DDE 0
        self.assertEqual(downside(bars_from([c for c in bumpy for _ in range(4)]), 15, 100, .01)[0], 0.)
        self.assertIsNone(downside(bars_from([5.]*400), 5, 400, .01)[0])                 # flat: not qualified
        self.assertIsNone(downside(bars, 5, 200, .01)[0])                                # under 24 h of history

    def test_veto_needs_both_conditions_or_an_unqualified_dde(self):
        self.assertTrue(vetoed(day(1, 0, dde=.5, drop=.03, spacing=.01), .3))
        self.assertFalse(vetoed(day(1, 0, dde=.5, drop=.02, spacing=.01), .3))           # drop not above 2 x spacing
        self.assertFalse(vetoed(day(1, 0, dde=.3, drop=.5, spacing=.01), .3))            # DDE not above T
        self.assertTrue(vetoed(day(1, 0, dde=None), .3))
        self.assertAlmostEqual(threshold({1: [('A', day(1, 0, dde=v/10)) for v in range(11)] + [('B', day(1, 0, dde=None))]}), .9)

    def test_a_vetoed_pair_is_replaced_by_the_next_ranked_and_an_empty_slot_is_cash(self):
        falling = dict(dde=.9, drop=.1, spacing=.01)
        days = {
            1: [('A', day(9, -6., **falling)), ('B', day(8, 1.)), ('C', day(7, 2.)), ('D', day(6, 3.))],
            2: [('A', day(9, 1.)), ('B', day(8, -3., **falling)), ('C', day(7, 2., **falling))],
        }
        r = compare(days, .5)
        self.assertEqual((r['vetoes'], r['days_changed'], r['cash_slots']), (3, 2, 2))
        self.assertAlmostEqual(r['base']['mean_net'], ((-6 + 1 + 2)/3 + (1 - 3 + 2)/3)/2)
        self.assertAlmostEqual(r['s2']['mean_net'], ((1 + 2 + 3)/3 + 1/3)/2)
        self.assertEqual((r['changed_days_s2_better'], r['changed_days_s2_worse']), (2, 0))
        self.assertAlmostEqual(r['vetoed_mean_next_day_net'], (-6 - 3 + 2)/3)

    def test_screen_requires_every_preregistered_condition(self):
        def result(net, worst, alpha, better=3, worse=1):
            return dict(base=dict(mean_net=0., worst_days_mean_net=-2., mean_alpha=1.),
                        s2=dict(mean_net=net, worst_days_mean_net=worst, mean_alpha=alpha),
                        changed_days_s2_better=better, changed_days_s2_worse=worse)
        self.assertTrue(passes(result(.1, -1., .95)))
        self.assertFalse(passes(result(0., -1., 1.)))            # net not above BASE
        self.assertFalse(passes(result(.1, -2., 1.)))            # worst days not better
        self.assertFalse(passes(result(.1, -1., .94)))           # alpha guard
        self.assertFalse(passes(result(.1, -1., 1., 2, 2)))      # changed days not won
        self.assertTrue(passes(result(0., -9., 0.), full=False))  # TRAIN 5m: net >= BASE only


if __name__ == '__main__':
    unittest.main()
