import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from replay.replay_files import raw_market_timing as timing
from replay.replay_files.raw_market_models import (
    BookData, RawMarketRecord, RawRecordType, ReceiveTiming, SessionEnd, SessionStart, TickerData,
)
from replay.replay_files.raw_market_recorder import RawMarketRecorder, iter_raw_market_records
from replay.replay_tests.raw_market_fixtures import SYMBOL, FakePublicExchange


def records_for_delays(delays):
    yield RawMarketRecord(RawRecordType.SESSION_START, "session", SessionStart((SYMBOL,), 1000, 100, "3.14"))
    for delay in delays:
        yield RawMarketRecord(RawRecordType.MARKET_TICKER, "session", TickerData(99, 101, 1, 1), SYMBOL, 1,
                              ReceiveTiming(None if delay is None else 1000 - delay, 1000, 100_000, 102_000, 107_000))
    yield RawMarketRecord(RawRecordType.SESSION_END, "session",
                          SessionEnd(2000, len(delays), 0, 0, 0, 0, 0, 0, 0, 0, None, True, "NORMAL", ()))


def test_observed_delay_keeps_negative_values_and_deterministic_linear_percentiles():
    profile = timing.profile_raw_market_timing(records_for_delays([-10, 0, 10, 20, 30]))
    distribution = profile.families[0].observed_exchange_to_local_delay_ms
    assert distribution.count == 5 and distribution.negative_delay_count == 1
    assert (distribution.minimum, distribution.p50, distribution.p90, distribution.p95, distribution.maximum) == (-10, 10, 26, 28, 30)
    assert distribution.p99 == pytest.approx(29.6)
    assert profile.session_complete
    assert profile.interpretation == "PUBLIC_FEED_INGESTION_TIMING_NOT_ORDER_EXECUTION_LATENCY"


def test_local_monotonic_overhead_and_queue_delay_are_distinct_correct_units():
    family = timing.profile_raw_market_timing(records_for_delays([0, 10])).families[0]
    assert family.receive_to_enqueue_us.count == 2
    assert family.receive_to_enqueue_us.p50 == family.receive_to_enqueue_us.p95 == family.receive_to_enqueue_us.p99 == family.receive_to_enqueue_us.maximum == 2
    assert family.enqueue_to_writer_dequeue_us.p50 == family.enqueue_to_writer_dequeue_us.maximum == 5


def test_missing_exchange_times_are_counted_not_invented_and_empty_family_stays_none():
    profile = timing.profile_raw_market_timing(records_for_delays([None, 10]))
    family = profile.families[0]
    assert family.missing_exchange_timestamp_count == 1
    assert family.observed_exchange_to_local_delay_ms.count == 1
    assert family.observed_exchange_to_local_delay_ms.p50 == 10
    assert family.receive_to_enqueue_us.count == 2
    for absent in profile.families[1:]:
        assert absent.observed_exchange_to_local_delay_ms.count == 0
        assert absent.observed_exchange_to_local_delay_ms.p50 is None


def test_missing_footer_is_incomplete_and_footer_count_tampering_is_detected():
    records = list(records_for_delays([10]))
    assert not timing.profile_raw_market_timing(iter(records[:-1])).session_complete
    records[-1] = replace(records[-1], payload=replace(records[-1].payload, total_ticker_records=2))
    with pytest.raises(ValueError, match="count mismatch"):
        timing.profile_raw_market_timing(iter(records))


def test_timing_profiles_keep_each_event_family_separate():
    records = list(records_for_delays([10]))
    records.insert(2, RawMarketRecord(RawRecordType.MARKET_BOOK, "session", BookData((), ()), SYMBOL, 1,
                                     ReceiveTiming(1200, 1000, 100, 200, 300)))
    records[-1] = replace(records[-1], payload=replace(records[-1].payload, total_book_records=1))
    profile = timing.profile_raw_market_timing(iter(records))
    assert profile.families[0].observed_exchange_to_local_delay_ms.p50 == 10
    assert profile.families[1].observed_exchange_to_local_delay_ms.p50 == -200
    assert profile.families[1].observed_exchange_to_local_delay_ms.negative_delay_count == 1


def test_clock_probe_records_public_request_evidence_without_clock_setting():
    async def exercise(path):
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        clock = [1000]
        exchange = FakePublicExchange()
        async def public_time():
            clock[0] = 1020
            exchange.calls.append("fetch_time")
            return 1015
        exchange.fetch_time = public_time
        with patch.object(timing.time, "time_ns", side_effect=lambda: clock[0] * 1_000_000), patch.object(
            timing.time, "monotonic_ns", side_effect=lambda: clock[0] * 1_000_000
        ):
            result = await timing.probe_public_server_clock(exchange, recorder)
            await recorder.close()
        assert result.error is None and result.enqueued
        assert result.sample.observed_rtt_ms == 20
        assert result.sample.approximate_server_minus_local_offset_ms == 5
        assert result.sample.approximate_uncertainty_ms == 10
        assert exchange.calls == ["fetch_time"]
        records = list(iter_raw_market_records(path))
        assert records[1].record_type is RawRecordType.CLOCK_SAMPLE
        assert records[-1].payload.clock_sample_count == 1 and records[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_clock_probe_failure_invalid_response_and_timeout_do_not_invalidate_market_capture():
    async def exercise(path):
        recorder = RawMarketRecorder(path, (SYMBOL,))
        await recorder.start()
        exchange = FakePublicExchange()
        async def fail():
            raise OSError("public time unavailable")
        exchange.fetch_time = fail
        outcome = await timing.probe_public_server_clock(exchange, recorder)
        assert outcome.sample is None and "public time unavailable" in outcome.error
        async def invalid():
            return None
        exchange.fetch_time = invalid
        assert (await timing.probe_public_server_clock(exchange, recorder)).error is not None
        exchange.fetch_time = lambda: asyncio.Event().wait()
        assert (await timing.probe_public_server_clock(exchange, recorder, timeout_seconds=0.001)).error is not None
        health = await recorder.close()
        assert health.status == "healthy" and health.complete
        end = list(iter_raw_market_records(path))[-1].payload
        assert end.clock_probe_failure_count == 3 and end.dropped_event_count == 0 and end.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))
