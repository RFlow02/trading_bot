"""L2 taker cost: walking the visible book and the lower bound beyond it."""
import unittest

from research.research_files.l2_taker_cost import walk


class L2TakerCostTests(unittest.TestCase):
    def test_a_sell_within_the_first_level_costs_the_half_spread(self):
        bp, beyond = walk([(99.9, 10.)], 100., 100.)
        self.assertAlmostEqual(bp, 10.)
        self.assertFalse(beyond)

    def test_a_sell_across_levels_pays_the_vwap(self):
        bp, beyond = walk([(99., 1.), (98., 10.)], 197., 100.)
        self.assertAlmostEqual(bp, (1 - 197/(1 + 98/98)/100)*1e4)
        self.assertFalse(beyond)

    def test_beyond_the_visible_book_the_last_level_prices_the_rest(self):
        bp, beyond = walk([(99., 1.)], 198., 100.)
        self.assertTrue(beyond)
        self.assertAlmostEqual(bp, 100.)


if __name__ == '__main__':
    unittest.main()
