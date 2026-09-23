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


if __name__ == "__main__":
    unittest.main()