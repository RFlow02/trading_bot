import asyncio
import copy
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from market_data.market_files import mexc_client as client
from market_data.market_files.market_observer import remove_failed_streams
from replay.replay_files.raw_market_models import RawRecordType
from replay.replay_files.raw_market_recorder import RawMarketRecorder, iter_raw_market_records
from replay.replay_tests.raw_market_fixtures import SYMBOL, FailedRecorder, SlowRecorder, FakePublicExchange, settle_streams, ticker


def test_recorder_disabled_preserves_market_state_trade_flow_and_task_ownership():
    async def collect(path, enabled):
        recorder = RawMarketRecorder(path, (SYMBOL,)) if enabled else None
        if recorder is not None:
            await recorder.start()
        exchange = FakePublicExchange()
        with patch.object(client.time, "time", return_value=1.0):
            streams = await client.start_market_streams(exchange, [SYMBOL], recorder=recorder)
            await settle_streams(streams)
            stream = streams[SYMBOL]
            snapshot = copy.deepcopy(stream["raw_state"]), list(stream["trade_window"]), list(stream["trade_events"])
            assert len(stream["tasks"]) == 5 and client.get_stream_failure(stream) is None
            if recorder is None:
                assert set(stream) == {"raw_state", "trade_window", "trade_events", "tasks"}
            await client.stop_market_streams(streams)
        if recorder is not None:
            assert (await recorder.close()).complete
        return snapshot
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "capture.jsonl"
        assert asyncio.run(collect(path, False)) == asyncio.run(collect(path, True))


