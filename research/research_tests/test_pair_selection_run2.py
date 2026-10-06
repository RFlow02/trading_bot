"""Run 2 plumbing and failure diagnostics, entirely offline."""
import asyncio
from collections import deque
import contextlib
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from market_data.market_files import market_observer as observer
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_client import (
    REQUIRED_READY_FIELDS, create_raw_state, is_state_ready, is_state_fresh,
)
from market_data.market_tests.test_market_tick_size import FakeExchange
from research import run_pair_selection as runner
from research.research_tests import test_pair_selection_runner as fixtures

RATIO = 0.06666666666666667
ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "research/pair_selector_run2_selection_criteria_v1.txt"
FAILURE_FIELDS = {
    "book_consumable", "missing_ready_fields", "ticker_age_ms", "depth_age_ms",
    "flow_age_ms", "warmup_duration_seconds",
}


def arguments(*extra):
    return runner.parser().parse_args(["--selector-config", str(fixtures.EXAMPLE), *extra])


async def offline_report(args, observed_depths=None):
    config, evidence = runner.load_selector_config(fixtures.EXAMPLE)

    async def observe(exchange, symbols, diagnostics, **kwargs):
        depth = kwargs["order_notional"] / kwargs["max_depth_participation_ratio"]
        for symbol in symbols:
            diagnostics[symbol] = {"status": "PROFILE_BUILT"}
        return [replace(fixtures.profile(symbol),
                        required_depth=depth if observed_depths is None else observed_depths[index],
                        max_depth_participation_ratio=kwargs["max_depth_participation_ratio"])
                for index, symbol in enumerate(symbols)]

    mock = AsyncMock(side_effect=observe)
    with patch.object(runner, "observe_pair_profiles", mock):
        report = await runner.run_selection(
            args, config, evidence,
            ["--max-depth-participation-ratio", str(args.max_depth_participation_ratio)],
            exchange=fixtures.OfflineValidatedMexc(),
        )
    return report, mock


class Run2CliTests(unittest.TestCase):
    def test_default_parameter_dict_is_exactly_legacy(self):
        args = arguments()
        self.assertEqual(args.max_depth_participation_ratio, 0.01)
        self.assertEqual(runner.observation_parameters(args, 1800), dict(
            sample_interval_seconds=0.5, sample_attempts=1800,
            max_warmup_attempts=60, max_ticker_age_ms=2000, max_depth_age_ms=2000,
            max_flow_age_ms=2000, volatility_horizon_seconds=1.0, volatility_window_size=5,
            max_return_lag_seconds=0.25, spread_threshold_bps=1.0, order_notional=10.0,
            max_depth_participation_ratio=0.01, volatility_thresholds_bps=[0.5, 1.0, 2.0],
            max_gap_seconds=1.0, markout_horizons=[1.0, 5.0], markout_max_lag_seconds=0.25,
        ))

    def test_explicit_run2_ratio_and_upper_boundary_are_accepted(self):
        for ratio in (RATIO, 1.0):
            with self.subTest(ratio=ratio):
                args = arguments("--max-depth-participation-ratio", str(ratio))
                runner.validate_arguments(args)
                self.assertEqual(args.max_depth_participation_ratio, ratio)

    def test_real_profile_uses_unchanged_depth_derivation(self):
        with patch.object(fixtures, "build_pair_profile", wraps=fixtures.build_pair_profile) as build:
            fixtures.profile("A/USDT")
        for ratio, expected in ((RATIO, 150), (0.01, 1000)):
            with self.subTest(ratio=ratio):
                profile = fixtures.build_pair_profile(**dict(
                    build.call_args.kwargs, max_depth_participation_ratio=ratio,
                ))
                self.assertAlmostEqual(profile.required_depth, expected)

    def test_invalid_ratio_is_argparse_error_before_config_or_run(self):
        for value in ("0", "-0.01", "1.01", "NaN", "Infinity", "inf", "-Infinity"):
            with self.subTest(value=value), \
                    patch.object(runner, "configure_console_output"), \
                    patch.object(runner, "load_selector_config") as config, \
                    patch.object(runner, "run_selection") as run, \
                    contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as failure:
                    runner.main(["--selector-config", "unused.json", f"--max-depth-participation-ratio={value}"])
                self.assertEqual(failure.exception.code, 2)
                self.assertIn("max_depth_participation_ratio", errors.getvalue())
                config.assert_not_called()
                run.assert_not_called()

    def test_json_export_keeps_ratio_contract_and_cli_provenance(self):
        args = arguments("--max-depth-participation-ratio", str(RATIO), "--live-candidate-count", "2")
        report, _ = asyncio.run(offline_report(args))
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "selection.json"
            cli = ["--selector-config", str(fixtures.EXAMPLE), "--output", str(output),
                   "--max-depth-participation-ratio", str(RATIO)]
            with patch.object(runner, "run_selection", AsyncMock(return_value=report)) as run, \
                    patch.object(runner, "print_summary"), \
                    patch.object(runner, "configure_console_output"), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(runner.main(cli), 0)
            run.assert_awaited_once()
            self.assertEqual(run.call_args.args[3], cli)
            exported = json.loads(output.read_text(encoding="utf-8"))
        configuration = exported["configuration"]
        self.assertEqual(configuration["max_depth_participation_ratio"], RATIO)
        self.assertEqual(configuration["order_notional"], 10)
        self.assertAlmostEqual(configuration["derived_required_depth"], 150)
        self.assertTrue(configuration["profile_required_depth_consistency"]["all_consistent"])
        self.assertEqual(configuration["run2_research_interpretation"]["status"],
                         "DOCUMENTED_ONLY_NOT_EXECUTED_BY_CODE")

    def test_criteria_preserve_run1_verbatim_before_addendum(self):
        original = (ROOT / "research/research_tests/fixtures/pair_selector_run1_criteria.txt").read_text(encoding="utf-8-sig")
        template = TEMPLATE.read_text(encoding="utf-8-sig")
        prefix, addendum = template.split("\nRUN 2 ADDENDUM — EXPLORATORY / UNVALIDATED — INFORMED BY RUN 1", 1)
        self.assertEqual(prefix, original)
        self.assertIn("Written BEFORE viewing Run 2 results.", addendum)
        self.assertIn("profile.sigma_q95_bps <= 0", addendum)
        self.assertIn("not enforced in code", addendum)


