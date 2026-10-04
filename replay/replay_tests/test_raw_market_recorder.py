import asyncio
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import pytest

from replay.replay_files.raw_market_models import RawRecordType
from replay.replay_files.raw_market_recorder import RawMarketRecorder, iter_raw_market_records
from replay.replay_tests.raw_market_fixtures import SYMBOL, FailedRecorder, SlowRecorder, book, ticker, trades


async def make_recorder(path, cls=RawMarketRecorder, capacity=100):
    recorder = cls(path, (SYMBOL,), capacity, session_id="test-session")
    await recorder.start()
    generation = recorder.start_stream(SYMBOL)
    return recorder, generation


def emit_ticker(recorder, generation, value=None):
    return recorder.record_ticker(SYMBOL, generation, ticker() if value is None else value, 1000, time.monotonic_ns())


def test_bounded_queue_clean_close_drains_and_footer_matches_persisted_counts():
    async def exercise(path):
        recorder, generation = await make_recorder(path)
        assert recorder._queue.maxsize == 100
        assert emit_ticker(recorder, generation)
        assert recorder.record_book(SYMBOL, generation, book(), 1000, time.monotonic_ns())
        for trade in trades():
            assert recorder.record_trade(SYMBOL, generation, trade, 1000, time.monotonic_ns())
        recorder.stop_stream(SYMBOL, generation)
        health = await asyncio.wait_for(recorder.close(), 2)
        assert health.status == "healthy" and health.complete and not health.accepting
        assert not emit_ticker(recorder, generation)
        assert await recorder.close() == health
        records = list(iter_raw_market_records(path))
        assert records[0].record_type is RawRecordType.SESSION_START
        assert records[-1].record_type is RawRecordType.SESSION_END
        footer = records[-1].payload
        assert (footer.total_ticker_records, footer.total_book_records, footer.total_trade_records) == (1, 1, 2)
        assert footer.stream_lifecycle_record_count == 2 and footer.dropped_event_count == 0
        assert footer.complete and footer.writer_failure is None
        assert recorder.record_counts["SESSION_START"] == recorder.record_counts["SESSION_END"] == 1
        assert sum(recorder.record_counts.values()) == len(records)
        for record in records:
            if record.timing is not None:
                assert record.timing.local_received_monotonic_ns <= record.timing.recorder_enqueued_monotonic_ns <= record.timing.writer_dequeued_monotonic_ns
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_slow_disk_is_off_loop_overflow_is_fast_visible_and_session_incomplete():
    async def exercise(path):
        recorder, generation = await make_recorder(path, SlowRecorder, 2)
        assert emit_ticker(recorder, generation)
        assert await asyncio.to_thread(recorder.entered.wait, 1)
        try:
            assert recorder.record_book(SYMBOL, generation, book(), 1000, time.monotonic_ns())
            assert recorder.record_trade(SYMBOL, generation, trades()[0], 1000, time.monotonic_ns())
            before = time.monotonic()
            assert not emit_ticker(recorder, generation)
            assert time.monotonic() - before < 0.1
            assert recorder.health.status == "data_loss_detected"
            assert recorder.health.dropped_event_count == 1
            # Even lifecycle overflow is accounted for, never indefinitely awaited.
            recorder.stop_stream(SYMBOL, generation)
        finally:
            recorder.release.set()
        health = await asyncio.wait_for(recorder.close(), 2)
        records = list(iter_raw_market_records(path))
        footer = records[-1].payload
        assert not footer.complete and not health.complete
        assert footer.dropped_event_count == 2
        assert (footer.total_ticker_records, footer.total_book_records, footer.total_trade_records) == (1, 1, 1)
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_writer_failure_is_inspectable_counts_lost_records_and_producers_fail_fast():
    async def exercise(path):
        recorder, generation = await make_recorder(path, FailedRecorder)
        assert emit_ticker(recorder, generation)
        assert recorder.record_book(SYMBOL, generation, book(), 1000, time.monotonic_ns())
        await asyncio.wait_for(recorder._writer_task, 2)
        assert isinstance(recorder.writer_exception, OSError)
        assert "offline disk failure" in recorder.health.writer_failure
        assert recorder.health.status == "writer_failed" and not recorder.health.complete
        assert recorder.health.dropped_event_count == 2
        before = time.monotonic()
        assert not emit_ticker(recorder, generation)
        assert time.monotonic() - before < 0.1
        assert recorder.health.dropped_event_count == 3
        await asyncio.wait_for(recorder.close(), 1)
        assert not any(r.record_type is RawRecordType.SESSION_END for r in iter_raw_market_records(path))
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_mutable_ccxt_books_are_frozen_before_next_watch_can_mutate_them():
    async def exercise(path):
        recorder, generation = await make_recorder(path)
        upstream = book()
        assert recorder.record_book(SYMBOL, generation, upstream, 1000, time.monotonic_ns())
        upstream["bids"][0][0] = 1
        upstream["asks"].clear()
        upstream["nonce"] = 999
        recorder.stop_stream(SYMBOL, generation)
        await recorder.close()
        persisted = next(r for r in iter_raw_market_records(path) if r.record_type is RawRecordType.MARKET_BOOK)
        assert persisted.payload.bids[0] == (99, 2)
        assert len(persisted.payload.asks) == 3 and persisted.payload.nonce == 12345
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_rejected_nonfinite_record_is_explicit_loss_but_crossed_ticker_is_retained():
    async def exercise(path):
        recorder, generation = await make_recorder(path)
        assert not emit_ticker(recorder, generation, dict(ticker(), bid=float("nan")))
        assert emit_ticker(recorder, generation, dict(ticker(), bid=102))
        assert recorder.health.rejected_event_count == 1 and recorder.health.last_rejection is not None
        recorder.stop_stream(SYMBOL, generation)
        await recorder.close()
        records = list(iter_raw_market_records(path))
        assert records[-1].payload.dropped_event_count == 1 and not records[-1].payload.complete
        retained = next(r for r in records if r.record_type is RawRecordType.MARKET_TICKER)
        assert retained.payload.best_bid == 102 and retained.payload.best_ask == 101
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_stream_failure_and_restart_have_distinct_generation_without_invented_reconnect():
    async def exercise(path):
        recorder, first = await make_recorder(path)
        assert emit_ticker(recorder, first)
        recorder.record_stream_failure(SYMBOL, first, "observed failure")
        recorder.record_stream_failure(SYMBOL, first, "observed failure")
        recorder.stop_stream(SYMBOL, first)
        second = recorder.start_stream(SYMBOL)
        assert second == 2 and emit_ticker(recorder, second)
        recorder.stop_stream(SYMBOL, second)
        await recorder.close()
        records = list(iter_raw_market_records(path))
        markets = [r for r in records if r.record_type is RawRecordType.MARKET_TICKER]
        assert [r.stream_generation for r in markets] == [1, 2]
        lifecycle = [r.payload.event.value for r in records if r.record_type is RawRecordType.STREAM_EVENT]
        assert lifecycle == ["STREAM_START", "STREAM_FAILURE", "STREAM_STOP", "STREAM_START", "STREAM_STOP"]
        assert records[-1].payload.upstream_failure_count == 1 and not records[-1].payload.complete
        assert recorder.health.status == "healthy"  # complete recording of a known feed gap
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_existing_output_is_never_overwritten_or_appended_into_a_prior_session():
    async def exercise(path):
        path.write_text("existing evidence\n", encoding="utf-8")
        recorder = RawMarketRecorder(path, (SYMBOL,))
        with pytest.raises(FileExistsError):
            await recorder.start()
        assert recorder.health.status == "writer_failed"
        await recorder.close()
        assert path.read_text(encoding="utf-8") == "existing evidence\n"
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_streaming_iterator_does_not_load_whole_file_and_detects_late_invalid_line():
    async def create(path):
        recorder, generation = await make_recorder(path)
        emit_ticker(recorder, generation)
        recorder.stop_stream(SYMBOL, generation)
        await recorder.close()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "capture.jsonl"
        asyncio.run(create(path))
        with path.open("a", encoding="utf-8") as output:
            output.write("torn invalid line")
        with patch.object(Path, "read_text", side_effect=AssertionError("full-file loading forbidden")):
            iterator = iter_raw_market_records(path)
            assert next(iterator).record_type is RawRecordType.SESSION_START
            assert next(iterator).record_type is RawRecordType.STREAM_EVENT
            assert next(iterator).record_type is RawRecordType.MARKET_TICKER
            assert next(iterator).record_type is RawRecordType.STREAM_EVENT
            assert next(iterator).record_type is RawRecordType.SESSION_END
            with pytest.raises(ValueError, match="line 6"):
                next(iterator)


def test_close_cancellation_still_drains_and_closes_the_file():
    async def exercise(path):
        recorder, generation = await make_recorder(path, SlowRecorder)
        emit_ticker(recorder, generation)
        assert await asyncio.to_thread(recorder.entered.wait, 1)
        recorder.stop_stream(SYMBOL, generation)
        closer = asyncio.create_task(recorder.close())
        await asyncio.sleep(0)
        closer.cancel()
        recorder.release.set()
        with pytest.raises(asyncio.CancelledError):
            await closer
        assert recorder.health.complete and recorder._writer_task.done()
        assert list(iter_raw_market_records(path))[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_session_close_without_stopping_streams_is_incomplete():
    async def exercise(path):
        recorder, _ = await make_recorder(path)
        await recorder.close()
        end = list(iter_raw_market_records(path))[-1].payload
        assert not end.complete and "streams not stopped" in end.incomplete_reasons[0]
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))
