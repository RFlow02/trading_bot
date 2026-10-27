"""U1-1m lab: swing count, the 1m anchor equals the lab's U1, the bot's 15m anchor uses closed buckets only, the
band mechanics and the verdict."""
import math
import unittest

from market_data.market_files.pine_kama import kama
from research.research_files import u1_1m_lab as u1
from research.research_files.grid_strategy_lab import Bar, PineParams, run_user_bands

T0 = 1_790_006_400_000 - 1_790_006_400_000 % u1.BUCKET


def walk(n):
    """Deterministic oscillating 1m bars around 100."""
    bars, prev = [], 100.
    for i in range(n):
        c = 100*(1 + .02*math.sin(i/37) + .006*math.sin(i/5))
        bars.append(Bar(T0 + i*60_000, prev, max(prev, c)*1.001, min(prev, c)*.999, c, 1.))
        prev = c
    return bars


class U1OneMinuteTests(unittest.TestCase):
    def test_swings_count_reversals_between_extremes(self):
        self.assertEqual(u1.swings([100, 101.5, 100.2, 99, 101, 100.5]), 2)
        self.assertEqual(u1.swings([100, 100.5, 100.2]), 0)

    def test_the_1m_anchor_reproduces_the_lab_u1_on_a_1m_chart(self):
        bars = walk(1500)
        mine = u1.run_bands(bars, u1.anchors_1m(bars), 10, trade_from=1200)
        lab = run_user_bands(bars, 1, PineParams(), trade_from=1200)
        self.assertGreater(mine['fills'], 0)
        self.assertEqual(mine['fills'], lab['fills'])
        for a, b in zip(mine['curve'], lab['curve']):                # band prices differ only by float rounding
            self.assertTrue(a is b is None or abs(a - b) < 1e-9)

    def test_the_bot_anchor_uses_only_15m_buckets_closed_before_the_bar(self):
        bars = walk(80*15)
        anchors = u1.anchors_15m(bars)
        closes = [bars[k*15 + 14].c for k in range(80)]
        fast, slow = kama(closes, 20), kama(closes, 75)
        self.assertIsNone(anchors[75*15 + 14])                        # bucket 75 still open
        self.assertEqual(anchors[76*15], (min(fast[75], slow[75]), closes[75]))
        self.assertEqual(anchors[76*15 + 14], anchors[76*15])         # unchanged inside the next bucket

    def test_bands_rest_on_both_sides_and_the_verdict_needs_both_throughs(self):
        bars = [Bar(T0 + i*60_000, 100., 100.5, 98.5, 100., 1.) for i in range(2)]
        anchors = [None, (100., 100.)]
        result = u1.run_bands(bars, anchors, 4, fee=0.)
        self.assertEqual(result['fills'], 1)                          # 1 bid band crossed (99), nothing to sell
        self.assertAlmostEqual(result['bases'][1], 250/99)
        result = u1.run_bands(bars + [Bar(T0 + 2*60_000, 100., 101.5, 100., 100., 1.)],
                              anchors + [(100., 100.)], 4, fee=0.)
        self.assertEqual(result['fills'], 2)                          # then 1/4 of the base sold at 101
        self.assertAlmostEqual(result['bases'][2], 250/99*3/4)
        g = lambda a, b: {'U1_1M@0': dict(alpha_vs_average_exposure_pct=a),
                          'U1_1M@5': dict(alpha_vs_average_exposure_pct=b)}
        self.assertTrue(u1.verdict([g(.2, .1), g(.3, .05), g(-.1, -.2)]))
        self.assertFalse(u1.verdict([g(.2, -.1), g(.3, -.05), g(-.1, -.2)]))


if __name__ == '__main__':
    unittest.main()