def test_ticker_book_and_trade_timing_are_at_watch_return_and_batch_is_individual():
    async def exercise(path):
        clock = [0]
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        exchange = FakePublicExchange(boundary_clock=clock)
        with patch.object(client.time, "time", side_effect=lambda: clock[0] / 1000), patch.object(
            client.time, "monotonic_ns", side_effect=lambda: clock[0] * 1_000_000
        ):
            streams = await client.start_market_streams(exchange, [SYMBOL], recorder=recorder)
            await settle_streams(streams)
            raw = streams[SYMBOL]["raw_state"]
            assert (raw["ticker_received_ms"], raw["depth_received_ms"], raw["trade_received_ms"]) == (1000, 2000, 3000)
            await client.stop_market_streams(streams)
            await recorder.close()
        records = list(iter_raw_market_records(path))
        market = [record for record in records if record.timing is not None]
        assert [r.record_type for r in market] == [RawRecordType.MARKET_TICKER, RawRecordType.MARKET_BOOK,
                                                   RawRecordType.MARKET_TRADE, RawRecordType.MARKET_TRADE]
        assert [r.timing.local_received_wall_clock_ms for r in market] == [1000, 2000, 3000, 3000]
        assert [r.timing.local_received_monotonic_ns for r in market] == [1_000_000_000, 2_000_000_000, 3_000_000_000, 3_000_000_000]
        assert [r.payload.side for r in market[2:]] == ["buy", "sell"]
        assert [r.payload.public_trade_id for r in market[2:]] == ["trade-1", None]
        assert [r.timing.exchange_timestamp_ms for r in market[2:]] == [900, 901]
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_real_recorder_integration_contains_market_failure_stop_end_in_order():
    async def exercise(path):
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        streams = await client.start_market_streams(FakePublicExchange(fail_trade=True), [SYMBOL], recorder=recorder)
        stream = streams[SYMBOL]
        await settle_streams(streams)
        assert "offline public trade stream failed" in client.get_stream_failure(stream)
        active, failures = await remove_failed_streams(streams, [SYMBOL])
        assert active == [] and streams == {} and SYMBOL in failures
        assert all(task.done() for task in stream["tasks"])
        await recorder.close()
        records = list(iter_raw_market_records(path))
        assert [r.record_type.value for r in records] == ["SESSION_START", "STREAM_EVENT", "MARKET_TICKER",
                                                         "MARKET_BOOK", "MARKET_TRADE", "MARKET_TRADE",
                                                         "STREAM_EVENT", "STREAM_EVENT", "SESSION_END"]
        lifecycle = [r for r in records if r.record_type is RawRecordType.STREAM_EVENT]
        assert [r.payload.event.value for r in lifecycle] == ["STREAM_START", "STREAM_FAILURE", "STREAM_STOP"]
        assert all(r.stream_generation == 1 for r in records[1:-1])
        assert "RuntimeError" in lifecycle[1].payload.reason
        assert records[-1].payload.upstream_failure_count == 1
        assert not records[-1].payload.complete and records[-1].payload.dropped_event_count == 0
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_writer_failure_does_not_crash_market_loops_or_change_supervision():
    async def exercise(path):
        recorder = FailedRecorder(path, (SYMBOL,))
        await recorder.start()
        streams = await client.start_market_streams(FakePublicExchange(), [SYMBOL], recorder=recorder)
        await settle_streams(streams)
        await asyncio.wait_for(recorder._writer_task, 2)
        assert recorder.health.status == "writer_failed"
        assert client.get_stream_failure(streams[SYMBOL]) is None
        active, failures = await remove_failed_streams(streams, [SYMBOL])
        assert active == [SYMBOL] and failures == {}
        assert streams[SYMBOL]["raw_state"]["best_bid"] == 99
        assert len(streams[SYMBOL]["trade_events"]) == 2
        await client.stop_market_streams(streams)
        await recorder.close()
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_empty_book_is_recorded_fully_while_existing_depth_readiness_is_invalidated():
    async def exercise(path):
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        exchange = FakePublicExchange()
        exchange.batches["book"]["bids"] = []
        streams = await client.start_market_streams(exchange, [SYMBOL], recorder=recorder)
        await settle_streams(streams)
        assert streams[SYMBOL]["raw_state"]["bid_depth"] is None
        assert client.get_stream_failure(streams[SYMBOL]) is None
        await client.stop_market_streams(streams)
        await recorder.close()
        record = next(r for r in iter_raw_market_records(path) if r.record_type is RawRecordType.MARKET_BOOK)
        assert record.payload.bids == () and len(record.payload.asks) == 3
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_explicit_stream_restart_gets_new_generation_and_stop_is_idempotent():
    async def exercise(path):
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        for generation in (1, 2):
            streams = await client.start_market_streams(FakePublicExchange(), [SYMBOL], recorder=recorder)
            await settle_streams(streams)
            assert streams[SYMBOL]["stream_generation"] == generation
            await client.stop_market_streams(streams)
            await client.stop_market_streams(streams)
        await recorder.close()
        records = list(iter_raw_market_records(path))
        lifecycle = [r for r in records if r.record_type is RawRecordType.STREAM_EVENT]
        assert [r.stream_generation for r in lifecycle] == [1, 1, 2, 2]
        assert records[-1].payload.upstream_failure_count == 0
        assert records[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_queue_pressure_does_not_block_the_actual_market_receive_loops():
    async def exercise(path):
        recorder = SlowRecorder(path, (SYMBOL,), queue_capacity=2)
        await recorder.start()
        first = recorder.start_stream(SYMBOL)
        recorder.record_ticker(SYMBOL, first, ticker(), 1000, time.monotonic_ns())
        assert await asyncio.to_thread(recorder.entered.wait, 1)
        recorder.stop_stream(SYMBOL, first)
        streams = {}
        try:
            streams = await client.start_market_streams(FakePublicExchange(), [SYMBOL], recorder=recorder)
            await asyncio.wait_for(settle_streams(streams), 0.2)
            assert streams[SYMBOL]["raw_state"]["best_bid"] == 99
            assert streams[SYMBOL]["raw_state"]["bid_depth"] is not None
            assert len(streams[SYMBOL]["trade_events"]) == 2
            assert client.get_stream_failure(streams[SYMBOL]) is None
            assert recorder.health.status == "data_loss_detected" and recorder.health.dropped_event_count >= 4
            await client.stop_market_streams(streams)
        finally:
            recorder.release.set()
            await recorder.close()
        end = list(iter_raw_market_records(path))[-1].payload
        assert not end.complete and end.dropped_event_count >= 4
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))
