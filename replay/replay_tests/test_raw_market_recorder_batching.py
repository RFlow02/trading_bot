"""The batched writer is an I/O change only: same bytes (apart from the shared dequeue time), order, counts and loss."""
import asyncio
import json
from pathlib import Path
import tempfile
import time

from replay.replay_files.raw_market_models import RawRecordType
from replay.replay_files.raw_market_recorder import RawMarketRecorder, iter_raw_market_records
from replay.replay_tests.raw_market_fixtures import SYMBOL, book, ticker, trades


def without_dequeue_time(path):
    rows = []
    for line in Path(path).read_bytes().splitlines():
        row = json.loads(line)
        if row.get("timing"):
            row["timing"]["writer_dequeued_monotonic_ns"] = None  # shared per batch by construction
            row["timing"]["recorder_enqueued_monotonic_ns"] = None  # real enqueue clock of each run
        if row["record_type"] in ("SESSION_START", "SESSION_END", "STREAM_EVENT"):
            # real wall/monotonic observation clocks of the two runs differ by construction
            row["payload"] = {k: v for k, v in row["payload"].items() if "clock" not in k and "monotonic" not in k}
        rows.append(row)
    return rows


async def burst(path, batch, receive_start_ns, count=1500, capacity=5000):
    recorder = RawMarketRecorder(path, (SYMBOL,), capacity, session_id="batch")
    recorder.WRITE_BATCH = batch
    await recorder.start()
    generation = recorder.start_stream(SYMBOL)
    clock = receive_start_ns
    for i in range(count):  # enqueued without yielding: the writer sees one large backlog
        clock += 1000
        kind = i % 3
        if kind == 0:
            assert recorder.record_ticker(SYMBOL, generation, ticker(), 1000 + i, clock)
        elif kind == 1:
            assert recorder.record_book(SYMBOL, generation, book(), 1000 + i, clock)
        else:
            assert recorder.record_trade(SYMBOL, generation, trades()[0], 1000 + i, clock)
    recorder.stop_stream(SYMBOL, generation)
    health = await asyncio.wait_for(recorder.close(), 30)
    return recorder, health


def test_batched_output_equals_one_by_one_output():
    with tempfile.TemporaryDirectory() as folder:
        one, batched = Path(folder) / "one.jsonl", Path(folder) / "batched.jsonl"
        # Receive stamps must precede the real enqueue clock; a fixed 10**12 ns (~17 min) failed right after a boot.
        start = time.monotonic_ns() - 1500 * 1000 - 1
        a, health_a = asyncio.run(burst(one, 1, start))
        b, health_b = asyncio.run(burst(batched, 512, start))
        assert health_a.complete and health_b.complete
        assert without_dequeue_time(one) == without_dequeue_time(batched)
        assert a.record_counts == b.record_counts
        records = list(iter_raw_market_records(batched))
        assert records[-1].payload.total_ticker_records == 500 and records[-1].payload.dropped_event_count == 0
        for record in records:
            if record.timing is not None:
                assert record.timing.recorder_enqueued_monotonic_ns <= record.timing.writer_dequeued_monotonic_ns


def test_failure_in_the_middle_of_a_batch_counts_every_unwritten_record_as_loss():
    class FailsAfter(RawMarketRecorder):
        limit = 700

        def _write_record(self, output, record):
            if sum(self._counts.values()) + getattr(self, "_pending", 0) >= self.limit:
                raise OSError("disk full")
            super()._write_record(output, record)
            self._pending = getattr(self, "_pending", 0) + 1

        def _write_batch(self, output, records, written):
            try:
                super()._write_batch(output, records, written)
            finally:
                self._pending = 0

    async def exercise(path):
        recorder = FailsAfter(path, (SYMBOL,), 5000, session_id="fail")
        await recorder.start()
        generation = recorder.start_stream(SYMBOL)
        for i in range(1500):
            assert recorder.record_ticker(SYMBOL, generation, ticker(), 1000 + i, time.monotonic_ns())
        health = await asyncio.wait_for(recorder.close(), 30)
        return recorder, health

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "fail.jsonl"
        recorder, health = asyncio.run(exercise(path))
        assert not health.complete and recorder.writer_exception is not None
        written = len(Path(path).read_bytes().splitlines())
        assert written == sum(recorder.record_counts.values())
        assert recorder.record_counts[RawRecordType.SESSION_END] == 0
        # every accepted market/stream record is either written or counted as dropped, never both, never lost silently
        accepted = 1500 + 1  # tickers + STREAM_START
        assert recorder._dropped == accepted - (written - 1)  # minus SESSION_START
