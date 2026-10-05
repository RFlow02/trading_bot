"""Deterministic orchestration evidence: real universe/selector, no network/orders."""
from collections import deque
import contextlib
from dataclasses import asdict, replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import ccxt.pro

from market_data.market_files import market_observer as observer
from market_data.market_files.book_integrity import RecoveryPolicy
from market_data.market_files.validated_mexc import ValidatedMexc, SOURCE_PINS
from market_data.market_tests.test_market_tick_size import FakeExchange
from pair_selection.selector_files.pair_selector import build_pair_profile, select_pairs
from research import run_pair_selection as runner

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"


def profile(symbol):
    times = list(range(8))
    post_fill = {side: {1.0: {"count": 5, "median_markout_bps": -0.5, "negative_ratio": 0.5}}
                 for side in ("BID", "ASK")}
    return build_pair_profile(
        symbol=symbol, window_start=0.0, window_end=7.0,
        spread_samples=list(zip(times, [5, 6, 7, 8, 7, 6, 5, 6])),
        bid_depth_samples=list(zip(times, [2000, 1800, 2100, 1900, 2200, 1900, 2300, 2000])),
        ask_depth_samples=list(zip(times, [1900, 1800, 2000, 1900, 2100, 1900, 2200, 2000])),
        returns=[1, -1, 1, -1, 1, -1, 1], volatilities=[1, 1.2, 1.1],
        spread_threshold_bps=1, order_notional=10, max_depth_participation_ratio=0.01,
        volatility_thresholds_bps=[0.5, 1, 2], volatility_horizon_seconds=1,
        volatility_window_size=5, max_gap_seconds=1, post_fill_move_profile=post_fill,
    )


