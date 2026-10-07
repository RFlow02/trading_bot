"""Pre-window acquisition accounting; synthetic files, fixed clocks, no network."""

from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import timedelta
import hashlib
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
from research import discovery_manager as manager
from research.research_files import discovery_state as state
from research.research_tests import test_discovery_manager as fixtures

NOW = fixtures.NOW
SYMBOLS = ("龙虾/USDT", "ZANO/USDT", "CASHCAT/USDT")
ERROR = "TimeoutError: authoritative seed/two-push integrity gate timed out; not a silence-derived version gap"
ROOT = Path(__file__).resolve().parents[2]
SOURCES = ("market_data/market_files/validated_mexc.py", "market_data/market_files/book_integrity.py",
    "market_data/market_files/mexc_stream_supervisor.py", "replay/replay_files/validated_market_recorder.py",
    "research/run_mexc_validated_capture.py")


class AcquisitionFailureTests(fixtures.DiscoveryTestCase):
    def setUp(self):
        super().setUp()
        markets = {s: {"id": s.replace("/", ""), "base": s.split("/")[0], "quote": "USDT", "spot": True,
            "active": True, "info": {"orderTypes": ["LIMIT_MAKER"]}} for s in SYMBOLS}
        state.atomic_write(self.universe_path, {"generated_at_utc": state.stamp(NOW), "source_id": "fixture",
            "markets": markets, "api_symbols": [m["id"] for m in markets.values()]})
        manager.refresh_universe(self.directory, self.universe_path, NOW, self.config, force=True)
        self.write_prescreen([{"symbol": s, "prescreen_rank": i, "spread_bps": 10, "quote_volume": 500000}
                              for i, s in enumerate(SYMBOLS, 1)])
        self.batch = self.plan(size=3)
        self.raw = self.root / "capture.raw.jsonl"
        self.summary_path = self.root / "capture.summary.json"
        self.start, self.end = NOW + timedelta(seconds=1), NOW + timedelta(seconds=94)
        self.records = [
            {"record_type": "SESSION_START", "schema_version": 2, "session_id": "attempt",
             "payload": {"started_wall_clock_ms": int(self.start.timestamp() * 1000), "symbols": list(SYMBOLS),
                "ccxt_version": CCXT_VERSION, "ccxt_source_sha256": SOURCE_PINS["mexc"],
                "book_recovery_policy": "FAIL_STOP", "transport_recovery_policy": "FAIL_STOP"}},
            {"record_type": "SESSION_END", "schema_version": 2, "session_id": "attempt",
             "payload": {"ended_wall_clock_ms": int(self.end.timestamp() * 1000), "complete": False,
                         "close_reason": "CAPTURE_ERROR", "incomplete_reasons": [ERROR]}}]
        self.write_raw()
        self.summary = {"format": "MEXC_VALIDATED_CAPTURE_V1", "schema_version": 2, "session_id": "attempt",
            "output": str(self.raw), "summary_output": str(self.summary_path), "symbols": list(SYMBOLS),
            "status": "FAILED", "close_reason": "CAPTURE_ERROR", "error": ERROR, "receive_window_seconds": 0,
            "elapsed_seconds": 93.5, "requested_duration_seconds": 1800, "bootstrap_requests": 2,
            "book_policy": "FAIL_STOP", "transport_policy": "FAIL_STOP",
            "final_states": {s: {"state": "BOOTSTRAPPING" if s == "ZANO/USDT" else "ACTIVE",
                                  "book_lineage_id": 0 if s == "ZANO/USDT" else 1, "transport_generation": 1} for s in SYMBOLS},
            "recorded_levels": {s: {"bids": 0 if s == "ZANO/USDT" else 20, "asks": 0 if s == "ZANO/USDT" else 20} for s in SYMBOLS},
            "provenance": {"ccxt_version": CCXT_VERSION, "installed_source_sha256": deepcopy(SOURCE_PINS),
                "repository_source_sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in SOURCES}}}
        self.write_summary()

    def write_raw(self):
        self.raw.write_bytes(b"".join(json.dumps(r, ensure_ascii=True).encode() + b"\n" for r in self.records))

    def write_summary(self):
        state.atomic_write(self.summary_path, self.summary)

    def register(self, batch=None, now=None):
        return manager.register_acquisition_failure(self.registry, "campaign", (batch or self.batch)["batch_id"],
            self.summary_path, self.raw, now or NOW + timedelta(minutes=2))

    def reject(self, message):
        before = self.registry.path.read_bytes()
        result = self.register()
        self.assertEqual(result["result"], "REJECTED")
        self.assertEqual(result["reason_codes"], ["REGISTRATION_REJECTED"])
        self.assertIn(message, result["message"])
        self.assertEqual(self.registry.path.read_bytes(), before)
        return result

    def test_one_failing_symbol_gets_dedicated_ttl_and_healthy_symbols_get_none(self):
        event = self.register()
        self.assertEqual(event["event_type"], "ACQUISITION_FAILED")
        self.assertEqual(event["details"]["failing_symbols"], ["ZANO/USDT"])
        self.assertEqual(event["details"]["healthy_symbols"], ["龙虾/USDT", "CASHCAT/USDT"])
        symbols = manager.status(self.registry, "campaign", NOW + timedelta(minutes=2))["symbols"]
        self.assertEqual(set(symbols), {"ZANO/USDT"})
        self.assertEqual(symbols["ZANO/USDT"]["acquisition_failure"], state.stamp(self.end))
        self.assertTrue(symbols["ZANO/USDT"]["ttl_active"]["acquisition_failure"])
        for field in ("warmup_failure", "dynamic_failure", "warmup_profile_observation", "latest_observation"):
            self.assertIsNone(symbols["ZANO/USDT"][field])

    def test_all_three_non_active_get_ttl_and_distinct_failing_counter(self):
        for row in self.summary["final_states"].values():
            row["state"] = "BOOTSTRAPPING"
        self.write_summary()
        event = self.register()
        self.assertEqual(event["details"]["healthy_symbols"], [])
        data = manager.status(self.registry, "campaign", NOW + timedelta(minutes=2))
        self.assertEqual(data["campaign_counts"]["acquisition_attempts_failed"], 1)
        self.assertEqual(data["campaign_counts"]["distinct_acquisition_failed_symbols"], 3)
        self.assertEqual(set(data["symbols"]), set(SYMBOLS))
        self.assertTrue(all(s["ttl_active"]["acquisition_failure"] for s in data["symbols"].values()))

    def test_all_active_is_unattributable_and_rejected_without_append(self):
        self.summary["final_states"]["ZANO/USDT"]["state"] = "ACTIVE"
        self.write_summary()
        self.reject("unsupported acquisition failure shape")

    def test_existing_denominators_and_gate_outcomes_are_untouched(self):
        before = state.counters(self.registry.load())
        with patch.object(manager, "evaluate_gate", side_effect=AssertionError("gate must not run")):
            self.register()
        after = state.counters(self.registry.load())
        for key in before:
            if key not in ("acquisition_attempts_failed", "distinct_acquisition_failed_symbols"):
                self.assertEqual(after[key], before[key], key)
        self.assertEqual(after["acquisition_attempts_failed"], 1)
        self.assertEqual(after["distinct_acquisition_failed_symbols"], 1)
        self.assertFalse(any(e["event_type"] in ("GATE_EVALUATED", "CAPTURE_REGISTERED", "R2_RESULT_REGISTERED", "STATUS_TRANSITION") for e in self.registry.load()))
        self.assertEqual(manager.status(self.registry, "campaign", NOW)["confirmed_candidates"], [])

    def test_next_plan_keeps_healthy_symbols_selectable_and_skips_only_failing(self):
        original = deepcopy(self.batch)
        self.register()
        plan = self.plan(NOW + timedelta(minutes=2), size=3)
        self.assertEqual(plan["selected_symbols"], ["龙虾/USDT", "CASHCAT/USDT"])
        self.assertEqual(plan["skipped_counts"], {"ACQUISITION_FAILURE_TTL_ACTIVE": 1})
        self.assertEqual(self.batch, original)

    def test_ttl_expires_at_observation_end_plus_warmup_ttl(self):
        self.register(now=NOW + timedelta(hours=5))
        boundary = self.end + timedelta(hours=self.config["warmup_failure_ttl_hours"])
        self.assertNotIn("ZANO/USDT", self.plan(boundary - timedelta(milliseconds=1))["selected_symbols"])
        self.assertEqual(self.plan(boundary)["selected_symbols"], list(SYMBOLS))
        states = state.replay(self.registry.load(), boundary, self.config, "campaign")
        self.assertFalse(states["ZANO/USDT"]["ttl_active"]["acquisition_failure"])

    def test_acquisition_ttl_uses_configured_short_value_not_dynamic_or_recent(self):
        registry = state.Registry(self.root / "custom_state")
        manager.init_campaign(registry, "custom", NOW, 30, warmup_failure_ttl_hours=.5, dynamic_failure_ttl_hours=120)
        config = state.campaign(registry.load(), "custom")
        manager.refresh_universe(registry.path.parent, self.universe_path, NOW, config)
        plan = manager.plan_batch(registry, "custom", self.prescreen_path, NOW, 3)
        event = manager.register_acquisition_failure(registry, "custom", plan["batch_id"], self.summary_path, self.raw, NOW + timedelta(minutes=2))
        self.assertEqual(event["event_type"], "ACQUISITION_FAILED")
        self.assertFalse(state.replay(registry.load(), self.end + timedelta(minutes=30), config, "custom")["ZANO/USDT"]["ttl_active"]["acquisition_failure"])

    def test_positive_receive_window_rejected(self):
        self.summary["receive_window_seconds"] = .001
        self.write_summary()
        self.reject("unsupported acquisition failure shape")

    def test_missing_or_invalid_receive_window_rejected(self):
        for value in (None, -1, False, "0"):
            with self.subTest(value=value):
                self.summary["receive_window_seconds"] = value
                self.write_summary()
                self.reject("unsupported acquisition failure shape")

    def test_unsupported_error_rejected(self):
        self.summary["error"] = "TimeoutError: ticker transport timed out"
        self.write_summary()
        self.reject("unsupported acquisition failure shape")

    def test_complete_summary_cannot_be_acquisition_failure(self):
        self.summary["status"] = "COMPLETE"
        self.write_summary()
        self.reject("unsupported acquisition failure shape")

    def test_missing_final_state_is_not_silently_attributed(self):
        del self.summary["final_states"]["CASHCAT/USDT"]
        self.write_summary()
        self.reject("unsupported acquisition failure shape")

    def test_duplicate_summary_sha_rejected_without_append(self):
        self.register()
        self.reject("already registered")
        self.assertEqual(state.counters(self.registry.load())["acquisition_attempts_failed"], 1)

    def test_identical_summary_at_another_path_is_still_a_duplicate(self):
        self.register()
        copy = self.root / "copied.summary.json"
        copy.write_bytes(self.summary_path.read_bytes())
        before = self.registry.path.read_bytes()
        result = manager.register_acquisition_failure(self.registry, "campaign", self.batch["batch_id"], copy, self.raw,
                                                     NOW + timedelta(minutes=2))
        self.assertIn("SHA-256 already registered", result["message"])
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_distinct_failed_attempts_count_separately_but_not_healthy_symbols(self):
        self.register()
        self.summary["elapsed_seconds"] = 93.6
        self.write_summary()
        self.register()
        count = state.counters(self.registry.load())
        self.assertEqual(count["acquisition_attempts_failed"], 2)
        self.assertEqual(count["distinct_acquisition_failed_symbols"], 1)

    def test_raw_start_before_named_plan_is_rejected(self):
        self.records[0]["payload"]["started_wall_clock_ms"] = int(NOW.timestamp() * 1000) - 1
        self.write_raw()
        self.reject("OBSERVED_BEFORE_PLAN")

    def test_raw_start_equal_named_plan_is_accepted(self):
        self.records[0]["payload"]["started_wall_clock_ms"] = int(NOW.timestamp() * 1000)
        self.write_raw()
        self.assertEqual(self.register()["event_type"], "ACQUISITION_FAILED")

    def test_capture_end_in_future_is_rejected(self):
        self.records[1]["payload"]["ended_wall_clock_ms"] = int((NOW + timedelta(hours=1)).timestamp() * 1000)
        self.write_raw()
        self.reject("CAPTURE_END_IN_FUTURE")

    def test_summary_symbols_must_exactly_match_canonical_batch_strings(self):
        for symbols in (["龙虾/USDT", "ZANO/USDT"], ["龙虾/USDT", "ZANO/USDT", "EXTRA/USDT"],
                        ["龍蝦/USDT", "ZANO/USDT", "CASHCAT/USDT"], list(SYMBOLS) + [SYMBOLS[0]]):
            with self.subTest(symbols=symbols):
                self.summary["symbols"] = symbols
                self.write_summary()
                self.reject("symbol set")

    def test_symbol_set_comparison_accepts_different_summary_order(self):
        self.summary["symbols"] = list(reversed(SYMBOLS))
        self.write_summary()
        self.assertEqual(self.register()["event_type"], "ACQUISITION_FAILED")

    def test_non_ascii_failing_symbol_round_trips_and_is_skipped(self):
        self.summary["final_states"]["龙虾/USDT"]["state"] = "BOOTSTRAPPING"
        self.summary["final_states"]["ZANO/USDT"]["state"] = "ACTIVE"
        self.write_summary()
        self.register()
        event = state.Registry(self.directory).load()[-1]
        self.assertEqual(event["details"]["failing_symbols"], ["龙虾/USDT"])
        self.assertIn("龙虾/USDT", state.replay(self.registry.load(), NOW, self.config, "campaign"))
        self.assertNotIn("龙虾/USDT", self.plan(NOW + timedelta(minutes=2))["selected_symbols"])

    def test_attribution_stays_bound_to_given_batch_after_later_plan(self):
        event = self.register()
        later = self.plan(NOW + timedelta(minutes=2))
        self.assertNotEqual(later["batch_id"], self.batch["batch_id"])
        self.assertEqual(self.registry.load()[-2], event)
        self.assertEqual(event["details"]["batch_id"], self.batch["batch_id"])
        self.assertEqual(event["details"]["batch_planned_at_utc"], self.batch["generated_at_utc"])

    def test_registration_before_later_plan_still_binds_old_batch(self):
        later = self.plan(NOW + timedelta(minutes=1))
        event = self.register()
        self.assertEqual(event["details"]["batch_id"], self.batch["batch_id"])
        self.assertNotEqual(event["details"]["batch_id"], later["batch_id"])

    def test_summary_raw_and_prior_registry_bytes_are_preserved(self):
        summary_bytes, raw_bytes, history = self.summary_path.read_bytes(), self.raw.read_bytes(), self.registry.path.read_bytes()
        event = self.register()
        self.assertEqual(self.summary_path.read_bytes(), summary_bytes)
        self.assertEqual(self.raw.read_bytes(), raw_bytes)
        self.assertTrue(self.registry.path.read_bytes().startswith(history))
        self.assertEqual(event["details"]["summary_sha256"], hashlib.sha256(summary_bytes).hexdigest())
        self.assertEqual(event["details"]["raw_sha256"], hashlib.sha256(raw_bytes).hexdigest())

    def test_recorded_level_zero_is_count_not_depth_and_depth_is_unavailable(self):
        event = self.register()
        self.assertEqual(event["details"]["recorded_levels"]["ZANO/USDT"], {"bids": 0, "asks": 0})
        self.assertIsNone(event["details"]["depth_evidence"])
        self.assertEqual(event["metrics"], {})

    def test_legacy_registry_replay_is_identical_to_baseline(self):
        self.profile(self.batch, symbol=SYMBOLS[0])
        before = self.registry.path.read_bytes()
        events = self.registry.load()
        # Exact pre-acquisition replay contract, including absence of new state keys.
        expected = {SYMBOLS[0]: {"status": "RECENTLY_OBSERVED", "latest_observation": state.stamp(NOW),
            "latest_observation_kind": "SYMBOL_PROFILED", "latest_observation_batch_id": self.batch["batch_id"],
            "warmup_profile_observation": None, "dynamic_failure": None, "warmup_failure": None, "calibration": None,
            "discovery_window": None, "structural_reason": None, "ttl_active": {"latest_observation": True,
            "dynamic_failure": False, "warmup_failure": False, "calibration": False}}}
        self.assertEqual(state.replay(events, NOW, self.config, "campaign"), expected)
        self.assertEqual(events, state.Registry(self.directory).load())
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_wrong_format_or_provenance_rejected_without_append(self):
        original = deepcopy(self.summary)
        mutations = [lambda s: s.update(format="UNKNOWN"), lambda s: s.update(provenance=None),
                     lambda s: s["provenance"].update(ccxt_version="unknown"),
                     lambda s: s["provenance"]["repository_source_sha256"].update({SOURCES[0]: "0" * 64})]
        for mutate in mutations:
            self.summary = deepcopy(original)
            mutate(self.summary)
            self.write_summary()
            with self.subTest(mutate=mutate):
                before = self.registry.path.read_bytes()
                self.assertEqual(self.register()["result"], "REJECTED")
                self.assertEqual(self.registry.path.read_bytes(), before)

    def test_raw_and_summary_paths_must_match_supplied_artifacts(self):
        for key in ("output", "summary_output"):
            original = self.summary[key]
            self.summary[key] = str(self.root / "different.json")
            self.write_summary()
            self.reject("path mismatch")
            self.summary[key] = original

    def test_invalid_raw_session_or_boundaries_rejected(self):
        original = deepcopy(self.records)
        for mutation in (lambda r: r[1].update(session_id="other"), lambda r: r[1].update(record_type="MARKET_BOOK")):
            self.records = deepcopy(original)
            mutation(self.records)
            self.write_raw()
            before = self.registry.path.read_bytes()
            self.assertEqual(self.register()["result"], "REJECTED")
            self.assertEqual(self.registry.path.read_bytes(), before)

    def test_raw_boundary_symbol_or_pin_disagreement_rejected(self):
        original = deepcopy(self.records)
        mutations = [lambda r: r[0]["payload"].update(symbols=["OTHER/USDT"]),
                     lambda r: r[0]["payload"].update(ccxt_source_sha256="0" * 64)]
        for mutation in mutations:
            self.records = deepcopy(original)
            mutation(self.records)
            self.write_raw()
            self.reject("boundary provenance/symbol mismatch")

    def test_missing_campaign_rejected_without_creating_state(self):
        registry = state.Registry(self.root / "unknown_state")
        result = manager.register_acquisition_failure(registry, "unknown", self.batch["batch_id"], self.summary_path,
                                                     self.raw, NOW + timedelta(minutes=2))
        self.assertEqual(result["result"], "REJECTED")
        self.assertIn("unknown", result["message"])
        self.assertFalse(registry.path.exists())

    def test_missing_or_ambiguous_batch_rejected_without_append(self):
        before = self.registry.path.read_bytes()
        missing = manager.register_acquisition_failure(self.registry, "campaign", "missing", self.summary_path, self.raw, NOW)
        self.assertEqual(missing["result"], "REJECTED")
        self.assertEqual(self.registry.path.read_bytes(), before)
        details = deepcopy(self.registry.load()[-1]["details"])
        self.registry.append("BATCH_PLANNED", "campaign", NOW, details=details)
        self.reject("ambiguous")

    def test_failed_r2_summary_is_rejected_before_capture_or_gate_registration(self):
        for status, receive, expected in (("FAILED", 0, "CAPTURE_SUMMARY_NOT_COMPLETE"),
                                          ("COMPLETE", 0, "NO_EVALUABLE_RECEIVE_WINDOW")):
            with self.subTest(status=status):
                report_path, summary_path = self.artifacts(session="r2", symbol=SYMBOLS[0])
                summary = json.loads(summary_path.read_text())
                summary.update(status=status, receive_window_seconds=receive)
                state.atomic_write(summary_path, summary)
                report = json.loads(report_path.read_text())
                report["metadata"]["summary_sha256"] = hashlib.sha256(summary_path.read_bytes()).hexdigest()
                state.atomic_write(report_path, report)
                before = state.counters(self.registry.load())
                result = manager.register_r2(self.registry, "campaign", self.batch["batch_id"], SYMBOLS[0], report_path, summary_path,
                                             NOW + timedelta(hours=1))
                self.assertEqual(result["reason_codes"], [expected])
                self.assertEqual(state.counters(self.registry.load()), before)
                self.assertEqual(self.registry.load()[-1]["event_type"], "REGISTRATION_REJECTED")

    def test_global_memory_and_campaign_counter_scopes_are_separate(self):
        self.register()
        manager.init_campaign(self.registry, "other", NOW, 30)
        data = manager.status(self.registry, "other", NOW + timedelta(minutes=2))
        self.assertEqual(data["campaign_counts"]["acquisition_attempts_failed"], 0)
        self.assertEqual(data["global_counts"]["acquisition_attempts_failed"], 1)
        self.assertTrue(data["symbols"]["ZANO/USDT"]["ttl_active"]["acquisition_failure"])

    def test_cli_requires_raw_and_reports_rejection_exit_two_without_append(self):
        common = ["--state-dir", str(self.directory), "--campaign-id", "campaign", "--batch-id", self.batch["batch_id"],
                  "--summary", str(self.summary_path), "--now", state.stamp(NOW + timedelta(minutes=2))]
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            manager.main(["register-acquisition-failure", *common])
        self.summary["error"] = "unsupported"
        self.write_summary()
        before = self.registry.path.read_bytes()
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(manager.main(["register-acquisition-failure", *common, "--raw-capture", str(self.raw)]), 2)
        self.assertIn("REGISTRATION_REJECTED", output.getvalue())
        self.assertIn("unsupported acquisition failure shape", output.getvalue())
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_cli_registers_exactly_one_failure_event_and_displays_counters(self):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(manager.main(["register-acquisition-failure", "--state-dir", str(self.directory),
                "--campaign-id", "campaign", "--batch-id", self.batch["batch_id"], "--summary", str(self.summary_path),
                "--raw-capture", str(self.raw), "--now", state.stamp(NOW + timedelta(minutes=2))]), 0)
        self.assertEqual(len([e for e in self.registry.load() if e["event_type"] == "ACQUISITION_FAILED"]), 1)
        self.assertIn("ACQUISITION_FAILED", output.getvalue())
        text = manager.summary_text(manager.status(self.registry, "campaign", NOW))
        self.assertIn("acquisition_attempts_failed: 1", text)
        self.assertIn("distinct_acquisition_failed_symbols: 1", text)


if __name__ == "__main__":
    unittest.main()
