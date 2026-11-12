"""G5 crowding lab: the premium signal and book, the unit position (marks, funding), turnover costs, the random
benchmark and the decision rule."""
import unittest

from research.research_files import g5_crowding_lab as g5
from research.research_files.g3_trend_lab import CAPITAL, Funding

DAY, HOUR = g5.DAY, g5.HOUR
T0 = 1_790_006_400_000 - 1_790_006_400_000 % DAY


def premiums(value, start, hours):
    return [dict(time=start + k*HOUR + 5, fundingRate='0', premium=str(value)) for k in range(hours)]


class SignalTests(unittest.TestCase):
    def test_mean_premium_of_the_lookback_and_the_ranked_book(self):
        entries = premiums(.001, T0, 7*24) + premiums(.5, T0 + 7*DAY, 24)          # the later ones are not seen
        times = [r['time'] for r in entries]
        self.assertAlmostEqual(g5.signal(entries, times, T0 + 7*DAY), .001)
        self.assertIsNone(g5.signal(entries[:143], times[:143], T0 + 7*DAY))
        signals = {f'P{i:02}': i/100 for i in range(12)}
        b = g5.book(signals)
        self.assertEqual(sorted(n for n, s in b.items() if s == 1), ['P00', 'P01', 'P02', 'P03', 'P04'])
        self.assertEqual(sorted(n for n, s in b.items() if s == -1), ['P07', 'P08', 'P09', 'P10', 'P11'])
        self.assertEqual(g5.book(dict(signals, P05=None)), {})
        self.assertEqual(g5.segments(T0, T0 + 10*DAY), [(T0, T0 + 7*DAY), (T0 + 7*DAY, T0 + 10*DAY)])


class RunTests(unittest.TestCase):
    def test_unit_marks_at_closes_and_pays_funding_by_settlement_day(self):
        closes = {T0 - DAY: 100., T0: 110., T0 + DAY: 99.}
        funding = Funding([dict(time=T0 + k*HOUR + 5, fundingRate='0.001') for k in range(1, 49)], T0, T0 + 3*DAY)
        daily, growth, paid = g5.unit(closes, funding, T0, T0 + 2*DAY)
        self.assertAlmostEqual(paid, .048)                                         # 48 settlements in (a, b]
        self.assertAlmostEqual(daily[T0], .1 - .024)
        self.assertAlmostEqual(daily[T0 + DAY], -.11 - .024)
        self.assertAlmostEqual(growth, .99)

    def test_turnover_costs_follow_the_change_of_each_position(self):
        segs = [(T0, T0 + DAY), (T0 + DAY, T0 + 2*DAY)]
        flat = ({T0: 0.}, 1., 0.)
        up = ({T0 + DAY: .1}, 1.1, 0.)
        cache = [dict(A=flat, B=flat), dict(A=up, B=({T0 + DAY: 0.}, 1., 0.))]
        books = [dict(A=1, B=-1), dict(A=1, B=-1)]
        size = CAPITAL/(2*g5.SIDE)
        pnl, turnover, funding = g5.run(segs, books, cache, .001)
        self.assertAlmostEqual(turnover, 2*size + 0. + size*1.1 + size)            # in, no change, out at the end
        self.assertAlmostEqual(sum(pnl.values()), .1*size - .001*turnover)
        pnl, turnover, _ = g5.run(segs, [dict(A=1, B=-1), dict(A=-1, B=1)], cache, .001)
        self.assertAlmostEqual(turnover, 2*size + 4*size + size*1.1 + size)        # both flipped


class DecisionTests(unittest.TestCase):
    def test_random_books_bound_the_p_value_and_the_rule(self):
        names = [f'P{i:02}' for i in range(10)]
        segs = [(T0 + k*DAY, T0 + (k + 1)*DAY) for k in range(6)]
        move = lambda k, i: .01*(1 if i < 5 else -1)*(1 + (k + i) % 3)
        cache = [{n: ({T0 + k*DAY: move(k, i)}, 1 + move(k, i), 0.) for i, n in enumerate(names)} for k in range(6)]
        books = [{n: (1 if i < 5 else -1) for i, n in enumerate(names)}]*6               # the best possible book
        target = g5.daily_metrics(g5.run(segs, books, cache, 0.)[0], T0, T0 + 6*DAY)['sharpe']
        self.assertEqual(g5.random_p(segs, books, cache, names, T0, T0 + 6*DAY, 0., target, draws=10), 1/11)
        worst = [{n: -s for n, s in b.items()} for b in books]
        low = g5.daily_metrics(g5.run(segs, worst, cache, 0.)[0], T0, T0 + 6*DAY)['sharpe']
        self.assertEqual(g5.random_p(segs, worst, cache, names, T0, T0 + 6*DAY, 0., low, draws=10), 1.)
        self.assertAlmostEqual(g5.rank_correlation([1, 2, 3], [3, 2, 1]), -1.)
        r = lambda base, stress, p: dict(BASE=dict(sharpe=base, random_p=p), STRESS=dict(sharpe=stress))
        self.assertTrue(g5.passes(r(.5, .1, .05), g5.TRAIN_P))
        self.assertFalse(g5.passes(r(.5, -.1, .01), g5.TRAIN_P))
        self.assertFalse(g5.passes(r(.5, .1, .06), g5.TRAIN_P))


if __name__ == '__main__':
    unittest.main()
