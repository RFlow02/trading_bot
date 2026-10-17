"""Targeted research admission and evidence; all acquisition is replaced offline."""
import contextlib
import copy
from collections import deque
from dataclasses import asdict
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from market_data.market_files import market_observer as observer
from pair_selection.selector_files.pair_selector import select_pairs
from research import run_pair_selection as runner
from research.research_files import targeted_research as targeted
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, EXAMPLE, profile

SYMBOLS = ["IOTX/USDT", "ZK/USDT"]


def exchange_fixture():
    exchange = OfflineValidatedMexc()
    # Synthetic metadata, not a claim that these instruments are currently listed.
    for old, symbol in zip(("C/USDT", "D/USDT"), SYMBOLS):
        market = exchange.fixture_markets.pop(old)
        market.update(symbol=symbol, id=symbol.replace("/", ""), base=symbol.split("/")[0])
        exchange.fixture_markets[symbol] = market
        exchange.fixture_tickers[symbol] = exchange.fixture_tickers.pop(old)
    return exchange


class TargetedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args(["--selector-config", str(EXAMPLE),
            "--target-symbols", *SYMBOLS, "--duration-seconds", "600"])
        self.config, self.evidence = runner.load_selector_config(EXAMPLE)
        self.exchange = exchange_fixture()

    async def successful(self, exchange, symbols, diagnostics, **kwargs):
        for symbol in symbols:
            diagnostics[symbol] = dict(status="PROFILE_BUILT", warmup_status="READY",
                sample_attempts=kwargs["sample_attempts"], recorded_samples=8)
        return [profile(s) for s in symbols]

    async def run_case(self, observe=None):
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe or self.successful)) as mock:
            report = await runner.run_selection(self.args, self.config, self.evidence, [], exchange=self.exchange)
        json.dumps(runner.strict_report(report), allow_nan=False)
        self.assertEqual(self.exchange.calls[-1], "close")
        return report, mock

    async def test_explicit_pair_cohort_once_for_600_seconds_native_parameters_and_selector(self):
        self.args.prescreen_count = self.args.live_candidate_count = 1
        with patch.object(runner, "allocate", side_effect=AssertionError("allocation forbidden")), \
                patch.object(runner, "prescreen_market_making_candidates", side_effect=AssertionError("ranking forbidden")):
            report, mock = await self.run_case()
        mock.assert_awaited_once()
        self.assertEqual(mock.call_args.args[1], SYMBOLS)
        native = runner.observation_parameters(self.args, 1200)
        self.assertEqual({k: mock.call_args.kwargs[k] for k in native}, native)
        self.assertEqual(report["metadata"]["execution_mode"], targeted.TARGETED)
        self.assertEqual(report["metadata"]["status"], "COMPLETE")
        self.assertNotIn("discovery", report)
        self.assertEqual(report["prescreen_candidates"], [])
        self.assertEqual(report["selector_results"], [asdict(r) for r in select_pairs([profile(s) for s in SYMBOLS], self.config)])
        self.assertEqual(len(report["targeted_research"]["observation_windows"]), 1)
        self.assertEqual(self.exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])

    async def test_missing_instrument_is_recorded_without_replacement_and_partial_is_explicit(self):
        del self.exchange.fixture_markets[SYMBOLS[0]]
        report, mock = await self.run_case()
        self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        self.assertEqual(report["metadata"]["status"], "PARTIAL")
        self.assertEqual(report["targeted_research"]["admission"][0]["reason"], "MARKET_NOT_FOUND")
        self.assertEqual(report["targeted_research"]["outcomes"][0]["status"], "UNAVAILABLE")

    async def test_no_requested_market_does_not_fall_back_to_discovery(self):
        self.args.target_symbols = ["MISSING/USDT"]
        report, mock = await self.run_case()
        mock.assert_not_awaited()
        self.assertEqual(report["metadata"]["status"], "NO_CANDIDATES")
        self.assertEqual(report["targeted_research"]["requested_symbols"], ["MISSING/USDT"])
        self.assertEqual(report["targeted_research"]["observation_windows"], [])

    async def test_duplicate_requests_rejected_and_other_explicit_request_retained(self):
        self.args.target_symbols = [SYMBOLS[0], SYMBOLS[0], SYMBOLS[1]]
        report, mock = await self.run_case()
        self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        self.assertEqual([r["reason"] for r in report["targeted_research"]["admission"]][:2], ["DUPLICATE_REQUEST"] * 2)
        self.assertEqual(len(report["targeted_research"]["outcomes"]), 3)

    async def test_identity_is_checked_against_metadata_never_reconstructed(self):
        for field, value in (("base", None), ("symbol", "OTHER/USDT"), ("id", "WRONG"), ("quote", "BTC")):
            with self.subTest(field=field):
                self.exchange = exchange_fixture()
                self.exchange.fixture_markets[SYMBOLS[0]][field] = value
                report, mock = await self.run_case()
                self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
                self.assertEqual(report["targeted_research"]["admission"][0]["status"], "FAIL")

    async def test_alias_market_id_in_unrequested_universe_vetoes_ambiguous_identity(self):
        self.exchange.fixture_markets["ALIAS/USDT"] = dict(self.exchange.fixture_markets[SYMBOLS[0]])
        report, mock = await self.run_case()
        self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        self.assertEqual(report["targeted_research"]["admission"][0]["reason"], "MISSING_OR_INCONSISTENT_MARKET_IDENTITY")

    async def test_market_universe_gates_and_prescreen_bounds_are_not_bypassed(self):
        changes = [("active", False), ("spot", False), ("info", {"orderTypes": []}),
                   ("limits", {"cost": {"min": 999}})]
        for field, value in changes:
            with self.subTest(field=field):
                self.exchange = exchange_fixture()
                self.exchange.fixture_markets[SYMBOLS[0]][field] = value
                report, mock = await self.run_case()
                self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        for key, value in (("quoteVolume", 1), ("bid", None), ("ask", 200)):
            with self.subTest(ticker=key):
                self.exchange = exchange_fixture()
                self.exchange.fixture_tickers[SYMBOLS[0]][key] = value
                report, mock = await self.run_case()
                self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])

    async def test_api_disabled_symbol_is_not_observed(self):
        self.exchange.spotPublicGetDefaultSymbols = AsyncMock(return_value={"data": ["ZKUSDT"]})
        report, mock = await self.run_case()
        self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        self.assertEqual(report["targeted_research"]["admission"][0]["reason"], "API_UNAVAILABLE")

    async def test_st_offline_delisting_and_side_restriction_veto(self):
        for key, value in (("st", True), ("st", "true"), ("status", "3"),
                           ("status", "2"), ("isSpotTradingAllowed", False), ("tradeSideType", 2)):
            with self.subTest(key=key, value=value):
                self.exchange = exchange_fixture()
                self.exchange.fixture_markets[SYMBOLS[0]]["info"][key] = value
                report, mock = await self.run_case()
                self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
                row = report["targeted_research"]["admission"][0]
                self.assertEqual(row["reason"], "LISTING_RISK_VETO")
                self.assertEqual(row["listing_risk"]["status"], "FAIL")

    async def test_absent_listing_fields_stay_unknown_public_research_only(self):
        report, _ = await self.run_case()
        for row in report["targeted_research"]["admission"]:
            self.assertEqual(row["listing_risk"]["status"], "UNKNOWN")
            self.assertEqual(row["listing_risk"]["announced_delisting_status"], "UNKNOWN")

    async def test_history_exclusion_has_no_substitution_or_cutoff(self):
        self.args.min_market_history_days = 30
        responses = [dict(history_gate_status="AGE_UNAVAILABLE", failure_reason="offline missing"),
                     dict(history_gate_status="PASS_HISTORY_PROVEN", failure_reason=None)]
        with patch.object(targeted, "fetch_market_history_evidence", AsyncMock(side_effect=responses)) as fetch:
            report, mock = await self.run_case()
        self.assertEqual(fetch.await_count, 2)
        self.assertEqual(mock.call_args.args[1], SYMBOLS[1:])
        self.assertEqual(report["targeted_research"]["admission"][0]["reason"], "AGE_UNAVAILABLE")

    async def test_feed_failure_is_visible_no_retry_no_replacement(self):
        async def failed(exchange, symbols, diagnostics, **kwargs):
            diagnostics[symbols[0]] = dict(status="STREAM_FAILED", runtime_stream_failure_reason="fixture disconnect")
            diagnostics[symbols[1]] = dict(sample_attempts=1200, recorded_samples=8)
            return [profile(symbols[1])]
        report, mock = await self.run_case(failed)
        mock.assert_awaited_once()
        self.assertEqual(report["metadata"]["status"], "PARTIAL")
        self.assertEqual(report["targeted_research"]["outcomes"][0]["status"], "FAIL")
        self.assertEqual(report["targeted_research"]["outcomes"][0]["reason"], "fixture disconnect")

    async def test_observer_aborts_and_no_profile_returns_preserve_requested_outcomes(self):
        for result in ([], OSError("feed fixture unavailable")):
            with self.subTest(result=str(result)):
                async def unavailable(*args, **kwargs):
                    if isinstance(result, Exception):
                        raise result
                    return result
                report, mock = await self.run_case(unavailable)
                mock.assert_awaited_once()
                self.assertEqual(report["profiles"], [])
                self.assertEqual(report["selector_results"], [])
                self.assertTrue(all(r["status"] == "UNAVAILABLE" for r in report["targeted_research"]["outcomes"]))
                self.assertTrue(all(r["coverage_ratio"] is None for r in report["targeted_research"]["outcomes"]))

    async def test_unrequested_or_duplicate_profile_is_refused(self):
        for symbols in (["A/USDT"], [SYMBOLS[0], SYMBOLS[0]]):
            async def invalid(*args, **kwargs):
                return [profile(s) for s in symbols]
            report, _ = await self.run_case(invalid)
            self.assertEqual(report["metadata"]["status"], "OBSERVATION_FAILED")
            self.assertEqual(report["profiles"], [])

    async def test_early_adapter_failure_retains_request_and_errors(self):
        self.exchange.apiKey = "offline-fixture-only"
        report, mock = await self.run_case()
        mock.assert_not_awaited()
        self.assertEqual(self.exchange.calls, ["close"])
        self.assertEqual(report["metadata"]["status"], "ADAPTER_SETUP_FAILED")
        self.assertEqual(len(report["targeted_research"]["outcomes"]), 2)

    async def test_failed_ticker_acquisition_retains_prior_metadata_and_explicit_unavailability(self):
        self.exchange.fetch_tickers = AsyncMock(side_effect=OSError("offline ticker failure"))
        report, mock = await self.run_case()
        mock.assert_not_awaited()
        evidence = report["targeted_research"]
        self.assertEqual(set(evidence["raw_market_metadata"]), set(SYMBOLS))
        self.assertIn("IOTXUSDT", evidence["api_symbols"])
        self.assertTrue(all(r["reason"] == "ADMISSION_UNAVAILABLE: PRESCREEN_FAILED" for r in evidence["outcomes"]))
        self.assertIn("offline ticker failure", report["metadata"]["errors"][0])

    def test_incompatible_modes_and_invalid_targets_fail_before_acquisition(self):
        for key, value in (("prescreen_only", True), ("discovery_policy", "BALANCED_DISCOVERY_V1"),
                           ("target_symbols", []), ("target_symbols", [True]), ("target_symbols", [" ZK/USDT"])):
            args = copy.copy(self.args)
            setattr(args, key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                runner.validate_arguments(args)


class ObserverEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_feed_failure_retains_partial_buffers_without_fabricating_post_fill(self):
        exchange = exchange_fixture()
        streams = {s: dict(raw_state={"step": 0}, trade_window=deque(), trade_events=deque(), tasks=[]) for s in SYMBOLS}
        def state(symbol, raw_state, local_timestamp_ms):
            raw_state["step"] += 1
            if raw_state["step"] == 4:
                raise OSError("synthetic feed interrupted")
            return SimpleNamespace(symbol=symbol, timestamp=raw_state["step"] * .5)
        def record(buffer, state):
            buffer["mid_samples"].append((state.timestamp, 100.0))
        samples, diagnostics, stop = {}, {}, AsyncMock()
        args = runner.parser().parse_args(["--selector-config", str(EXAMPLE)])
        with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", stop), \
                patch.object(observer.asyncio, "sleep", AsyncMock()), \
                patch.object(observer, "is_state_ready", return_value=True), \
                patch.object(observer, "is_state_fresh", return_value=True), \
                patch.object(observer, "build_market_state", side_effect=state), \
                patch.object(observer, "record_market_state", side_effect=record), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(OSError, "synthetic feed interrupted"):
            await observer.observe_pair_profiles(exchange, SYMBOLS, diagnostics=diagnostics, sample_evidence=samples,
                                                 **runner.observation_parameters(args, 6))
        stop.assert_awaited_once()
        for symbol in SYMBOLS:
            self.assertEqual(len(samples[symbol]["observation_buffer"]["mid_samples"]), 3)
            self.assertEqual(samples[symbol]["post_fill_status"], "UNAVAILABLE")
            self.assertIsNone(samples[symbol]["post_fill_move_samples"])
        await exchange.close()

    async def test_real_observer_profiles_and_samples_unchanged_when_capture_enabled(self):
        outputs = []
        for capture in (False, True):
            exchange = exchange_fixture()
            args = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--target-symbols", *SYMBOLS,
                                              "--duration-seconds", "6"])
            config, evidence = runner.load_selector_config(EXAMPLE)
            streams = {s: dict(raw_state={"symbol": s, "step": 0}, trade_window=deque(),
                               trade_events=deque(), tasks=[]) for s in SYMBOLS}
            def state(symbol, raw_state, local_timestamp_ms):
                raw_state["step"] += 1
                timestamp = raw_state["step"] * .5
                mid = 100 + timestamp * .01
                for side in ("buy", "sell"):
                    streams[symbol]["trade_events"].append((int(timestamp*1000), int(timestamp*1000), side, 1, mid, mid))
                return SimpleNamespace(symbol=symbol, timestamp=timestamp, mid=mid)
            def record(buffer, state):
                if buffer["window_start"] is None:
                    buffer["window_start"] = state.timestamp
                buffer["window_end"] = state.timestamp
                for key, value in (("mid_samples", state.mid), ("spread_samples", 5),
                                   ("bid_depth_samples", 2000), ("ask_depth_samples", 2000)):
                    buffer[key].append((state.timestamp, value))
            stop = AsyncMock()
            samples, diagnostics = {}, {}
            with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                    patch.object(observer, "stop_market_streams", stop), \
                    patch.object(observer.asyncio, "sleep", AsyncMock()), \
                    patch.object(observer, "is_state_ready", return_value=True), \
                    patch.object(observer, "is_state_fresh", return_value=True), \
                    patch.object(observer, "build_market_state", side_effect=state), \
                    patch.object(observer, "record_market_state", side_effect=record), \
                    patch.object(observer, "run_directional_validation", return_value=None), \
                    patch.object(observer, "format_directional_validation", return_value=""), \
                    contextlib.redirect_stdout(io.StringIO()):
                profiles = await observer.observe_pair_profiles(exchange, SYMBOLS, diagnostics=diagnostics,
                    **({"sample_evidence": samples} if capture else {}), **runner.observation_parameters(args, 12))
            outputs.append([asdict(p) for p in profiles])
            stop.assert_awaited_once()
            if capture:
                for symbol in SYMBOLS:
                    raw = samples[symbol]
                    self.assertEqual(len(raw["observation_buffer"]["mid_samples"]), 12)
                    self.assertEqual(raw["post_fill_status"], "AVAILABLE")
                    self.assertGreater(len(raw["post_fill_move_samples"]["BID"][1.0]), 3)
                    self.assertEqual(raw["post_fill_move_samples"]["BID"][1.0], raw["markout_samples"]["BID"][1.0])
            await exchange.close()
        self.assertEqual(outputs[0], outputs[1])
