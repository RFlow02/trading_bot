"""Opt-in bounded D1.1 public experiment; output must stay outside the repo."""
import argparse
import asyncio
import ctypes
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import aiohttp
import websockets

from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_d1_decoder import DESCRIPTOR_SHA256, SCHEMA_COMMIT
from market_data.market_files.mexc_feed_evidence import (
    MexcFrameBuffer, MexcFrameReceipt, ReceiveClock, clock_anomalies, sample_receive_clock,
)
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from replay.replay_files.raw_market_models import ClockSample
from research.mexc_feed_evidence_analysis import analyse_mexc_receipts

CHANNEL = "spot@public.aggre.deals.v3.api.pb@100ms@ETHUSDT"


def _process_memory():
    if os.name != "nt": return None
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("PageFaultCount", ctypes.c_uint32)] + [
            (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize",
            "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
            "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = ctypes.c_void_p
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
    if not get_memory(current(), ctypes.byref(counters), counters.cb): return None
    return dict(working_set_bytes=counters.WorkingSetSize, peak_working_set_bytes=counters.PeakWorkingSetSize,
                private_bytes=counters.PrivateUsage, scope="whole opt-in process, including imports and native libraries")


def _save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, indent=2, sort_keys=True, allow_nan=False)


async def _clock_probe(fetch_time):
    before = sample_receive_clock()
    try:
        server = await asyncio.wait_for(fetch_time(), 5)
        after = sample_receive_clock()
        if type(server) is not int or server <= 0:
            raise ValueError("positive native public server timestamp required")
        sample = ClockSample(before.wall_ms, before.monotonic_before_ns, server,
                             after.wall_ms, after.monotonic_after_ns)
        return dict(before=asdict(before), after=asdict(after), sample=asdict(sample),
                    observed_rtt_ms=sample.observed_rtt_ms,
                    approximate_midpoint_offset_ms=sample.approximate_server_minus_local_offset_ms,
                    clock_anomalies=clock_anomalies(before, after, tolerance_ns=5_000_000),
                    operational_clock_bound=False)
    except Exception as error:
        return dict(before=asdict(before), after=asdict(sample_receive_clock()),
                    error=f"{type(error).__name__}: {error}", operational_clock_bound=False)


async def _diagnostic(buffer, duration, evidence):
    controls, samples = [], []
    evidence.update(book_bound=False, controls=controls, clock_samples=samples)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
        async def fetch_time():
            async with session.get("https://api.mexc.com/api/v3/time") as response:
                response.raise_for_status()
                if response.content_length is not None and response.content_length > 4096:
                    raise ValueError("public clock body size exceeded")
                try: raw = await response.content.readexactly(4097)
                except asyncio.IncompleteReadError as error: raw = error.partial
                if len(raw) > 4096: raise ValueError("public clock body size exceeded")
                return json.loads(raw)["serverTime"]
        samples.append(await _clock_probe(fetch_time))
        try:
            async with websockets.connect("wss://wbs-api.mexc.com/ws", open_timeout=12,
                    close_timeout=2, ping_interval=None, max_size=buffer.max_frame_bytes, max_queue=16) as connection:
                await connection.send(json.dumps(dict(method="SUBSCRIPTION", params=[CHANNEL], id=11)))
                deadline = time.monotonic() + duration
                while time.monotonic() < deadline and buffer.total_frames < buffer.max_frames:
                    try: raw = await asyncio.wait_for(connection.recv(), min(.5, max(.001, deadline-time.monotonic())))
                    except TimeoutError: continue
                    clock = sample_receive_clock()
                    if type(raw) is bytes:
                        buffer.capture(raw, transport_generation=1, clock=clock)
                    else:
                        if len(controls) >= 32 or len(raw.encode("utf-8")) > 4096:
                            raise ValueError("public control capacity exceeded")
                        controls.append(dict(clock=asdict(clock), message=json.loads(raw)))
        finally:
            samples.append(await _clock_probe(fetch_time))
    evidence["subscription_ack"] = any(row["message"].get("code") == 0
                and row["message"].get("msg") == CHANNEL for row in controls)


async def _shared(buffer, duration, evidence):
    exchange = FrameTapMexc({'newUpdates': True, 'enableRateLimit': True, 'timeout': 5000},
                           frame_buffer=buffer)
    tasks, samples = [], []
    evidence.update(book_bound=False, book_active_observed=False, clock_samples=samples)
    active_observed = False
    try:
        samples.append(await _clock_probe(exchange.fetch_time))
        await asyncio.wait_for(exchange.load_markets(), 10)
        async def watch(method):
            while True: await method("ETH/USDT")
        tasks = [asyncio.create_task(watch(exchange.watch_order_book), name="book"),
                 asyncio.create_task(watch(exchange.watch_trades), name="trades")]
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline and buffer.total_frames < buffer.max_frames:
            if buffer.failure: raise ValueError(buffer.failure)
            for task in tasks:
                if task.done():
                    evidence["failed_watch"] = task.get_name()
                    task.result()
                    raise ValueError("watch task ended")
            status = exchange.book_supervisor.books.get("ETH/USDT")
            active_observed |= status is not None and status.state is BookValidity.ACTIVE
            if status is not None and status.state in (BookValidity.INVALID, BookValidity.FAIL_STOP):
                raise ValueError(status.invalidation_reason)
            await asyncio.sleep(.01)
        samples.append(await _clock_probe(exchange.fetch_time))
        client = exchange.clients.get(exchange.urls['api']['ws']['spot'])
        bound = client is not None and client is exchange.book_supervisor.current_client and client is exchange._capture_client
        status = exchange.book_supervisor.books.get("ETH/USDT")
        evidence.update(book_bound=bound, book_active_observed=active_observed,
                    book_state=status.state.value if status else None,
                    book_lineage=status.book_lineage_id if status else None,
                    book_nonce=status.nonce if status else None, clock_samples=samples,
                    subscription_ack=bool(exchange.ack_evidence))
    finally:
        client = exchange.clients.get(exchange.urls['api']['ws']['spot'])
        status = exchange.book_supervisor.books.get("ETH/USDT")
        evidence.update(
            book_bound=client is not None and client is exchange.book_supervisor.current_client and client is exchange._capture_client,
            book_active_observed=active_observed,
            book_state=status.state.value if status else None,
            book_invalidation_reason=status.invalidation_reason if status else None,
            book_lineage=status.book_lineage_id if status else None,
            book_nonce=status.nonce if status else None,
            snapshot_request_count=exchange.snapshot_request_count,
            snapshot_errors=list(exchange.snapshot_errors),
            transport_healthy=exchange.book_supervisor.transport_healthy,
            subscription_ack=bool(exchange.ack_evidence))
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.wait_for(exchange.close(), 5)


async def capture_mexc_feed(*, output, mode="diagnostic", duration_seconds=30):
    if mode not in ("diagnostic", "shared") or type(duration_seconds) is not int or not 1 <= duration_seconds <= 60:
        raise ValueError("explicit diagnostic/shared mode and duration 1..60 seconds required")
    output = Path(output).resolve()
    repo = Path(__file__).resolve().parents[1]
    if output.is_relative_to(repo) or output.exists():
        raise ValueError("new runtime capture directory outside the repository required")
    output.mkdir(parents=True)  # Exclusive identity, no reuse.
    (output / "frames").mkdir()
    provenance = "DIAGNOSTIC_WS" if mode == "diagnostic" else "CCXT_SHARED_CLIENT"
    buffer = MexcFrameBuffer(uuid4().hex, provenance=provenance)
    intent = dict(format="MEXC_ORIGINAL_RECEIPTS_V1", source_id=buffer.source_id, provenance=provenance,
        duration_seconds=duration_seconds, max_frames=buffer.max_frames, max_bytes=buffer.max_bytes,
        max_frame_bytes=buffer.max_frame_bytes, wall_monotonic_tolerance_ns=buffer.wall_monotonic_tolerance_ns,
        schema_commit=SCHEMA_COMMIT, descriptor_sha256=DESCRIPTOR_SHA256,
        paper_connected=False, original_payloads=True)
    _save(output / "intent.json", intent)
    start, cpu = time.perf_counter(), time.process_time()
    evidence, error = {}, None
    try:
        await (_diagnostic(buffer, duration_seconds, evidence) if mode == "diagnostic"
               else _shared(buffer, duration_seconds, evidence))
    except Exception as exception:
        error = f"{type(exception).__name__}: {exception}"
    receipts = [buffer.pop() for _ in range(len(buffer))]
    metadata = []
    for receipt in receipts:
        filename = f"frames/{receipt.sequence:06d}.bin"
        with (output / filename).open("xb") as handle: handle.write(receipt.frame)
        metadata.append(dict(source_id=receipt.source_id, provenance=receipt.provenance,
            transport_generation=receipt.transport_generation, sequence=receipt.sequence,
            clock=asdict(receipt.clock), file=filename, bytes=len(receipt.frame),
            sha256=hashlib.sha256(receipt.frame).hexdigest()))
    _save(output / "receipts.json", metadata)
    analysis_error = None
    try: analysis = analyse_mexc_receipts(receipts)
    except ValueError as exception:
        analysis_error = str(exception)
        analysis = dict(error=analysis_error, complete=False)
    _save(output / "analysis.json", analysis)
    result = dict(receive_window_completed=error is None and buffer.failure is None and buffer.total_frames < buffer.max_frames,
        stop_reason="ERROR" if error else "FRAME_LIMIT_REACHED" if buffer.total_frames >= buffer.max_frames else "DURATION_REACHED",
        analysis_error=analysis_error,
        error=error, buffer_failure=buffer.failure, frames=buffer.total_frames, bytes=buffer.total_bytes,
        elapsed_seconds=time.perf_counter()-start, cpu_seconds=time.process_time()-cpu,
        process_memory=_process_memory(),
        paper_connected=False, operational_authority=False, **evidence)
    _save(output / "result.json", result)
    return result


def _bounded_read(path, limit):
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("capture file capacity exceeded")
    return data


def load_mexc_receipts(directory):
    """Read-only bounded replay input; hashes/identity never authorize Paper."""
    directory = Path(directory).resolve()
    intent_path, metadata_path = directory / "intent.json", directory / "receipts.json"
    intent = json.loads(_bounded_read(intent_path, 16384))
    if intent["schema_commit"] != SCHEMA_COMMIT or intent["descriptor_sha256"] != DESCRIPTOR_SHA256:
        raise ValueError("capture decoder pin differs")
    rows = json.loads(_bounded_read(metadata_path, 512 * 2048))
    if type(rows) is not list or len(rows) > 512: raise ValueError("capture receipt count exceeded")
    receipts, total = [], 0
    for row in rows:
        path = (directory / row["file"]).resolve()
        if not path.is_relative_to(directory / "frames") or not path.is_file():
            raise ValueError("original frame path outside capture")
        size = path.stat().st_size
        if not 0 < size <= 1024 * 1024 or total + size > 8 * 1024 * 1024:
            raise ValueError("original capture byte limit exceeded")
        data = _bounded_read(path, min(1024 * 1024, 8 * 1024 * 1024 - total))
        if len(data) != size or len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("original capture byte length/hash differs")
        if row["source_id"] != intent["source_id"] or row["provenance"] != intent["provenance"]:
            raise ValueError("original capture source differs")
        receipts.append(MexcFrameReceipt(row["source_id"], row["provenance"], row["transport_generation"],
            row["sequence"], ReceiveClock(**row["clock"]), data))
        total += size
    return tuple(receipts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output")
    group.add_argument("--analyse", help="read-only analysis of a saved capture, without network")
    parser.add_argument("--mode", choices=("diagnostic", "shared"), default="diagnostic")
    parser.add_argument("--seconds", type=int, default=30)
    arguments = parser.parse_args()
    result = (analyse_mexc_receipts(load_mexc_receipts(arguments.analyse)) if arguments.analyse
              else asyncio.run(capture_mexc_feed(output=arguments.output, mode=arguments.mode,
                                                 duration_seconds=arguments.seconds)))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
