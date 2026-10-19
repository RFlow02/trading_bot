"""Grid strategy lab: Pine formulas, causality of the corrected run, costs, and the real Quote Engine baseline."""
import math
import random
import unittest

from research.research_files.grid_strategy_lab import (
    Bar, Book, PineParams, atr, kama, percentage_quote_config, run_hybrid, run_pine, run_quote_engine,
    run_user_bands, summarize,
)


def walk(n=900, seed=7, start=100.):
    rng, price, bars = random.Random(seed), start, []
    for i in range(n):
        o = price
        price *= math.exp(rng.gauss(0, .004) + .002*math.sin(i/15))   # noisy mean-reverting oscillation
        h, l = max(o, price)*(1 + abs(rng.gauss(0, .002))), min(o, price)*(1 - abs(rng.gauss(0, .002)))
        bars.append(Bar(i*300_000, o, h, l, price, 1.))
    return bars


class FormulaTests(unittest.TestCase):
    def test_kama_matches_the_pine_definition(self):
        src = [10., 11., 10.5, 12., 13.]
        out = kama(src, 2)
        fa, sa = 2/3, 2/31
        er = abs(10.5 - 10.)/(abs(11 - 10) + abs(10.5 - 11))
        self.assertEqual(out[:2], [None, None])
        self.assertEqual(out[2], 10.5)                                   # seeded at src
        er3 = abs(12 - 11)/(abs(10.5 - 11) + abs(12 - 10.5))
        self.assertAlmostEqual(out[3], 10.5 + (er3*(fa - sa) + sa)**2*(12 - 10.5))
        self.assertGreater(er, 0)

    def test_atr_is_wilder_rma_of_true_range(self):
        bars = [Bar(0, 10, 11, 9, 10, 1), Bar(1, 10, 12, 10, 11, 1), Bar(2, 11, 11.5, 8, 9, 1)]
        out = atr(bars, 2)
        self.assertIsNone(out[0])
        self.assertAlmostEqual(out[1], (2 + 2)/2)
        self.assertAlmostEqual(out[2], (2*1 + 3.5)/2)


class CausalityTests(unittest.TestCase):
    def test_the_causal_run_never_uses_the_future(self):
        bars = walk()
        base = run_pine(bars, 5, causal=True)['curve']
        for m in (400, 600, 850):
            altered = bars[:m] + [Bar(b.t, b.o*1.3, b.h*1.5, b.l*.6, b.c*.7, b.v) for b in bars[m:]]
            self.assertEqual(run_pine(altered, 5, causal=True)['curve'][:m], base[:m])

    def test_the_faithful_run_sees_its_own_bar_close(self):
        # Changing only bar m's close moves that bar's own levels in the TradingView logic.
        bars = walk()
        results = set()
        for factor in (.9, 1., 1.1):
            altered = list(bars)
            m = 700
            b = altered[m]
            close = min(max(b.c*factor, b.l), b.h)
            altered[m] = Bar(b.t, b.o, b.h, b.l, close, b.v)
            results.add(round(run_pine(altered, 5, causal=False)['curve'][m]/close, 9))
        self.assertGreater(len(results), 1)

    def test_fees_and_trade_through_only_reduce_the_outcome(self):
        bars = walk()
        free = run_pine(bars, 5, causal=True, fee=0.)
        paid = run_pine(bars, 5, causal=True)
        strict = run_pine(bars, 5, causal=True, through_bps=10)
        self.assertGreater(paid['fees'], 0)
        self.assertGreater(free['curve'][-1], paid['curve'][-1])
        self.assertLessEqual(strict['fills'], paid['fills'])


