"""Search M3: the equity stop, the CASH and SWITCH rules, the candidate space and the twin comparison."""
import math
import unittest

from research.research_files.grid_strategy_lab import CAPITAL, Bar
from research.research_files.grid_v2_lab import TAKER_FEE, run_g2, warmup_bars
from research.research_files.grid_v2_search_m1 import CONFIGS, LIVE, TOPS
from research.research_files.grid_v2_search_m2 import FRACTIONS
from research.research_files.grid_v2_search_m3 import RULES, Pair, day_net, day_ranking, name, twin

STEP = 900_000                                   # 15m
SPAN = 96


def series(n, path):
    bars, prev = [], path(0)
    for i in range(n):
        close = path(i + 1)
        bars.append(Bar(i*STEP, prev, max(prev, close)*1.001, min(prev, close)*.999, close, 1e6))
        prev = close
    return bars


N = 900
DAY = -(-(warmup_bars(15) + 3*SPAN)//SPAN)*SPAN  # the first day open with the warmup and 3 trailing days


def falling(i):                                  # flat noise, then -12% over the test day
    return 100.*(1 + .004*math.sin(i/3))*(1 - .12*max(0, min(1, (i - DAY)/SPAN)))


def flat(i):
    return 50.*(1 + .006*math.sin(i/2))


class SearchM3Tests(unittest.TestCase):
    def setUp(self):
        self.pairs = {'A': Pair(series(N, falling), 15), 'B': Pair(series(N, flat), 15)}

    def test_the_space_holds_m2_and_six_stop_rules(self):
        self.assertEqual(len(RULES), 7)
        self.assertEqual(len(CONFIGS)*len(TOPS)*len(FRACTIONS)*len(RULES), 15120)
        n = name(LIVE, 3, 1., 3., 'SWITCH')
        self.assertTrue(n.endswith('|top3|f1.00|STOP3_SWITCH'))
        self.assertEqual(twin(n), name(LIVE, 3, 1., None, 'CASH'))

    def test_a_slot_without_stop_is_the_plain_run(self):
        a = self.pairs['A']
        full = run_g2(a.bars[:DAY + SPAN], 15, LIVE, trade_from=DAY, cache=a.cache)
        equity, stopped = a.slot(LIVE, 0., DAY, DAY + SPAN, None)
        self.assertAlmostEqual(equity, full['curve'][DAY + SPAN - 1])
        self.assertIsNone(stopped)

    def test_the_stop_sells_at_the_next_open_with_the_taker_fee(self):
        a = self.pairs['A']
        w, curve, bases = a.run(LIVE, 0., DAY, DAY + SPAN)
        equity, stopped = a.slot(LIVE, 0., DAY, DAY + SPAN, 2.)
        i = stopped - 1
        self.assertLessEqual(curve[i - w], CAPITAL*.98)
        self.assertTrue(all(curve[j - w] > CAPITAL*.98 for j in range(DAY, i)))
        cash = curve[i - w] - bases[i - w]*a.bars[i].c
        self.assertAlmostEqual(equity, cash + bases[i - w]*a.bars[stopped].o*(1 - TAKER_FEE))
        plain, _ = a.slot(LIVE, 0., DAY, DAY + SPAN, None)
        self.assertGreater(equity, plain)        # the stop saved part of the -12% day

    def test_cash_keeps_the_stopped_equity_and_switch_moves_it_to_the_next_pair(self):
        ranking = [('A', DAY, 0.), ('B', DAY, 0.)]
        a, b = self.pairs['A'], self.pairs['B']
        stopped_equity, at = a.slot(LIVE, 0., DAY, DAY + SPAN, 2.)
        self.assertAlmostEqual(day_net(self.pairs, ranking, LIVE, 0., 1, 2., 'CASH'), 100*(stopped_equity/CAPITAL - 1))
        expected, _ = b.slot(LIVE, 0., at, DAY + SPAN, 2., capital=stopped_equity)
        self.assertAlmostEqual(day_net(self.pairs, ranking, LIVE, 0., 1, 2., 'SWITCH'), 100*(expected/CAPITAL - 1))
        self.assertEqual(day_net(self.pairs, ranking, LIVE, 0., 3, 2., 'SWITCH'), 0.)   # too few pairs: cash

    def test_the_ranking_takes_the_trailing_cycles_of_the_live_g2(self):
        ranking = day_ranking(self.pairs, DAY*STEP, 15)
        self.assertEqual({c for c, _, _ in ranking}, {'A', 'B'})
        self.assertTrue(all(end == DAY for _, end, _ in ranking))
        hold_a = next(h for c, _, h in ranking if c == 'A')
        bars = self.pairs['A'].bars
        self.assertAlmostEqual(hold_a, 100*((1 - TAKER_FEE)*bars[DAY + SPAN - 1].c/bars[DAY].o - 1))


if __name__ == '__main__':
    unittest.main()
