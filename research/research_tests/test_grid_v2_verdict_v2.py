"""Verdict V2 harness: the account series, the steadiness bar, the data checks and the live config reaching H1."""
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research.research_files import grid_v2_hedge_h1 as h1
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_verdict_v1 import LIVE
from research.research_files.grid_v2_verdict_v2 import (
    DAYS, FIRST_DAY_MS, RULES, account_series, check_data, report, steadiness, steady,
)


def day(t, net):
    return t, {'DAY': dict(net=net), 'unhedged': dict(net=net), 'live': dict(net=net)}


class VerdictV2Tests(unittest.TestCase):
    def test_the_hedged_account_includes_the_perp_margin_and_a_missing_day_is_cash(self):
        self.assertAlmostEqual(RULES['DAY'], 1.375)
        days = dict([day(FIRST_DAY_MS, 1.375), day(FIRST_DAY_MS + 2*DAY_MS, -2.75)])
        series = account_series(days, 'DAY')
        self.assertEqual(len(series), DAYS)
        self.assertAlmostEqual(series[0], 1.)
        self.assertAlmostEqual(series[2], -2.)
        self.assertEqual(series[1], 0.)
        self.assertAlmostEqual(account_series(days, 'unhedged')[0], 1.375)
        self.assertEqual(report(days)['DAY']['cash_days'], DAYS - 2)

    def test_steadiness_measures_blocks_worst_day_and_drawdown(self):
        series = [.1]*6 + [-1., .5, .2] + [.05]*6
        s = steadiness(series)
        self.assertEqual(s['blocks'][2], -1. + .5 + .2)
        self.assertEqual(s['positive_blocks'], 4)
        self.assertEqual(s['worst_day'], -1.)
        self.assertAlmostEqual(s['max_drawdown'], 1.)
        self.assertAlmostEqual(s['annual'], 365*sum(series)/15)
        self.assertAlmostEqual(s['total'], 100*(math.prod(1 + n/100 for n in series) - 1))

    def test_the_steadiness_bar(self):
        good = dict(annual=10., positive_blocks=4, worst_day=-2., max_drawdown=3.)
        self.assertTrue(steady(good))
        for field, value in (('annual', 9.99), ('positive_blocks', 3), ('worst_day', -2.01), ('max_drawdown', 3.01)):
            self.assertFalse(steady(dict(good, **{field: value})))

    def test_data_checks(self):
        universe = [dict(coin='@1'), dict(coin='@2')]
        with tempfile.TemporaryDirectory() as tmp:
            spot, perp = Path(tmp)/'spot', Path(tmp)/'perp'
            for d, end in ((spot, FIRST_DAY_MS + DAYS*DAY_MS), (perp, FIRST_DAY_MS + DAYS*DAY_MS + 1)):
                d.mkdir()
                (d/'manifest.json').write_text(json.dumps(dict(summary=dict(end_ms=end))))
            self.assertEqual(check_data(spot, perp, universe, universe), [])
            self.assertEqual(len(check_data(spot, perp, universe[:1], universe)), 1)
            (perp/'manifest.json').write_text(json.dumps(dict(summary=dict(end_ms=FIRST_DAY_MS))))
            self.assertEqual(len(check_data(spot, perp, universe, universe)), 1)
            (spot/'manifest.json').write_text(json.dumps(dict(summary=dict(end_ms=FIRST_DAY_MS))))
            self.assertEqual(len(check_data(spot, perp, universe, universe)), 1)

    def test_pair_days_runs_the_given_config_and_defaults_to_h1s(self):
        step = 900_000
        bars = [Bar(i*step, 100., 100.5, 99.5, 100.*(1 + .01*math.sin(i/7)), 1e6) for i in range(700)]
        seen = []
        real = h1.run_g2

        def recording(b, minutes, config, **kw):
            seen.append(config)
            return real(b, minutes, config, **kw)
        with patch.object(h1, 'load_bars', return_value=bars), patch.object(h1, 'run_g2', recording):
            coin, out = h1.pair_days((None, dict(coin='X', pair_index=0), '15m', None, None, LIVE))
            self.assertTrue(out)
            self.assertEqual(set(seen), {LIVE})
            seen.clear()
            h1.pair_days((None, dict(coin='X', pair_index=0), '15m', None, None))
            self.assertEqual(set(seen), {h1.LIVE})
        self.assertNotEqual(LIVE, h1.LIVE)            # V2 runs h = 0 (D2); H1 ran the h = 0.25 of its time
        self.assertEqual(LIVE.hysteresis, 0.)


if __name__ == '__main__':
    unittest.main()