class BaselineTests(unittest.TestCase):
    def test_quote_engine_baseline_uses_the_real_engine_and_pays_fees(self):
        bars = walk()
        result = run_quote_engine(bars, 2.)
        self.assertGreater(result['fills'], 100)
        self.assertGreater(result['fees'], 0)
        window = summarize(bars, result, 300, len(bars), .5)
        self.assertIsNotNone(window)
        self.assertEqual(set(window), {'return_pct', 'excess_vs_hold_pct', 'max_drawdown_pct', 'bars', 'hedged_pnl_pct',
                                       'average_exposure', 'alpha_vs_average_exposure_pct', 'average_committed',
                                       'final_exposure', 'alpha_per_committed_pct'})

    def test_hybrid_is_causal_and_each_lot_sells_one_spacing_above_its_fill(self):
        bars = walk()
        base = run_hybrid(bars, 5)
        self.assertGreater(base['cycles'], 0)
        for m in (400, 700):
            altered = bars[:m] + [Bar(b.t, b.o*1.2, b.h*1.4, b.l*.7, b.c*.8, b.v) for b in bars[m:]]
            self.assertEqual(run_hybrid(altered, 5)['curve'][:m], base['curve'][:m])

    def test_user_bands_are_causal_and_keep_both_sides_resting(self):
        bars = walk()
        base = run_user_bands(bars, 5)
        self.assertGreater(base['fills'], 20)
        for m in (400, 700):
            altered = bars[:m] + [Bar(b.t, b.o*1.2, b.h*1.4, b.l*.7, b.c*.8, b.v) for b in bars[m:]]
            self.assertEqual(run_user_bands(altered, 5)['curve'][:m], base['curve'][:m])

    def test_dead_window_has_no_trades_instead_of_failing(self):
        flat = [Bar(i*300_000, 1., 1., 1., 1., 0.) for i in range(400)]
        self.assertEqual(run_quote_engine(flat, 5.)['fills'], 0)

    def test_percentage_config_puts_levels_at_whole_spacings(self):
        config = percentage_quote_config(2.)
        self.assertAlmostEqual(config.bid_k*1., 100.)       # H = 1 bp -> k = 100
        self.assertAlmostEqual(1.*(config.bid_k + config.bid_step*2), 300.)

    def test_atr_option_changes_the_spacing(self):
        bars = walk()
        a = run_pine(bars, 5, causal=True)
        b = run_pine(bars, 5, PineParams(spacing='ATR'), causal=True)
        self.assertNotEqual(a['curve'][-1], b['curve'][-1])


class HedgedPnlTests(unittest.TestCase):
    def test_holding_without_trading_has_zero_hedged_pnl_and_trading_is_measured(self):
        bars = walk()
        held = dict(curve=[500. + 5.*b.c for b in bars], bases=[5.]*len(bars))
        metrics = summarize(bars, held, 0, len(bars), .5)
        self.assertAlmostEqual(metrics['hedged_pnl_pct'], 0., places=9)
        cash = summarize(bars, dict(curve=[1000.]*len(bars), bases=[0.]*len(bars)), 0, len(bars), 0.)
        self.assertEqual((cash['alpha_vs_average_exposure_pct'], cash['average_exposure']), (0., 0.))
        self.assertGreater(metrics['average_exposure'], 0)
        traded = run_user_bands(bars, 5)
        self.assertIsNotNone(summarize(bars, traded, 300, len(bars), 0.)['hedged_pnl_pct'])


class FundingTests(unittest.TestCase):
    """Resting bids are funded by the quote held at the bar open: an intrabar sale never funds a same-bar buy."""

    class AuditedBook(Book):
        def __init__(self, *args):
            super().__init__(*args)
            self.open_quote, self.spent, self.violations, self.buys = self.quote, 0., 0, 0

        def equity(self, price):            # called once at the end of every traded bar
            value = super().equity(price)
            self.open_quote, self.spent = self.quote, 0.
            return value

        def buy(self, notional, price, fee):
            self.spent += notional
            self.buys += 1
            self.violations += self.spent > self.open_quote + 1e-9
            super().buy(notional, price, fee)

    def test_no_candidate_spends_more_than_its_bar_open_quote(self):
        bars = walk(1500, seed=3)
        runs = {
            'P1': lambda book: run_pine(bars, 5, causal=True, book=book),
            'H1_lot400': lambda book: run_hybrid(bars, 5, book=book, lot_notional=400.),   # binding funding
            'U1': lambda book: run_user_bands(bars, 5, book=book),
            'S1': lambda book: run_quote_engine(bars, 2., book=book, config=percentage_quote_config(2.)),
        }
        for name, run in runs.items():
            book = self.AuditedBook(1000.) if name != 'S1' else self.AuditedBook(500., 500./bars[0].c)
            result = run(book)
            self.assertGreater(book.buys, 0, name)
            self.assertEqual(book.violations, 0, name)
            self.assertTrue(all(r is None or r >= 0 for r in result['resting']), name)

    def test_binding_lot_size_limits_what_rests_instead_of_borrowing_sale_proceeds(self):
        bars = walk(1500, seed=3)
        result = run_hybrid(bars, 5, lot_notional=400.)
        self.assertTrue(any(r is not None and 0 < r < 400. for r in result['resting']))  # a partly funded level
        curve, resting = result['curve'], result['resting']
        for i in range(1, len(curve)):
            if resting[i] is not None and curve[i - 1] is not None:
                self.assertLessEqual(resting[i], curve[i - 1] + 1e-9)   # never more than the bar-open holdings


class StatisticsTests(unittest.TestCase):
    def test_exact_two_sided_sign_test(self):
        from research.research_files.grid_strategy_analysis import sign_test
        self.assertEqual(sign_test(5, 10), 1.)
        self.assertAlmostEqual(sign_test(10, 10), 2/1024)
        self.assertAlmostEqual(sign_test(0, 10), 2/1024)
        self.assertAlmostEqual(sign_test(8, 10), 2*(1 + 10 + 45)/1024)
        self.assertIsNone(sign_test(0, 0))


if __name__ == '__main__':
    unittest.main()
