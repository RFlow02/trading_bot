"""Amendment A10 harness: the variants, the 72 h windows, falls, the screen and the fresh confirmation rule."""
from dataclasses import asdict
import json
from pathlib import Path
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_amendment_a10 import (
    LIVE, VARIANTS, choose, compare, passes_fresh, passes_screen, windows,
)
from research.research_files.grid_v2_lab import run_g2, warmup_bars


def window(market, live_net, variant_net, live_alpha=0., variant_alpha=0.):
    return dict(market=market, **{LIVE.name: dict(net=live_net, alpha=live_alpha, drawdown=1.),
                                  VARIANTS[1].name: dict(net=variant_net, alpha=variant_alpha, drawdown=.5)})


def result(fall_diff=.2, share=.7, p=.05, all_diff=0., alpha_diff=0.):
    return {'all': dict(mean_net_diff=all_diff, median_alpha_diff=alpha_diff),
            'falls': dict(mean_net_diff=fall_diff, better_share=share, sign_test_p=p)}


class AmendmentA10Tests(unittest.TestCase):
    def test_live_is_the_continuous_config_and_variants_change_only_the_cap(self):
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())['g2']['config']
        self.assertEqual(LIVE, G2Config(**config))
        changed = [{k for k, v in asdict(c).items() if asdict(LIVE)[k] != v} for c in VARIANTS[1:]]
        self.assertEqual(changed, [{'inventory_cap'}]*3)
        self.assertEqual([c.inventory_cap for c in VARIANTS], [.75, .7, .65, .6])

    def test_windows_are_72_hours_from_a_day_boundary_after_the_warmup(self):
        day = 288                                    # 5m bars per day
        bars = [Bar(i*300_000, 1., 1., 1., 1., 1.) for i in range(day*12)]
        found = windows(bars, 5)
        first = -(-warmup_bars(5)//day)*day          # the first day boundary at or after the warmup
        self.assertEqual(found[0], (first, first + 3*day))
        self.assertTrue(all(b - a == 3*day and b <= len(bars) for a, b in found))
        self.assertTrue(all(x[1] == y[0] for x, y in zip(found, found[1:])))
        later = windows(bars, 5, from_ms=bars[first + 1].t)
        self.assertEqual(later[0][0], first + day)   # the next boundary after `from_ms`

    def test_falls_are_the_windows_down_by_at_least_three_percent(self):
        rows = [window(-5., -3., -2.), window(-3., -1., -1.5), window(4., 2., 1.)]
        r = compare(rows, VARIANTS[1].name)
        self.assertEqual((r['all']['windows'], r['falls']['windows']), (3, 2))
        self.assertAlmostEqual(r['falls']['mean_net_diff'], .25)
        self.assertEqual(r['falls']['better_share'], .5)
        self.assertAlmostEqual(r['all']['mean_net_diff'], -.5/3)
        self.assertEqual((r['falls']['live_mean_drawdown'], r['falls']['mean_drawdown']), (1., .5))
        self.assertIsNone(compare(rows[2:], VARIANTS[1].name)['falls'])

    def test_a_lower_cap_holds_less_base_and_loses_less_in_a_fall(self):
        bars, price = [], 100.
        for i in range(900):                         # a flat day of noise, then a steady decline with noise
            price *= .999 if i >= 400 else 1.
            wiggle = .004 if i % 2 else -.004
            bars.append(Bar(i*300_000, price, price*(1 + abs(wiggle)), price*(1 - abs(wiggle)), price*(1 + wiggle), 1.))
        runs = [run_g2(bars, 5, c, trade_from=300) for c in VARIANTS]
        held = [sum(b for b in r['bases'][400:] if b) for r in runs]
        self.assertEqual(held, sorted(held, reverse=True))
        self.assertEqual(len(set(held)), len(held))
        finals = [r['curve'][-1] for r in runs]
        self.assertEqual(finals, sorted(finals))
        for config, r in zip(VARIANTS, runs):        # the cap binds: the base share never exceeds it materially
            shares = [r['bases'][i]*bars[i].c/r['curve'][i] for i in range(400, 900) if r['bases'][i] is not None]
            self.assertLess(max(shares), config.inventory_cap + .005)
            self.assertGreater(max(shares), config.inventory_cap - .005)

    def test_screen_needs_falls_gain_without_losing_the_rest(self):
        self.assertTrue(passes_screen(result(), result(p=1., share=.4)))           # 5m falls: mean net only
        self.assertFalse(passes_screen(result(fall_diff=0.), result()))
        self.assertFalse(passes_screen(result(share=.5), result()))
        self.assertFalse(passes_screen(result(p=.11), result()))
        self.assertFalse(passes_screen(result(), result(fall_diff=-.01)))
        self.assertFalse(passes_screen(result(all_diff=-.06), result()))
        self.assertFalse(passes_screen(result(), result(alpha_diff=-.06)))
        self.assertTrue(passes_screen(result(all_diff=-.05, alpha_diff=-.05), result()))
        self.assertFalse(passes_screen(dict(result(), falls=None), result()))

    def test_choice_and_fresh_rule(self):
        report = {c.name: dict(passed=False, train15=result(fall_diff=.1)) for c in VARIANTS[1:]}
        self.assertIsNone(choose(report))
        report[VARIANTS[1].name] = dict(passed=True, train15=result(fall_diff=.3))
        report[VARIANTS[3].name] = dict(passed=True, train15=result(fall_diff=.3))
        self.assertEqual(choose(report), VARIANTS[1].name)                        # a tie: the cap nearest LIVE
        report[VARIANTS[3].name]['train15'] = result(fall_diff=.4)
        self.assertEqual(choose(report), VARIANTS[3].name)
        self.assertTrue(passes_fresh(result(p=1.)))                                # fresh: no sign test
        self.assertFalse(passes_fresh(result(share=.5)))
        self.assertFalse(passes_fresh(result(all_diff=-.06)))


if __name__ == '__main__':
    unittest.main()
