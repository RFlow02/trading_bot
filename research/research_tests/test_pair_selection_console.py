"""Windows console regressions, using cp1252 byte streams without live data."""
from collections import deque
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from market_data.market_files import market_observer as observer
from market_data.market_tests.test_market_tick_size import FakeExchange
from research import run_pair_selection as runner

SYMBOL = "研究🚀/USDT"
REASON = "行情暂不可用 — 等待🧊"
CONFIG = Path(__file__).resolve().parents[2] / "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"


@contextlib.contextmanager
def windows_console():
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", newline="\n", write_through=True)
    try:
        yield stream, raw
    finally:
        stream.close()


class FixedCp1252Stream:
    """Capture sink with a fixed encoding and no reconfigure method."""
    encoding = "cp1252"

    def __init__(self):
        self.parts = []

    def write(self, text):
        text.encode(self.encoding, errors="strict")
        self.parts.append(text)
        return len(text)

    def flush(self):
        pass

    def getvalue(self):
        return "".join(self.parts)


def summary_report():
    return {
        "metadata": {"status": "PARTIAL", "errors": [REASON]},
        "pipeline_counts": {"prescreen_candidate_count": 1, "profiles_produced": 0},
        "prescreen_candidates": [dict(symbol=SYMBOL, spread_bps=8, quote_volume=600000,
                                      prescreen_rank=1, selected_for_live_observation=True,
                                      status="SELECTED_FOR_OBSERVATION", exclusion_reason=None)],
        "live_observation_symbols": [SYMBOL], "profiles": [], "selector_results": [],
        "observation_diagnostics": {
            SYMBOL: dict(status="WARMUP_FAILED", recorded_samples=0, sample_attempts=0,
                         skipped_not_ready=0, skipped_not_fresh=0, warmup_failure_reason=REASON)
        },
    }


