"""Amendment A9 harness: the variants, the screen choice and the fresh confirmation rule."""
import json
from dataclasses import asdict
from pathlib import Path
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_amendment_a9 import LIVE, VARIANTS, choose, confirmed
from research.research_files.grid_v2_lab import run_g2


def row(variant, *, eligible=True, t5=1., t15=1.):
    return dict(variant=variant, eligible=eligible, train5=dict(median_alpha=t5), train15=dict(median_alpha=t15))


class AmendmentA9Tests(unittest.TestCase):
    def test_live_is_the_continuous_config_and_variants_change_only_the_asks(self):
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())['g2']['config']
        self.assertEqual(LIVE, G2Config(**config))
        for variant in VARIANTS[1:]:
            changed = {k for k, v in asdict(variant).items() if asdict(LIVE)[k] != v}
            self.assertEqual(changed, {'ask_trend_gain', 'ask_trend_max'})

    def test_lifted_asks_hold_inventory_longer_in_a_rise(self):
        bars, price = [], 100.
        for i in range(700):                       # a flat day of noise, then a steady climb with noise
            price *= 1.0004 if i >= 400 else 1.
            wiggle = .004 if i % 2 else -.004
            bars.append(Bar(i*300_000, price, price*(1 + abs(wiggle)), price*(1 - abs(wiggle)), price*(1 + wiggle), 1.))
        live = run_g2(bars, 5, LIVE, trade_from=300)
        lifted = run_g2(bars, 5, VARIANTS[-1], trade_from=300)
        self.assertGreater(sum(b for b in lifted['bases'][400:] if b), sum(b for b in live['bases'][400:] if b))

    def test_choice_needs_a_better_eligible_variant(self):
        live, other = LIVE.name, VARIANTS[1].name
        self.assertEqual(choose([row(live), row(other, t5=1.2)]), other)
        self.assertIsNone(choose([row(live), row(other, t5=1.2, t15=.9)]))         # loses on 15m
        self.assertIsNone(choose([row(live), row(other, t5=1.)]))                  # no better on 5m
        self.assertIsNone(choose([row(live, t5=2.), row(other, t5=1.2)]))          # LIVE is the best
        self.assertIsNone(choose([row(live), row(other, t5=1.2, eligible=False)]))
        self.assertIsNone(choose([row(live, eligible=False), row(other, eligible=False)]))

    def test_confirmation_needs_both_throughs_and_bounded_drawdown(self):
        good = {0.: dict(median_diff=.1), 5.: dict(median_diff=.05)}
        self.assertTrue(confirmed(good, dict(chosen=5., live=4.5)))
        self.assertFalse(confirmed(good, dict(chosen=5.6, live=4.5)))
        self.assertFalse(confirmed({0.: dict(median_diff=.1), 5.: dict(median_diff=0.)}, dict(chosen=4., live=4.)))
        self.assertFalse(confirmed({0.: None, 5.: dict(median_diff=.1)}, dict(chosen=4., live=4.)))


if __name__ == '__main__':
    unittest.main()
