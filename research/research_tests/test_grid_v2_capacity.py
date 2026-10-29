"""Capacity analysis: the liquidity floor filters pair-days and the per-day top 3 by the cycles score."""
import unittest

from research.research_files.grid_v2_capacity import by_floor


def day(notional, cycles, net, alpha):
    return dict(notional=notional, cycles=cycles, net=net, alpha=alpha, drawdown=1.)


class CapacityTests(unittest.TestCase):
    def test_floor_filters_pair_days_and_keeps_the_top_three_by_cycles(self):
        rows = {
            'A': {1: day(5e6, 9., 1., 2.), 2: day(5e5, 9., -9., -9.)},
            'B': {1: day(5e6, 1., 3., -1.)},
            'C': {1: day(5e6, 5., 2., 1.)},
            'D': {1: day(5e6, 4., 0., 0.)},
        }
        deep = by_floor(rows, 1e6)
        self.assertEqual((deep['pair_days'], deep['pairs'], deep['days_with_pairs']), (4, 4, 1))
        self.assertAlmostEqual(deep['top_mean_alpha'], (2. + 1. + 0.)/3)           # A, C, D: B has the lowest cycles
        self.assertAlmostEqual(deep['all_mean_net'], (1. + 3. + 2. + 0.)/4)
        self.assertEqual(deep['all_positive_share'], .5)
        shallow = by_floor(rows, 1e5)
        self.assertEqual((shallow['pair_days'], shallow['days_with_pairs']), (5, 2))
        self.assertAlmostEqual(shallow['top_mean_net'], ((1. + 2. + 0.)/3 - 9.)/2)
        self.assertIsNone(by_floor(rows, 1e7))


if __name__ == '__main__':
    unittest.main()
