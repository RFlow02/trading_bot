"""Descriptive public-feed timing; never private execution-latency calibration."""

import asyncio
from bisect import bisect_left
from dataclasses import asdict, dataclass
import json
import math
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
    estimated_clock_corrected_delay_ms: TimingDistribution | None = None
    raw_sample_count: int = 0
    corrected_sample_count: int = 0
    corrected_coverage_ratio: float | None = None
    interpolated_offset_ms: TimingDistribution | None = None
    corrected_interpretation: str = "CLOCK_CORRECTED_PUBLIC_FEED_DELAY_ESTIMATE_NOT_EXECUTION_LATENCY"


@dataclass(frozen=True)
class ClockCorrectionQuality:
    max_clock_probe_rtt_ms: float | None
    valid_clock_probe_count: int
    rejected_clock_probe_count: int
    rejection_reasons: tuple[tuple[str, int], ...]
    all_probe_rtt_ms: TimingDistribution
    valid_probe_rtt_ms: TimingDistribution
    valid_probe_uncertainty_ms: TimingDistribution
    first_probe_midpoint_wall_ms: float | None
    last_probe_midpoint_wall_ms: float | None
    first_server_minus_local_offset_ms: float | None
    last_server_minus_local_offset_ms: float | None
    extrapolation: str = "NONE"


@dataclass(frozen=True)
class SymbolTimingProfile:
    symbol: str
    families: tuple[FamilyTimingProfile, ...]


@dataclass(frozen=True)
class RawTimingProfile:
    session_id: str
    session_complete: bool
    families: tuple[FamilyTimingProfile, ...]
    interpretation: str = "PUBLIC_FEED_INGESTION_TIMING_NOT_ORDER_EXECUTION_LATENCY"
    raw_interpretation: str = "RAW_OBSERVED_DELAY_NOT_EXECUTION_LATENCY"
    clock_correction: ClockCorrectionQuality | None = None
    symbols: tuple[SymbolTimingProfile, ...] = ()


def _distribution(values):
    return TimingDistribution(len(values), min(values) if values else None,
                              percentile(values, 0.50), percentile(values, 0.90),
                              percentile(values, 0.95), percentile(values, 0.99),
                              max(values) if values else None, sum(value < 0 for value in values))


def _valid_clock_probes(probes, threshold):
    if threshold is not None and (type(threshold) not in (int, float) or not math.isfinite(threshold) or threshold < 0):
        raise ValueError("max_clock_probe_rtt_ms must be finite nonnegative or None")
    valid, rejected = [], {}
    for probe in probes:
        midpoint = (probe.request_started_wall_clock_ms + probe.response_received_wall_clock_ms) / 2
        reason = None
        if threshold is not None and probe.observed_rtt_ms > threshold:
            reason = "rtt_above_threshold"
        elif probe.response_received_wall_clock_ms < probe.request_started_wall_clock_ms:
            reason = "wall_clock_rollback_during_probe"
        elif valid and midpoint <= valid[-1][0]:
            reason = "non_increasing_probe_midpoint"
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
        else:
            valid.append((midpoint, probe.approximate_server_minus_local_offset_ms, probe))
    quality = ClockCorrectionQuality(
        threshold, len(valid), sum(rejected.values()), tuple(sorted(rejected.items())),
        _distribution([p.observed_rtt_ms for p in probes]),
        _distribution([p.observed_rtt_ms for _, _, p in valid]),
        _distribution([p.approximate_uncertainty_ms for _, _, p in valid]),
        valid[0][0] if valid else None, valid[-1][0] if valid else None,
        valid[0][1] if valid else None, valid[-1][1] if valid else None,
    )
    return valid, quality


def _family_profile(kind, rows, valid_probes):
    raw, ingestion, queue, corrected, offsets = [], [], [], [], []
    missing_exchange = missing_writer = 0
    probe_times = [p[0] for p in valid_probes]
    for wall, delay, ingest, queued in rows:
        ingestion.append(ingest)
        if queued is None:
            missing_writer += 1
        else:
            queue.append(queued)
        if delay is None:
            missing_exchange += 1
            continue
        raw.append(delay)
        if len(valid_probes) < 2 or wall < probe_times[0] or wall > probe_times[-1]:
            continue
        right = bisect_left(probe_times, wall)
        if right == 0 or probe_times[right] == wall:
            offset = valid_probes[right][1]
        else:
            left_time, left_offset, _ = valid_probes[right - 1]
            right_time, right_offset, _ = valid_probes[right]
            weight = (wall - left_time) / (right_time - left_time)
            offset = left_offset + weight * (right_offset - left_offset)
        offsets.append(offset)
        corrected.append(delay + offset)
    return FamilyTimingProfile(
        kind.value, _distribution(raw), _distribution(ingestion), _distribution(queue),
        missing_exchange, missing_writer, _distribution(corrected) if corrected else None,
        len(raw), len(corrected), len(corrected) / len(raw) if raw and len(valid_probes) >= 2 else None,
        _distribution(offsets) if offsets else None,
    )


def profile_raw_market_timing(records, *, max_clock_probe_rtt_ms=None) -> RawTimingProfile:
    """Consume a streaming iterator, retaining only numeric timing samples.

    Exact existing linear percentiles need O(events) scalar memory; no books,
    trades or raw frames are retained. Missing exchange times stay unavailable;
    negative observed wall-clock delays are retained, not clipped or filtered.
    A missing footer is explicitly incomplete. Footer counters are cross-checked.
    """
    _valid_clock_probes((), max_clock_probe_rtt_ms)  # validate even an empty input
    samples = {kind: [] for kind in MARKET_RECORD_TYPES}
    symbol_samples, probes = {}, []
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
        if record.record_type is RawRecordType.CLOCK_SAMPLE:
            probes.append(record.payload)
        if record.record_type not in MARKET_RECORD_TYPES:
            continue
        timing = record.timing
        row = (timing.local_received_wall_clock_ms,
               None if timing.exchange_timestamp_ms is None else timing.local_received_wall_clock_ms - timing.exchange_timestamp_ms,
               (timing.recorder_enqueued_monotonic_ns - timing.local_received_monotonic_ns) / 1000,
               None if timing.writer_dequeued_monotonic_ns is None else (timing.writer_dequeued_monotonic_ns - timing.recorder_enqueued_monotonic_ns) / 1000)
        samples[record.record_type].append(row)
        symbol_samples.setdefault(record.symbol, {kind: [] for kind in MARKET_RECORD_TYPES})[record.record_type].append(row)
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
    valid_probes, quality = _valid_clock_probes(probes, max_clock_probe_rtt_ms)
    families = tuple(_family_profile(kind, samples[kind], valid_probes) for kind in MARKET_RECORD_TYPES)
    symbols = tuple(SymbolTimingProfile(symbol, tuple(_family_profile(kind, rows[kind], valid_probes)
                                                     for kind in MARKET_RECORD_TYPES))
                    for symbol, rows in sorted(symbol_samples.items()))
    return RawTimingProfile(session_id, end is not None and end.complete, families,
                            clock_correction=quality, symbols=symbols)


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
    parser.add_argument("--max-clock-probe-rtt-ms", type=float, default=None,
                        help="explicit analytical RTT filter; None preserves all RTTs")
    arguments = parser.parse_args()
    profile = profile_raw_market_timing(iter_raw_market_records(arguments.capture),
                                       max_clock_probe_rtt_ms=arguments.max_clock_probe_rtt_ms)
    print(json.dumps(asdict(profile), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
