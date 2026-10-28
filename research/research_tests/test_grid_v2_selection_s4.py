"""Selection amendment S4: return correlation, the ranked walk with cash, portfolio drawdown, screen and choice."""
import json
from math import log
from pathlib import Path
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_selection_s4 import (
    LIVE, choose, compare, pair_correlation, passes, pick, portfolio_drawdown, returns,
)


def day(cycles, net, moves, curve=None, alpha=0., drawdown=0.):
    """A pair-day whose 24 h returns are `moves` at times 0..n-1 and whose next-day equity is `curve`."""
    return dict(cycles=cycles, net=net, alpha=alpha, drawdown=drawdown, returns=dict(enumerate(moves)),
                curve=curve if curve is not None else {0: 1000.})


UP_DOWN = [.01, -.01, .02, -.02, .01, -.01]
SAME = [2*m for m in UP_DOWN]                    # correlation 1 with UP_DOWN
OTHER = [.01, .01, -.01, -.01, .02, -.02]        # correlation below 0.5 with UP_DOWN


class SelectionS4Tests(unittest.TestCase):
    def test_live_is_the_continuous_config(self):
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())['g2']['config']
        self.assertEqual(LIVE, G2Config(**config))

    def test_returns_cover_the_day_before_the_decision_bar(self):
        bars = [Bar(i*300_000, 1., 1., 1., 100.*(1.01 if i % 2 else 1.), 1.) for i in range(600)]
        r = returns(bars, 5, 400)
        self.assertEqual(sorted(r), [bars[i].t for i in range(112, 400)])     # 288 returns, none at or after `end`
        self.assertAlmostEqual(r[bars[399].t], log(1.01))

    def test_correlation_on_common_times_and_undefined_cases(self):
        a, b = dict(enumerate(UP_DOWN)), dict(enumerate(SAME))
        self.assertAlmostEqual(pair_correlation(a, b), 1.)
        self.assertLess(pair_correlation(a, dict(enumerate(OTHER))), .5)
        self.assertIsNone(pair_correlation(a, {0: .01, 1: -.01}))              # under half of the longer series
        self.assertIsNone(pair_correlation(a, dict(enumerate([.01]*6))))       # constant series

    def test_walk_skips_correlated_pairs_and_leaves_cash(self):
        ranked = [('A', day(9, 0., UP_DOWN)), ('B', day(8, 0., SAME)), ('C', day(7, 0., OTHER)),
                  ('D', day(6, 0., [.01]*6))]
        self.assertEqual([c for c, _ in pick(ranked, .5)], ['A', 'C'])         # B too close to A, D undefined
        self.assertEqual([c for c, _ in pick(ranked, 2.)], ['A', 'B', 'C'])  # no limit: D still undefined

    def test_portfolio_drawdown_sums_slots_and_carries_equity_forward(self):
        falls = ('A', day(1, 0., UP_DOWN, {1: 1000., 2: 900., 4: 1000.}))
        rises = ('B', day(1, 0., UP_DOWN, {1: 1000., 3: 1100.}))
        # time 2: 900 + 1000 + 1000 cash = 2900 of 3000; time 3: 900 + 1100 + 1000 = 3000; time 4: 3100
        self.assertAlmostEqual(portfolio_drawdown([falls, rises]), 100/30)
        self.assertEqual(portfolio_drawdown([]), 0.)

    def test_compare_counts_changes_cash_and_outcomes(self):
        days = {1: [('A', day(9, 2., UP_DOWN, {1: 900.})), ('B', day(8, 1., SAME, {1: 900.})),
                    ('C', day(7, 0., OTHER))]}
        r = compare(days, .5)
        self.assertEqual((r['days_changed'], r['cash_slots']), (1, 1))
        self.assertAlmostEqual(r['base']['mean_net'], 1.)
        self.assertAlmostEqual(r['s4']['mean_net'], 2/3)                        # A and C, the third slot cash
        self.assertAlmostEqual(r['base']['mean_portfolio_drawdown'], 200/30)
        self.assertAlmostEqual(r['s4']['mean_portfolio_drawdown'], 100/30)
        self.assertEqual((r['changed_days_s4_better'], r['changed_days_s4_worse']), (0, 1))

    def test_screen_conditions_and_choice(self):
        def result(dd, net=0., alpha=1., worst=-2.):
            return dict(base=dict(mean_net=0., mean_alpha=1., mean_portfolio_drawdown=3., worst_days_mean_net=-2.),
                        s4=dict(mean_net=net, mean_alpha=alpha, mean_portfolio_drawdown=dd, worst_days_mean_net=worst))
        self.assertTrue(passes(result(2.9, net=-.05), 'train15'))
        self.assertFalse(passes(result(3.), 'train15'))                         # drawdown not lower
        self.assertFalse(passes(result(2.9, net=-.06), 'train15'))              # net tolerance
        self.assertFalse(passes(result(2.9, alpha=.94), 'train15'))             # alpha tolerance
        self.assertFalse(passes(result(2.9, worst=-2.1), 'train15'))            # worst days worse
        self.assertTrue(passes(result(3., alpha=0., worst=-9.), 'train5'))      # TRAIN 5m: drawdown <= and net
        self.assertFalse(passes(result(3.1), 'train5'))
        self.assertTrue(passes(result(2.9, worst=-9.), 'fresh'))                # fresh: no worst-days test
        self.assertFalse(passes(result(3.), 'fresh'))
        report = {'0.5': dict(train15=result(2.5), train5=result(3.)),
                  '0.7': dict(train15=result(2.8), train5=result(3.))}
        self.assertEqual(choose(report), .5)
        report['0.7']['train15'] = result(2.5)
        self.assertEqual(choose(report), .7)                                    # a tie: the higher limit
        report['0.5']['train5'] = report['0.7']['train5'] = result(3.1)
        self.assertIsNone(choose(report))


if __name__ == '__main__':
    unittest.main()
