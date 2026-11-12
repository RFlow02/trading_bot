"""G3 trend lab: breakout entry at the next open, ATR stop and gap fill, period end, funding, metrics and the screen."""
import unittest

from research.research_files.g3_trend_lab import (DAY, HOUR, WARMUP_DAYS, Funding, Horizon, buy_hold, choose,
                                                  daily_metrics, holdout_passes, integrity, random_p, simulate)
from research.research_files.grid_strategy_lab import Bar

T0 = 1_790_006_400_000 - 1_790_006_400_000 % DAY
H = Horizon('T', '1d', 2)
NONE = Funding([], T0, T0)


def series(tail):
    """20 quiet days (true range 2, so ATR 2), then the given (o, h, l, c) days."""
    rows = [(100., 101., 99., 100.)]*20 + tail
    return [Bar(T0 + i*DAY, o, h, l, c, 1.) for i, (o, h, l, c) in enumerate(rows)]


BREAKOUT = [(100., 105., 99.5, 105.), (106., 108., 105., 107.), (104., 104., 100., 102.),
            (102., 103., 101., 102.), (102., 103., 101., 102.)]


def mirror(rows):
    return [(200 - o, 200 - l, 200 - h, 200 - c) for o, h, l, c in rows]


class SimulateTests(unittest.TestCase):
    def test_breakout_enters_at_next_open_and_exits_at_the_two_atr_stop(self):
        bars = series(BREAKOUT)
        trades, pnl = simulate(bars, H, bars[0].t, bars[-1].t + DAY, .001, NONE, 50.)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        stop = 106 - 2*(2*13 + 5.5)/14                               # ATR after the breakout day = 31.5 / 14
        self.assertEqual((t['side'], t['entry'], t['entry_i'], t['held']), (1, 106., 21, 2))
        self.assertAlmostEqual(t['exit'], stop)
        self.assertAlmostEqual(t['net'], stop/106 - 1 - .002)
        qty = 50/106
        self.assertAlmostEqual(sum(pnl.values()), qty*(stop - 106) - .001*50 - .001*qty*stop)

    def test_a_short_gapping_through_its_stop_exits_at_the_open(self):
        rows = mirror(BREAKOUT)
        rows[2] = (99., 100., 96., 98.)                             # opens above the short stop (98.5)
        bars = series([(o, h, l, c) for o, h, l, c in rows])
        trades, _ = simulate(bars, H, bars[0].t, bars[-1].t + DAY, 0., NONE, 50.)
        self.assertEqual((trades[0]['side'], trades[0]['entry'], trades[0]['exit']), (-1, 94., 99.))

    def test_an_open_position_closes_at_the_period_end_and_pays_funding(self):
        bars = series(BREAKOUT[:2])
        funding = Funding([dict(time=bars[21].t + k*HOUR + 5, fundingRate='0.0001') for k in range(1, 25)],
                          bars[0].t, bars[-1].t + DAY)
        trades, pnl = simulate(bars, H, bars[0].t, bars[-1].t + DAY, 0., funding, 50.)
        t = trades[0]
        self.assertEqual((t['exit'], t['held']), (107., 1))
        self.assertAlmostEqual(t['funding'], -.0023)                 # a long pays 23 settlements in (open, close]
        self.assertAlmostEqual(sum(pnl.values()), 50/106*(107 - 106) - .0023*50)
        # no signal bar before the period start trades
        self.assertEqual(simulate(bars, H, bars[-1].t, bars[-1].t + DAY, 0., NONE, 50.)[0], [])

    def test_funding_prefix_sums_count_missing_hours(self):
        f = Funding([dict(time=0, fundingRate='0.1'), dict(time=2*HOUR + 3, fundingRate='0.2')], 0, 3*HOUR)
        self.assertEqual(f.between(-1, 2*HOUR), (.30000000000000004, 1))
        self.assertEqual(f.between(0, HOUR), (0., 1))
        # hours of the range before the first and after the last entry are missing too, not skipped
        self.assertEqual(Funding([dict(time=HOUR, fundingRate='0.1')], 0, 3*HOUR).total_missing, 2)

    def test_integrity_refuses_gaps_conflicts_and_missing_funding(self):
        start, end = T0 + WARMUP_DAYS*DAY, T0 + (WARMUP_DAYS + 2)*DAY
        bars = {'4h': {'X': [Bar(t, 1., 1., 1., 1., 1.) for t in range(start, end, 4*HOUR)]},
                '1d': {'X': [Bar(t, 1., 1., 1., 1., 1.) for t in range(T0, end, DAY)]}}
        summary = dict(universe=['X'], perps=dict(X=dict(conflicts=0, funding_conflicts=0)))
        full = {'X': Funding([dict(time=t, fundingRate='0') for t in range(start, end, HOUR)], start, end)}
        self.assertEqual(integrity(summary, bars, full, start, end), [])
        gap = dict(bars, **{'4h': {'X': bars['4h']['X'][:3] + bars['4h']['X'][4:]}})
        self.assertIn('4h bars not contiguous', integrity(summary, gap, full, start, end)[0])
        short = dict(bars, **{'1d': {'X': bars['1d']['X'][1:]}})                  # warm-up incomplete
        self.assertIn('1d bars not contiguous', integrity(summary, short, full, start, end)[0])
        empty = {'X': Funding([], start, end)}
        self.assertIn('48 funding hours missing', integrity(summary, bars, empty, start, end)[0])
        summary['perps']['X']['conflicts'] = 1
        self.assertIn('conflicts', integrity(summary, bars, full, start, end)[0])


