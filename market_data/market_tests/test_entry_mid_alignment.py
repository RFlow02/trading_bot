import unittest

from market_data.market_files.mexc_client import classify_entry_mid_alignment

from types import SimpleNamespace
from collections import deque
import asyncio
from unittest.mock import patch

from market_data.market_files import mexc_client as client

import asyncio
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch

from market_data.market_files import mexc_client as client


class EntryMidAlignmentTests(unittest.TestCase):
    def test_post_trade_ticker_is_detected(self):
        status, delta_ms = classify_entry_mid_alignment(
            ticker_timestamp_ms=1100,
            trade_timestamp_ms=1000,
            max_age_ms=250,
        )

        self.assertEqual(status, "POST_TRADE")
        self.assertEqual(delta_ms, -100)

    def test_same_timestamp_is_ambiguous(self):
        status, delta_ms = classify_entry_mid_alignment(
            ticker_timestamp_ms=1000,
            trade_timestamp_ms=1000,
            max_age_ms=250,
        )

        self.assertEqual(status, "SAME_TIMESTAMP")
        self.assertEqual(delta_ms, 0)

    def test_pre_trade_fresh_ticker_is_detected(self):
        status, delta_ms = classify_entry_mid_alignment(
            ticker_timestamp_ms=900,
            trade_timestamp_ms=1000,
            max_age_ms=250,
        )

        self.assertEqual(status, "PRE_TRADE_FRESH")
        self.assertEqual(delta_ms, 100)

    def test_pre_trade_stale_ticker_is_detected(self):
        status, delta_ms = classify_entry_mid_alignment(
            ticker_timestamp_ms=700,
            trade_timestamp_ms=1000,
            max_age_ms=250,
        )

        self.assertEqual(status, "PRE_TRADE_STALE")
        self.assertEqual(delta_ms, 300)

    def test_missing_timestamp_is_unavailable(self):
        for ticker_timestamp_ms, trade_timestamp_ms in (
            (None, 1000),
            (900, None),
        ):
            with self.subTest(
                ticker_timestamp_ms=ticker_timestamp_ms,
                trade_timestamp_ms=trade_timestamp_ms,
            ):
                status, delta_ms = classify_entry_mid_alignment(
                    ticker_timestamp_ms=ticker_timestamp_ms,
                    trade_timestamp_ms=trade_timestamp_ms,
                    max_age_ms=250,
                )

                self.assertEqual(status, "UNAVAILABLE")
                self.assertIsNone(delta_ms)

    def test_raw_state_starts_with_alignment_diagnostics(self):
        raw = client.create_raw_state()

        self.assertEqual(
            raw["entry_mid_alignment_counts"],
        {
            "POST_TRADE": 0,
            "SAME_TIMESTAMP": 0,
            "PRE_TRADE_FRESH": 0,
            "PRE_TRADE_STALE": 0,
            "UNAVAILABLE": 0,
        },
    )

        self.assertIsNone(raw["entry_mid_alignment_last_status"])
        self.assertIsNone(raw["entry_mid_alignment_last_delta_ms"])
        self.assertEqual(raw["post_trade_entry_mid_recovered"], 0)
        self.assertEqual(raw["post_trade_entry_mid_unresolved"], 0)

    def test_alignment_ratios_are_computed_from_counts(self):
            counts = {
        "POST_TRADE": 2,
        "SAME_TIMESTAMP": 1,
        "PRE_TRADE_FRESH": 5,
        "PRE_TRADE_STALE": 1,
        "UNAVAILABLE": 1,
    }

            ratios = client.entry_mid_alignment_ratios(counts)

            self.assertEqual(ratios["POST_TRADE"], 0.2)
            self.assertEqual(ratios["SAME_TIMESTAMP"], 0.1)
            self.assertEqual(ratios["PRE_TRADE_FRESH"], 0.5)
            self.assertEqual(ratios["PRE_TRADE_STALE"], 0.1)
            self.assertEqual(ratios["UNAVAILABLE"], 0.1)

    def test_alignment_ratios_are_zero_when_no_trades_were_observed(self):
        counts = {
        "POST_TRADE": 0,
        "SAME_TIMESTAMP": 0,
        "PRE_TRADE_FRESH": 0,
        "PRE_TRADE_STALE": 0,
        "UNAVAILABLE": 0,
    }

        ratios = client.entry_mid_alignment_ratios(counts)

        self.assertEqual(
        ratios,
        {
            "POST_TRADE": 0.0,
            "SAME_TIMESTAMP": 0.0,
            "PRE_TRADE_FRESH": 0.0,
            "PRE_TRADE_STALE": 0.0,
            "UNAVAILABLE": 0.0,
        },
    )

    def test_alignment_snapshot_combines_counts_and_ratios(self):
        raw = client.create_raw_state()

        raw["entry_mid_alignment_counts"].update(
        POST_TRADE=2,
        SAME_TIMESTAMP=1,
        PRE_TRADE_FRESH=5,
        PRE_TRADE_STALE=1,
        UNAVAILABLE=1,
    )

        raw["entry_mid_alignment_last_status"] = "PRE_TRADE_FRESH"
        raw["entry_mid_alignment_last_delta_ms"] = 80

        snapshot = client.entry_mid_alignment_snapshot(raw)

        self.assertEqual(snapshot["total"], 10)
        self.assertEqual(snapshot["counts"]["PRE_TRADE_FRESH"], 5)
        self.assertEqual(snapshot["ratios"]["PRE_TRADE_FRESH"], 0.5)
        self.assertEqual(snapshot["ratios"]["POST_TRADE"], 0.2)
        self.assertEqual(snapshot["last_status"], "PRE_TRADE_FRESH")
        self.assertEqual(snapshot["last_delta_ms"], 80)


    def test_find_pre_trade_mid_uses_latest_prior_ticker(self):
        ticker_history = [
        (900, 100.0),
        (980, 101.0),
        (1010, 102.0),
    ]

        mid, delta_ms = client.find_pre_trade_mid(
        ticker_history=ticker_history,
        trade_timestamp_ms=1000,
        max_age_ms=250,
    )

        self.assertEqual(mid, 101.0)
        self.assertEqual(delta_ms, 20)

    def test_find_pre_trade_mid_returns_none_when_no_fresh_prior_ticker_exists(self):
        ticker_history = [
        (600, 99.0),
        (700, 100.0),
        (1010, 102.0),
    ]

        mid, delta_ms = client.find_pre_trade_mid(
        ticker_history=ticker_history,
        trade_timestamp_ms=1000,
        max_age_ms=250,
    )

        self.assertIsNone(mid)
        self.assertIsNone(delta_ms)

    def test_find_pre_trade_mid_rejects_same_timestamp(self):
        ticker_history = [
        (950, 100.0),
        (1000, 101.0),
    ]

        mid, delta_ms = client.find_pre_trade_mid(
        ticker_history=ticker_history,
        trade_timestamp_ms=1000,
        max_age_ms=250,
    )

        self.assertEqual(mid, 100.0)
        self.assertEqual(delta_ms, 50)

    def test_raw_state_starts_with_empty_ticker_history(self):
        raw = client.create_raw_state()

        self.assertEqual(list(raw["ticker_history"]), [])
        self.assertEqual(raw["ticker_history"].maxlen, client.ENTRY_MID_TICKER_HISTORY_SIZE)


