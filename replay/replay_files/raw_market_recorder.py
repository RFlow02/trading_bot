"""Optional, bounded, non-blocking capture; one off-loop buffered JSONL writer."""

import asyncio
from dataclasses import dataclass, replace
import json
from pathlib import Path
import platform
import time
import uuid

from replay.replay_files.raw_market_models import (
    BookData, ClockSample, MARKET_RECORD_TYPES, RawMarketRecord, RawRecordType,
    ReceiveTiming, SessionEnd, SessionStart, StreamEvent, StreamEventType,
    TickerData, TradeData, raw_market_record_from_dict, raw_market_record_to_dict,
)


@dataclass(frozen=True)
class RecorderHealth:
    status: str
    accepting: bool
    dropped_event_count: int
    rejected_event_count: int
    writer_failure: str | None
    last_rejection: str | None
    complete: bool


class RawMarketRecorder:
    """Use on its owning asyncio loop. Enqueue never awaits or touches disk.

    Snapshot the full CCXT result synchronously before CCXT can mutate its book.
    Structural rejection is counted as loss; finite crossed quotes/empty books
    are retained as observed, without domain repair/filtering. Writer failures
    are inspectable and never raised in the market receive path.
    """

    record_class = RawMarketRecord

    def __init__(self, path, symbols: tuple[str, ...], queue_capacity=10000, *,
                 session_id=None, ccxt_version=None, book_subscription_limit=None,
                 ccxt_new_updates=None):
        self.path = Path(path)
        self.session_id = session_id or uuid.uuid4().hex
        self._metadata = SessionStart(symbols, 0, queue_capacity, platform.python_version(),
                                      ccxt_version, book_subscription_limit, ccxt_new_updates)
        # Validate the session envelope before creating any task/file.
        self.record_class(RawRecordType.SESSION_START, self.session_id, self._metadata)
        self._queue = asyncio.Queue(maxsize=queue_capacity)
        self._ready = asyncio.Event()
        self._writer_task = None
        self._close_task = None
        self._accepting = False
        self._closing = False
        self._complete = False
        self._close_reason = "NORMAL"
        self.writer_exception = None
        self._dropped = 0
        self._rejected = 0
        self._last_rejection = None
        self._counts = {kind: 0 for kind in RawRecordType}
        self._generations = {}
        self._active = set()
        self._failed_segments = set()
        self._incomplete_reasons = []
        self.clock_probe_failure_count = 0
        self.accepted_market_record_count = 0

    @property
    def health(self):
        failure = None if self.writer_exception is None else f"{type(self.writer_exception).__name__}: {self.writer_exception}"
        status = "writer_failed" if failure else "data_loss_detected" if self._dropped else "healthy"
        return RecorderHealth(status, self._accepting and failure is None, self._dropped,
                              self._rejected, failure, self._last_rejection, self._complete)

    @property
    def record_counts(self):
        return {kind.value: count for kind, count in self._counts.items()}

    @property
    def symbols(self):
        return self._metadata.symbols

    def generation_for(self, symbol):
        return self._generations[symbol]

    def mark_incomplete(self, reason):
        if reason not in self._incomplete_reasons:
            self._incomplete_reasons.append(reason)

    async def start(self):
        if self._writer_task is not None or self._closing:
            raise RuntimeError("recorder cannot be started twice or after close")
        self._writer_task = asyncio.create_task(self._writer(), name=f"raw-recorder:{self.session_id}")
        await self._ready.wait()
        if self.writer_exception is not None:
            raise self.writer_exception
        self._accepting = True
        return self.health

    def _can_enqueue(self):
        if not self._accepting:
            return False
        if self.writer_exception is not None or self._queue.full():
            self._dropped += 1
            return False
        return True

    def _record_market(self, kind, symbol, generation, upstream, payload_factory, wall_ms, mono_ns):
        if not self._can_enqueue():
            return False
        try:
            if (symbol not in self._metadata.symbols or generation != self._generations.get(symbol)
                    or (symbol, generation) not in self._active):
                raise ValueError("record must belong to a declared current stream generation")
            if upstream.get("symbol") not in (None, symbol):
                raise ValueError("CCXT result symbol differs from subscription")
            payload = payload_factory()
            timing = ReceiveTiming(upstream.get("timestamp"), wall_ms, mono_ns, time.monotonic_ns())
            record = self.record_class(kind, self.session_id, payload, symbol, generation, timing)
            self._queue.put_nowait(record)
            self.accepted_market_record_count += 1
            return True
        except Exception as exception:
            # Includes structural validation; recording must not kill the feed.
            self._dropped += 1
            self._rejected += 1
            self._last_rejection = f"{type(exception).__name__}: {exception}"
            return False

    def record_ticker(self, symbol, generation, ticker, wall_ms, mono_ns):
        return self._record_market(RawRecordType.MARKET_TICKER, symbol, generation, ticker,
                                  lambda: TickerData(ticker["bid"], ticker["ask"], ticker["bidVolume"],
                                                     ticker["askVolume"], ticker.get("id")), wall_ms, mono_ns)

    def record_book(self, symbol, generation, book, wall_ms, mono_ns):
        return self._record_market(RawRecordType.MARKET_BOOK, symbol, generation, book,
                                  lambda: BookData(tuple(tuple(level) for level in book["bids"]),
                                                   tuple(tuple(level) for level in book["asks"]),
                                                   book.get("nonce"), book.get("sequence"), book.get("checksum")),
                                  wall_ms, mono_ns)

    def record_trade(self, symbol, generation, trade, wall_ms, mono_ns):
        return self._record_market(RawRecordType.MARKET_TRADE, symbol, generation, trade,
                                  lambda: TradeData(trade["side"], trade["price"], trade["amount"], trade.get("id")),
                                  wall_ms, mono_ns)

    def start_stream(self, symbol):
        generation = self._generations.get(symbol, 0) + 1
        self._generations[symbol] = generation
        self._active.add((symbol, generation))
        self.record_stream_event(symbol, generation, StreamEventType.STREAM_START)
        return generation

    def _stream_event_payload(self, event, symbol, generation, reason):
        return StreamEvent(event, time.time_ns() // 1_000_000, time.monotonic_ns(), reason)

    def record_stream_event(self, symbol, generation, event, reason=None):
        segment = (symbol, generation)
        if event is StreamEventType.STREAM_FAILURE:
            if segment in self._failed_segments:
                return False
            self._failed_segments.add(segment)
            self.mark_incomplete("upstream stream failure")
        if event is StreamEventType.STREAM_STOP:
            if segment not in self._active:
                return False
            self._active.remove(segment)
        if not self._can_enqueue():
            return False
        try:
            if symbol not in self._metadata.symbols or generation != self._generations.get(symbol):
                raise ValueError("lifecycle record must belong to a declared current generation")
            payload = self._stream_event_payload(event, symbol, generation, reason)
            self._queue.put_nowait(self.record_class(RawRecordType.STREAM_EVENT, self.session_id,
                                                 payload, symbol, generation))
            return True
        except Exception as exception:
            self._dropped += 1
            self._rejected += 1
            self._last_rejection = f"{type(exception).__name__}: {exception}"
            return False

    def record_stream_failure(self, symbol, generation, reason):
        return self.record_stream_event(symbol, generation, StreamEventType.STREAM_FAILURE, reason)

    def stop_stream(self, symbol, generation):
        return self.record_stream_event(symbol, generation, StreamEventType.STREAM_STOP)

    def record_clock_sample(self, sample: ClockSample):
        if not self._can_enqueue():
            return False
        try:
            timing = ReceiveTiming(sample.server_timestamp_ms, sample.response_received_wall_clock_ms,
                                   sample.response_received_monotonic_ns, time.monotonic_ns())
            self._queue.put_nowait(self.record_class(RawRecordType.CLOCK_SAMPLE, self.session_id, sample, timing=timing))
            return True
        except Exception as exception:
            self._dropped += 1
            self._rejected += 1
            self._last_rejection = f"{type(exception).__name__}: {exception}"
            return False

    def _open_output(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive new session file: never truncate/overwrite/append into old evidence.
        return self.path.open("x", encoding="utf-8", newline="\n")

    def _write_record(self, output, record):
        line = json.dumps(raw_market_record_to_dict(record), ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
        if output.write(line) != len(line):
            raise OSError("short JSONL record write")

    WRITE_BATCH = 512  # records per thread hop; output bytes and order are identical to one-by-one writes

    def _write_batch(self, output, records, written):
        """Write in order; `written` collects each record type as soon as its line is fully written."""
        for record in records:
            self._write_record(output, record)
            written.append(record.record_type)

    def _end_record(self):
        if self._active:
            self.mark_incomplete("streams not stopped before recorder close")
        if self._dropped:
            self.mark_incomplete("recorder data loss")
        health = self.health
        payload = SessionEnd(time.time_ns() // 1_000_000,
                             self._counts[RawRecordType.MARKET_TICKER], self._counts[RawRecordType.MARKET_BOOK],
                             self._counts[RawRecordType.MARKET_TRADE], self._counts[RawRecordType.STREAM_EVENT],
                             self._counts[RawRecordType.CLOCK_SAMPLE], self._dropped, self._rejected,
                             len(self._failed_segments), self.clock_probe_failure_count, health.writer_failure,
                             not self._incomplete_reasons and health.writer_failure is None,
                             self._close_reason, tuple(self._incomplete_reasons))
        return self.record_class(RawRecordType.SESSION_END, self.session_id, payload)

    def _writer_failed(self, exception, inflight):
        self.writer_exception = exception
        self._complete = False
        self.mark_incomplete("writer failed; SESSION_END may be absent")
        if inflight is not None:
            self._dropped += len(inflight) if isinstance(inflight, list) else 1
        while not self._queue.empty():
            if self._queue.get_nowait() is not None:
                self._dropped += 1

    async def _writer(self):
        output = None
        inflight = None
        try:
            output = await asyncio.to_thread(self._open_output)
            start = self.record_class(RawRecordType.SESSION_START, self.session_id,
                                    replace(self._metadata, started_wall_clock_ms=time.time_ns() // 1_000_000))
            await asyncio.to_thread(self._write_record, output, start)
            self._counts[RawRecordType.SESSION_START] += 1
            self._ready.set()
            stop = False
            while not stop:
                # One thread hop per available batch instead of per record. The close sentinel (None) is only
                # enqueued on an empty queue, so it can only be the last element of a batch.
                batch = [await self._queue.get()]
                while len(batch) < self.WRITE_BATCH and not self._queue.empty():
                    batch.append(self._queue.get_nowait())
                stop = batch[-1] is None
                dequeued = time.monotonic_ns()
                inflight = [record if record.timing is None else
                            replace(record, timing=replace(record.timing, writer_dequeued_monotonic_ns=dequeued))
                            for record in batch if record is not None]
                written = []
                try:
                    await asyncio.to_thread(self._write_batch, output, inflight, written)
                finally:
                    for kind in written:
                        self._counts[kind] += 1
                    inflight = inflight[len(written):] or None
                inflight = None
                if self._closing and self._queue.empty():
                    break
            end = self._end_record()
            await asyncio.to_thread(self._write_record, output, end)
            self._counts[RawRecordType.SESSION_END] += 1
            await asyncio.to_thread(output.flush)
            self._complete = end.payload.complete
        except Exception as exception:
            self._writer_failed(exception, inflight)
        finally:
            self._ready.set()
            if output is not None:
                try:
                    await asyncio.to_thread(output.close)
                except Exception as exception:
                    self._writer_failed(exception, None)

    async def _finish_close(self, reason):
        self._accepting = False
        self._closing = True
        self._close_reason = reason
        if self._writer_task is not None:
            if not self._writer_task.done() and self._queue.empty():
                self._queue.put_nowait(None)
            await self._writer_task
        return self.health

    async def close(self, reason="NORMAL"):
        # One shared close task: cancellation cannot strand an open output file.
        if self._close_task is None:
            self._accepting = False
            self._close_task = asyncio.create_task(self._finish_close(reason))
        try:
            return await asyncio.shield(self._close_task)
        except asyncio.CancelledError:
            await asyncio.shield(self._close_task)
            raise


def iter_raw_market_records(path):
    """Stream one immutable record at a time; reject torn/invalid lines explicitly."""
    with Path(path).open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            try:
                if not line.endswith("\n"):
                    raise ValueError("unterminated JSONL line")
                yield raw_market_record_from_dict(json.loads(line))
            except (ValueError, TypeError) as exception:
                raise ValueError(f"invalid raw market record at line {line_number}: {exception}") from exception
