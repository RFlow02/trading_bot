"""Grid + trend GT1 (docs/TREND_T1/PHASE2_PREREGISTRATION.md): the accounts, the rule and the fresh data checks."""
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import trend_gt1 as gt1
from research.research_files.grid_v2_experiment import DAY_MS

D0 = gt1.FIRST_DAY_MS


class AccountTests(unittest.TestCase):
    def test_gt1_is_half_grid_half_trend_and_the_control_half_grid_half_cash(self):
        days = [D0, D0 + DAY_MS, D0 + 2*DAY_MS]
        series = gt1.combine({D0: 2., D0 + DAY_MS: None, D0 + 2*DAY_MS: -4.}, dict.fromkeys(days, 1.), days)
        self.assertEqual(series['g'], [2., 0., -4.])                                  # no 3 pairs: cash
        self.assertEqual(series['P'], [1.5, .5, -1.5])
        self.assertEqual(series['Q'], [1., 0., -2.])
        self.assertEqual(series['cash_days'], 1)
        with self.assertRaises(ValueError):
            gt1.combine({D0: 1.}, {}, [D0])

    def test_t1_must_add_return_without_adding_drawdown(self):
        rule = lambda g, t: gt1.judge(dict(P=[.5*a + .5*b for a, b in zip(g, t)], Q=[.5*a for a in g]))
        offsetting = rule([1., -3., 1.], [0., 2., 0.])                                 # T1 gains when the grid loses
        self.assertEqual(offsetting['checks'], dict(adds_return=True, adds_no_drawdown=True))
        self.assertTrue(offsetting['improves'])
        doubling = rule([1., -3., 1.], [1., -1., 1.])                                  # more return, deeper fall
        self.assertEqual(doubling['checks'], dict(adds_return=True, adds_no_drawdown=False))
        losing = rule([1., -3., 1.], [-.1, 0., 0.])
        self.assertFalse(losing['checks']['adds_return'])

    def test_the_report_names_every_curve_and_the_v2_windows(self):
        days = [D0 + k*DAY_MS for k in range(20)]
        grid = {day: (1. if k % 2 else -1.) for k, day in enumerate(days)}
        trend = {day: (-.5 if k % 2 else .5) for k, day in enumerate(days)}
        result = gt1.run(grid, trend, days)
        self.assertEqual(set(result['curves']), {'P', 'Q', 'g', 't'})
        self.assertAlmostEqual(result['correlation_g_t'], -1.)
        self.assertEqual(result['t1_on_grid_losing_days'], dict(days=10, sum=5.))
        self.assertEqual(result['v2_bar_on_P']['windows'], 20 - gt1.DAYS + 1)


class FreshDataTests(unittest.TestCase):
    def test_fresh_needs_the_train_universe_and_both_datasets_past_11_16(self):
        with tempfile.TemporaryDirectory() as folder:
            spot, daily = Path(folder)/'spot', Path(folder)/'daily'
            for path, end in ((spot, D0 + 16*DAY_MS), (daily, D0 + 14*DAY_MS)):
                path.mkdir()
                (path/'manifest.json').write_text(json.dumps(dict(summary=dict(end_ms=end))))
            universe = [dict(coin='@1')]
            self.assertEqual(gt1.check_fresh(spot, daily, universe, universe),
                             ['the daily perp dataset ends before 2026-11-16 00:00 UTC'])
            self.assertEqual(len(gt1.check_fresh(spot, daily, universe, [dict(coin='@2')])), 2)


class ScreenTests(unittest.TestCase):
    def test_the_screen_writes_the_registered_parts(self):
        days = [D0 + k*DAY_MS for k in range(20)]
        grid_days, trend_days = gt1.grid_days, gt1.trend_days
        gt1.grid_days = lambda dataset, jobs=6: {day: (.4 if k % 3 else -1.) for k, day in enumerate(days)}
        gt1.trend_days = lambda daily: {day: (.1 if k % 3 else .3) for k, day in enumerate(days)}
        try:
            with tempfile.TemporaryDirectory() as folder:
                for name in ('train', 'daily'):
                    (Path(folder)/name).mkdir()
                    (Path(folder)/name/'manifest.json').write_text('{}')
                gt1.main(['screen', '--train', str(Path(folder)/'train'), '--daily', str(Path(folder)/'daily'),
                          '--output', str(Path(folder)/'out.json')])
                result = json.loads((Path(folder)/'out.json').read_bytes())
        finally:
            gt1.grid_days, gt1.trend_days = grid_days, trend_days
        self.assertEqual((result['step'], result['days'], result['improves']), ('TRAIN_SCREEN', 20, True))
        self.assertEqual(len(result['series']['P']), 20)


if __name__ == '__main__':
    unittest.main()