class OfflineValidatedMexc(ValidatedMexc):
    """Real validated/pinned constructor; allow only the three public REST calls."""
    def __init__(self):
        super().__init__()
        self.calls = []
        self.fixture_markets = {
            symbol: {"symbol": symbol, "id": symbol.replace("/", ""), "quote": "USDT",
                     "spot": True, "active": True, "info": {"orderTypes": ["LIMIT_MAKER"]},
                     "limits": {"cost": {"min": 1}}, "precision": {"price": 0.01}}
            for symbol in ("A/USDT", "B/USDT", "C/USDT", "D/USDT")
        }
        self.fixture_tickers = {
            symbol: {"bid": 100 - spread / 200, "ask": 100 + spread / 200, "quoteVolume": volume}
            for symbol, spread, volume in (
                ("A/USDT", 8, 50000), ("B/USDT", 8, 50000),
                ("C/USDT", 6, 60000), ("D/USDT", 5, 70000))
        }

    async def load_markets(self):
        self.calls.append("load_markets")
        self.markets = self.fixture_markets
        return self.fixture_markets

    async def spotPublicGetDefaultSymbols(self):
        self.calls.append("public_default_symbols")
        return {"data": [market["id"] for market in self.fixture_markets.values()]}

    async def fetch_tickers(self):
        self.calls.append("fetch_tickers")
        return self.fixture_tickers

    async def close(self):
        self.calls.append("close")

    async def create_order(self, *args, **kwargs):
        raise AssertionError("order API must never be invoked")

    async def fetch_balance(self, *args, **kwargs):
        raise AssertionError("private API must never be invoked")


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args(["--selector-config", str(EXAMPLE),
                                              "--live-candidate-count", "2"])
        self.config, self.evidence = runner.load_selector_config(EXAMPLE)

    async def run_case(self, exchange=None, observe=None):
        exchange = exchange if exchange is not None else OfflineValidatedMexc()

        async def successful(exchange, symbols, diagnostics, **kwargs):
            result = [profile(symbol) for symbol in symbols]
            for item in result:
                diagnostics[item.symbol] = {
                    "status": "PROFILE_BUILT", "warmup_status": "READY",
                    "warmup_failure_reason": None, "runtime_stream_failure_reason": None,
                    "profile_construction_status": "BUILT", "profile_construction_failure_reason": None,
                    "sample_attempts": kwargs["sample_attempts"], "recorded_samples": 8,
                    "skipped_not_ready": 0, "skipped_not_fresh": 0, "coverage_ratio": item.coverage_ratio,
                }
            return result

        mock = AsyncMock(side_effect=observe or successful)
        with patch.object(runner, "observe_pair_profiles", mock), \
                patch.object(runner, "git_head", return_value="fixture-head"), \
                patch.object(runner, "utc_now", side_effect=["start-utc", "end-utc"]), \
                patch.object(runner, "monotonic", side_effect=[10.0, 12.0]):
            result = await runner.run_selection(self.args, self.config, self.evidence,
                                                ["--selector-config", str(EXAMPLE)], exchange=exchange)
        return result, exchange, mock

    async def test_existing_flow_calls_observer_then_real_selector(self):
        result, exchange, mock = await self.run_case()
        self.assertEqual(exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])
        self.assertEqual(mock.call_args.args[1], ["A/USDT", "B/USDT"])
        kwargs = mock.call_args.kwargs
        self.assertEqual(kwargs["sample_attempts"], 1800)
        self.assertEqual(kwargs["max_ticker_age_ms"], 2000)
        self.assertEqual(kwargs["max_flow_age_ms"], 2000)
        self.assertEqual(kwargs["max_depth_age_ms"], 2000)
        self.assertEqual(kwargs["volatility_window_size"], 5)
        self.assertEqual(result["selector_results"],
                         [asdict(row) for row in select_pairs([profile("A/USDT"), profile("B/USDT")], self.config)])

    async def test_full_pipeline_uses_real_observer_metrics_profiles_and_selector(self):
        exchange = OfflineValidatedMexc()
        self.args.duration_seconds = 6
        streams = {symbol: dict(raw_state={"symbol": symbol, "step": 0}, trade_window=deque(),
                                trade_events=deque(), tasks=[])
                   for symbol in ("A/USDT", "B/USDT")}

        def sampled_state(symbol, raw_state, local_timestamp_ms):
            raw_state["step"] += 1
            timestamp = raw_state["step"] * 0.5
            mid = 100 + timestamp * 0.01
            for side in ("buy", "sell"):
                streams[symbol]["trade_events"].append((int(timestamp * 1000), int(timestamp * 1000), side, 1, mid, mid))
            return SimpleNamespace(symbol=symbol, timestamp=timestamp, mid=mid)

        def record_sample(buffer, state):
            buffer["window_start"] = buffer["window_start"] or state.timestamp
            buffer["window_end"] = state.timestamp
            depth = 2000 + (100 if int(state.timestamp * 2) % 2 else -100)
            for name, value in (("mid_samples", state.mid), ("spread_samples", 5),
                                ("bid_depth_samples", depth), ("ask_depth_samples", depth)):
                buffer[name].append((state.timestamp, value))

        with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", AsyncMock()), \
                patch.object(observer.asyncio, "sleep", AsyncMock()), \
                patch.object(observer, "is_state_ready", return_value=True), \
                patch.object(observer, "is_state_fresh", return_value=True), \
                patch.object(observer, "build_market_state", side_effect=sampled_state), \
                patch.object(observer, "record_market_state", side_effect=record_sample), \
                patch.object(observer, "run_directional_validation", return_value=None), \
                patch.object(observer, "format_directional_validation", return_value=""), \
                contextlib.redirect_stdout(io.StringIO()):
            result = await runner.run_selection(self.args, self.config, self.evidence, [], exchange=exchange)
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])
        self.assertEqual(result["pipeline_counts"]["selector_rankable_count"], 2, result["selector_results"])
        self.assertEqual(exchange.calls.count("load_markets"), 2)
        self.assertEqual(result["observation_diagnostics"]["A/USDT"]["recorded_samples"], 12)
        self.assertGreater(result["profiles"][0]["return_count"], 0)
        self.assertGreater(result["profiles"][0]["post_fill_move_profile"]["BID"][1.0]["count"], 3)

    async def test_stock_mexc_is_rejected_before_rest_or_observation(self):
        exchange = ccxt.pro.mexc()
        exchange.load_markets = AsyncMock(side_effect=AssertionError("stock REST must not run"))
        result, _, mock = await self.run_case(exchange)
        self.assertEqual(result["metadata"]["status"], "ADAPTER_SETUP_FAILED")
        self.assertIn("stock MEXC is rejected", result["metadata"]["errors"][0])
        exchange.load_markets.assert_not_awaited()
        mock.assert_not_awaited()

    async def test_validated_mock_is_accepted_public_without_credentials(self):
        result, exchange, _ = await self.run_case()
        self.assertEqual(result["metadata"]["status"], "COMPLETE")
        self.assertEqual(exchange.options["defaultType"], "spot")
        self.assertTrue(all(not getattr(exchange, key, None) for key in ("apiKey", "secret", "password", "uid")))
        self.assertEqual(exchange.book_supervisor.book_policy, RecoveryPolicy.FAIL_STOP)

    async def test_credentials_are_rejected_before_public_calls(self):
        exchange = OfflineValidatedMexc()
        exchange.apiKey = "offline-fixture"
        result, _, mock = await self.run_case(exchange)
        self.assertEqual(result["metadata"]["status"], "ADAPTER_SETUP_FAILED")
        self.assertNotIn("offline-fixture", json.dumps(result))
        self.assertEqual(exchange.calls, ["close"])
        mock.assert_not_awaited()

    async def test_recovery_policy_cannot_be_silently_changed(self):
        exchange = OfflineValidatedMexc()
        exchange.book_supervisor.book_policy = RecoveryPolicy.SYMBOL_INVALIDATE_RESEED
        result, _, _ = await self.run_case(exchange)
        self.assertEqual(result["metadata"]["status"], "ADAPTER_SETUP_FAILED")
        self.assertIn("FAIL_STOP", result["metadata"]["errors"][0])

    async def test_full_prescreen_and_live_cutoff_remain_visible(self):
        result, _, _ = await self.run_case()
        rows = result["prescreen_candidates"]
        self.assertEqual([row["symbol"] for row in rows], ["A/USDT", "B/USDT", "C/USDT", "D/USDT"])
        self.assertEqual([row["prescreen_rank"] for row in rows], [1, 2, 3, 4])
        self.assertEqual([row["selected_for_live_observation"] for row in rows], [True, True, False, False])
        self.assertEqual(rows[2]["status"], "PRESCREENED_NOT_OBSERVED")
        self.assertEqual(rows[2]["exclusion_reason"], "live_candidate_count cutoff")

    async def test_prescreen_count_does_not_discard_full_evidence(self):
        self.args.prescreen_count = 2
        result, _, _ = await self.run_case()
        self.assertEqual(len(result["prescreen_candidates"]), 4)
        self.assertEqual(result["prescreen_candidates"][2]["exclusion_reason"], "prescreen_count cutoff")

    async def test_crossed_and_invalid_tickers_do_not_enter_shortlist(self):
        exchange = OfflineValidatedMexc()
        exchange.fixture_tickers["A/USDT"]["ask"] = 99
        exchange.fixture_tickers["B/USDT"]["bid"] = float("nan")
        result, _, _ = await self.run_case(exchange)
        self.assertEqual(result["live_observation_symbols"], ["C/USDT", "D/USDT"])
        self.assertEqual(result["pipeline_counts"]["budget_compatible_markets"], 2)

    async def test_counts_and_profiles_are_internally_consistent(self):
        result, _, _ = await self.run_case()
        counts = result["pipeline_counts"]
        for name in ("total_markets", "spot_usdt_markets", "active_spot_usdt_markets",
                     "api_enabled_spot_usdt", "limit_maker_supported", "eligible_markets",
                     "budget_compatible_markets", "prescreen_candidate_count"):
            self.assertEqual(counts[name], 4)
        for name in ("live_observation_candidate_count", "profiles_produced",
                     "selector_eligible_count", "selector_rankable_count"):
            self.assertEqual(counts[name], 2)
        self.assertEqual(len(result["profiles"]), len(result["selector_results"]))

    async def test_unavailable_candidate_count_is_explicit(self):
        self.args.live_candidate_count = 5
        result, _, _ = await self.run_case()
        self.assertEqual(result["pipeline_counts"]["live_observation_candidate_count"], 4)
        self.assertIn("only 4", result["configuration"]["live_count_availability"])

    async def test_no_candidates_does_not_observe_but_closes_and_records_time(self):
        self.args.min_quote_volume = 1e9
        result, exchange, mock = await self.run_case()
        self.assertEqual(result["metadata"]["status"], "NO_CANDIDATES")
        self.assertEqual(result["metadata"]["utc_end"], "end-utc")
        self.assertEqual(exchange.calls[-1], "close")
        mock.assert_not_awaited()

    async def test_warmup_failure_visible_without_fabricated_selection(self):
        async def fail(exchange, symbols, diagnostics, **kwargs):
            for symbol in symbols:
                diagnostics[symbol] = dict(status="WARMUP_FAILED", warmup_status="FAILED",
                                           warmup_failure_reason="fixture not ready",
                                           profile_construction_failure_reason="warm-up failed")
            raise TimeoutError("No pair completed the warm-up in time.")
        result, _, _ = await self.run_case(observe=fail)
        self.assertEqual(len(result["observation_diagnostics"]), 2)
        self.assertEqual(result["selector_results"], [])
        self.assertEqual(result["observation_diagnostics"]["A/USDT"]["status"], "WARMUP_FAILED")

    async def test_runtime_failure_and_missing_profile_visible(self):
        async def partial(exchange, symbols, diagnostics, **kwargs):
            diagnostics[symbols[1]] = dict(status="STREAM_FAILED", runtime_stream_failure_reason="native book gap",
                                         profile_construction_failure_reason="runtime stream failed")
            return [profile(symbols[0])]
        result, _, _ = await self.run_case(observe=partial)
        self.assertEqual(result["metadata"]["status"], "PARTIAL")
        self.assertEqual(result["observation_diagnostics"]["B/USDT"]["status"], "STREAM_FAILED")
        self.assertEqual([row["symbol"] for row in result["selector_results"]], ["A/USDT"])

    async def test_unexplained_missing_profile_is_labeled_unavailable(self):
        async def partial(exchange, symbols, diagnostics, **kwargs):
            return [profile(symbols[0])]
        result, _, _ = await self.run_case(observe=partial)
        row = result["observation_diagnostics"]["B/USDT"]
        self.assertEqual(row["status"], "PROFILE_BUILD_FAILED")
        self.assertIn("no profile", row["profile_construction_failure_reason"])

    async def test_existing_selector_rejection_and_unrankable_preserved(self):
        profiles = [replace(profile("A/USDT"), spread_mean_bps=-1),
                    replace(profile("B/USDT"), two_sided_replenishment_ratio=None)]
        async def selected(exchange, symbols, diagnostics, **kwargs):
            return profiles
        result, _, _ = await self.run_case(observe=selected)
        rows = {row["symbol"]: row for row in result["selector_results"]}
        self.assertFalse(rows["A/USDT"]["eligible"])
        self.assertEqual(rows["A/USDT"]["gate_results"]["spread_mean_bps"]["status"], "FAIL")
        self.assertTrue(rows["B/USDT"]["eligible"])
        self.assertFalse(rows["B/USDT"]["rankable"])
        self.assertIn("two_sided_replenishment_ratio", rows["B/USDT"]["missing_ranking_features"])
        self.assertEqual(result["observation_diagnostics"]["B/USDT"]["status"], "SELECTOR_UNRANKABLE")
        self.assertEqual(result["observation_diagnostics"]["A/USDT"]["status"], "SELECTOR_REJECTED")

    async def test_order_is_deterministic_with_ties_and_reversed_metadata(self):
        first, _, _ = await self.run_case()
        exchange = OfflineValidatedMexc()
        exchange.fixture_markets = dict(reversed(list(exchange.fixture_markets.items())))
        second, _, _ = await self.run_case(exchange)
        self.assertEqual(first["selector_results"], second["selector_results"])
        self.assertEqual(first["prescreen_candidates"], second["prescreen_candidates"])

    async def test_provenance_and_relative_semantics_are_explicit(self):
        result, _, _ = await self.run_case()
        meta = result["metadata"]
        self.assertEqual(meta["format"], runner.FORMAT)
        self.assertEqual(meta["git_head"], "fixture-head")
        self.assertEqual((meta["utc_start"], meta["utc_end"], meta["elapsed_wall_seconds"]), ("start-utc", "end-utc", 2.0))
        self.assertEqual(meta["cli_args"], ["--selector-config", str(EXAMPLE)])
        self.assertEqual(meta["validated_mexc"]["source_pins"], SOURCE_PINS)
        self.assertEqual(meta["score_meaning"], runner.SCORE_MEANING)
        self.assertIn("expected P&L", meta["scores_do_not_measure"])
        config = result["configuration"]["selector_config"]
        self.assertEqual(config["sha256"], hashlib.sha256(EXAMPLE.read_bytes()).hexdigest())
        self.assertEqual(config["contents"], asdict(self.config))
        json.dumps(runner.strict_report(result), allow_nan=False)

    async def test_terminal_shows_cutoffs_failures_gates_and_absolute_features(self):
        async def selected(exchange, symbols, diagnostics, **kwargs):
            diagnostics[symbols[1]] = dict(status="NO_USABLE_SAMPLES", profile_construction_failure_reason="no usable market samples")
            return [replace(profile(symbols[0]), spread_mean_bps=-1)]
        result, _, _ = await self.run_case(observe=selected)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            runner.print_summary(result)
        text = output.getvalue()
        for expected in ("D/USDT", "NO_USABLE_SAMPLES", "no usable market samples",
                         "spread_mean_bps: FAIL", "absolute features", runner.SCORE_MEANING):
            self.assertIn(expected, text)


