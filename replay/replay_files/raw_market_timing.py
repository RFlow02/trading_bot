"""Descriptive public-feed timing; never private execution-latency calibration."""

import asyncio
from dataclasses import asdict, dataclass
import json
import time

from pair_selection.selector_files.pair_metrics_updated import percentile
from replay.replay_files.raw_market_models import ClockSample, MARKET_RECORD_TYPES, RawRecordType
from replay.replay_files.raw_market_recorder import iter_raw_market_records


@dataclass(frozen=True)
class TimingDistribution:
    count: int
    minimum: float | None
    p50: float | None
    p90: float | None
    p95: float | None
    p99: float | None
    maximum: float | None
    negative_delay_count: int


@dataclass(frozen=True)
class FamilyTimingProfile:
    record_type: str
    observed_exchange_to_local_delay_ms: TimingDistribution
    receive_to_enqueue_us: TimingDistribution
    enqueue_to_writer_dequeue_us: TimingDistribution
    missing_exchange_timestamp_count: int
    missing_writer_dequeue_count: int


@dataclass(frozen=True)
class RawTimingProfile:
    session_id: str
    session_complete: bool
    families: tuple[FamilyTimingProfile, ...]
    interpretation: str = "PUBLIC_FEED_INGESTION_TIMING_NOT_ORDER_EXECUTION_LATENCY"


def _distribution(values):
    return TimingDistribution(len(values), min(values) if values else None,
                              percentile(values, 0.50), percentile(values, 0.90),
                              percentile(values, 0.95), percentile(values, 0.99),
                              max(values) if values else None, sum(value < 0 for value in values))


def profile_raw_market_timing(records) -> RawTimingProfile:
    """Consume a streaming iterator, retaining only numeric timing samples.

    Exact existing linear percentiles need O(events) scalar memory; no books,
    trades or raw frames are retained. Missing exchange times stay unavailable;
    negative observed wall-clock delays are retained, not clipped or filtered.
    A missing footer is explicitly incomplete. Footer counters are cross-checked.
    """
    samples = {kind: ([], [], []) for kind in MARKET_RECORD_TYPES}
    missing = {kind: [0, 0] for kind in MARKET_RECORD_TYPES}
    counts = {kind: 0 for kind in RawRecordType}
    start, end, session_id = None, None, None
    for record in records:
        if end is not None:
            raise ValueError("records after SESSION_END")
        if start is None:
            if record.record_type is not RawRecordType.SESSION_START:
                raise ValueError("session must begin with SESSION_START")
            start, session_id = record.payload, record.session_id
        elif record.record_type is RawRecordType.SESSION_START:
            raise ValueError("one capture file must contain exactly one session")
        if record.session_id != session_id:
            raise ValueError("mixed session IDs")
        counts[record.record_type] += 1
        if record.record_type is RawRecordType.SESSION_END:
            end = record.payload
        if record.record_type not in MARKET_RECORD_TYPES:
            continue
        timing = record.timing
        exchange_delays, ingestion_delays, queue_delays = samples[record.record_type]
        if timing.exchange_timestamp_ms is None:
            missing[record.record_type][0] += 1
        else:
            exchange_delays.append(timing.local_received_wall_clock_ms - timing.exchange_timestamp_ms)
        ingestion_delays.append((timing.recorder_enqueued_monotonic_ns - timing.local_received_monotonic_ns) / 1000)
        if timing.writer_dequeued_monotonic_ns is None:
            missing[record.record_type][1] += 1
        else:
            queue_delays.append((timing.writer_dequeued_monotonic_ns - timing.recorder_enqueued_monotonic_ns) / 1000)
    if start is None:
        raise ValueError("empty raw market capture")
    if end is not None:
        for kind, name in ((RawRecordType.MARKET_TICKER, "total_ticker_records"),
                           (RawRecordType.MARKET_BOOK, "total_book_records"),
                           (RawRecordType.MARKET_TRADE, "total_trade_records"),
                           (RawRecordType.STREAM_EVENT, "stream_lifecycle_record_count"),
                           (RawRecordType.CLOCK_SAMPLE, "clock_sample_count")):
            if counts[kind] != getattr(end, name):
                raise ValueError(f"SESSION_END count mismatch: {name}")
    families = tuple(FamilyTimingProfile(kind.value, *(_distribution(values) for values in samples[kind]),
                                        *missing[kind]) for kind in MARKET_RECORD_TYPES)
    return RawTimingProfile(session_id, end is not None and end.complete, families)


@dataclass(frozen=True)
class ClockProbeOutcome:
    sample: ClockSample | None
    enqueued: bool
    error: str | None


async def probe_public_server_clock(exchange, recorder, timeout_seconds=5.0):
    """Public fetch_time; midpoint approximation, no clock setting or fee/order calls."""
    before_wall = time.time_ns() // 1_000_000
    before_mono = time.monotonic_ns()
    try:
        timestamp = await asyncio.wait_for(exchange.fetch_time(), timeout_seconds)
        after_wall = time.time_ns() // 1_000_000
        after_mono = time.monotonic_ns()
        sample = ClockSample(before_wall, before_mono, timestamp, after_wall, after_mono)
        return ClockProbeOutcome(sample, recorder.record_clock_sample(sample), None)
    except Exception as exception:
        recorder.clock_probe_failure_count += 1
        return ClockProbeOutcome(None, False, f"{type(exception).__name__}: {exception}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Offline public-feed timing profile; not execution latency")
    parser.add_argument("capture")
    arguments = parser.parse_args()
    profile = profile_raw_market_timing(iter_raw_market_records(arguments.capture))
    print(json.dumps(asdict(profile), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