class TradeLoopAlignmentTests(unittest.IsolatedAsyncioTestCase):
    async def test_trade_loop_records_pre_trade_fresh_alignment(self):
        batch = [
            {"timestamp": 1000, "side": "sell", "amount": 0.25, "price": 100.0},
        ]

        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades=watch_trades)

        raw = client.create_raw_state()
        raw.update(
            best_bid=99.0,
            best_ask=101.0,
            ticker_timestamp_ms=900,
        )

        task = asyncio.create_task(
            client.trade_loop(
                exchange,
                "TEST",
                raw,
                deque(),
                deque(),
            )
        )

        try:
            await delivered.wait()
            await asyncio.sleep(0)

            if task.done():
                task.result()

            self.assertEqual(
                raw["entry_mid_alignment_counts"]["PRE_TRADE_FRESH"],
                1,
            )

            self.assertEqual(
                raw["entry_mid_alignment_last_status"],
                "PRE_TRADE_FRESH",
            )

            self.assertEqual(
                raw["entry_mid_alignment_last_delta_ms"],
                100,
            )

        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


    async def test_trade_loop_classifies_each_trade_in_batch(self):
        batch = [
        {"timestamp": 1000, "side": "sell", "amount": 0.25, "price": 100.0},
        {"timestamp": 1200, "side": "buy", "amount": 0.10, "price": 101.0},
    ]
        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades = watch_trades)

        raw = client.create_raw_state()
        raw.update(
        best_bid=99.0,
        best_ask=101.0,
        ticker_timestamp_ms=900,
    )

        task = asyncio.create_task(
        client.trade_loop(exchange, "TEST", raw, deque(), deque())
    )
        try:
            await delivered.wait()
            await asyncio.sleep(0)

            self.assertEqual(
            raw["entry_mid_alignment_counts"]["PRE_TRADE_FRESH"],
            1,
        )
            self.assertEqual(
            raw["entry_mid_alignment_counts"]["PRE_TRADE_STALE"],
            1,
        )

            self.assertEqual(
            sum(raw["entry_mid_alignment_counts"].values()),
            2,
        )

            self.assertEqual(
            raw["entry_mid_alignment_last_status"],
            "PRE_TRADE_STALE",
        )
            self.assertEqual(
            raw["entry_mid_alignment_last_delta_ms"],
            300,
        )

        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_trade_loop_detects_post_trade_ticker(self):
        batch = [
        {"timestamp": 1000, "side": "sell", "amount": 0.25, "price": 100.0},
    ]

        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades=watch_trades)

        raw = client.create_raw_state()
        raw.update(
        best_bid=99.0,
        best_ask=101.0,
        ticker_timestamp_ms=1100,
    )

        trade_events = deque()

        task = asyncio.create_task(
        client.trade_loop(exchange, "TEST", raw, deque(), trade_events)
    )

        try:
            await delivered.wait()
            await asyncio.sleep(0)

            self.assertEqual(
            raw["entry_mid_alignment_counts"]["POST_TRADE"],
            1,
        )

            self.assertEqual(
            raw["entry_mid_alignment_last_status"],
            "POST_TRADE",
        )

            self.assertEqual(
            raw["entry_mid_alignment_last_delta_ms"],
            -100,
        )

            self.assertEqual(len(trade_events), 1)
            self.assertIsNone(trade_events[0][5])

            self.assertEqual(raw["post_trade_entry_mid_recovered"], 0)
            self.assertEqual(raw["post_trade_entry_mid_unresolved"], 1)

        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


    async def test_ticker_loop_records_mid_in_ticker_history(self):
        delivered = asyncio.Event()

        async def watch_ticker(symbol):
            if not delivered.is_set():
                delivered.set()
                return {
                "bid": 100.0,
                "ask": 102.0,
                "bidVolume": 5.0,
                "askVolume": 6.0,
                "timestamp": 1000,
            }

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_ticker=watch_ticker)
        raw = client.create_raw_state()

        task = asyncio.create_task(
        client.ticker_loop(exchange, "TEST/USDT", raw)
    )

        try:
            await delivered.wait()
            await asyncio.sleep(0)

            self.assertEqual(
            list(raw["ticker_history"]),
            [(1000, 101.0)],
        )

        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_trade_loop_uses_pre_trade_mid_from_history(self):
        batch = [
        {
            "timestamp": 1000,
            "side": "sell",
            "amount": 0.25,
            "price": 100.0,
        },
    ]

        delivered = asyncio.Event()

        async def watch_trades(symbol):
            if not delivered.is_set():
                delivered.set()
                return batch

            await asyncio.Event().wait()

        exchange = SimpleNamespace(watch_trades=watch_trades)
        raw = client.create_raw_state()

    # Il ticker corrente è già successivo al trade.
        raw.update(
        best_bid=110.0,
        best_ask=112.0,
        ticker_timestamp_ms=1010,
    )

    # Ma abbiamo conservato un ticker valido precedente.
        raw["ticker_history"].append(
        (980, 101.0)
    )

        trade_window = deque()
        trade_events = deque()

        task = asyncio.create_task(
        client.trade_loop(
            exchange,
            "TEST/USDT",
            raw,
            trade_window,
            trade_events,
        )
    )

        try:
            await delivered.wait()
            await asyncio.sleep(0)

            self.assertEqual(len(trade_events), 1)

            trade_event = trade_events[0]

            self.assertEqual(
            trade_event[5],
            101.0,
        )

        # Manteniamo la diagnostica sul ticker corrente:
        # ci dice che senza history sarebbe stato post-trade.
            self.assertEqual(
            raw["entry_mid_alignment_last_status"],
            "POST_TRADE",
        )
            self.assertEqual(raw["post_trade_entry_mid_recovered"], 1)
            self.assertEqual(raw["post_trade_entry_mid_unresolved"], 0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    
    

if __name__ == "__main__":
    unittest.main(verbosity=2)