"""Verdict V1 harness: the passive grid and hold benchmarks, the fixed fresh periods and the decisive rule."""
import json
import math
from pathlib import Path
import unittest

from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import CAPITAL, Bar
from research.research_files.grid_v2_lab import (
    TAKER_FEE, market_cache, passive_target, rebalance_notional, run_g2, run_hold, run_passive_grid, warmup_bars,
)
from research.research_files.grid_v2_verdict_v1 import (
    FRESH_PERIODS, FRESH_START_MS, G2, HOLD, LIVE, PASSIVE, fresh_windows, g2_beats_passive, outcomes, versus,
)

STEP = 300_000                                       # 5m


def wave(n, amplitude=.02, period=288, drift=1., t0=0):
    """A sine around a price that moves by `drift` per bar; each bar's high/low span its open and close."""
    bars, level, prev = [], 100., 100.
    for i in range(n):
        level *= drift
        close = level*(1 + amplitude*math.sin(2*math.pi*i/period))
        bars.append(Bar(t0 + i*STEP, prev, max(prev, close)*1.0005, min(prev, close)*.9995, close, 1.))
        prev = close
    return bars


def share(result, bars, i):
    return result['bases'][i]*bars[i].c/result['curve'][i]


def row(alpha_g2, alpha_other, period=0, other=PASSIVE, net=0.):
    stats = lambda a: dict(alpha=a, net=net, drawdown=1., exposure=.5)
    return {'period': period, f'{G2}@0': stats(alpha_g2), f'{other}@0': stats(alpha_other),
            f'{G2}@5': stats(alpha_g2), f'{other}@5': stats(alpha_other)}