class ConsoleEncodingTests(unittest.TestCase):
    def test_cp1252_fixture_reproduces_original_unicode_failure(self):
        with windows_console() as (stream, _):
            with self.assertRaises(UnicodeEncodeError):
                stream.write(SYMBOL)

    def test_startup_configures_both_native_streams_to_utf8(self):
        with windows_console() as (stdout, out_bytes), windows_console() as (stderr, err_bytes), \
                patch.object(sys, "stdout", stdout), patch.object(sys, "stderr", stderr):
            runner.configure_console_output()
            self.assertIs(sys.stdout, stdout)
            self.assertIs(sys.stderr, stderr)
            self.assertEqual((stdout.encoding, stdout.errors), ("utf-8", "replace"))
            self.assertEqual((stderr.encoding, stderr.errors), ("utf-8", "replace"))
            print(SYMBOL)
            print(REASON, file=sys.stderr)
            self.assertEqual(out_bytes.getvalue().decode("utf-8"), SYMBOL + "\n")
            self.assertEqual(err_bytes.getvalue().decode("utf-8"), REASON + "\n")

    def test_summary_prescreen_unicode_and_reasons_under_cp1252(self):
        report = summary_report()
        original = deepcopy(report)
        with windows_console() as (stdout, raw), patch.object(sys, "stdout", stdout), \
                patch.object(sys, "stderr", io.StringIO()):
            runner.print_summary(report)
            text = raw.getvalue().decode("utf-8")
        self.assertIn(SYMBOL, text)
        self.assertIn(REASON, text)
        self.assertIn("WARMUP_FAILED", text)
        self.assertEqual(report, original)

    def test_summary_nonreconfigurable_cp1252_fallback_is_display_only(self):
        report = summary_report()
        original = deepcopy(report)
        stream = FixedCp1252Stream()
        with patch.object(sys, "stdout", stream), patch.object(sys, "stderr", io.StringIO()):
            runner.print_summary(report)
        escaped = SYMBOL.encode("cp1252", errors="backslashreplace").decode("cp1252")
        self.assertIn(escaped, stream.getvalue())
        self.assertIn("WARMUP_FAILED", stream.getvalue())
        self.assertEqual(report, original)

    def test_mocked_streams_without_reconfigure_do_not_break_startup(self):
        stdout, stderr = Mock(spec=["write", "flush"]), Mock(spec=["write", "flush"])
        with patch.object(sys, "stdout", stdout), patch.object(sys, "stderr", stderr):
            with self.assertRaises(SystemExit) as exit_status:
                runner.main(["--help"])
        self.assertEqual(exit_status.exception.code, 0)
        stdout.write.assert_called()

    def test_denied_reconfigure_falls_back_and_is_idempotent(self):
        for error in (io.UnsupportedOperation("capture"), ValueError("closed to reconfiguration"),
                      RuntimeError("custom stream")):
            stream = FixedCp1252Stream()
            stream.reconfigure = Mock(side_effect=error)
            with self.subTest(error=type(error).__name__), patch.object(sys, "stdout", stream), \
                    patch.object(sys, "stderr", io.StringIO()):
                runner.configure_console_output()
                protected = sys.stdout
                runner.configure_console_output()
                self.assertIs(sys.stdout, protected)
                print(SYMBOL + " café €")
            self.assertIn("café €", stream.getvalue())
            stream.reconfigure.assert_called_once_with(encoding="utf-8", errors="replace")

    def test_absent_streams_are_safe(self):
        with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
            runner.configure_console_output()
            self.assertIsNone(sys.stdout)
            self.assertIsNone(sys.stderr)

    def test_other_io_errors_are_not_hidden(self):
        stream = Mock(spec=["write", "flush"])
        stream.write.side_effect = OSError("disk/full pipe")
        with patch.object(sys, "stdout", stream), patch.object(sys, "stderr", io.StringIO()):
            runner.configure_console_output()
            with self.assertRaisesRegex(OSError, "disk/full pipe"):
                print(SYMBOL)

    def test_argparse_unicode_error_is_safe_on_cp1252_stderr(self):
        with tempfile.TemporaryDirectory() as directory, windows_console() as (stderr, raw), \
                patch.object(sys, "stdout", io.StringIO()), patch.object(sys, "stderr", stderr), \
                patch.object(runner, "ValidatedMexc") as exchange_factory:
            missing = Path(directory) / "不存在🚀.json"
            with self.assertRaises(SystemExit) as error:
                runner.main(["--selector-config", str(missing)])
            text = raw.getvalue().decode("utf-8")
        self.assertEqual(error.exception.code, 2)
        self.assertIn("不存在🚀.json", text)
        exchange_factory.assert_not_called()

    def test_main_protects_workflow_prints_and_preserves_unicode_json(self):
        report = summary_report()

        async def workflow(*args, **kwargs):
            print("Skipped symbols:")
            print("  SKIP -", SYMBOL)
            print(f"  DROP - {SYMBOL}: {REASON}")
            return report

        with tempfile.TemporaryDirectory() as directory, windows_console() as (stdout, raw), \
                patch.object(sys, "stdout", stdout), patch.object(sys, "stderr", io.StringIO()), \
                patch.object(runner, "run_selection", AsyncMock(side_effect=workflow)):
            path = Path(directory) / "会话🚀" / "pair_selection.json"
            code = runner.main(["--selector-config", str(CONFIG), "--output", str(path)])
            actual = json.loads(path.read_bytes().decode("utf-8"))
            text = raw.getvalue().decode("utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(actual, runner.strict_report(report))
        self.assertEqual(actual["prescreen_candidates"][0]["symbol"], SYMBOL)
        self.assertEqual(actual["observation_diagnostics"][SYMBOL]["warmup_failure_reason"], REASON)
        self.assertIn("SKIP - " + SYMBOL, text)
        self.assertIn(REASON, text)
        self.assertIn("会话🚀", text)


class ObserverConsoleTests(unittest.IsolatedAsyncioTestCase):
    async def check_observer_output(self, mode):
        good = "GOOD/USDT"
        symbols = [good, SYMBOL]
        streams = {symbol: dict(raw_state={"symbol": symbol}, trade_window=deque(),
                                trade_events=deque(), tasks=[]) for symbol in symbols}
        args = runner.parser().parse_args(["--selector-config", str(CONFIG)])
        params = runner.observation_parameters(args, 1)
        params["max_warmup_attempts"] = 1
        diagnostics, polls = {}, {}

        def stream_failure(stream):
            symbol = stream["raw_state"]["symbol"]
            if symbol != SYMBOL or mode not in ("runtime", "final_runtime"):
                return None
            polls[symbol] = polls.get(symbol, 0) + 1
            return REASON if mode == "runtime" or polls[symbol] >= 2 else None

        def record_sample(buffer, state):
            if mode == "profile_skip" and buffer["symbol"] == SYMBOL:
                return
            buffer.update(window_start=1.0, window_end=2.0)
            for field, value in (("mid_samples", 100), ("spread_samples", 5),
                                 ("bid_depth_samples", 2000), ("ask_depth_samples", 2000)):
                buffer[field].append((1.0, value))

        with windows_console() as (stdout, raw), patch.object(sys, "stdout", stdout), \
                patch.object(sys, "stderr", io.StringIO()), \
                patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", AsyncMock()) as stop, \
                patch.object(observer.asyncio, "sleep", AsyncMock()), \
                patch.object(observer, "is_state_ready", side_effect=lambda state: mode != "warmup" or state["symbol"] == good), \
                patch.object(observer, "is_state_fresh", return_value=True), \
                patch.object(observer, "get_stream_failure", side_effect=stream_failure), \
                patch.object(observer, "build_market_state", return_value=SimpleNamespace()), \
                patch.object(observer, "record_market_state", side_effect=record_sample), \
                patch.object(observer, "fixed_horizon_returns", return_value=[1]), \
                patch.object(observer, "rolling_volatility", return_value=[1]), \
                patch.object(observer, "run_directional_validation", return_value={"信号🌀": {}}), \
                patch.object(observer, "build_pair_profile", side_effect=lambda symbol, **kwargs: SimpleNamespace(symbol=symbol, coverage_ratio=0.75)):
            runner.configure_console_output()  # Same process setup as main().
            profiles = await observer.observe_pair_profiles(FakeExchange(), symbols, diagnostics=diagnostics, **params)
            text = raw.getvalue().decode("utf-8")
        self.assertEqual([profile.symbol for profile in profiles], [good])
        self.assertIn(SYMBOL, text)
        self.assertIn("信号🌀", text)  # Actual formatter/helper output, not a replaced print.
        stop.assert_awaited()
        return diagnostics[SYMBOL], text

    async def test_unicode_warmup_skipped_symbol_does_not_abort_observation(self):
        row, text = await self.check_observer_output("warmup")
        self.assertEqual(row["status"], "WARMUP_FAILED")
        self.assertIn("SKIP - " + SYMBOL, text)

    async def test_unicode_runtime_failure_reason_keeps_other_profile(self):
        row, text = await self.check_observer_output("runtime")
        self.assertEqual(row["runtime_stream_failure_reason"], REASON)
        self.assertIn(REASON, text)

    async def test_unicode_final_runtime_failure_output_is_safe(self):
        row, text = await self.check_observer_output("final_runtime")
        self.assertEqual(row["status"], "STREAM_FAILED")
        self.assertIn("Final runtime stream failures:", text)
        self.assertIn(REASON, text)

    async def test_unicode_skipped_profile_output_is_safe(self):
        row, text = await self.check_observer_output("profile_skip")
        self.assertEqual(row["status"], "NO_USABLE_SAMPLES")
        self.assertIn("Profiles skipped:", text)
        self.assertIn(SYMBOL + ": no usable market samples", text)


if __name__ == "__main__":
    unittest.main()
