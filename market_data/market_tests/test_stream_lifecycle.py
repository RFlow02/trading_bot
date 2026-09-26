"""Offline tests for existing stream ownership, warm-up and cleanup contracts."""

import asyncio
from collections import deque
import contextlib
import importlib
import io
from types import SimpleNamespace
import unittest
from market_data.market_tests.test_market_tick_size import FakeExchange
from unittest.mock import AsyncMock, patch

from market_data.market_files import market_observer as observer
from market_data.market_files import mexc_client as client


class StreamLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_awaits_cancelled_and_already_failed_tasks(self):
        cleaned = asyncio.Event()

        async def waiting():
            try:
                await asyncio.Event().wait()
            finally:
                cleaned.set()

        async def failing():
            raise RuntimeError("synthetic stream failure")

        tasks = [asyncio.create_task(waiting()), asyncio.create_task(failing())]
        await asyncio.sleep(0)
        await client.stop_market_streams({"TEST": {"tasks": tasks}})
        self.assertTrue(cleaned.is_set())
        self.assertTrue(all(task.done() for task in tasks))
        self.assertTrue(tasks[0].cancelled())
        self.assertIsInstance(tasks[1].exception(), RuntimeError)
        await client.stop_market_streams({})

    async def test_trade_loop_keeps_both_buffers_and_receive_time(self):
        batch = [dict(timestamp=900, side="sell", amount=0.25, price=100)]
        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch
            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades=watch_trades)
        raw = client.create_raw_state()
        raw["ticker_history"].append(
        (800, 100.5)
        )
        raw.update(best_bid = 100.0, best_ask = 101.0,)
        window, events = deque(), deque()
        with patch.object(client.time, "time", return_value=1.0):
            task = asyncio.create_task(
                client.trade_loop(exchange, "TEST", raw, window, events)
            )
            try:
                await delivered.wait()
                self.assertEqual(list(window), [(1000, 900, "sell", 0.25, 100)])
                self.assertEqual(list(events), [(1000, 900, "sell", 0.25, 100, 100.5)])
                self.assertEqual(raw["trade_received_ms"], 1000)
                self.assertEqual(raw["trade_timestamp_ms"], 900)
                client.calculate_flow_5s(window, 7000)
                self.assertEqual(list(window), [])
                self.assertEqual(len(events), 1)
            finally:
                await client.stop_market_streams({"TEST": {"tasks": [task]}})

    async def test_trade_loop_uses_none_entry_mid_for_crossed_quote(self):
        batch = [dict(timestamp=900, side="sell", amount=0.25, price=100)]

        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades=watch_trades)

        raw = client.create_raw_state()
        raw.update(best_bid=102.0, best_ask=100.0)

        window = deque()
        events = deque()

        with patch.object(client.time, "time", return_value=1.0):
            task = asyncio.create_task(client.trade_loop(exchange, "TEST", raw, window, events))

            try:
                await delivered.wait()

                self.assertEqual(list(window), [(1000, 900, "sell", 0.25, 100)])
                self.assertEqual(list(events), [(1000, 900, "sell", 0.25, 100, None)])
            finally:
                await client.stop_market_streams({"TEST": {"tasks": [task]}})


    async def test_single_stream_demo_closes_all_returned_tasks_and_exchange(self):
        demo = importlib.import_module("market_data.market_tests.test_ccxt_stream")
        exchange = SimpleNamespace(load_markets=AsyncMock(), close=AsyncMock())
        raw = client.create_raw_state()
        task = asyncio.create_task(asyncio.Event().wait())
        try:
            with (
                patch.object(demo.ccxt.pro, "mexc", return_value=exchange),
                patch.object(
                    demo,
                    "start_market_stream",
                    return_value=(raw, deque(), deque(), [task]),
                ),
                patch.object(demo.asyncio, "sleep", new=AsyncMock()),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                await demo.main()
            exchange.close.assert_awaited_once()
            self.assertTrue(task.done())
            self.assertTrue(task.cancelled())
        finally:
            await client.stop_market_streams({"TEST": {"tasks": [task]}})


class ObserverLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def make_streams(self):
        ready = client.create_raw_state()
        ready.update(dict.fromkeys(ready, 1000))
        ready.update(best_bid=99, best_ask=101, bid_depth=1000, ask_depth=1000)
        streams = {}
        for symbol, raw in (("READY", ready), ("WAITING", client.create_raw_state())):
            streams[symbol] = {
                "raw_state": raw,
                "trade_window": deque(),
                "trade_events": deque([(1000, 900, "sell", 0.1, 99, 100)]),
                "tasks": [asyncio.create_task(asyncio.Event().wait())],
            }
        self.addAsyncCleanup(client.stop_market_streams, streams)
        return streams

    async def observe(self, streams, **overrides):
        arguments = dict(
            exchange=FakeExchange(),
            symbols=list(streams),
            sample_interval_seconds=1,
            sample_attempts=3,
            max_warmup_attempts=2,
            max_ticker_age_ms=100000,
            max_depth_age_ms=100000,
            max_flow_age_ms=100000,
            volatility_horizon_seconds=1,
            volatility_window_size=1,
            max_return_lag_seconds=0.25,
            spread_threshold_bps=1,
            order_notional=10,
            max_depth_participation_ratio=0.05,
            volatility_thresholds_bps=[1],
            max_gap_seconds=2,
            markout_horizons=[1, 5],
            markout_max_lag_seconds=0.25,
        )
        arguments.update(overrides)
        clock = [0]
        real_sleep = asyncio.sleep

        async def tick(seconds):
            clock[0] += 1
            await real_sleep(0)

        with (
            patch.object(observer, "start_market_streams", new=AsyncMock(return_value=streams)),
            patch.object(observer.asyncio, "sleep", side_effect=tick),
            patch.object(observer.time, "time", side_effect=lambda: clock[0]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return await observer.observe_pair_profiles(**arguments)

    def assert_stopped(self, streams):
        self.assertTrue(
            all(task.done() for stream in streams.values() for task in stream["tasks"])
        )

    async def test_usable_pair_proceeds_when_another_never_warms_up(self):
        streams = self.make_streams()
        profiles = await self.observe(streams)
        self.assertEqual([profile.symbol for profile in profiles], ["READY"])
        self.assertEqual(profiles[0].sample_count, 3)
        self.assertEqual(
            profiles[0].markout_profile,
            {
                "BID": {1: None, 5: None},
                "ASK": {1: None, 5: None},
            },
        )
        self.assertEqual(
           profiles[0].post_fill_move_profile,{
        "BID": {1: None, 5: None},
        "ASK": {1: None, 5: None},
           },
        )
        self.assertEqual(len(streams["READY"]["trade_events"]), 0)
        self.assert_stopped(streams)

    async def test_no_usable_pair_times_out_and_cleans_up(self):
        streams = self.make_streams()
        streams["READY"]["raw_state"] = client.create_raw_state()
        with self.assertRaisesRegex(TimeoutError, "No pair completed"):
            await self.observe(streams)
        self.assert_stopped(streams)

    async def test_profile_build_failure_still_cleans_up(self):
        streams = self.make_streams()
        with self.assertRaisesRegex(ValueError, "No valid pair profiles could be built"):
            await self.observe(streams, sample_attempts=0)
        self.assert_stopped(streams)

    async def test_cancellation_propagates_after_cleanup(self):
        streams = self.make_streams()
        exchange = FakeExchange()
        # Cancel while the observer is sleeping during warm-up.
        with patch.object(observer, "start_market_streams", new=AsyncMock(return_value=streams)):
            arguments = dict(
                exchange=exchange,
                symbols=list(streams),
                sample_interval_seconds=60,
                sample_attempts=3,
                max_warmup_attempts=2,
                max_ticker_age_ms=1000,
                max_depth_age_ms=1000,
                max_flow_age_ms=1000,
                volatility_horizon_seconds=1,
                volatility_window_size=1,
                max_return_lag_seconds=0.25,
                spread_threshold_bps=1,
                order_notional=10,
                max_depth_participation_ratio=0.05,
                volatility_thresholds_bps=[1],
                max_gap_seconds=2,
                markout_horizons=[1, 5],
                markout_max_lag_seconds=0.25,
            )
            task = asyncio.create_task(observer.observe_pair_profiles(**arguments))
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assert_stopped(streams)
        # The exchange is caller-owned, unlike the observer's stream tasks.
        exchange.close.assert_not_awaited()


class LiveImportTests(unittest.TestCase):
    def test_importing_live_scripts_does_not_open_an_exchange(self):
        modules = (
            "market_data.market_tests.test_ccxt_stream",
            "market_data.market_tests.test_multi_stream",
            "market_data.market_tests.test_live_observer",
            "market_data.market_tests.test_live_multi_profile",
            "pair_selection.selector_tests.test_live_market_universe",
        )
        with patch(
            "ccxt.pro.mexc", side_effect=AssertionError("unexpected network setup")
        ):
            for name in modules:
                importlib.reload(importlib.import_module(name))


if __name__ == "__main__":
    unittest.main()
