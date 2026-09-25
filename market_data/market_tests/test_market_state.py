"""MarketState copies values and preserves separate timestamp domains."""

import unittest

from market_data.market_files.market_state import build_market_state


class MarketStateTests(unittest.TestCase):
    def test_fields_are_copied_without_reinterpreting_timestamps(self):
        raw_state = {
            "volatility_bps": 3.25,
            "volatility_updated_ms": 1021,
            "best_bid": 100.0,
            "best_ask": 100.1,
            "bid_quantity": 2.5,
            "ask_quantity": 3.0,
            "bid_depth": 15000.0,
            "ask_depth": 12000.0,
            "buy_volume_5s": 8.0,
            "sell_volume_5s": 6.0,
            "ticker_timestamp_ms": 900,
            "ticker_received_ms": 1000,
            "depth_timestamp_ms": 910,
            "depth_received_ms": 1010,
            "trade_timestamp_ms": 920,
            "trade_received_ms": 1020,
        }
        state = build_market_state("BTCUSDT", raw_state, 1025)
        self.assertEqual(state.symbol, "BTCUSDT")
        self.assertEqual(state.local_timestamp_ms, 1025)
        for name, value in raw_state.items():
            self.assertEqual(getattr(state, name), value)


    def test_volatility_copy_preserves_unavailable_zero_and_legacy_states(self):
        from market_data.market_files.mexc_client import create_raw_state
        raw = create_raw_state()
        for value, timestamp in ((None, None), (0.0, 1000)):
            raw.update(volatility_bps=value, volatility_updated_ms=timestamp)
            state = build_market_state("TEST/USDT", raw, 1001)
            self.assertEqual(state.volatility_bps, value)
            self.assertEqual(state.volatility_updated_ms, timestamp)
        del raw["volatility_bps"]
        del raw["volatility_updated_ms"]
        state = build_market_state("TEST/USDT", raw, 1001)
        self.assertIsNone(state.volatility_bps)
        self.assertIsNone(state.volatility_updated_ms)


if __name__ == "__main__":
    unittest.main()