class Run2ReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_ratio_reaches_observer_unchanged_and_derives_150(self):
        args = arguments("--max-depth-participation-ratio", str(RATIO), "--live-candidate-count", "2")
        report, observe = await offline_report(args)
        self.assertEqual(observe.call_args.kwargs["max_depth_participation_ratio"], RATIO)
        self.assertEqual(observe.call_args.kwargs["order_notional"], 10)
        self.assertAlmostEqual(report["configuration"]["derived_required_depth"], 150)
        self.assertEqual(report["metadata"]["cli_args"], ["--max-depth-participation-ratio", str(RATIO)])

    async def test_default_ratio_derives_1000(self):
        report, _ = await offline_report(arguments("--live-candidate-count", "2"))
        self.assertEqual(report["configuration"]["derived_required_depth"], 1000)
        self.assertIsNone(report["configuration"]["run2_research_interpretation"])
        self.assertTrue(report["configuration"]["profile_required_depth_consistency"]["all_consistent"])

    async def test_run2_interpretation_uses_required_depth_relative_tolerance(self):
        for ratio, expected in ((RATIO, True), (RATIO * (1 + 0.5e-9), True),
                                (RATIO * (1 + 2e-9), False)):
            with self.subTest(ratio=ratio):
                report, _ = await offline_report(arguments(
                    "--live-candidate-count", "2", "--max-depth-participation-ratio", str(ratio),
                ))
                configuration = report["configuration"]
                interpretation = configuration["run2_research_interpretation"]
                self.assertEqual(interpretation is not None, expected)
                if expected:
                    self.assertEqual(interpretation["status"], "DOCUMENTED_ONLY_NOT_EXECUTED_BY_CODE")
                self.assertTrue(configuration["profile_required_depth_consistency"]["all_consistent"])

    async def test_no_profiles_leaves_consistency_unevaluated(self):
        for mode, expected_status in (("no_candidates", "NO_CANDIDATES"),
                                      ("empty_profiles", "PARTIAL"),
                                      ("observer_failure", "OBSERVATION_FAILED")):
            with self.subTest(mode=mode):
                args = arguments("--live-candidate-count", "2",
                                 "--max-depth-participation-ratio", str(RATIO))
                if mode == "no_candidates":
                    args.min_quote_volume = 1e9
                config, evidence = runner.load_selector_config(fixtures.EXAMPLE)
                observe = AsyncMock(return_value=[])
                if mode == "observer_failure":
                    observe.side_effect = RuntimeError("offline warm-up failure")
                with patch.object(runner, "observe_pair_profiles", observe):
                    report = await runner.run_selection(
                        args, config, evidence, [], exchange=fixtures.OfflineValidatedMexc(),
                    )
                exported = json.loads(json.dumps(runner.strict_report(report), allow_nan=False))
                self.assertEqual(exported["metadata"]["status"], expected_status)
                self.assertEqual(exported["profiles"], [])
                consistency = exported["configuration"]["profile_required_depth_consistency"]
                self.assertEqual(consistency["per_symbol"], {})
                self.assertIsNone(consistency["all_consistent"])
                if mode == "no_candidates":
                    observe.assert_not_awaited()
                else:
                    observe.assert_awaited_once()

    async def test_mismatch_is_reported_per_symbol_without_aborting(self):
        args = arguments("--max-depth-participation-ratio", str(RATIO), "--live-candidate-count", "2")
        depths = [150 * (1 + 0.5e-9), 999.0]
        report, _ = await offline_report(args, depths)
        check = report["configuration"]["profile_required_depth_consistency"]
        self.assertEqual(report["metadata"]["status"], "COMPLETE")
        self.assertFalse(check["all_consistent"])
        for index, symbol in enumerate(report["live_observation_symbols"]):
            self.assertEqual(check["per_symbol"][symbol]["observed_required_depth"], depths[index])
            self.assertEqual(check["per_symbol"][symbol]["matches"], index == 0)


