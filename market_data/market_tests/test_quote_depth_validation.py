"""Offline regressions for fix batch v1; no exchange connection is opened."""
import asyncio
from collections import deque
from copy import deepcopy
import math
import unittest
from market_data.market_tests.test_market_tick_size import FakeExchange
from unittest.mock import AsyncMock, patch

from market_data.market_files import market_observer as observer
from market_data.market_files import mexc_client as client
from market_data.market_files.market_state import build_market_state
from market_data.market_tests.test_market_observer import build_fake_raw_state


def state(bid=100.0, ask=101.0, timestamp=1000, symbol="TEST/USDT"):
    return build_market_state(symbol, build_fake_raw_state(bid, ask, 10000, 12000), timestamp)


class QuoteValidationTests(unittest.TestCase):
    def test_invalid_quotes_leave_entire_buffer_unchanged(self):
        for bid, ask in [(101, 100)] + [
            pair for value in (0, -1, math.nan, math.inf, -math.inf, None)
            for pair in ((value, 101), (100, value))
        ]:
            for populated in (False, True):
                with self.subTest(bid=bid, ask=ask, populated=populated):
                    buffer = observer.create_observation_buffer("TEST/USDT")
                    if populated:
                        observer.record_market_state(buffer, state())
                    before = deepcopy(buffer)
                    observer.record_market_state(buffer, state(bid, ask, 2000))
                    self.assertEqual(buffer, before)

    def test_valid_quote_after_rejection_is_recorded(self):
        buffer = observer.create_observation_buffer("TEST/USDT")
        observer.record_market_state(buffer, state(102, 100))
        observer.record_market_state(buffer, state(timestamp=2000))
        self.assertEqual(buffer["window_start"], 2.0)
        self.assertEqual(buffer["window_end"], 2.0)
        self.assertEqual(buffer["mid_samples"], [(2.0, 100.5)])
        self.assertAlmostEqual(buffer["spread_samples"][0][1], 10000 / 100.5)
        for key in ("spread_samples", "bid_depth_samples", "ask_depth_samples", "mid_samples"):
            self.assertEqual(len(buffer[key]), 1)

    def test_locked_positive_quote_is_valid(self):
        buffer = observer.create_observation_buffer("TEST/USDT")
        observer.record_market_state(buffer, state(100, 100))
        self.assertEqual(buffer["spread_samples"], [(1.0, 0.0)])

    def test_large_finite_quotes_do_not_overflow(self):
        buffer = observer.create_observation_buffer("TEST/USDT")
        observer.record_market_state(buffer, state(1e308, 1.1e308))
        self.assertTrue(math.isfinite(buffer["mid_samples"][0][1]))
        self.assertAlmostEqual(buffer["spread_samples"][0][1], 10000 / 10.5)

    def test_wrong_symbol_still_raises(self):
        with self.assertRaises(ValueError):
            observer.record_market_state(observer.create_observation_buffer("OTHER"), state())

    def test_backward_timestamp_is_ignored_and_recovery_continues(self):
        buffer = observer.create_observation_buffer("TEST/USDT")

        observer.record_market_state(buffer, state(timestamp=2000))
        before = deepcopy(buffer)

        observer.record_market_state(buffer, state(timestamp=1000))
        self.assertEqual(buffer, before)

        observer.record_market_state(buffer, state(timestamp=3000))

        self.assertEqual(buffer["window_end"], 3.0)
        self.assertEqual(len(buffer["mid_samples"]), 2)





class DepthValidationTests(unittest.TestCase):
    def test_incomplete_books_return_unavailable_without_mutation(self):
        for bids, asks in (([], [[101, 2]]), ([[100, 1]], []), ([], [])):
            with self.subTest(bids=bids, asks=asks):
                book = dict(bids=bids, asks=asks, timestamp=1000)
                before = deepcopy(book)
                self.assertIsNone(client.calculate_depth(book))
                self.assertEqual(book, before)

    def test_valid_depth_retains_price_band_and_notional_units(self):
        book = dict(bids=[[99.9, 2], [99.5, 3], [99.4, 99]],
                    asks=[[100.1, 4], [100.4, 5], [100.7, 99]])
        self.assertEqual(client.calculate_depth(book), (99.9 * 2 + 99.5 * 3, 100.1 * 4 + 100.4 * 5))


class DepthRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_incomplete_book_invalidates_depth_and_stream_recovers(self):
        for bids, asks in (([], [[101, 2]]), ([[100, 1]], []), ([], [])):
            with self.subTest(bids=bids, asks=asks):
                raw = build_fake_raw_state(100, 101, 10000, 12000)
                queue = asyncio.Queue()
                class Exchange:
                    async def watch_order_book(self, symbol):
                        return await queue.get()
                task = asyncio.create_task(client.depth_loop(Exchange(), "TEST/USDT", raw))
                try:
                    queue.put_nowait(dict(bids=bids, asks=asks, timestamp=2000))
                    await asyncio.sleep(0)
                    self.assertFalse(task.done())
                    for key in ("bid_depth", "ask_depth", "depth_timestamp_ms", "depth_received_ms"):
                        self.assertIsNone(raw[key])
                    self.assertEqual(raw["best_bid"], 100)
                    self.assertFalse(client.is_state_ready(raw))
                    self.assertFalse(client.is_state_fresh(raw, 2000, 9999, 9999, 9999))
                    queue.put_nowait(dict(bids=[[100, 2]], asks=[[101, 3]], timestamp=3000))
                    await asyncio.sleep(0)
                    self.assertFalse(task.done())
                    self.assertEqual((raw["bid_depth"], raw["ask_depth"]), (200, 303))
                    self.assertEqual(raw["depth_timestamp_ms"], 3000)
                    self.assertIsNotNone(raw["depth_received_ms"])
                    self.assertTrue(client.is_state_ready(raw))
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)


class ObservationIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_pair_does_not_kill_real_profile_build_and_can_recover(self):
        symbols = ["GOOD/USDT", "CROSSED/USDT", "NAN/USDT", "RECOVER/USDT"]
        streams = {symbol: dict(raw_state=build_fake_raw_state(100, 101, 10000, 12000),
                                trade_events=deque(), trade_window=deque(), tasks=[])
                   for symbol in symbols}
        tick = 0
        async def advance(_):
            nonlocal tick
            tick += 1
            for symbol, stream in streams.items():
                bid, ask = 100 + tick, 101 + tick
                if symbol == "CROSSED/USDT" or (symbol == "RECOVER/USDT" and tick == 2):
                    bid, ask = 102, 100
                elif symbol == "NAN/USDT":
                    bid = math.nan
                stream["raw_state"].update(build_fake_raw_state(bid, ask, 10000, 12000))
        stop = AsyncMock()
        with (patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)),
              patch.object(observer, "stop_market_streams", stop),
              patch.object(observer.asyncio, "sleep", side_effect=advance),
              patch.object(observer.time, "time", side_effect=lambda: float(tick))):
            profiles = await observer.observe_pair_profiles(
                exchange=FakeExchange(), symbols=symbols, sample_interval_seconds=1,
                sample_attempts=5, max_warmup_attempts=1,
                max_ticker_age_ms=10000, max_depth_age_ms=10000, max_flow_age_ms=10000,
                volatility_horizon_seconds=1, volatility_window_size=2,
                max_return_lag_seconds=0.25, spread_threshold_bps=1,
                order_notional=10, max_depth_participation_ratio=0.01,
                volatility_thresholds_bps=[0.5, 1, 2], max_gap_seconds=1,
                markout_horizons=[1, 5], markout_max_lag_seconds=0.25)
        self.assertEqual([profile.symbol for profile in profiles], ["GOOD/USDT", "RECOVER/USDT"])
        stop.assert_awaited_once()