class MetricTests(unittest.TestCase):
    def test_daily_metrics_and_buy_hold(self):
        m = daily_metrics({T0: 10., T0 + DAY: -5., T0 + 3*DAY: 5.}, T0, T0 + 4*DAY)
        self.assertEqual(m['days'], 4)
        self.assertAlmostEqual(m['total_return_pct'], 1.)
        self.assertAlmostEqual(m['max_drawdown_pct'], .5)
        rising = [Bar(T0 + i*DAY, 100. + i, 101. + i, 100. + i, 101. + i, 1.) for i in range(3)]
        b = buy_hold({'X': rising}, T0, T0 + 3*DAY, cost=0.)
        self.assertAlmostEqual(b['total_return_pct'], 100*(50/100*3)/1000)

    def test_random_entries_bound_the_p_value(self):
        bars = [Bar(T0 + i*DAY, 100., 100., 100., 100., 1.) for i in range(30)]
        good = {'X': [dict(net=1., side=1, held=3)]}
        bad = {'X': [dict(net=-1., side=1, held=3)]}
        self.assertEqual(random_p(good, {'X': bars}, {'X': NONE}, T0, T0 + 30*DAY, 0., draws=10), 1/11)
        self.assertEqual(random_p(bad, {'X': bars}, {'X': NONE}, T0, T0 + 30*DAY, 0., draws=10), 1.)


class ScreenTests(unittest.TestCase):
    def test_train_choice_and_holdout_rule(self):
        r = lambda base, stress, p: dict(BASE=dict(sharpe=base, random_p=p), STRESS=dict(sharpe=stress))
        train = dict(H1D=r(2., -.1, .01), H7D=r(.8, .3, .04), H30D=r(1., .5, .2))
        self.assertEqual(choose(train), 'H7D')
        self.assertIsNone(choose(dict(H1D=r(1., 1., .06))))
        self.assertTrue(holdout_passes(r(.9, .1, .1), dict(sharpe=.9)))
        self.assertFalse(holdout_passes(r(.9, .1, .1), dict(sharpe=1.)))
        self.assertFalse(holdout_passes(r(.9, .1, .11), dict(sharpe=0.)))


if __name__ == '__main__':
    unittest.main()
