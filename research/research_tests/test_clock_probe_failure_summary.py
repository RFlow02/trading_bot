import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from research import run_mexc_market_capture as capture
from replay.replay_files.raw_market_models import raw_market_record_to_dict
from replay.replay_files.raw_market_recorder import iter_raw_market_records
from replay.replay_files.raw_market_timing import probe_public_server_clock
from replay.replay_tests.raw_market_fixtures import SYMBOL, FakePublicExchange


def run_capture(exchange, *, interval=0.005):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'capture.jsonl'
        result = asyncio.run(capture.capture_public_market(exchange, symbols=(SYMBOL,),
                              duration_seconds=0.025, output=path, clock_probe_interval=interval))
        records = list(iter_raw_market_records(path))
        return result, records


def test_clock_error_in_summary_and_schema_one_footer_unchanged():
    exchange = FakePublicExchange()
    async def fail():
        raise OSError('public time unavailable')
    exchange.fetch_time = fail
    summary, records = run_capture(exchange)
    assert summary.complete and summary.error is None
    assert summary.last_clock_probe_error == 'OSError: public time unavailable'
    assert json.loads(json.dumps(asdict(summary)))['last_clock_probe_error'] == summary.last_clock_probe_error
    assert records[-1].payload.clock_probe_failure_count >= 1
    assert records[-1].payload.dropped_event_count == 0
    footer = raw_market_record_to_dict(records[-1])
    assert footer['schema_version'] == 1 and 'last_clock_probe_error' not in footer['payload']


def test_later_success_preserves_last_clock_failure_and_cancellation_is_not_failure():
    async def exercise():
        third = asyncio.Event()
        calls = 0
        async def fetch_time():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise OSError('initial clock failure')
            if calls == 2:
                return 1000
            third.set()
            await asyncio.Event().wait()
        exchange = SimpleNamespace(fetch_time=fetch_time)
        recorder = SimpleNamespace(clock_probe_failure_count=0, record_clock_sample=lambda sample: True)
        diagnostic = dict(last_clock_probe_error=None)
        task = asyncio.create_task(capture._clock_probes(exchange, recorder, 0, diagnostic))
        try:
            await asyncio.wait_for(third.wait(), 1)
            assert recorder.clock_probe_failure_count == 1
            assert diagnostic['last_clock_probe_error'] == 'OSError: initial clock failure'
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert recorder.clock_probe_failure_count == 1
        assert diagnostic['last_clock_probe_error'] == 'OSError: initial clock failure'
    asyncio.run(exercise())


def test_disabled_probes_and_previous_summary_constructor_are_compatible():
    summary, _ = run_capture(FakePublicExchange(), interval=0)
    assert summary.last_clock_probe_error is None
    assert summary.complete
    previous = capture.MarketCaptureSummary(None, 'path', 0, None, (), (), None, 'NORMAL')
    assert previous.last_clock_probe_error is None


def test_invalid_public_time_response_is_summary_diagnostic_only():
    exchange = FakePublicExchange()
    async def invalid():
        return None
    exchange.fetch_time = invalid
    summary, records = run_capture(exchange)
    assert summary.last_clock_probe_error.startswith('ValueError:')
    assert records[-1].payload.clock_probe_failure_count >= 1
    assert summary.complete and records[-1].payload.complete


def test_timeout_is_retained_without_invalidating_market_capture():
    exchange = FakePublicExchange()
    exchange.fetch_time = lambda: asyncio.Event().wait()
    async def quick_probe(exchange, recorder):
        return await probe_public_server_clock(exchange, recorder, timeout_seconds=0.001)
    with patch.object(capture, 'probe_public_server_clock', quick_probe):
        summary, records = run_capture(exchange)
    assert summary.last_clock_probe_error.startswith('TimeoutError:')
    assert summary.complete and records[-1].payload.clock_probe_failure_count >= 1
