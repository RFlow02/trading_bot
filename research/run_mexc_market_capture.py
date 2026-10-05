"""Bounded public spot research capture; no credentials, orders or strategy runtime."""

import argparse
import asyncio
from dataclasses import asdict, dataclass
import importlib.metadata
import json
import math
import time

from market_data.market_files.market_observer import remove_failed_streams
from market_data.market_files.mexc_client import start_market_streams, stop_market_streams
from replay.replay_files.raw_market_recorder import RawMarketRecorder, RecorderHealth
from replay.replay_files.raw_market_timing import probe_public_server_clock


@dataclass(frozen=True)
class MarketCaptureSummary:
    session_id: str | None
    output: str
    duration_seconds: float
    recorder_health: RecorderHealth | None
    record_counts: tuple[tuple[str, int], ...]
    stream_failures: tuple[tuple[str, str], ...]
    error: str | None
    close_reason: str
    last_clock_probe_error: str | None = None

    @property
    def complete(self):
        return self.error is None and self.recorder_health is not None and self.recorder_health.complete


def _positive_seconds(value, name, allow_zero=False):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}")


def create_public_exchange():
    import ccxt.pro
    # All calls below are public. Never load credentials from environment/files.
    return ccxt.pro.mexc({"newUpdates": True, "enableRateLimit": True,
                         "options": {"defaultType": "spot"}})


async def _clock_probes(exchange, recorder, interval, diagnostic=None):
    while True:
        outcome = await probe_public_server_clock(exchange, recorder)
        if diagnostic is not None and outcome.error is not None:
            # Summary-only evidence; never change the schema-1 raw envelope/footer.
            # Later successes do not erase the last failure in this session.
            diagnostic['last_clock_probe_error'] = outcome.error
        await asyncio.sleep(interval)


async def capture_public_market(exchange, *, symbols, duration_seconds, output,
                                queue_capacity=10000, clock_probe_interval=0):
    """Own/close the supplied exchange; reuse existing stream supervision/cleanup.

    Validation is offline; a capture lasts at most the requested receive window
    plus bounded request/cleanup time. Ctrl+C drains the recorded prefix. CCXT's
    internal reconnects are not inferred from task state. A writer error causes
    this research runner to stop; the underlying ingestion loops remain optional.
    """
    started = time.monotonic()
    recorder, streams, probe_task = None, {}, None
    failures = {}
    clock_diagnostic = {'last_clock_probe_error': None}
    reason, error = "DURATION_REACHED", None
    try:
        _positive_seconds(duration_seconds, "duration_seconds")
        _positive_seconds(clock_probe_interval, "clock_probe_interval", allow_zero=True)
        # Constructor validates the immutable session, queue and symbol settings.
        try:
            ccxt_version = importlib.metadata.version("ccxt")
        except importlib.metadata.PackageNotFoundError:
            ccxt_version = None
        recorder = RawMarketRecorder(output, tuple(symbols), queue_capacity,
                                     ccxt_version=ccxt_version, ccxt_new_updates=getattr(exchange, "newUpdates", None))
        if getattr(exchange, "newUpdates", None) is not True:
            raise ValueError("public capture requires CCXT newUpdates=True; cached trade batches may repeat")
        await exchange.load_markets()
        for symbol in recorder.symbols:
            if exchange.market(symbol).get("spot") is not True:
                raise ValueError(f"public capture v1 supports spot symbols only: {symbol}")
        await recorder.start()
        streams = await start_market_streams(exchange, recorder.symbols, recorder=recorder)
        active = list(streams)
        if clock_probe_interval:
            probe_task = asyncio.create_task(_clock_probes(exchange, recorder, clock_probe_interval, clock_diagnostic), name="public-clock-probe")
        deadline = time.monotonic() + duration_seconds
        while active and time.monotonic() < deadline:
            await asyncio.sleep(min(0.1, max(0, deadline - time.monotonic())))
            active, observed = await remove_failed_streams(streams, active)
            failures.update(observed)
            # This runner persists raw trades, rather than analyzing fill proxies.
            for stream in streams.values():
                stream["trade_events"].clear()
            if recorder.health.writer_failure is not None:
                reason = "WRITER_FAILURE"
                break
        if not active:
            reason = "ALL_STREAMS_FAILED"
        if recorder.accepted_market_record_count == 0:
            recorder.mark_incomplete("no market records received")
    except asyncio.CancelledError:
        reason = "INTERRUPTED"
        if recorder is not None and recorder.accepted_market_record_count == 0:
            recorder.mark_incomplete("interrupted before receiving market data")
    except Exception as exception:
        reason = "CAPTURE_ERROR"
        error = f"{type(exception).__name__}: {exception}"
        if recorder is not None:
            recorder.mark_incomplete("capture runner error")
    finally:
        if probe_task is not None:
            probe_task.cancel()
            await asyncio.gather(probe_task, return_exceptions=True)
        try:
            await stop_market_streams(streams)
        finally:
            try:
                if recorder is not None:
                    await recorder.close(reason)
            finally:
                await exchange.close()
    return MarketCaptureSummary(recorder.session_id if recorder is not None else None, str(output),
                                time.monotonic() - started, recorder.health if recorder is not None else None,
                                tuple(recorder.record_counts.items()) if recorder is not None else (),
                                tuple(failures.items()), error, reason,
                                last_clock_probe_error=clock_diagnostic['last_clock_probe_error'])


def main():
    parser = argparse.ArgumentParser(description="MEXC PUBLIC spot data capture; no trading or execution-latency calibration")
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--duration-seconds", type=float, required=True)
    parser.add_argument("--output", required=True, help="new JSONL file; existing files are never overwritten")
    parser.add_argument("--queue-capacity", type=int, default=10000)
    parser.add_argument("--clock-probe-interval", type=float, default=0,
                        help="public server-time probe seconds; 0 disables")
    args = parser.parse_args()
    # Reject malformed arguments before opening even a public network connection.
    _positive_seconds(args.duration_seconds, "duration_seconds")
    _positive_seconds(args.clock_probe_interval, "clock_probe_interval", allow_zero=True)
    if args.queue_capacity <= 0 or len(set(args.symbols)) != len(args.symbols):
        parser.error("positive queue capacity and distinct symbols required")
    summary = asyncio.run(capture_public_market(create_public_exchange(), symbols=args.symbols,
                                                duration_seconds=args.duration_seconds, output=args.output,
                                                queue_capacity=args.queue_capacity,
                                                clock_probe_interval=args.clock_probe_interval))
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2, allow_nan=False))
    print("PUBLIC MARKET CAPTURE: COMPLETE" if summary.complete else "PUBLIC MARKET CAPTURE: INCOMPLETE — inspect loss/failure evidence")
    return 0 if summary.complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