class VerdictV1Tests(unittest.TestCase):
    def test_live_is_the_continuous_config(self):
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())['g2']['config']
        self.assertEqual(LIVE, G2Config(**config))

    def test_rebalance_notional_restores_the_target_share(self):
        quote, base, price = 400., 3., 100.          # 300 of 700 in base
        buy = rebalance_notional(.5, quote, base, price)
        self.assertAlmostEqual(buy, 50.)
        self.assertAlmostEqual((base*price + buy)/(quote + base*price), .5)
        self.assertLess(rebalance_notional(.5, 100., 8., 100.), 0)

    def test_passive_target_moves_one_lot_per_level_within_the_cap(self):
        t = lambda n: passive_target(n, start=.5, levels=6, cap=.75)
        self.assertEqual(t(0), .5)
        self.assertAlmostEqual(t(1), .5 - 1/6)
        self.assertAlmostEqual(t(-1), .5 + 1/6)
        self.assertEqual((t(-2), t(-9)), (.75, .75))
        self.assertEqual((t(3), t(9)), (0., 0.))

    def test_passive_grid_starts_like_g2_and_trades_both_sides_of_a_wave(self):
        bars = wave(1300)                            # a 2% daily wave: hourly sigma ~0.4%, about 5 levels each way
        start = warmup_bars(5)
        result = run_passive_grid(bars, 5, trade_from=start)
        self.assertEqual(next(i for i, e in enumerate(result['curve']) if e is not None), start)
        g2 = run_g2(bars, 5, LIVE, trade_from=start)
        self.assertEqual(next(i for i, e in enumerate(g2['curve']) if e is not None), start)
        self.assertGreater(result['cycles'], 5)
        self.assertGreater(result['fills'] - result['cycles'] - 1, 5)   # buys after the start purchase
        self.assertGreater(result['realized'], 0)    # it sells a level above where it bought
        shares = [share(result, bars, i) for i in range(start, len(bars))]
        self.assertTrue(all(0 <= s <= .76 for s in shares))   # the cap holds at the fill price, not at the close
        self.assertGreater(max(shares) - min(shares), .1)                # a lot per level, not a constant mix

    def test_passive_grid_buys_a_decline_to_the_cap_and_holds_it(self):
        bars = wave(900, amplitude=0., drift=.999)
        start = warmup_bars(5)
        result = run_passive_grid(bars, 5, trade_from=start)
        self.assertEqual(result['cycles'], 0)
        self.assertAlmostEqual(share(result, bars, len(bars) - 1), .75, delta=.03)
        self.assertLessEqual(max(share(result, bars, i) for i in range(start, len(bars))), .76)

    def test_passive_grid_sells_a_rise_down_to_no_base(self):
        bars = wave(900, amplitude=0., drift=1.001)
        start = warmup_bars(5)
        result = run_passive_grid(bars, 5, trade_from=start)
        self.assertEqual(result['fills'] - result['cycles'], 1)         # only the start purchase
        self.assertLess(share(result, bars, len(bars) - 1), .02)

    def test_hold_buys_half_at_the_first_open_with_the_taker_fee(self):
        bars = wave(400)
        start = warmup_bars(5)
        result = run_hold(bars, 5, .5, trade_from=start)
        expected = CAPITAL/2 + CAPITAL/2*(1 - TAKER_FEE)*bars[-1].c/bars[start].o
        self.assertAlmostEqual(result['curve'][-1], expected)
        self.assertIsNone(result['curve'][start - 1])

    def test_outcomes_compare_the_three_policies_on_one_window(self):
        bars = wave(1300)
        start = warmup_bars(5)
        found = outcomes(bars, 5, start, start + 864, 0., market_cache(bars, 5))
        self.assertEqual(set(found), {G2, PASSIVE, HOLD})
        self.assertTrue(all(found.values()))
        self.assertGreater(found[PASSIVE]['alpha'], found[HOLD]['alpha'])   # a grid harvests a pure wave

    def test_fresh_periods_are_fixed_and_a_gap_drops_the_period(self):
        span = 864                                   # 72 h of 5m bars
        t0 = FRESH_START_MS - 400*STEP
        bars = [Bar(t0 + i*STEP, 1., 1., 1., 1., 1.) for i in range(400 + FRESH_PERIODS*span)]
        found = fresh_windows(bars, 5)
        self.assertEqual([p for p, _, _ in found], list(range(FRESH_PERIODS)))
        self.assertEqual([bars[s].t for _, s, _ in found], [FRESH_START_MS + p*span*STEP for p in range(FRESH_PERIODS)])
        self.assertTrue(all(e - s == span for _, s, e in found))
        holed = bars[:400 + span + 10] + bars[400 + span + 11:]       # one bar missing in period 1
        self.assertNotIn(1, [p for p, _, _ in fresh_windows(holed, 5)])
        self.assertEqual([p for p, _, _ in fresh_windows(bars[:400 + 2*span - 1], 5)], [0])   # period 1 incomplete

    def test_versus_pairs_by_window_and_by_period(self):
        rows = [row(1., 0., 0), row(-1., 0., 0), row(.5, 0., 1), row(.2, 0., 2)]
        s = versus(rows, 0., PASSIVE)
        self.assertAlmostEqual(s['mean_alpha_diff'], .175)
        self.assertEqual((s['better_share'], s['periods'], s['periods_better']), (.75, 3, 2))
        self.assertEqual(s['period_alpha_diff'], [0., .5, .2])
        self.assertIsNone(versus([], 0., PASSIVE))

    def test_decisive_rule(self):
        def report(zero, five):
            return {f'vs_{PASSIVE}@0': zero, f'vs_{PASSIVE}@5': five}
        good = dict(mean_alpha_diff=.2, better_share=.6, periods=5, periods_better=3)
        self.assertTrue(g2_beats_passive(report(good, good)))
        for field, value in (('mean_alpha_diff', 0.), ('better_share', .5), ('periods_better', 2)):
            self.assertFalse(g2_beats_passive(report(dict(good, **{field: value}), good)))
        self.assertFalse(g2_beats_passive(report(good, dict(good, mean_alpha_diff=-.01))))
        self.assertFalse(g2_beats_passive(report(None, good)))


if __name__ == '__main__':
    unittest.main()
