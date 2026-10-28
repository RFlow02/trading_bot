"""Selection amendment S3: hourly directional efficiency per rule, the veto, replacement, the screen and choice."""
import json
from pathlib import Path
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_selection_s3 import (
    LIVE, choose, compare, directional, passes, threshold, vetoed,
)


def bars_from(closes):
    return [Bar(i*300_000, c, c, c, c, 1.) for i, c in enumerate(closes)]


def day(cycles, net, up=(.1, .1), both=(.1, .1), spacing=.01, alpha=0., drawdown=0.):
    return dict(cycles=cycles, net=net, alpha=alpha, drawdown=drawdown, directional=dict(UP=up, BOTH=both),
                spacing=spacing)


class SelectionS3Tests(unittest.TestCase):
    def test_live_is_the_continuous_config(self):
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())['g2']['config']
        self.assertEqual(LIVE, G2Config(**config))

    def test_efficiency_uses_the_hourly_closes_before_the_decision_bar(self):
        rise = [100. + h for h in range(25)]                     # a straight rise of 24 over 24 hours
        closes = [c for c in rise for _ in range(12)]
        bars = bars_from(closes + [1., 1000.])                   # bars at and after `end` must not matter
        moves, spacing = directional(bars, 5, len(closes), .001)
        self.assertEqual(spacing, .002)                          # spacing floor 20 bp
        self.assertEqual(moves, dict(UP=(1., .24), BOTH=(1., .24)))
        fall = [c for c in [100. - h for h in range(25)] for _ in range(12)]
        moves, _ = directional(bars_from(fall), 5, len(fall), .001)
        self.assertEqual(moves, dict(UP=(0., 0.), BOTH=(1., .24)))   # a fall is not a rise
        moves, _ = directional(bars_from([5.]*400), 5, 400, .01)
        self.assertEqual((moves['UP'][0], moves['BOTH'][0]), (None, None))      # flat: not qualified
        self.assertIsNone(directional(bars, 5, 200, .01)[0]['UP'][0])           # under 24 h of history

    def test_veto_needs_both_conditions_or_an_unqualified_efficiency(self):
        self.assertTrue(vetoed(day(1, 0, up=(.5, .03)), 'UP', .3))
        self.assertFalse(vetoed(day(1, 0, up=(.5, .02)), 'UP', .3))       # move not above 2 x spacing
        self.assertFalse(vetoed(day(1, 0, up=(.3, .5)), 'UP', .3))        # efficiency not above T
        self.assertFalse(vetoed(day(1, 0, up=(.1, .1), both=(.9, .5)), 'UP', .3))
        self.assertTrue(vetoed(day(1, 0, up=(.1, .1), both=(.9, .5)), 'BOTH', .3))
        self.assertTrue(vetoed(day(1, 0, up=(None, None)), 'UP', .3))
        days = {1: [('A', day(1, 0, up=(v/10, 0.))) for v in range(11)] + [('B', day(1, 0, up=(None, None)))]}
        self.assertAlmostEqual(threshold(days, 'UP'), .9)

    def test_a_vetoed_pair_is_replaced_by_the_next_ranked_and_an_empty_slot_is_cash(self):
        rising = dict(up=(.9, .1))
        days = {
            1: [('A', day(9, -6., **rising)), ('B', day(8, 1.)), ('C', day(7, 2.)), ('D', day(6, 3.))],
            2: [('A', day(9, 1.)), ('B', day(8, -3., **rising)), ('C', day(7, 2., **rising))],
        }
        r = compare(days, 'UP', .5)
        self.assertEqual((r['vetoes'], r['days_changed'], r['cash_slots']), (3, 2, 2))
        self.assertAlmostEqual(r['base']['mean_net'], ((-6 + 1 + 2)/3 + (1 - 3 + 2)/3)/2)
        self.assertAlmostEqual(r['s3']['mean_net'], ((1 + 2 + 3)/3 + 1/3)/2)
        self.assertEqual((r['changed_days_s3_better'], r['changed_days_s3_worse']), (2, 0))

    def test_screen_conditions_and_choice(self):
        def result(net, worst, alpha, better=3, worse=1):
            return dict(base=dict(mean_net=0., worst_days_mean_net=-2., mean_alpha=1.),
                        s3=dict(mean_net=net, worst_days_mean_net=worst, mean_alpha=alpha),
                        changed_days_s3_better=better, changed_days_s3_worse=worse)
        self.assertTrue(passes(result(.1, -1., .95)))
        self.assertFalse(passes(result(0., -1., 1.)))            # net not above BASE
        self.assertFalse(passes(result(.1, -2., 1.)))            # worst days not better
        self.assertTrue(passes(result(.1, -2., 1.), worst=False))  # fresh: worst days not required
        self.assertFalse(passes(result(.1, -1., .94)))           # alpha guard
        self.assertFalse(passes(result(.1, -1., 1., 2, 2)))      # changed days not won
        self.assertTrue(passes(result(0., -9., 0.), full=False))  # TRAIN 5m: net >= BASE only
        report = dict(UP=dict(train15=result(.1, -1., 1.), train5=result(0., -9., 0.)),
                      BOTH=dict(train15=result(.1, -1., 1.2), train5=result(0., -9., 0.)))
        self.assertEqual(choose(report), 'BOTH')
        report['BOTH']['train5'] = result(-.1, -9., 0.)
        self.assertEqual(choose(report), 'UP')
        report['UP']['train15'] = result(.1, -1., .9)
        self.assertIsNone(choose(report))


if __name__ == '__main__':
    unittest.main()