class ConfigAndCliTests(unittest.TestCase):
    def test_config_required_before_any_adapter_is_created(self):
        with patch.object(runner, "ValidatedMexc") as factory, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                runner.main([])
        self.assertEqual(error.exception.code, 2)
        factory.assert_not_called()

    def test_duration_rounds_up_without_rewriting_observer_contract(self):
        args = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--duration-seconds", "1.1"])
        self.assertEqual(runner.validate_arguments(args), 3)
        self.assertEqual(runner.observation_parameters(args, 3)["sample_attempts"], 3)

    def test_invalid_cli_values_fail_visibly(self):
        args = runner.parser().parse_args(["--selector-config", str(EXAMPLE)])
        for key, value in (("duration_seconds", 0), ("sample_interval_seconds", float("nan")),
                           ("budget", -1), ("live_candidate_count", 11), ("prescreen_count", 0)):
            bad = SimpleNamespace(**vars(args))
            setattr(bad, key, value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                runner.validate_arguments(bad)

    def test_exact_config_fields_and_strict_numbers(self):
        config, _ = runner.load_selector_config(EXAMPLE)
        variants = [dict(asdict(config), extra=1), {"min_window_duration": 1},
                    dict(asdict(config), min_coverage_ratio=float("nan")),
                    dict(asdict(config), min_markout_samples_per_side=3.5),
                    dict(asdict(config), min_window_duration=True)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for data in variants:
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.subTest(data=data), self.assertRaises(ValueError):
                    runner.load_selector_config(path)
            path.write_text('{"min_window_duration": 1, "min_window_duration": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                runner.load_selector_config(path)

    def test_nonfinite_export_labels_unavailable_without_mutating_inputs(self):
        original = {"metadata": {}, "value": float("inf"), "nested": [float("nan")]}
        exported = runner.strict_report(original)
        self.assertIsNone(exported["value"])
        self.assertEqual(exported["nested"], [None])
        self.assertEqual(len(exported["metadata"]["nonfinite_observations_exported_as_unavailable"]), 2)
        self.assertTrue(original["value"] > 0)
        json.dumps(exported, allow_nan=False)

    def test_main_writes_complete_strict_json_and_exit_status(self):
        report = {"metadata": {"status": "OBSERVATION_FAILED"}, "value": float("nan")}
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(runner, "run_selection", AsyncMock(return_value=report)), \
                patch.object(runner, "print_summary"), contextlib.redirect_stdout(io.StringIO()):
            path = Path(directory) / "nested/session.json"
            exit_code = runner.main(["--selector-config", str(EXAMPLE), "--output", str(path)])
            self.assertEqual(exit_code, 1)
            self.assertIsNone(json.loads(path.read_text(encoding="utf-8"))["value"])


class ObserverDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def observe_case(self, *, ready=None, fresh=None, record=True, returns=None,
                           volatilities=None, builder_error=None, failure=None, diagnostics=True):
        symbols = ["A/USDT"]
        streams = {symbol: dict(raw_state={"symbol": symbol}, trade_window=deque(), trade_events=deque(), tasks=[])
                   for symbol in symbols}
        args = runner.parser().parse_args(["--selector-config", str(EXAMPLE)])
        params = runner.observation_parameters(args, 8)
        params["max_warmup_attempts"] = 1
        collector = {} if diagnostics else None

        def record_sample(buffer, state):
            if not record:
                return
            timestamp = len(buffer["mid_samples"]) + 1.0
            buffer["window_start"] = buffer["window_start"] or timestamp
            buffer["window_end"] = timestamp
            for name, value in (("mid_samples", 100 + timestamp * 0.01), ("spread_samples", 5),
                                ("bid_depth_samples", 2000 + timestamp), ("ask_depth_samples", 2000 + timestamp)):
                buffer[name].append((timestamp, value))

        with contextlib.ExitStack() as stack:
            for name, mock in (
                ("start_market_streams", AsyncMock(return_value=streams)),
                ("stop_market_streams", AsyncMock()),
                ("is_state_ready", unittest.mock.Mock(side_effect=ready) if ready else unittest.mock.Mock(return_value=True)),
                ("is_state_fresh", unittest.mock.Mock(side_effect=fresh) if fresh else unittest.mock.Mock(return_value=True)),
                ("get_stream_failure", unittest.mock.Mock(side_effect=failure) if failure else unittest.mock.Mock(return_value=None)),
                ("build_market_state", unittest.mock.Mock(return_value=SimpleNamespace(symbol="A/USDT"))),
                ("record_market_state", unittest.mock.Mock(side_effect=record_sample)),
                ("run_directional_validation", unittest.mock.Mock(return_value=None)),
                ("format_directional_validation", unittest.mock.Mock(return_value="")),
            ):
                stack.enter_context(patch.object(observer, name, mock))
            stack.enter_context(patch.object(observer.asyncio, "sleep", AsyncMock()))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            if returns is not None:
                stack.enter_context(patch.object(observer, "fixed_horizon_returns", return_value=returns))
            if volatilities is not None:
                stack.enter_context(patch.object(observer, "rolling_volatility", return_value=volatilities))
            if builder_error:
                stack.enter_context(patch.object(observer, "build_pair_profile", side_effect=builder_error))
            try:
                profiles = await observer.observe_pair_profiles(FakeExchange(), symbols, diagnostics=collector, **params)
                return profiles, collector, None
            except Exception as error:
                return None, collector, error

    async def test_diagnostics_none_preserves_real_profiles_and_errors(self):
        plain, _, error = await self.observe_case(diagnostics=False)
        measured, _, measured_error = await self.observe_case()
        self.assertIsNone(error)
        self.assertIsNone(measured_error)
        self.assertEqual(plain, measured)
        for diagnostics in (False, True):
            _, _, error = await self.observe_case(record=False, diagnostics=diagnostics)
            self.assertIsInstance(error, ValueError)
            self.assertEqual(str(error), "No valid pair profiles could be built.")

    async def test_record_counts_and_coverage_from_real_profile(self):
        profiles, diagnostics, error = await self.observe_case()
        self.assertIsNone(error)
        row = diagnostics["A/USDT"]
        self.assertEqual((row["warmup_attempts"], row["sample_attempts"], row["recorded_samples"]), (1, 8, 8))
        self.assertEqual(row["profile_construction_status"], "BUILT")
        self.assertEqual(row["coverage_ratio"], profiles[0].coverage_ratio)

    async def test_readiness_and_freshness_skips_are_measured(self):
        _, diagnostics, _ = await self.observe_case(ready=[True, False, True, True, True, True, True, True, True],
                                                   fresh=[True, False, False, True, True, True, True, True, True])
        row = diagnostics["A/USDT"]
        self.assertEqual(row["sample_attempts"], 8)
        self.assertEqual(row["skipped_not_ready"], 1)
        self.assertEqual(row["skipped_not_fresh"], 2)
        self.assertEqual(row["recorded_samples"], 6)

    async def test_actual_warmup_failure_reason_and_zero_sampling(self):
        _, diagnostics, error = await self.observe_case(ready=[False], fresh=[True])
        self.assertIsInstance(error, TimeoutError)
        row = diagnostics["A/USDT"]
        self.assertEqual(row["status"], "WARMUP_FAILED")
        self.assertEqual(row["sample_attempts"], 0)
        self.assertFalse(row["warmup_last_ready"])
        self.assertIsNotNone(row["warmup_failure_reason"])

    async def test_actual_runtime_failure_is_preserved(self):
        _, diagnostics, error = await self.observe_case(failure=lambda stream: "native continuity gap")
        self.assertIsInstance(error, ValueError)
        row = diagnostics["A/USDT"]
        self.assertEqual(row["status"], "STREAM_FAILED")
        self.assertEqual(row["runtime_stream_failure_reason"], "native continuity gap")

    async def test_zero_samples_rejected_record_is_visible(self):
        _, diagnostics, _ = await self.observe_case(record=False)
        row = diagnostics["A/USDT"]
        self.assertEqual(row["status"], "NO_USABLE_SAMPLES")
        self.assertEqual(row["skipped_record_rejected"], 8)
        self.assertIsNone(row["coverage_ratio"])

    async def test_missing_returns_or_volatility_and_profile_exception_visible(self):
        cases = [(dict(returns=[]), "no valid fixed-horizon returns"),
                 (dict(volatilities=[]), "no rolling volatility values"),
                 (dict(builder_error=ValueError("fixture build failure")), "fixture build failure")]
        for kwargs, reason in cases:
            _, diagnostics, error = await self.observe_case(**kwargs)
            with self.subTest(reason=reason):
                self.assertIsNotNone(error)
                self.assertEqual(diagnostics["A/USDT"]["status"], "PROFILE_BUILD_FAILED")
                self.assertIn(reason, diagnostics["A/USDT"]["profile_construction_failure_reason"])


if __name__ == "__main__":
    unittest.main()
