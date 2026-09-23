import asyncio
import unittest

from market_data.market_files.mexc_client import (
    get_stream_failure,
    stop_market_streams,
)

from market_data.market_files.market_observer import (
    remove_failed_streams,
)


class RuntimeSupervisionTests(
    unittest.IsolatedAsyncioTestCase
):

    async def test_failed_task_is_detected(self):
        async def failing_task():
            raise RuntimeError("boom")

        task = asyncio.create_task(
            failing_task(),
            name="BAD/USDT:trade",
        )

        # Lasciamo alla coroutine il tempo
        # di terminare con l'eccezione.
        await asyncio.sleep(0)

        stream = {
            "tasks": [task],
        }

        failure = get_stream_failure(
            stream
        )

        self.assertIsNotNone(
            failure
        )

        self.assertIn(
            "BAD/USDT:trade",
            failure,
        )

        self.assertIn(
            "RuntimeError",
            failure,
        )

        self.assertIn(
            "boom",
            failure,
        )

    async def test_failed_pair_is_isolated(self):
        async def failing_task():
            raise RuntimeError("stream died")

        async def sleeping_task():
            await asyncio.Event().wait()

        bad_failed_task = asyncio.create_task(
            failing_task(),
            name="BAD/USDT:trade",
        )

        bad_sibling_task = asyncio.create_task(
            sleeping_task(),
            name="BAD/USDT:ticker",
        )

        good_task = asyncio.create_task(
            sleeping_task(),
            name="GOOD/USDT:ticker",
        )

        await asyncio.sleep(0)

        streams = {
            "BAD/USDT": {
                "tasks": [
                    bad_failed_task,
                    bad_sibling_task,
                ],
            },
            "GOOD/USDT": {
                "tasks": [
                    good_task,
                ],
            },
        }

        try:
            active_symbols = [
                "BAD/USDT",
                "GOOD/USDT",
            ]

            active_symbols, failures = await remove_failed_streams(
                streams,
                active_symbols,
            )

            self.assertEqual(
                active_symbols,
                ["GOOD/USDT"],
            )

            self.assertIn(
                "BAD/USDT",
                failures,
            )

            self.assertNotIn(
                "BAD/USDT",
                streams,
            )

            self.assertIn(
                "GOOD/USDT",
                streams,
            )

            self.assertTrue(
                bad_sibling_task.cancelled()
            )

            self.assertFalse(
                good_task.done()
            )

        finally:
            if "GOOD/USDT" in streams:
                await stop_market_streams({
                    "GOOD/USDT": streams["GOOD/USDT"]
                })


if __name__ == "__main__":
    unittest.main()