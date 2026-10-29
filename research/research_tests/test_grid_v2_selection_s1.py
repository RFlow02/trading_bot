"""Selection amendment S1: causal trailing scores, top-3 ranking per day and the pre-registered screen."""
import unittest

from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_lab import market_cache, selection_score
from research.research_files.grid_v2_selection_s1 import LIVE, day_scores, rank_days, screen
from research.research_tests.test_grid_v2_lab import walk


def day(notional, cycles, total, total_dd, net, alpha=0., drawdown=0.):
    return dict(notional=notional, cycles=cycles, total=total, total_dd=total_dd, net=net, alpha=alpha,
                drawdown=drawdown)


def rules(cycles, total, total_dd, days=(3, 1)):
    table = dict(cycles=dict(mean_net=cycles[0], mean_alpha=cycles[1]))
    for name, (net, alpha) in (('total', total), ('total_dd', total_dd)):
        table[name] = dict(mean_net=net, mean_alpha=alpha, days_net_better_than_cycles=days[0],
                           days_net_worse_than_cycles=days[1])
    return dict(rules=table)


class SelectionS1Tests(unittest.TestCase):
    def test_trailing_scores_are_causal_and_cycles_is_the_live_score(self):
        bars = walk(2100)
        rows = day_scores(bars, 5)
        self.assertEqual(sorted(rows), [5*DAY_MS, 6*DAY_MS])
        end = 5*288                                              # the bar that opens day 5
        self.assertAlmostEqual(rows[5*DAY_MS]['cycles'], selection_score(bars, 5, LIVE, end, cache=market_cache(bars, 5)))
        changed = bars[:end] + [Bar(b.t, b.o*3, b.h*3, b.l*3, b.c*3, b.v) for b in bars[end:]]
        moved = day_scores(changed, 5)[5*DAY_MS]
        for key in ('notional', 'cycles', 'total', 'total_dd'):
            self.assertEqual(moved[key], rows[5*DAY_MS][key])
        self.assertNotEqual(moved['net'], rows[5*DAY_MS]['net'])  # the outcome is the next day, after the change
        self.assertLessEqual(rows[5*DAY_MS]['total_dd'], rows[5*DAY_MS]['total'])

    def test_each_rule_keeps_its_top_three_eligible_pairs(self):
        rows = {
            'A': {1: day(3e5, 9., 1., 1., -5.)},
            'B': {1: day(3e5, 8., 2., 2., 1.)},
            'C': {1: day(3e5, 7., 3., 3., 2.)},
            'D': {1: day(3e5, 1., 4., 4., 3.)},
            'E': {1: day(1e5, 99., 99., 99., -50.), 2: day(3e5, 1., 1., 1., 1.)},   # below 200k notional on day 1
        }
        days = rank_days(rows)
        self.assertEqual(list(days), [1])                        # day 2 has a single eligible pair
        self.assertAlmostEqual(days[1]['cycles']['net'], (-5. + 1. + 2.)/3)
        self.assertAlmostEqual(days[1]['total']['net'], (1. + 2. + 3.)/3)
        self.assertAlmostEqual(days[1]['all']['net'], (-5. + 1. + 2. + 3.)/4)

    def test_screen_requires_every_preregistered_condition(self):
        base = ((0., 0.), (1., 0.), (.5, 0.))
        self.assertEqual(screen(rules(*base), rules(*base)), 'total')
        self.assertIsNone(screen(rules((0., 0.), (1., -.06), (-1., 0.)), rules(*base)))         # alpha guard
        self.assertIsNone(screen(rules(*base, days=(2, 2)), rules(*base)))                       # days not won
        self.assertIsNone(screen(rules(*base), rules((0., 0.), (0., 0.), (-1., 0.))))           # TRAIN 5m net
        self.assertEqual(screen(rules(*base), rules((0., 0.), (-1., 0.), (.1, 0.))), 'total_dd')


if __name__ == '__main__':
    unittest.main()
