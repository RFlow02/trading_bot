"""QE numeric domain (audit Q01/Q02): extremes give a reasoned no-quote or a config refusal, never an exception from
inside the decision; non-numbers are refused; and every ordinary decision is bit-identical to the previous engine."""
from dataclasses import asdict
import importlib.util
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from market_data.market_files.market_state import MarketState
from quote_engine.quote_files import quote_engine as q
from quote_engine.quote_files.inventory import InventoryConfig, InventoryState
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig

ROOT = Path(__file__).resolve().parents[2]


def state(b=99., a=101., **kw):
    fields = dict(symbol='TEST/USDC', local_timestamp_ms=1000, ticker_timestamp_ms=1000, ticker_received_ms=1000,
                  depth_timestamp_ms=1000, depth_received_ms=1000, trade_timestamp_ms=1000, trade_received_ms=1000,
                  best_bid=b, best_ask=a, bid_quantity=10., ask_quantity=10., bid_depth=10000., ask_depth=10000.,
                  buy_volume_5s=1., sell_volume_5s=1., volatility_bps=20., volatility_updated_ms=1000)
    fields.update(kw)
    return MarketState(**fields)


def config(**kw):
    fields = dict(num_levels=3, bid_k=1., ask_k=1., bid_step=.5, ask_step=.5, bid_target_notional=150.,
                  ask_target_notional=150., bid_size_decay=.7, ask_size_decay=.7, min_spread_bps=0.)
    fields.update(kw)
    return q.QuoteConfig(**fields)


def previous_engine():
    """The engine as committed before this change (git HEAD of the file), loaded under a private name."""
    source = subprocess.run(['git', 'show', 'HEAD~0:quote_engine/quote_files/quote_engine.py'], cwd=ROOT,
                            capture_output=True, check=True).stdout
    revision = subprocess.run(['git', 'log', '-1', '--format=%H', '--', 'quote_engine/quote_files/quote_engine.py'],
                              cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if b'is_finite_number' in source:  # HEAD already contains this change: compare with its parent revision
        source = subprocess.run(['git', 'show', revision + '~1:quote_engine/quote_files/quote_engine.py'], cwd=ROOT,
                                capture_output=True, check=True).stdout
    folder = tempfile.mkdtemp()
    path = Path(folder)/'previous_quote_engine.py'
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location('previous_quote_engine', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DomainTests(unittest.TestCase):
    def test_audit_extremes_are_reasoned_no_quotes(self):
        cases = {
            'underflow_budget': (state(), config(bid_target_notional=5e-324, ask_target_notional=0)),
            'vanishing_k': (state(), config(bid_k=1e-20, ask_k=1e-20)),
        }
        for name, (market, cfg) in cases.items():
            decision = q.generate_quotes(market, cfg, q.InstrumentConstraints(.01, 0))
            self.assertFalse(decision.should_quote, name)
            self.assertEqual(decision.reason, 'invalid_quote_geometry', name)
        for bid, ask in ((1e308, 1.1e308), (1e304, 1.1e304)):   # mid sum / spread*10000 overflow near float max
            decision = q.generate_quotes(state(bid, ask), config(), q.InstrumentConstraints(.01, 0))
            self.assertIsInstance(decision, q.QuoteDecision)
            for level in decision.bids + decision.asks:
                self.assertTrue(math.isfinite(level.price) and level.price > 0 and level.distance_bps > 0)
            self.assertTrue(all(l.price < decision.reference_price for l in decision.bids))
            self.assertTrue(all(l.price > decision.reference_price for l in decision.asks))

    def test_underflowing_decay_is_refused_at_configuration(self):
        with self.assertRaisesRegex(ValueError, 'underflows'):
            config(bid_size_decay=1e-200)
        config(num_levels=2, bid_size_decay=1e-200)   # the last weight is 1e-200: still a valid level

    def test_non_numbers_are_refused_not_coerced(self):
        for bid in (True, 'missing', None, float('nan')):
            decision = q.generate_quotes(state(bid, 101.), config(), q.InstrumentConstraints(.01, 0))
            self.assertEqual(decision.reason, 'invalid_market_data')
        for field in ('bid_k', 'bid_target_notional', 'ask_size_decay'):
            for value in (True, '1', None):
                with self.assertRaises(ValueError):
                    config(**{field: value})

    def test_ordinary_decisions_are_bit_identical_to_the_previous_engine(self):
        old = previous_engine()
        rng = random.Random(20261019)
        for _ in range(3000):
            mid = 10 ** rng.uniform(-6, 6)
            spread = mid*10 ** rng.uniform(-5, -1)
            tick = 10 ** round(rng.uniform(-8, 2))
            market = state(mid - spread/2, mid + spread/2, volatility_bps=rng.uniform(0, 200),
                           bid_depth=rng.uniform(0, 1e6), ask_depth=rng.uniform(0, 1e6))
            kw = dict(num_levels=rng.randint(1, 6), bid_k=rng.uniform(.1, 4), ask_k=rng.uniform(.1, 4),
                      bid_step=rng.uniform(.1, 3), ask_step=rng.uniform(.1, 3),
                      bid_target_notional=rng.choice([0., rng.uniform(1, 5000)]),
                      ask_target_notional=rng.uniform(1, 5000), bid_size_decay=rng.uniform(.2, 1),
                      ask_size_decay=rng.uniform(.2, 1), min_spread_bps=rng.choice([0., rng.uniform(0, 50)]))
            minimum = rng.choice([0., 5., 50.])
            extras = {}
            if rng.random() < .5:
                extras.update(inventory=InventoryState('TEST/USDC', rng.uniform(0, 100), rng.uniform(0, 1e4)),
                              inventory_config=InventoryConfig(.5, rng.uniform(0, .9), .1, .9))
            if rng.random() < .3:
                extras['volatility_config'] = VolatilityConfig(rng.uniform(.1, 2), rng.uniform(1, 5))
            if rng.random() < .3:
                extras['sizing_config'] = SizingConfig(rng.uniform(.01, 1))
            outcomes = []
            for module in (q, old):
                try:
                    decision = module.generate_quotes(market, module.QuoteConfig(**kw),
                                                      module.InstrumentConstraints(tick, minimum), **extras)
                    outcomes.append(('OK', asdict(decision)))
                except Exception as error:   # noqa: BLE001 - compared, not swallowed
                    outcomes.append(('RAISE', type(error).__name__, str(error)))
            if outcomes[1][0] == 'OK':
                self.assertEqual(outcomes[0], outcomes[1])
            else:
                # Previously an exception escaped; now it must be a reasoned no-quote, never a quote.
                self.assertTrue(outcomes[0][0] == 'RAISE' or not outcomes[0][1]['should_quote'], outcomes)


if __name__ == '__main__':
    unittest.main()
