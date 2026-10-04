import asyncio
import importlib
from pathlib import Path
import tempfile
from unittest.mock import patch

from replay.replay_files.raw_market_models import RawRecordType
from replay.replay_files.raw_market_recorder import iter_raw_market_records
from replay.replay_tests.raw_market_fixtures import SYMBOL, FailedRecorder, FakePublicExchange
from research import run_mexc_market_capture as capture


def test_public_capture_setup_requires_no_keys_and_invokes_no_auth_or_order_api():
    import ccxt.pro
    with patch.object(ccxt.pro, "mexc", return_value="public exchange") as constructor:
        assert capture.create_public_exchange() == "public exchange"
    constructor.assert_called_once_with({"newUpdates": True, "enableRateLimit": True,
                                        "options": {"defaultType": "spot"}})
    with patch.object(ccxt.pro, "mexc", side_effect=AssertionError("import cannot connect")):
        importlib.reload(capture)


def test_bounded_fake_capture_closes_resources_preserves_public_records_and_footer():
    async def exercise(path):
        before = asyncio.all_tasks()
        exchange = FakePublicExchange()
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert summary.complete and summary.close_reason == "DURATION_REACHED"
        assert summary.error is None and summary.stream_failures == ()
        assert exchange.closed and exchange.calls[-1] == "close"
        assert asyncio.all_tasks() == before
        records = list(iter_raw_market_records(path))
        assert records[0].record_type is RawRecordType.SESSION_START
        assert records[0].payload.ccxt_new_updates is True
        assert records[-1].record_type is RawRecordType.SESSION_END
        assert records[-1].payload.complete and records[-1].payload.total_trade_records == 2
        assert set(exchange.calls) <= {"load_markets", "market", "watch_ticker", "watch_book", "watch_trade", "close"}
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_failed_public_stream_is_reported_as_incomplete_capture_with_failure_evidence():
    async def exercise(path):
        exchange = FakePublicExchange(fail_trade=True)
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert not summary.complete and summary.close_reason == "ALL_STREAMS_FAILED"
        assert len(summary.stream_failures) == 1 and exchange.closed
        records = list(iter_raw_market_records(path))
        assert any(r.record_type is RawRecordType.STREAM_EVENT and r.payload.event.value == "STREAM_FAILURE" for r in records)
        assert not records[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_capture_cancellation_drains_prefix_and_closes_all_resources():
    async def exercise(path):
        before = asyncio.all_tasks()
        exchange = FakePublicExchange()
        task = asyncio.create_task(capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=60, output=path))
        # Wait for actual market ingestion, not merely file creation.
        for _ in range(200):
            if len(exchange.delivered) == 3:
                break
            await asyncio.sleep(0.001)
        assert len(exchange.delivered) == 3
        task.cancel()
        summary = await asyncio.wait_for(task, 2)
        assert summary.close_reason == "INTERRUPTED" and summary.complete
        assert exchange.closed and asyncio.all_tasks() == before
        assert list(iter_raw_market_records(path))[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_public_setup_failure_and_invalid_queue_still_close_exchange():
    async def exercise(path):
        exchange = FakePublicExchange()
        async def fail():
            raise OSError("offline markets unavailable")
        exchange.load_markets = fail
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert not summary.complete and "offline markets unavailable" in summary.error and exchange.closed
        assert not path.exists()
        second = FakePublicExchange()
        invalid = await capture.capture_public_market(second, symbols=(SYMBOL,), duration_seconds=0.02, output=path, queue_capacity=0)
        assert not invalid.complete and invalid.error is not None and second.closed
        assert second.calls == ["close"]
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_runner_requires_new_updates_and_rejects_nonspot_symbols_without_recording():
    async def exercise(path):
        exchange = FakePublicExchange()
        exchange.newUpdates = False
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert "newUpdates=True" in summary.error and exchange.closed and not path.exists()
        exchange = FakePublicExchange()
        exchange.market = lambda symbol: {"spot": False}
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert "spot symbols" in summary.error and exchange.closed and not path.exists()
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_optional_clock_probe_failure_keeps_capture_complete_and_is_reported():
    async def exercise(path):
        exchange = FakePublicExchange()
        async def fail():
            exchange.calls.append("fetch_time")
            raise OSError("public time unavailable")
        exchange.fetch_time = fail
        summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.025,
                                                     output=path, clock_probe_interval=0.005)
        assert summary.complete and "fetch_time" in exchange.calls and exchange.closed
        end = list(iter_raw_market_records(path))[-1].payload
        assert end.complete and end.clock_probe_failure_count >= 1 and end.dropped_event_count == 0
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))


def test_capture_runner_terminates_on_writer_failure_and_closes_public_resources():
    async def exercise(path):
        exchange = FakePublicExchange()
        with patch.object(capture, "RawMarketRecorder", FailedRecorder):
            summary = await capture.capture_public_market(exchange, symbols=(SYMBOL,), duration_seconds=0.02, output=path)
        assert not summary.complete and summary.close_reason == "WRITER_FAILURE" and exchange.closed
        assert summary.recorder_health.status == "writer_failed"
        assert "offline disk failure" in summary.recorder_health.writer_failure
        assert summary.recorder_health.dropped_event_count >= 1
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder) / "capture.jsonl"))
