"""Direct discovery, exposure audit and plan-first boundaries; no public network."""

from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import timedelta
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from research import discovery_manager as manager, run_pair_selection as runner
from research.research_files import discovery_input_export as exporter
from research.research_files.discovery_state import atomic_write, campaign, counters, replay, stamp
from research.research_tests import test_discovery_manager as fixtures
from research.research_tests import test_pair_selection_runner as runner_fixtures

NOW, SYMBOL = fixtures.NOW, fixtures.SYMBOL


class PrescreenOnlyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args([
            "--selector-config", str(runner_fixtures.EXAMPLE), "--prescreen-only",
            "--prescreen-count", "1", "--live-candidate-count", "1"])
        self.config, self.evidence = runner.load_selector_config(runner_fixtures.EXAMPLE)
        self.exchange = runner_fixtures.OfflineValidatedMexc()
        for symbol, market in self.exchange.fixture_markets.items():
            market["base"] = symbol.split("/")[0]

    async def run_prescreen(self):
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=AssertionError("observer forbidden"))) as observe, \
                patch.object(runner, "select_pairs", side_effect=AssertionError("selector forbidden")) as select, \
                patch.object(runner, "fetch_market_history_evidence", AsyncMock(side_effect=AssertionError("history forbidden"))) as history, \
                patch.object(runner, "filter_gate0", wraps=runner.filter_gate0) as gate, \
                patch.object(runner, "filter_budget_compatible", wraps=runner.filter_budget_compatible) as budget, \
                patch.object(runner, "prescreen_market_making_candidates", wraps=runner.prescreen_market_making_candidates) as economic, \
                patch.object(runner, "git_head", return_value="fixture"), \
                patch.object(runner, "utc_now", side_effect=[stamp(NOW), stamp(NOW + timedelta(seconds=1))]):
            report = await runner.run_selection(self.args, self.config, self.evidence, ["--prescreen-only"], exchange=self.exchange)
            observe.assert_not_called()
            select.assert_not_called()
            history.assert_not_called()
            gate.assert_called_once()
            budget.assert_called_once()
            economic.assert_called_once()
        return report

    async def test_public_acquisition_filters_and_cleanup_without_live_calls(self):
        report = await self.run_prescreen()
        self.assertEqual(self.exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])
        self.assertEqual(report["pipeline_counts"]["eligible_markets"], 4)
        self.assertEqual(report["pipeline_counts"]["budget_compatible_markets"], 4)

    async def test_full_ordered_cohort_ignores_both_top_n_limits(self):
        report = await self.run_prescreen()
        self.assertEqual([r["symbol"] for r in report["prescreen_candidates"]], ["A/USDT", "B/USDT", "C/USDT", "D/USDT"])
        self.assertEqual([r["prescreen_rank"] for r in report["prescreen_candidates"]], [1, 2, 3, 4])
        self.assertEqual(report["pipeline_counts"]["prescreen_candidate_count"], 4)
        self.assertTrue(all(not r["selected_for_live_observation"] for r in report["prescreen_candidates"]))

    async def test_no_profiles_diagnostics_or_sampling_attempts_and_success(self):
        report = await self.run_prescreen()
        self.assertEqual(report["metadata"]["status"], "PRESCREEN_COMPLETE")
        self.assertEqual(report["metadata"]["execution_mode"], "PRESCREEN_ONLY")
        self.assertEqual(report["metadata"]["format"], "pair_selector_live_runner_v1")
        for field in ("live_observation_symbols", "profiles", "selector_results"):
            self.assertEqual(report[field], [])
        self.assertEqual(report["observation_diagnostics"], {})
        for field in ("live_observation_candidate_count", "profiles_produced", "selector_eligible_count", "selector_rankable_count"):
            self.assertEqual(report["pipeline_counts"][field], 0)
        self.assertEqual(report["configuration"]["derived_sample_attempts"], 0)

    async def test_history_option_does_not_trigger_history_in_cheap_mode(self):
        self.args.min_market_history_days = 30
        report = await self.run_prescreen()
        self.assertEqual(report["configuration"]["market_history"]["status"], "NOT_APPLICABLE_PRESCREEN_ONLY")
        self.assertEqual(report["pipeline_counts"]["history_candidates_checked"], 0)

    async def test_real_gate_budget_and_economic_rejections(self):
        self.exchange.fixture_markets["A/USDT"]["active"] = False
        self.exchange.fixture_markets["B/USDT"]["limits"]["cost"]["min"] = 11
        self.exchange.fixture_tickers["C/USDT"]["quoteVolume"] = 1
        report = await self.run_prescreen()
        self.assertEqual(report["pipeline_counts"]["eligible_markets"], 3)
        self.assertEqual(report["pipeline_counts"]["budget_compatible_markets"], 2)
        self.assertEqual([r["symbol"] for r in report["prescreen_candidates"]], ["D/USDT"])

    async def test_empty_prescreen_is_successful_and_closed(self):
        self.args.min_quote_volume = 1e10
        report = await self.run_prescreen()
        self.assertEqual(report["prescreen_candidates"], [])
        self.assertEqual(report["metadata"]["status"], "PRESCREEN_COMPLETE")
        self.assertEqual(self.exchange.calls[-1], "close")

    async def test_saved_artifact_is_consumed_by_manager_and_history_exporter(self):
        report = await self.run_prescreen()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            prescreen, universe = root / "prescreen.json", root / "universe.json"
            atomic_write(prescreen, runner.strict_report(report))
            atomic_write(universe, {"generated_at_utc": stamp(NOW), "source_id": "fixture", "api_symbols": [],
                                   "markets": self.exchange.fixture_markets})
            rows, _, count = manager.prescreen_artifact(prescreen)
            self.assertEqual(count, 4)
            markets, _ = exporter.history_inputs(universe, prescreen=prescreen)
            self.assertEqual(list(markets), [r["symbol"] for r in rows])

    async def test_cleanup_failure_is_not_claimed_as_success(self):
        self.exchange.close = AsyncMock(side_effect=OSError("close failed"))
        report = await self.run_prescreen()
        self.assertEqual(report["metadata"]["status"], "CLEANUP_FAILED")

    async def test_acquisition_failure_closes_adapter_without_live_state(self):
        self.exchange.fetch_tickers = AsyncMock(side_effect=OSError("public snapshot failed"))
        report = await self.run_prescreen_failure()
        self.assertEqual(report["metadata"]["status"], "PRESCREEN_FAILED")
        self.assertEqual(report["live_observation_symbols"], [])
        self.assertEqual(report["observation_diagnostics"], {})
        self.assertEqual(self.exchange.calls[-1], "close")

    async def run_prescreen_failure(self):
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=AssertionError("no observer"))), \
                patch.object(runner, "select_pairs", side_effect=AssertionError("no selector")):
            return await runner.run_selection(self.args, self.config, self.evidence, [], exchange=self.exchange)

    def test_cli_defaults_and_frozen_operational_parameters(self):
        default = runner.parser().parse_args(["--selector-config", str(runner_fixtures.EXAMPLE)])
        self.assertFalse(default.prescreen_only)
        self.assertEqual((default.budget, default.min_quote_volume, default.min_spread_bps, default.max_spread_bps,
                          default.max_depth_participation_ratio), (10, 20000, 3, 100, .01))
        configured = runner.parser().parse_args(["--selector-config", str(runner_fixtures.EXAMPLE), "--prescreen-only",
            "--budget", "10", "--min-quote-volume", "500000", "--min-spread-bps", "8", "--max-spread-bps", "25",
            "--max-depth-participation-ratio", "0.06666666666666667"])
        self.assertEqual(configured.budget / configured.max_depth_participation_ratio, 150)

    def test_cli_prescreen_success_exit_and_saved_report(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "prescreen.json"
            report = {"metadata": {"status": "PRESCREEN_COMPLETE"}}
            with patch.object(runner, "run_selection", AsyncMock(return_value=report)), \
                    patch.object(runner, "print_summary"), redirect_stdout(StringIO()):
                self.assertEqual(runner.main(["--selector-config", str(runner_fixtures.EXAMPLE), "--prescreen-only", "--output", str(output)]), 0)
            self.assertEqual(json.loads(output.read_text())["metadata"]["status"], "PRESCREEN_COMPLETE")


class VoidAuditTests(fixtures.DiscoveryTestCase):
    def void_artifact(self, exposed=None):
        data = json.loads(self.prescreen_path.read_text())
        data["metadata"].update(utc_start=stamp(NOW - timedelta(minutes=15)), utc_end=stamp(NOW), git_head="source-revision")
        data["live_observation_symbols"] = exposed or [fixtures.SYMBOLS[1], fixtures.SYMBOLS[3]]
        path = self.root / "diagnostic.json"
        atomic_write(path, data)
        return path

    def void(self, path=None, now=NOW):
        return manager.register_void(self.registry, "campaign", path or self.void_artifact(), now)

    def test_one_audit_event_derives_hash_interval_symbols_and_provenance(self):
        path = self.void_artifact()
        before, artifact = self.registry.path.read_bytes(), path.read_bytes()
        event = self.void(path)
        self.assertEqual(event["event_type"], "RUN_VOIDED")
        self.assertEqual(event["details"]["void_run_id"], hashlib.sha256(artifact).hexdigest())
        self.assertEqual(event["source_artifacts"][0]["path"], str(path.resolve()))
        self.assertEqual(event["git_commit"], "source-revision")
        self.assertEqual(event["capture_end"], stamp(NOW))
        self.assertEqual(event["details"]["exposed_symbols"], [fixtures.SYMBOLS[1], fixtures.SYMBOLS[3]])
        self.assertEqual(event["result"], "EXCLUDED_FROM_CAMPAIGN_TESTS")
        self.assertEqual(event["reason_codes"], ["OBSERVED_BEFORE_PLAN"])
        for field in ("session_id", "window_id", "symbol", "new_status", "previous_status"):
            self.assertIsNone(event[field])
        self.assertTrue(self.registry.path.read_bytes().startswith(before))
        self.assertEqual(len(self.registry.load()), 2)
        self.assertEqual(path.read_bytes(), artifact)

    def test_void_does_not_pollute_any_existing_counters(self):
        before = counters(self.registry.load(), "campaign")
        self.void()
        after = counters(self.registry.load(), "campaign")
        for key in before:
            if key not in ("voided_runs_registered", "distinct_voided_symbols"):
                self.assertEqual(after[key], before[key], key)
        self.assertEqual(after["voided_runs_registered"], 1)
        self.assertEqual(after["distinct_voided_symbols"], 2)
        self.assertEqual(manager.status(self.registry, "campaign", NOW)["awaiting_confirmation"], [])

    def test_only_live_exposed_symbols_receive_ttl(self):
        self.void()
        states = replay(self.registry.load(), NOW, self.config, "campaign")
        self.assertEqual(set(states), {fixtures.SYMBOLS[1], fixtures.SYMBOLS[3]})
        for state in states.values():
            self.assertEqual(state["status"], "RECENTLY_OBSERVED")
            self.assertTrue(state["ttl_active"]["latest_observation"])
            self.assertEqual(state["latest_observation_kind"], "RUN_VOIDED")
            self.assertIsNone(state["dynamic_failure"])
            self.assertIsNone(state["discovery_window"])

    def test_ttl_uses_observation_end_not_registration_and_expires_exactly(self):
        self.void(now=NOW + timedelta(hours=71))
        events = self.registry.load()
        self.assertTrue(replay(events, NOW + timedelta(hours=72, milliseconds=-1), self.config, "campaign")[fixtures.SYMBOLS[1]]["ttl_active"]["latest_observation"])
        self.assertEqual(replay(events, NOW + timedelta(hours=72), self.config, "campaign")[fixtures.SYMBOLS[1]]["status"], "NEVER_OBSERVED")

    def test_duplicate_hash_from_another_path_or_campaign_cannot_append(self):
        path = self.void_artifact()
        self.void(path)
        copy = self.root / "same_bytes.json"
        copy.write_bytes(path.read_bytes())
        manager.init_campaign(self.registry, "second", NOW, 30)
        before = self.registry.path.read_bytes()
        for cid, source in (("campaign", path), ("second", copy)):
            with self.assertRaisesRegex(ValueError, "already registered"):
                manager.register_void(self.registry, cid, source, NOW)
            self.assertEqual(self.registry.path.read_bytes(), before)

    def test_global_recency_and_local_void_counters_remain_separate(self):
        self.void()
        manager.init_campaign(self.registry, "second", NOW, 30)
        data = manager.status(self.registry, "second", NOW)
        self.assertEqual(data["campaign_counts"]["voided_runs_registered"], 0)
        self.assertEqual(data["global_counts"]["voided_runs_registered"], 1)
        self.assertEqual(data["symbols"][fixtures.SYMBOLS[1]]["status"], "RECENTLY_OBSERVED")

    def test_unknown_or_uncertain_void_artifact_fails_without_writing(self):
        source = self.void_artifact()
        original = json.loads(source.read_text())
        changes = [("format", "unknown"), ("utc_start", None), ("utc_end", None),
                   ("utc_start", "2026-10-06T12:00:00"), ("utc_end", stamp(NOW + timedelta(seconds=1)))]
        for key, value in changes:
            data = deepcopy(original)
            data["metadata"][key] = value
            atomic_write(source, data)
            before = self.registry.path.read_bytes()
            with self.subTest(key=key, value=value), self.assertRaises((ValueError, TypeError)):
                self.void(source)
            self.assertEqual(self.registry.path.read_bytes(), before)
        for exposed in (None, [], ["A", "A"], [None]):
            data = deepcopy(original)
            data["live_observation_symbols"] = exposed
            atomic_write(source, data)
            with self.subTest(exposed=exposed), self.assertRaises(ValueError):
                self.void(source)

    def test_aware_local_observation_offsets_are_normalized(self):
        source = self.void_artifact()
        data = json.loads(source.read_text())
        data["metadata"].update(utc_start="2026-10-06T13:45:00+02:00", utc_end="2026-10-06T14:00:00+02:00")
        atomic_write(source, data)
        self.assertEqual(self.void(source)["capture_end"], stamp(NOW))

    def test_old_registry_without_void_replays_and_all_void_counts_are_zero(self):
        self.profile()
        self.assertEqual(replay(self.registry.load(), NOW, self.config, "campaign")[SYMBOL]["status"], "RECENTLY_OBSERVED")
        count = counters(self.registry.load())
        self.assertEqual((count["voided_runs_registered"], count["distinct_voided_symbols"]), (0, 0))

    def test_six_symbol_plan_skips_b_d_and_restores_normal_rank_after_ttl(self):
        symbols = [f"{s}/USDT" for s in "ABCDEF"]
        universe = json.loads(self.universe_path.read_text())
        universe["markets"] = {s: {"id": s.replace("/", ""), "base": s.split("/")[0], "quote": "USDT", "spot": True,
                                  "active": True, "info": {"orderTypes": ["LIMIT_MAKER"]}} for s in symbols}
        universe["api_symbols"] = [m["id"] for m in universe["markets"].values()]
        atomic_write(self.universe_path, universe)
        manager.refresh_universe(self.directory, self.universe_path, NOW, self.config, force=True)
        self.write_prescreen([{"symbol": s, "prescreen_rank": i, "spread_bps": 10, "quote_volume": 500000} for i, s in enumerate(symbols, 1)])
        self.void(self.void_artifact(["B/USDT", "D/USDT"]))
        self.assertEqual(self.plan(size=3)["selected_symbols"], ["A/USDT", "C/USDT", "E/USDT"])
        later = NOW + timedelta(hours=72)
        universe["generated_at_utc"] = stamp(later)
        atomic_write(self.universe_path, universe)
        manager.refresh_universe(self.directory, self.universe_path, later, self.config, force=True)
        self.assertEqual(self.plan(later, size=3)["selected_symbols"], symbols[:3])
        self.assertIn("D/USDT", self.plan(later, size=6)["selected_symbols"])

    def test_later_clean_discovery_counts_normally_without_profile(self):
        self.void()
        plan = self.plan(size=1)
        outcome = self.result(plan=plan)
        self.assertEqual(outcome["new_status"], "DISCOVERY_CANDIDATE")
        counts_ = counters(self.registry.load(), "campaign")
        self.assertEqual(counts_["voided_runs_registered"], 1)
        for key in ("discovery_windows_completed", "discovery_windows_evaluable", "discovery_candidates_found", "validated_capture_windows_registered"):
            self.assertEqual(counts_[key], 1)
        self.assertEqual(counts_["distinct_symbols_profiled"], 0)

    def test_void_cli_and_status_show_separate_counts(self):
        path = self.void_artifact()
        common = ["--state-dir", str(self.directory), "--campaign-id", "campaign", "--now", stamp(NOW)]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(manager.main(["register-void", *common, "--artifact", str(path), "--reason", "OBSERVED_BEFORE_PLAN"]), 0)
            self.assertEqual(manager.main(["status", *common]), 0)
        self.assertIn("voided_runs_registered: 1", output.getvalue())
        self.assertIn("distinct_voided_symbols: 2", output.getvalue())

    def test_different_artifacts_count_runs_once_and_symbols_distinctly(self):
        path = self.void_artifact()
        self.void(path)
        data = json.loads(path.read_text())
        data["metadata"]["git_head"] = "another-source-revision"
        atomic_write(path, data)
        self.void(path)
        count = counters(self.registry.load())
        self.assertEqual((count["voided_runs_registered"], count["distinct_voided_symbols"]), (2, 2))

    def test_later_registration_of_old_void_cannot_replace_newer_observation(self):
        self.profile(now=NOW + timedelta(hours=1), symbol=fixtures.SYMBOLS[1])
        self.void(now=NOW + timedelta(hours=2))
        state = replay(self.registry.load(), NOW + timedelta(hours=2), self.config, "campaign")[fixtures.SYMBOLS[1]]
        self.assertEqual(state["latest_observation"], stamp(NOW + timedelta(hours=1)))
        self.assertEqual(state["latest_observation_kind"], "SYMBOL_PROFILED")

    def test_invalid_void_event_or_duplicate_on_disk_fails_closed(self):
        event = self.void()
        before = self.registry.path.read_bytes()
        bad = deepcopy(event)
        bad["event_id"] = "corrupt-void"
        bad["session_id"] = "invented-session"
        self.registry.path.write_bytes(before + json.dumps(bad).encode() + b"\n")
        with self.assertRaisesRegex(ValueError, "invalid void provenance"):
            self.registry.load()
        bad["session_id"] = None
        self.registry.path.write_bytes(before + json.dumps(bad).encode() + b"\n")
        with self.assertRaisesRegex(ValueError, "duplicate void artifact"):
            self.registry.load()


class TemporalAndDirectCaptureTests(fixtures.DiscoveryTestCase):
    def register(self, plan, start, *, mode="DISCOVERY", session="capture", report=None):
        if mode == "CONFIRMATION" and session == "capture":
            session = "confirmation"
        paths = self.artifacts(report, session, start)
        return manager.register_r2(self.registry, "campaign", plan["batch_id"], SYMBOL, *paths,
                                   max(NOW, start) + timedelta(minutes=31), mode=mode)

    def test_discovery_start_one_second_after_plan_allowed_without_profile(self):
        plan = self.plan(size=1)
        outcome = self.register(plan, NOW + timedelta(seconds=1))
        self.assertEqual(outcome["result"], "PASS")
        self.assertFalse(any(e["event_type"] == "SYMBOL_PROFILED" for e in self.registry.load()))

    def test_discovery_start_equal_plan_is_allowed(self):
        self.assertEqual(self.register(self.plan(size=1), NOW)["result"], "PASS")

    def test_discovery_start_one_millisecond_before_plan_rejected_without_status_or_counts(self):
        plan = self.plan(size=1)
        before = counters(self.registry.load(), "campaign")
        outcome = self.register(plan, NOW - timedelta(milliseconds=1))
        self.assertEqual(outcome["reason_codes"], ["OBSERVED_BEFORE_PLAN"])
        self.assertEqual(counters(self.registry.load(), "campaign"), before)
        state = replay(self.registry.load(), NOW, self.config, "campaign")[SYMBOL]
        self.assertEqual(state["status"], "NEVER_OBSERVED")
        self.assertIsNone(state["latest_observation"])
        self.assertEqual(self.registry.load()[-1]["event_type"], "REGISTRATION_REJECTED")

    def confirmation_batch(self):
        self.register(self.plan(size=1), NOW)
        planned = NOW + timedelta(hours=7)
        return self.plan(planned, mode="CONFIRMATION", symbols=(SYMBOL,), size=1), planned

    def test_confirmation_start_equal_plan_is_allowed_without_profile(self):
        plan, planned = self.confirmation_batch()
        self.assertEqual(self.register(plan, planned, mode="CONFIRMATION")["new_status"], "CONFIRMED_CANDIDATE")

    def test_confirmation_start_after_plan_is_allowed(self):
        plan, planned = self.confirmation_batch()
        self.assertEqual(self.register(plan, planned + timedelta(seconds=1), mode="CONFIRMATION")["result"], "PASS")

    def test_confirmation_start_before_plan_preserves_candidate_and_denominators(self):
        plan, planned = self.confirmation_batch()
        before = counters(self.registry.load(), "campaign")
        self.assertEqual(self.register(plan, planned - timedelta(milliseconds=1), mode="CONFIRMATION")["reason_codes"], ["OBSERVED_BEFORE_PLAN"])
        self.assertEqual(counters(self.registry.load(), "campaign"), before)
        self.assertEqual(manager.status(self.registry, "campaign", planned)["awaiting_confirmation"], [SYMBOL])

    def test_unplanned_symbol_fails_even_with_legacy_dropped_profile_elsewhere(self):
        old = self.profile(reason="MANUAL_DECISION")
        plan = self.plan(size=1)
        paths = self.artifacts()
        with self.assertRaisesRegex(ValueError, "not selected"):
            manager.register_r2(self.registry, "campaign", plan["batch_id"], SYMBOL, *paths, NOW + timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "dropped profile"):
            manager.register_r2(self.registry, "campaign", old["batch_id"], SYMBOL, *paths, NOW + timedelta(hours=1))

    def test_capture_failure_and_low_activity_do_not_backfill_or_change_plan(self):
        plan = self.plan(size=1)
        original = deepcopy(plan)
        report = fixtures.passing_report()
        report["capture_validation"] = None
        outcome = self.register(plan, NOW, report=report)
        self.assertEqual(outcome["result"], "NOT_EVALUABLE")
        self.assertEqual(plan, original)
        self.assertEqual(counters(self.registry.load())["distinct_symbols_planned"], 1)
        paths = self.artifacts(symbol=fixtures.SYMBOLS[1])
        with self.assertRaisesRegex(ValueError, "not selected"):
            manager.register_r2(self.registry, "campaign", plan["batch_id"], fixtures.SYMBOLS[1], *paths, NOW + timedelta(hours=1))

    def test_accepted_gate_output_identical_with_and_without_profile(self):
        expected = manager.evaluate_gate(fixtures.passing_report(), SYMBOL, self.config)
        plan = self.plan(size=1)
        outcome = self.register(plan, NOW)
        for key in ("result", "reason_codes", "metrics"):
            self.assertEqual(outcome[key], expected[key])
        # A second fixture registry exercises the retained legacy path with the same inputs.
        with TemporaryDirectory() as directory:
            registry = manager.Registry(directory)
            manager.init_campaign(registry, "campaign", NOW, 30)
            batch = self.registry.load()[1]
            registry.append("BATCH_PLANNED", "campaign", NOW, details=batch["details"])
            manager.register_profile(registry, "campaign", plan["batch_id"], SYMBOL, NOW)
            paths = self.artifacts()
            legacy = manager.register_r2(registry, "campaign", plan["batch_id"], SYMBOL, *paths, NOW + timedelta(hours=1))
            self.assertEqual(legacy, outcome)

    def test_ambiguous_batch_fails_even_if_only_one_copy_selects_symbol(self):
        plan = self.plan(size=1)
        original = self.registry.load()[-1]
        duplicate = deepcopy(original["details"])
        duplicate["selected_symbols"] = [fixtures.SYMBOLS[1]]
        self.registry.append("BATCH_PLANNED", "campaign", NOW, details=duplicate)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.register(plan, NOW)

    def test_raw_boundary_controls_guard_despite_later_filename_mtime_and_report_time(self):
        plan = self.plan(size=1)
        paths = self.artifacts(start=NOW - timedelta(milliseconds=1))
        data = json.loads(paths[0].read_text())
        data["metadata"]["utc_start"] = stamp(NOW + timedelta(hours=1))
        atomic_write(paths[0], data)
        outcome = manager.register_r2(self.registry, "campaign", plan["batch_id"], SYMBOL, *paths, NOW + timedelta(hours=1))
        self.assertEqual(outcome["reason_codes"], ["OBSERVED_BEFORE_PLAN"])

    def test_early_profile_artifact_rejected_without_profile_or_drop(self):
        plan = self.plan(size=1)
        artifact = self.root / "profile.json"
        atomic_write(artifact, {"metadata": {"utc_start": stamp(NOW - timedelta(milliseconds=1))}})
        before = counters(self.registry.load())
        outcome = manager.register_profile(self.registry, "campaign", plan["batch_id"], SYMBOL, NOW,
                                           artifact_path=artifact, drop_reason="MANUAL_DECISION")
        self.assertEqual(outcome["reason_codes"], ["OBSERVED_BEFORE_PLAN"])
        self.assertEqual(counters(self.registry.load()), before)
        self.assertEqual(self.registry.load()[-1]["event_type"], "REGISTRATION_REJECTED")

    def test_profile_equal_boundary_and_missing_observation_time_remain_compatible(self):
        plan = self.plan(size=2)
        path = self.root / "profile.json"
        for symbol, metadata in ((SYMBOL, {"utc_start": stamp(NOW)}), (fixtures.SYMBOLS[1], {})):
            atomic_write(path, {"metadata": metadata})
            self.assertEqual(manager.register_profile(self.registry, "campaign", plan["batch_id"], symbol, NOW,
                            artifact_path=path)["result"], "PROFILE_REGISTERED")

    def test_profile_cli_reports_temporal_rejection_exit_two(self):
        plan = self.plan(size=1)
        path = self.root / "profile.json"
        atomic_write(path, {"metadata": {"utc_start": stamp(NOW - timedelta(seconds=1))}})
        with redirect_stdout(StringIO()):
            self.assertEqual(manager.main(["register-profile", "--state-dir", str(self.directory), "--campaign-id", "campaign",
                "--batch-id", plan["batch_id"], "--symbol", SYMBOL, "--now", stamp(NOW), "--profile-artifact", str(path)]), 2)

    def test_low_legacy_profile_metrics_create_no_promotion_threshold(self):
        plan = self.plan(size=1)
        path = self.root / "low_profile.json"
        atomic_write(path, {"metadata": {"utc_start": stamp(NOW)}, "profiles": [],
                           "selector_results": [{"eligible": False, "rankable": False, "score": 0}]})
        manager.register_profile(self.registry, "campaign", plan["batch_id"], SYMBOL, NOW, artifact_path=path)
        self.assertEqual(self.register(plan, NOW)["result"], "PASS")

    def test_r2_cli_logs_early_capture_and_exits_two(self):
        plan = self.plan(size=1)
        report, summary = self.artifacts(start=NOW - timedelta(milliseconds=1))
        with redirect_stdout(StringIO()):
            self.assertEqual(manager.main(["register-r2", "--state-dir", str(self.directory), "--campaign-id", "campaign",
                "--batch-id", plan["batch_id"], "--symbol", SYMBOL, "--now", stamp(NOW + timedelta(hours=1)),
                "--report", str(report), "--summary", str(summary)]), 2)
        self.assertEqual(self.registry.load()[-1]["reason_codes"], ["OBSERVED_BEFORE_PLAN"])

    def test_early_capture_reason_takes_precedence_over_capital_mismatch(self):
        report = fixtures.passing_report()
        report["configuration"]["capital_budget_usdt_decimal"] = "20"
        outcome = self.register(self.plan(size=1), NOW - timedelta(milliseconds=1), report=report)
        self.assertEqual(outcome["reason_codes"], ["OBSERVED_BEFORE_PLAN"])


if __name__ == "__main__":
    unittest.main()
