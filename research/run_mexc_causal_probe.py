"""Opt-in bounded ETH spot A/B or driver evidence; outputs must stay outside Git.

python -B -m research.run_mexc_causal_probe --live --mode ab --output <outside-repo>
python -B -m research.run_mexc_causal_probe --live --mode driver --output <outside-repo>
"""
import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4

from market_data.market_files.book_integrity import BookValidity, FaultKind
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_feed_evidence import MexcFrameBuffer, sample_receive_clock
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from market_data.market_files.validated_mexc import ValidatedMexc, native_version, verify_installed_source
from research.run_mexc_feed_validation import _process_memory


def output_directory(path):
    path = Path(path).resolve()
    repo = Path(__file__).resolve().parents[1]
    if path == repo or repo in path.parents:
        raise ValueError("runtime evidence must remain outside the repository")
    path.mkdir(parents=True, exist_ok=False)
    return path


def save(path, value):
    text = json.dumps(value, indent=2, allow_nan=False)
    with path.open("x", encoding="utf-8") as stream: stream.write(text)


def bounded_append(rows, value, limit):
    if len(rows) >= limit: raise ValueError("probe telemetry capacity exceeded")
    rows.append(value)


async def trial(directory, mode):
    directory.mkdir()
    source_id = uuid4().hex
    buffer = MexcFrameBuffer(source_id, provenance="CCXT_SHARED_CLIENT") if mode != "A" else None
    config = dict(newUpdates=True, enableRateLimit=True, timeout=10000)
    cls = dict(A=ValidatedMexc, B=FrameTapMexc, DRIVER=MexcCausalDriver)[mode]
    exchange = cls(config) if mode == "A" else cls(config, frame_buffer=buffer)
    events, snapshots, intervals, http, callbacks, throttles, tap_ns, records = [], [], [], [], [], [], [], []
    consumer_clocks = []
    started, cpu = time.monotonic(), time.process_time()
    counts = dict(binary=0, text=0, bytes=0, applied=0)
    record_bytes = 0
    result = dict(mode=mode, source_id=source_id, timeout_ms=10000, window_seconds=30,
                  active_window_required_seconds=8, paper_connected=False, source_pins_verified=True)

    def transition(event):
        bounded_append(events, dict(event, clock=asdict(sample_receive_clock())), 128)
    exchange.book_supervisor.listeners.append(transition)
    original_snapshot = exchange.fetch_order_book
    async def snapshot(*args, **kwargs):
        row = dict(start=asdict(sample_receive_clock()), symbol=args[0], limit=args[1])
        bounded_append(snapshots, row, 4)
        try:
            book = await original_snapshot(*args, **kwargs)
            row.update(outcome="RECEIVED", snapshot=book)
            return book
        except BaseException as error:
            row.update(outcome=type(error).__name__, reason=str(error)); raise
        finally:
            row["end"] = asdict(sample_receive_clock())
            row["elapsed_ms"] = (row["end"]["monotonic_after_ns"] - row["start"]["monotonic_before_ns"]) / 1e6
    exchange.fetch_order_book = snapshot
    original_fetch = exchange.fetch
    async def fetch(url, *args, **kwargs):
        row = dict(url=url, start_ns=time.monotonic_ns())
        bounded_append(http, row, 32)
        try:
            response = await original_fetch(url, *args, **kwargs)
            row["outcome"] = "RECEIVED"
            return response
        except BaseException as error:
            row.update(outcome=type(error).__name__, reason=str(error)); raise
        finally: row["elapsed_ms"] = (time.monotonic_ns() - row["start_ns"]) / 1e6
    exchange.fetch = fetch
    original_throttle = exchange.throttle
    async def throttle(cost=None):
        row = dict(cost=cost, tokens_before=exchange.throttler.config["tokens"], start_ns=time.monotonic_ns())
        bounded_append(throttles, row, 64)
        try: return await original_throttle(cost)
        finally:
            row.update(elapsed_ms=(time.monotonic_ns() - row["start_ns"]) / 1e6,
                       tokens_after=exchange.throttler.config["tokens"])
    exchange.throttle = throttle
    if buffer is not None:
        original_capture = buffer.capture
        def capture(*args, **kwargs):
            start = time.monotonic_ns()
            try: return original_capture(*args, **kwargs)
            finally: bounded_append(tap_ns, time.monotonic_ns() - start, 1024)
        buffer.capture = capture
    original_message = exchange.handle_message
    def message(client, raw):
        start = time.monotonic_ns()
        try: return original_message(client, raw)
        finally:
            bounded_append(callbacks, time.monotonic_ns() - start, 1024)
            binary = type(raw) is bytes
            counts["binary" if binary else "text"] += 1
            if binary: counts["bytes"] += len(raw)
    exchange.handle_message = message
    original_delta = exchange.handle_delta
    def delta(book, raw):
        before = book.get("nonce")
        original_delta(book, raw)
        after = book.get("nonce")
        bounded_append(intervals, dict(head=native_version(raw, ["fromVersion", "version", "r"]),
            tail=native_version(raw, ["toVersion", "version", "r"]), before=before, after=after,
            completed=asdict(sample_receive_clock()), after_binary_count=counts["binary"]), 512)
        counts["applied"] += before != after
    exchange.handle_delta = delta

    def collect():
        nonlocal record_bytes
        if mode != "DRIVER": return
        while exchange._output:
            size = len(exchange._output[0].receipt.frame)
            if len(records) >= 1024 or record_bytes + size > 16 * 1024 * 1024:
                raise ValueError("probe evidence retention capacity exceeded")
            event = exchange.pop_event()
            record_bytes += size
            records.append(event)
            consumer_clocks.append(sample_receive_clock())

    def collect_at_stop():
        try: collect()
        except Exception as error:
            result.update(stop_reason="ERROR", error=f"{type(error).__name__}: {error}")
            exchange.book_supervisor.invalidate(None, FaultKind.TRANSPORT, "PROBE_CONSUMER_FAILED: " + str(error))

    tasks, active_start = [], None
    try:
        await asyncio.wait_for(exchange.load_markets(), 15)
        result["throttle_after_markets"] = dict(exchange.throttler.config)
        async def watch(method):
            while True: await method("ETH/USDT")
        tasks = [asyncio.create_task(watch(exchange.watch_order_book), name="D12-book"),
                 asyncio.create_task(watch(exchange.watch_trades), name="D12-trades")]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            collect()
            if buffer is not None and buffer.failure: raise ValueError(buffer.failure)
            for task in tasks:
                if task.done(): task.result(); raise ValueError("watch ended")
            status = exchange.book_supervisor.books.get("ETH/USDT")
            if status and status.state in (BookValidity.INVALID, BookValidity.FAIL_STOP):
                raise ValueError(status.invalidation_reason)
            if status and status.state is BookValidity.ACTIVE:
                active_start = active_start or time.monotonic()
                if time.monotonic() - active_start >= 8: break
            await asyncio.sleep(.01)
        result["stop_reason"] = "ACTIVE_WINDOW" if active_start and time.monotonic() - active_start >= 8 else "PROBE_DEADLINE"
    except Exception as error:
        result.update(stop_reason="ERROR", error=f"{type(error).__name__}: {error}")
    finally:
        collect_at_stop()
        status = exchange.book_supervisor.books.get("ETH/USDT")
        result.update(status=asdict(status) if status else None, active_seconds=time.monotonic() - active_start if active_start else 0,
            events=events, snapshots=snapshots, intervals=intervals, http=http, counts=counts, throttles=throttles,
            bootstrap_evidence=list(exchange.bootstrap_evidence), snapshot_errors=list(exchange.snapshot_errors),
            snapshot_request_count=exchange.snapshot_request_count, transport_healthy=exchange.book_supervisor.transport_healthy,
            native_counts=[dict(symbol=k[0], classification=k[1], count=v) for k, v in exchange.book_supervisor.native_counts.items()],
            callback_ns=callbacks, capture_ns=tap_ns, buffer_failure=buffer.failure if buffer is not None else None)
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await asyncio.wait_for(exchange.close(), 5)
            result["close"] = "CLOSED"
        except Exception as error: result["close"] = f"{type(error).__name__}: {error}"
        collect_at_stop()
        await asyncio.sleep(0)
        result["tasks_after_stop"] = [dict(name=t.get_name(), coroutine=t.get_coro().__qualname__)
            for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        result["bootstrap_tasks_after_stop"] = len(exchange.bootstrap_tasks)
        result["watch_tasks_after_stop"] = [dict(name=t.get_name(), done=t.done(), cancelled=t.cancelled()) for t in tasks]
        result.update(elapsed_seconds=time.monotonic() - started, cpu_seconds=time.process_time() - cpu,
                      process_memory=_process_memory())
        if mode == "DRIVER":
            result.update(driver_failure=exchange.failure, driver_metrics=dict(exchange.metrics),
                          driver_digest=exchange.prefix_sha256, driver_backlog_after_stop=exchange.backlog,
                          driver_bytes_after_stop=exchange.held_bytes, paper_qualified=exchange.paper_qualified)
        if buffer is not None:
            (directory / "frames").mkdir()
            rows = []
            receipts = [event.receipt for event in records]
            while len(buffer): receipts.append(buffer.pop())
            for receipt in receipts:
                filename = f"frames/{receipt.sequence:06d}.bin"
                (directory / filename).write_bytes(receipt.frame)
                bounded_append(rows, dict(source_id=receipt.source_id, provenance=receipt.provenance,
                    transport_generation=receipt.transport_generation, sequence=receipt.sequence,
                    clock=asdict(receipt.clock), file=filename, bytes=len(receipt.frame),
                    sha256=hashlib.sha256(receipt.frame).hexdigest()), 1024)
            save(directory / "receipts.json", rows)
            save(directory / "causal.json", [dict(sequence=x.receipt.sequence, decoded_at=asdict(x.decoded_at),
                applied_at=asdict(x.applied_at) if x.applied_at else None, available_at=asdict(x.available_at),
                disposition=x.disposition, accepted_trade_indices=x.accepted_trade_indices,
                book_nonce=x.book_nonce, book_state=x.book_state, prefix_sha256=x.prefix_sha256,
                consumer_observed_at=asdict(observed)) for x, observed in zip(records, consumer_clocks)])
        save(directory / "result.json", result)
        print(json.dumps(dict(mode=mode, stop_reason=result["stop_reason"], active_seconds=result["active_seconds"],
            error=result.get("error"), snapshot_ms=[s.get("elapsed_ms") for s in snapshots], binary=counts["binary"],
            close=result["close"], orphan_tasks=result["tasks_after_stop"])), flush=True)
    return result


async def campaign(output, mode):
    verify_installed_source()
    modes = ("A", "B", "A", "B") if mode == "ab" else ("DRIVER", "DRIVER")
    results = []
    for index, kind in enumerate(modes): results.append(await trial(output / f"{index}_{kind}", kind))
    save(output / "summary.json", results)
    return all(x["stop_reason"] == "ACTIVE_WINDOW" and not x["tasks_after_stop"]
               and x["close"] == "CLOSED" and not x.get("driver_failure") for x in results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--mode", choices=("ab", "driver"), required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if not args.live: parser.error("public network probe requires explicit --live")
    return 0 if asyncio.run(campaign(output_directory(args.output), args.mode)) else 1


if __name__ == "__main__": raise SystemExit(main())