class Run2WarmupTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_public_trade_is_diagnosed_with_consumable_fresh_book(self):
        raw = create_raw_state()
        raw.update({field: 1 for field in REQUIRED_READY_FIELDS})
        raw.update(trade_timestamp_ms=None, trade_received_ms=None,
                   buy_volume_5s=None, sell_volume_5s=None,
                   ticker_received_ms=9000, depth_received_ms=9000, flow_updated_ms=9000)
        self.assertFalse(is_state_ready(raw))
        self.assertTrue(is_state_fresh(raw, 10000, 2000, 2000, 2000))
        streams = {"A/USDT": dict(raw_state=raw, trade_window=deque(), trade_events=deque(), tasks=[])}
        params = runner.observation_parameters(arguments(), 0)
        params["max_warmup_attempts"] = 1
        diagnostics = {}
        with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", AsyncMock()), \
                patch.object(observer, "get_stream_failure", return_value=None), \
                patch.object(observer.asyncio, "sleep", AsyncMock()), \
                patch.object(observer.time, "time", return_value=10.0), \
                patch.object(observer.time, "monotonic", side_effect=[5.0, 6.0]):
            with self.assertRaises(TimeoutError):
                await observer.observe_pair_profiles(FakeExchange(), list(streams), diagnostics=diagnostics, **params)
        row = diagnostics["A/USDT"]
        self.assertTrue(row["book_consumable"])
        self.assertEqual(set(row["missing_ready_fields"]), {
            "trade_timestamp_ms", "trade_received_ms", "buy_volume_5s", "sell_volume_5s",
        })
        self.assertEqual([row[f"{channel}_age_ms"] for channel in ("ticker", "depth", "flow")], [1000] * 3)
        self.assertEqual(row["warmup_duration_seconds"], 1.0)
        self.assertFalse(row["warmup_last_ready"])
        self.assertTrue(row["warmup_last_fresh"])

    async def test_only_failed_symbol_records_last_attempt_and_actual_elapsed_time(self):
        good, bad = create_raw_state(), create_raw_state()
        for raw in (good, bad):
            raw.update({field: 1 for field in REQUIRED_READY_FIELDS})
            raw.update(ticker_received_ms=9000, depth_received_ms=9000, flow_updated_ms=9000)
        bad.update(trade_timestamp_ms=None, trade_received_ms=None,
                   buy_volume_5s=None, sell_volume_5s=None, depth_received_ms=None,
                   flow_updated_ms=8000, _book_status=SimpleNamespace(state=BookValidity.INVALID))
        streams = {symbol: dict(raw_state=raw, trade_window=deque(), trade_events=deque(), tasks=[])
                   for symbol, raw in (("GOOD/USDT", good), ("BAD/USDT", bad))}
        before = (is_state_ready(good), is_state_ready(bad),
                  is_state_fresh(good, 11000, 2000, 2000, 2000),
                  is_state_fresh(bad, 11000, 2000, 2000, 2000))
        params = runner.observation_parameters(arguments(), 0)
        params["max_warmup_attempts"] = 2
        diagnostics = {}
        with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", AsyncMock()), \
                patch.object(observer, "get_stream_failure", return_value=None), \
                patch.object(observer.asyncio, "sleep", AsyncMock()) as sleep, \
                patch.object(observer.time, "time", side_effect=[10.0, 11.0]), \
                patch.object(observer.time, "monotonic", side_effect=[100.0, 101.75]), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "No valid pair profiles"):
                await observer.observe_pair_profiles(FakeExchange(), list(streams), diagnostics=diagnostics, **params)
        failed = diagnostics["BAD/USDT"]
        self.assertEqual(failed["status"], "WARMUP_FAILED")
        self.assertEqual(failed["warmup_attempts"], 2)
        self.assertFalse(failed["book_consumable"])
        self.assertEqual(set(failed["missing_ready_fields"]), {
            "trade_timestamp_ms", "trade_received_ms", "buy_volume_5s", "sell_volume_5s", "depth_received_ms",
        })
        self.assertEqual(failed["ticker_age_ms"], 2000)
        self.assertIsNone(failed["depth_age_ms"])
        self.assertEqual(failed["flow_age_ms"], 3000)
        self.assertEqual(failed["warmup_duration_seconds"], 1.75)
        self.assertTrue(FAILURE_FIELDS.isdisjoint(diagnostics["GOOD/USDT"]))
        self.assertEqual(sleep.await_count, 2)
        self.assertEqual(before, (True, False, True, False))
        self.assertEqual(before, (is_state_ready(good), is_state_ready(bad),
                                 is_state_fresh(good, 11000, 2000, 2000, 2000),
                                 is_state_fresh(bad, 11000, 2000, 2000, 2000)))
