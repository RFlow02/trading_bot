import asyncio
import unittest
from collections import deque
from unittest.mock import patch

from market_data.market_files.mexc_client import (
    start_market_streams,
)


class StreamStartupTests(unittest.IsolatedAsyncioTestCase):

    async def test_duplicate_symbols_are_rejected_before_startup(self):
        with patch(
            "market_data.market_files.mexc_client.start_market_stream"
        ) as start_mock:

            with self.assertRaisesRegex(
                ValueError,
                "Duplicate symbols are not allowed",
            ):
                await start_market_streams(
                    exchange=object(),
                    symbols=[
                        "SOL/USDT",
                        "XRP/USDT",
                        "SOL/USDT",
                    ],
                )

        start_mock.assert_not_called()

    async def test_partial_startup_cleans_existing_tasks(self):
        async def sleeper():
            await asyncio.sleep(60)

        first_task = asyncio.create_task(
            sleeper()
        )

        first_stream = (
            {},
            deque(),
            deque(),
            [first_task],
        )

        with patch(
            "market_data.market_files.mexc_client.start_market_stream",
            side_effect=[
                first_stream,
                RuntimeError("startup failed"),
            ],
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "startup failed",
            ):
                await start_market_streams(
                    exchange=object(),
                    symbols=[
                        "SOL/USDT",
                        "XRP/USDT",
                    ],
                )

        self.assertTrue(
            first_task.cancelled()
        )


    async def test_single_stream_starts_and_cleans_all_five_real_tasks(self):
        from market_data.market_files import mexc_client as client

        class FakeExchange:
            async def watch_ticker(self, symbol):
                await asyncio.Event().wait()
            async def watch_order_book(self, symbol):
                await asyncio.Event().wait()
            async def watch_trades(self, symbol):
                await asyncio.Event().wait()

        before = asyncio.all_tasks()
        raw, flow, events, tasks = client.start_market_stream(FakeExchange(), "TEST/USDT")
        streams = {"TEST/USDT": {"tasks": tasks}}
        try:
            self.assertEqual(len(tasks), 5)
            self.assertEqual({t.get_name() for t in tasks}, {
                f"TEST/USDT:{name}" for name in ("ticker", "depth", "trade", "flow", "volatility")
            })
            await asyncio.sleep(0)
            self.assertIsNone(client.get_stream_failure(streams["TEST/USDT"]))
            self.assertTrue(all(not t.done() for t in tasks))
            self.assertIsNot(flow, events)
            self.assertEqual(asyncio.all_tasks() - before, set(tasks))
        finally:
            await client.stop_market_streams(streams)
        self.assertTrue(all(t.cancelled() for t in tasks))
        self.assertEqual(asyncio.all_tasks(), before)

    async def test_volatility_failure_is_supervised_and_all_siblings_are_cleaned(self):
        from market_data.market_files import mexc_client as client

        async def wait_forever(*args):
            await asyncio.Event().wait()
        async def fail(raw):
            raise RuntimeError("volatility failed")
        with patch.object(client, "ticker_loop", side_effect=wait_forever), patch.object(
            client, "depth_loop", side_effect=wait_forever
        ), patch.object(client, "trade_loop", side_effect=wait_forever), patch.object(
            client, "flow_loop", side_effect=wait_forever
        ), patch.object(client, "volatility_loop", side_effect=fail):
            _, _, _, tasks = client.start_market_stream(object(), "TEST/USDT")
            stream = {"tasks": tasks}
            try:
                await asyncio.sleep(0)
                failure = client.get_stream_failure(stream)
                self.assertIn("TEST/USDT:volatility", failure)
                self.assertIn("RuntimeError", failure)
            finally:
                await client.stop_market_streams({"TEST/USDT": stream})
            self.assertTrue(all(t.done() for t in tasks))


if __name__ == "__main__":
    unittest.main()