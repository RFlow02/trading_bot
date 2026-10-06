"""Offline discovery contracts, using injected clocks and temporary state only."""

from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import timedelta
import hashlib
from io import StringIO
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research import discovery_manager as manager
from research.research_files.discovery_gate import DEFAULTS, GATE_CONFIG, SPREAD_DEFINITION, evaluate_gate
from research.research_files.discovery_state import Registry, atomic_write, campaign, counters, encoded, replay, stamp, utc
from research.research_tests.test_quote_distance_fill_proxy import summary as capture_summary

NOW = utc("2026-10-06T12:00:00Z")
SYMBOL = "DOT/USDT"
SYMBOLS = (SYMBOL, "INJ/USDT", "ZRO/USDT", "NMR/USDT")


def passing_report(symbol=SYMBOL):
    sides = {}
    for side in ("BID", "ASK"):
        values = {"touch_supported_fill_ratio": .25, "ALL": {}}
        for horizon in (1, 5):
            values["ALL"].update({f"valid_post_fill_move_{horizon}s_samples": 10,
                f"post_fill_move_{horizon}s_bps": {"p50": -2.4},
                f"negative_post_fill_move_{horizon}s_ratio": .50})
        sides[side] = values
    return {"metadata": {"analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R2"},
        "configuration": {"capital_budget_usdt_decimal": "30"},
        "capture_validation": {"status": "COMPLETE", "counts_match": True},
        "stateful_queue_free_proxy": {"scenarios": [{"symbol": symbol, **GATE_CONFIG["reference_cell"],
            "capital_budget_usdt_decimal": "30", "sides": sides,
            "inventory": {"observation_monotonic_ms": 30 * 60_000, "bid_acquired_base": 1,
                          "ask_released_base": .25, "bid_blocked_observation_fraction": .75}}]},
        "window_spread_p50_bps": {"definition": deepcopy(SPREAD_DEFINITION), "values": {symbol: 10}}}


class DiscoveryTestCase(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / "state"
        self.registry = Registry(self.directory)
        manager.init_campaign(self.registry, "campaign", NOW, 30)
        self.config = campaign(self.registry.load(), "campaign")
        self.universe_path = self.root / "universe.json"
        self.prescreen_path = self.root / "prescreen.json"
        self.refresh(NOW)
        self.write_prescreen()
        # Test bodies cannot accidentally open a socket.
        self.network = patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def refresh(self, now, overrides=None):
        markets = {symbol: {"id": symbol.replace("/", ""), "base": symbol.split("/")[0],
            "quote": "USDT", "spot": True, "active": True, "info": {"orderTypes": ["LIMIT_MAKER"]}}
            for symbol in SYMBOLS}
        for symbol, fields in (overrides or {}).items():
            markets[symbol].update(fields)
        atomic_write(self.universe_path, {"generated_at_utc": stamp(now), "source_id": "saved-fixture",
            "source_version": "fixture-v1", "markets": markets, "api_symbols": [m["id"] for m in markets.values()]})
        return manager.refresh_universe(self.directory, self.universe_path, now, self.config, force=True)

    def write_prescreen(self, rows=None):
        rows = rows if rows is not None else [{"symbol": symbol, "prescreen_rank": index,
            "spread_bps": 20 - index, "quote_volume": 500_000 + index}
            for index, symbol in enumerate(SYMBOLS, 1)]
        atomic_write(self.prescreen_path, {"metadata": {"format": "pair_selector_live_runner_v1",
            "utc_start": stamp(NOW), "entrypoint": "python -B -m research.run_pair_selection", "git_head": "fixture"},
            "pipeline_counts": {"eligible_markets": 1500, "prescreen_candidate_count": len(rows)},
            "configuration": {"prescreen": {"prescreen_count": 1}}, "prescreen_candidates": rows})

    def plan(self, now=NOW, mode="DISCOVERY", symbols=(), size=4):
        return manager.plan_batch(self.registry, "campaign", self.prescreen_path, now, size, mode=mode, symbols=symbols)

    def profile(self, plan=None, now=NOW, symbol=SYMBOL, reason=None):
        plan = plan or self.plan(now)
        manager.register_profile(self.registry, "campaign", plan["batch_id"], symbol, now,
                                 mode=plan["mode"], drop_reason=reason)
        return plan

    def artifacts(self, report=None, session="discovery", start=None, symbol=SYMBOL):
        # Valid evidence now begins at/after its plan, rather than before it.
        start = start or NOW
        end = start + timedelta(minutes=30)
        raw = self.root / f"{session}.raw.jsonl"
        records = [{"record_type": "SESSION_START", "session_id": session,
                    "payload": {"started_wall_clock_ms": int(start.timestamp() * 1000)}},
                   {"record_type": "SESSION_END", "session_id": session,
                    "payload": {"ended_wall_clock_ms": int(end.timestamp() * 1000)}}]
        raw.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in records))
        summary = capture_summary()
        summary.update(session_id=session, symbols=[symbol], final_states={symbol: {
            "state": "ACTIVE", "book_lineage_id": 1, "transport_generation": 1}})
        summary_path = self.root / f"{session}.summary.json"
        atomic_write(summary_path, summary)
        report = deepcopy(report or passing_report(symbol))
        report["metadata"].update(session_id=session, input=str(raw), summary=str(summary_path),
            raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(), summary_sha256=hashlib.sha256(summary_path.read_bytes()).hexdigest())
        report_path = self.root / f"{session}.r2.json"
        atomic_write(report_path, report)
        return report_path, summary_path

    def result(self, report=None, now=NOW, session="discovery", start=None, mode="DISCOVERY", plan=None, symbol=SYMBOL):
        plan = plan or self.profile(now=now, symbol=symbol)
        report_path, summary_path = self.artifacts(report, session, start, symbol)
        now = max(now, (start or NOW) + timedelta(minutes=31))
        return manager.register_r2(self.registry, "campaign", plan["batch_id"], symbol,
                                  report_path, summary_path, now, mode=mode)

    def discover(self):
        outcome = self.result()
        self.assertEqual(outcome["new_status"], "DISCOVERY_CANDIDATE")

    def confirm(self, report=None, gap=6, session="confirmation"):
        self.discover()
        start = NOW + timedelta(minutes=30) + timedelta(hours=gap)
        now = max(start + timedelta(minutes=31), NOW)
        # Plan before capture; overlap/gap fixtures still exercise those independent rules.
        planned = min(start, NOW + timedelta(minutes=30))
        plan = self.profile(self.plan(planned, "CONFIRMATION", (SYMBOL,)), planned)
        return self.result(report, now, session, start, "CONFIRMATION", plan)


class RegistryTests(DiscoveryTestCase):
    def test_empty_registry(self):
        empty = Registry(self.root / "empty")
        self.assertEqual(empty.load(), [])
        self.assertFalse(empty.path.exists())

    def test_append_discovery_persists_and_reloads(self):
        self.discover()
        loaded = Registry(self.directory)
        self.assertEqual(self.registry.load(), loaded.load())
        self.assertEqual(manager.status(loaded, "campaign", NOW)["awaiting_confirmation"], [SYMBOL])

    def test_append_preserves_previous_bytes_and_complete_lines(self):
        before = self.registry.path.read_bytes()
        self.profile()
        self.assertTrue(self.registry.path.read_bytes().startswith(before))
        self.assertTrue(self.registry.path.read_bytes().endswith(b"\n"))

    def test_duplicate_event_id_is_rejected_without_writing(self):
        first = self.registry.load()[0]
        before = self.registry.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate event_id"):
            self.registry.append("BATCH_PLANNED", "campaign", NOW, event_id=first["event_id"])
        self.assertEqual(before, self.registry.path.read_bytes())

    def test_duplicate_event_in_file_names_line(self):
        line = self.registry.path.read_bytes()
        self.registry.path.write_bytes(line + line)
        with self.assertRaisesRegex(ValueError, "registry line 2: duplicate event_id"):
            self.registry.load()

    def test_malformed_middle_and_truncated_final_lines_fail_closed(self):
        original = self.registry.path.read_bytes()
        for suffix in (b"{broken}\n", b"{}", b"\n", b'"not object"\n', b'{"event_id":"x","event_id":"y"}\n'):
            with self.subTest(suffix=suffix):
                damaged = original + suffix
                self.registry.path.write_bytes(damaged)
                with self.assertRaisesRegex(ValueError, "registry line 2"):
                    self.registry.load()
                self.assertEqual(self.registry.path.read_bytes(), damaged)
        self.registry.path.write_bytes(original)

    def test_replay_is_pure_and_deterministic(self):
        self.profile()
        events = self.registry.load()
        original = deepcopy(events)
        self.assertEqual(replay(events, NOW, self.config, "campaign"), replay(deepcopy(events), NOW, self.config, "campaign"))
        self.assertEqual(events, original)

    def test_semantically_malformed_event_fails_closed_with_line_number(self):
        self.plan()
        events = self.registry.load()
        events[1]["details"]["selected_symbols"] = ["NOT_IN_PRESCREEN/USDT"]
        self.registry.path.write_bytes(b"".join(json.dumps(event).encode() + b"\n" for event in events))
        with self.assertRaisesRegex(ValueError, "registry line 2"):
            self.registry.load()

    def test_campaign_statuses_are_separate_and_recency_is_shared(self):
        self.discover()
        manager.init_campaign(self.registry, "second", NOW, 30)
        state = manager.status(self.registry, "second", NOW)
        self.assertEqual(state["awaiting_confirmation"], [])
        self.assertEqual(state["campaign_counts"]["discovery_windows_completed"], 0)
        self.assertEqual(state["symbols"][SYMBOL]["status"], "RECENTLY_OBSERVED")

    def test_persisted_configuration_is_complete(self):
        self.assertEqual(self.config["gate"], GATE_CONFIG)
        for key, value in DEFAULTS.items():
            self.assertEqual(self.config[key], value)
        self.assertEqual(self.config["capital_budget_usdt_decimal"], "30")

    def test_code_gate_mismatch_is_explicit(self):
        config = deepcopy(self.config)
        config["gate"]["min_release_ratio"] = .1
        with self.assertRaisesRegex(ValueError, "GATE_CONFIG_MISMATCH"):
            evaluate_gate(passing_report(), SYMBOL, config)

    def test_restart_in_a_fresh_process_keeps_observation_memory(self):
        self.profile()
        command = [sys.executable, "-B", "-m", "research.discovery_manager", "plan", "--campaign-id", "campaign",
            "--state-dir", str(self.directory), "--now", stamp(NOW), "--prescreen", str(self.prescreen_path),
            "--batch-size", "1", "--output", str(self.root / "after_restart.json")]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.root / "after_restart.json").read_text())
        self.assertEqual(data["selected_symbols"], ["INJ/USDT"])


class PlanAndTTLTests(DiscoveryTestCase):
    def test_recent_top_pair_is_skipped_and_next_unseen_is_selected(self):
        self.profile()
        plan = self.plan(size=1)
        self.assertEqual(plan["selected_symbols"], ["INJ/USDT"])
        self.assertEqual(plan["skipped"][0]["reason_code"], "RECENTLY_OBSERVED")

    def test_recent_observation_expires_at_exact_boundary(self):
        self.profile()
        now = NOW + timedelta(hours=72)
        self.refresh(now)
        self.assertEqual(self.plan(now, size=1)["selected_symbols"], [SYMBOL])

    def test_structural_failure_is_excluded_after_dynamic_ttls(self):
        self.profile(reason="LIMIT_MAKER_UNSUPPORTED")
        now = NOW + timedelta(days=8)
        self.refresh(now, {SYMBOL: {"info": {"orderTypes": ["LIMIT"]}}})
        plan = self.plan(now)
        self.assertNotIn(SYMBOL, plan["selected_symbols"])
        self.assertEqual(plan["skipped"][0]["reason_code"], "STRUCTURAL_INELIGIBLE")

    def test_explicit_refresh_can_clear_obsolete_structural_evidence(self):
        self.profile(reason="LIMIT_MAKER_UNSUPPORTED")
        now = NOW + timedelta(days=8)
        self.refresh(now)
        self.assertIn(SYMBOL, self.plan(now)["selected_symbols"])
        self.assertTrue(any(e["event_type"] == "STRUCTURAL_ELIGIBILITY_REFRESHED" for e in self.registry.load()))

    def test_cached_structural_failure_is_excluded(self):
        self.refresh(NOW, {SYMBOL: {"active": False}})
        self.assertEqual(self.plan()["skipped"][0]["reason_code"], "STRUCTURAL_INELIGIBLE")

    def test_dynamic_drop_is_recorded_counted_and_expires(self):
        self.profile(reason="PROFILE_SPREAD_TOO_NARROW")
        self.assertEqual(self.plan()["skipped"][0]["reason_code"], "DYNAMIC_FAILURE_TTL_ACTIVE")
        self.assertEqual(counters(self.registry.load(), "campaign")["symbols_dropped_after_profile"], 1)
        now = NOW + timedelta(hours=72)
        self.refresh(now)
        self.assertIn(SYMBOL, self.plan(now)["selected_symbols"])

    def test_human_can_record_drop_after_earlier_profile_without_overwriting_it(self):
        plan = self.profile()
        before = self.registry.path.read_bytes()
        manager.register_profile(self.registry, "campaign", plan["batch_id"], SYMBOL,
                                 NOW + timedelta(minutes=1), drop_reason="MANUAL_DECISION")
        self.assertTrue(self.registry.path.read_bytes().startswith(before))
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["profile_attempts_registered"], 1)
        self.assertEqual(counts["symbols_dropped_after_profile"], 1)

    def test_warmup_drop_uses_six_hours_instead_of_recent_ttl(self):
        self.profile(reason="WARMUP_FAILED")
        self.assertEqual(self.plan()["skipped"][0]["reason_code"], "WARMUP_TTL_ACTIVE")
        self.assertNotIn(SYMBOL, self.plan(NOW + timedelta(hours=5))["selected_symbols"])
        self.assertIn(SYMBOL, self.plan(NOW + timedelta(hours=6))["selected_symbols"])

    def test_explicit_confirmation_ignores_discovery_recency(self):
        self.discover()
        plan = self.plan(mode="CONFIRMATION", symbols=(SYMBOL,))
        self.assertEqual(plan["selected_symbols"], [SYMBOL])
        self.assertEqual(self.plan()["skipped"][0]["reason_code"], "AWAITING_CONFIRMATION")

    def test_plan_contains_no_duplicates_and_short_batch_is_clean(self):
        plan = self.plan(size=100)
        self.assertEqual(plan["selected_symbols"], list(SYMBOLS))
        self.assertEqual(len(set(plan["selected_symbols"])), len(plan["selected_symbols"]))

    def test_identical_inputs_state_and_clock_produce_identical_bytes(self):
        rows, identity, count = manager.prescreen_artifact(self.prescreen_path)
        inputs = (self.registry.load(), "campaign", rows, identity, count, manager.load_cache(self.directory), NOW, 2)
        self.assertEqual(encoded(manager.build_plan(*inputs)), encoded(manager.build_plan(*inputs)))

    def test_ties_use_symbol_and_not_dictionary_input_order(self):
        rows = [{"symbol": s, "prescreen_rank": 1, "spread_bps": 10, "quote_volume": 500000} for s in reversed(SYMBOLS)]
        self.write_prescreen(rows)
        self.assertEqual(self.plan()["selected_symbols"], sorted(SYMBOLS))

    def test_every_candidate_is_selected_or_has_one_reconciled_skip(self):
        self.profile()
        plan = self.plan(size=1)
        self.assertEqual(len(plan["selected_symbols"]) + sum(plan["skipped_counts"].values()), 4)
        self.assertEqual(len(plan["skipped"]), sum(plan["skipped_counts"].values()))

    def test_full_prescreen_is_used_beyond_existing_top_n_cutoff(self):
        self.profile()
        self.assertEqual(self.plan(size=1)["selected_symbols"], ["INJ/USDT"])

    def test_truncated_top_n_artifact_is_rejected(self):
        artifact = json.loads(self.prescreen_path.read_text())
        artifact["prescreen_candidates"] = artifact["prescreen_candidates"][:1]
        atomic_write(self.prescreen_path, artifact)
        with self.assertRaisesRegex(ValueError, "FULL_PRESCREEN_REQUIRED"):
            self.plan()

    def test_older_selector_local_offset_is_normalized_to_utc(self):
        artifact = json.loads(self.prescreen_path.read_text())
        artifact["metadata"]["utc_start"] = "2026-10-06T14:00:00+02:00"
        atomic_write(self.prescreen_path, artifact)
        self.assertEqual(self.plan()["prescreen_artifact"]["generated_at_utc"], stamp(NOW))

    def test_calibration_is_separate_and_respects_recent_ttl(self):
        manager.register_calibration(self.registry, "campaign", SYMBOL, "old", NOW - timedelta(hours=1), NOW, NOW)
        self.assertEqual(self.plan()["skipped"][0]["reason_code"], "CALIBRATION_TTL_ACTIVE")
        values = counters(self.registry.load(), "campaign")
        self.assertEqual(values["calibration_windows_registered"], 1)
        for key in ("discovery_windows_completed", "discovery_candidates_found", "confirmed_candidates_found", "distinct_symbols_observed"):
            self.assertEqual(values[key], 0)

    def test_calibration_cannot_be_reclassified_as_discovery(self):
        start = NOW
        manager.register_calibration(self.registry, "campaign", SYMBOL, "old", start, start + timedelta(minutes=30),
                                     NOW + timedelta(minutes=30))
        # Manually registered profile from an earlier planned batch is still not permission to reuse calibration.
        self.registry.append("BATCH_PLANNED", "campaign", NOW, details={"batch_id": "older", "selected_symbols": [SYMBOL],
            "considered_symbols": [SYMBOL], "universe_sizes": {"structural_universe_size_at_prescreen": 1500, "prescreen_eligible_size": 1}})
        plan = {"batch_id": "older", "mode": "DISCOVERY"}
        self.profile(plan)
        outcome = self.result(session="old", start=start, plan=plan)
        self.assertEqual(outcome["reason_codes"], ["CALIBRATION_WINDOW_REUSE"])
        self.assertEqual(counters(self.registry.load(), "campaign")["discovery_windows_completed"], 0)


class GateTests(DiscoveryTestCase):
    def gate(self, report=None):
        return evaluate_gate(report or passing_report(), SYMBOL, self.config)

    def test_all_exact_boundaries_pass(self):
        self.assertEqual(self.gate()["result"], "PASS")

    def test_one_failure_becomes_discovery_failed(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["ask_released_base"] = .249
        self.assertEqual(self.result(report)["new_status"], "DISCOVERY_FAILED")

    def test_each_side_and_horizon_requires_ten_samples(self):
        for side in ("BID", "ASK"):
            for horizon in (1, 5):
                report = passing_report()
                report["stateful_queue_free_proxy"]["scenarios"][0]["sides"][side]["ALL"][f"valid_post_fill_move_{horizon}s_samples"] = 9
                self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_missing_required_field_is_not_evaluable(self):
        report = passing_report()
        del report["stateful_queue_free_proxy"]["scenarios"][0]["sides"]["ASK"]["ALL"]["negative_post_fill_move_5s_ratio"]
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_null_required_containers_and_nonfinite_metrics_fail_closed(self):
        for container in ("inventory", "sides"):
            report = passing_report()
            report["stateful_queue_free_proxy"]["scenarios"][0][container] = None
            self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")
        report = passing_report()
        report["window_spread_p50_bps"] = None
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_reference_cell_must_be_exact(self):
        for key, value in (("distance_bps", 1), ("rearm_delay_ms", 0), ("requote_latency_ms", 0), ("tick_mode", "USER_SUPPLIED")):
            report = passing_report()
            report["stateful_queue_free_proxy"]["scenarios"][0][key] = value
            self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_better_alternative_cell_cannot_rescue_reference_failure(self):
        report = passing_report()
        cells = report["stateful_queue_free_proxy"]["scenarios"]
        alternative = deepcopy(cells[0])
        alternative["distance_bps"] = 1
        cells.append(alternative)
        cells[0]["sides"]["BID"]["touch_supported_fill_ratio"] = .24
        self.assertEqual(self.gate(report)["result"], "FAIL")

    def test_bid_and_ask_touch_ratio_below_quarter_fail(self):
        for side in ("BID", "ASK"):
            report = passing_report()
            report["stateful_queue_free_proxy"]["scenarios"][0]["sides"][side]["touch_supported_fill_ratio"] = .249
            self.assertEqual(self.gate(report)["result"], "FAIL")

    def test_median_cap_rule_twenty_minus_four_fails_ten_minus_24_passes(self):
        for spread, median, expected in ((20, -4, "FAIL"), (10, -2.4, "PASS"), (10, -2.6, "FAIL"), (20, -3, "PASS")):
            with self.subTest(spread=spread, median=median):
                report = passing_report()
                report["window_spread_p50_bps"]["values"][SYMBOL] = spread
                report["stateful_queue_free_proxy"]["scenarios"][0]["sides"]["ASK"]["ALL"]["post_fill_move_5s_bps"]["p50"] = median
                self.assertEqual(self.gate(report)["result"], expected)

    def test_negative_ratio_each_side_horizon_has_upper_bound(self):
        for side in ("BID", "ASK"):
            for horizon in (1, 5):
                report = passing_report()
                report["stateful_queue_free_proxy"]["scenarios"][0]["sides"][side]["ALL"][f"negative_post_fill_move_{horizon}s_ratio"] = .501
                self.assertEqual(self.gate(report)["result"], "FAIL")

    def test_release_ratio_zero_denominator_is_not_evaluable(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["bid_acquired_base"] = 0
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_release_ratio_is_released_over_acquired_base(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"].update(bid_acquired_base=2, ask_released_base=.499)
        result = self.gate(report)
        self.assertEqual(result["result"], "FAIL")
        self.assertEqual(result["metrics"]["release_ratio"], .2495)

    def test_blocked_fraction_boundary(self):
        report = passing_report()
        inv = report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]
        inv["bid_blocked_observation_fraction"] = .7501
        self.assertEqual(self.gate(report)["result"], "FAIL")
        inv["bid_blocked_observation_fraction"] = None
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_missing_window_spread_never_uses_prescreen_spread(self):
        report = passing_report()
        del report["window_spread_p50_bps"]
        report["spread_p50_bps"] = 100
        report["prescreen_spread_p50_bps"] = 100
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_wrong_spread_definition_is_not_evaluable(self):
        report = passing_report()
        report["window_spread_p50_bps"]["definition"]["max_gap_seconds"] = None
        self.assertEqual(self.gate(report)["result"], "NOT_EVALUABLE")

    def test_observation_shorter_than_25_minutes_is_not_evaluable(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["observation_monotonic_ms"] = 25 * 60_000 - 1
        result = self.gate(report)
        self.assertEqual(result["result"], "NOT_EVALUABLE")
        self.assertIn("OBSERVATION_TOO_SHORT", result["reason_codes"])

    def test_capital_mismatch_rejected_and_not_counted(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["capital_budget_usdt_decimal"] = "20"
        self.assertEqual(self.result(report)["reason_codes"], ["CAPITAL_BUDGET_MISMATCH"])
        self.assertEqual(counters(self.registry.load(), "campaign")["discovery_windows_completed"], 0)

    def test_invalid_capture_is_not_evaluable(self):
        self.assertEqual(evaluate_gate(passing_report(), SYMBOL, self.config, capture_valid=False)["result"], "NOT_EVALUABLE")

    def test_insufficient_evidence_is_recorded_in_completed_denominator(self):
        report = passing_report()
        del report["window_spread_p50_bps"]
        self.assertEqual(self.result(report)["new_status"], "DISCOVERY_NOT_EVALUABLE")
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["discovery_windows_completed"], 1)
        self.assertEqual(counts["discovery_windows_evaluable"], 0)
        self.assertEqual(len(counts["observed_window_durations"]), 1)


class ConfirmationAndAccountingTests(DiscoveryTestCase):
    def test_discovery_alone_never_confirms(self):
        self.discover()
        self.assertEqual(manager.status(self.registry, "campaign", NOW)["confirmed_candidates"], [])

    def test_independent_second_pass_at_minimum_gap_confirms(self):
        result = self.confirm()
        self.assertEqual(result["new_status"], "CONFIRMED_CANDIDATE")
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["confirmation_windows_completed"], 1)
        self.assertEqual(counts["confirmed_candidates_found"], 1)

    def test_same_capture_is_rejected_without_confirmation_denominator(self):
        result = self.confirm(session="discovery")
        self.assertEqual(result["reason_codes"], ["SAME_CAPTURE"])
        self.assertEqual(counters(self.registry.load(), "campaign")["confirmation_windows_completed"], 0)

    def test_overlapping_capture_is_rejected(self):
        result = self.confirm(gap=-.25)
        self.assertEqual(result["reason_codes"], ["OVERLAPPING_WINDOW"])

    def test_too_close_capture_is_rejected_and_recorded(self):
        result = self.confirm(gap=5.99)
        self.assertEqual(result["reason_codes"], ["CONFIRMATION_GAP_TOO_SHORT"])
        self.assertEqual(self.registry.load()[-1]["event_type"], "REGISTRATION_REJECTED")
        self.assertEqual(counters(self.registry.load(), "campaign")["confirmation_windows_completed"], 0)

    def test_independent_fail_is_final_in_same_campaign_no_retry(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["ask_released_base"] = .1
        self.assertEqual(self.confirm(report)["new_status"], "CONFIRMATION_FAILED")
        before = len(self.registry.load())
        self.assertEqual(len(self.registry.load()), before)
        now = NOW + timedelta(days=8)
        self.refresh(now)
        plan = self.plan(now)
        self.assertNotIn(SYMBOL, plan["selected_symbols"])
        self.assertEqual(plan["skipped"][0]["reason_code"], "NEW_RESEARCH_DECISION_REQUIRED")

    def test_insufficient_confirmation_is_recorded(self):
        report = passing_report()
        del report["window_spread_p50_bps"]
        self.assertEqual(self.confirm(report)["new_status"], "CONFIRMATION_NOT_EVALUABLE")
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["confirmation_windows_completed"], 1)
        self.assertEqual(counts["confirmation_windows_evaluable"], 0)

    def test_distinct_symbols_considered_uses_full_artifact_and_planned_is_separate(self):
        self.plan(size=1)
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["distinct_symbols_considered"], 4)
        self.assertEqual(counts["distinct_symbols_planned"], 1)
        self.assertEqual(counts["prescreen_universe_sizes"][0]["structural_universe_size_at_prescreen"], 1500)

    def test_failed_windows_stay_in_history_and_denominator(self):
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["ask_released_base"] = .1
        self.result(report)
        count = counters(self.registry.load(), "campaign")
        self.assertEqual(count["discovery_windows_completed"], 1)
        self.assertEqual(count["discovery_windows_evaluable"], 1)
        self.assertEqual(count["discovery_candidates_found"], 0)

    def test_multi_symbol_capture_counts_one_window_per_symbol(self):
        plan = self.profile()
        self.result(plan=plan)
        self.profile(plan, symbol="INJ/USDT")
        self.result(plan=plan, symbol="INJ/USDT")
        counts = counters(self.registry.load(), "campaign")
        self.assertEqual(counts["discovery_windows_completed"], 2)
        self.assertEqual(counts["distinct_symbols_observed"], 2)

    def test_unresolved_profile_is_visible_until_explicit_drop_or_capture(self):
        self.profile()
        self.assertTrue(manager.status(self.registry, "campaign", NOW)["unresolved_profiles"])

    def test_artifact_hash_mismatch_rejected_without_mutating_status(self):
        plan = self.profile()
        report, summary = self.artifacts()
        with summary.open("ab") as stream:
            stream.write(b" \n")
        outcome = manager.register_r2(self.registry, "campaign", plan["batch_id"], SYMBOL, report, summary, NOW)
        self.assertEqual(outcome["reason_codes"], ["SUMMARY_SHA256_MISMATCH_OR_MISSING"])

    def test_null_capture_validation_is_not_evaluable_and_preserved(self):
        report = passing_report()
        report["capture_validation"] = None
        outcome = self.result(report)
        self.assertEqual(outcome["new_status"], "DISCOVERY_NOT_EVALUABLE")
        self.assertEqual(counters(self.registry.load(), "campaign")["distinct_symbols_observed"], 0)

    def test_profile_cannot_disappear_into_capture_after_drop(self):
        plan = self.profile(reason="MANUAL_DECISION")
        with self.assertRaisesRegex(ValueError, "dropped profile"):
            self.result(plan=plan)

    def test_one_batch_symbol_cannot_be_retested_until_a_pass(self):
        plan = self.profile()
        report = passing_report()
        report["stateful_queue_free_proxy"]["scenarios"][0]["inventory"]["ask_released_base"] = .1
        self.result(report, plan=plan)
        outcome = self.result(session="another", plan=plan)
        self.assertEqual(outcome["reason_codes"], ["BATCH_SYMBOL_ALREADY_EVALUATED"])
        self.assertEqual(counters(self.registry.load(), "campaign")["discovery_windows_completed"], 1)


class CacheAndCLITests(DiscoveryTestCase):
    def test_valid_structural_cache_avoids_recomputation(self):
        with patch.object(manager, "filter_gate0", side_effect=AssertionError("should hit cache")):
            result = manager.refresh_universe(self.directory, self.universe_path, NOW, self.config)
        self.assertEqual(result, {"cache_hits": 4, "cache_misses": 0})

    def test_expired_cache_requires_explicit_refresh_and_never_network(self):
        with self.assertRaisesRegex(ValueError, "UNIVERSE_CACHE_MISS_OR_EXPIRED"):
            self.plan(NOW + timedelta(hours=24))

    def test_explicit_universe_refresh_bypasses_hit(self):
        with patch.object(manager, "filter_gate0", wraps=manager.filter_gate0) as filter_:
            manager.refresh_universe(self.directory, self.universe_path, NOW, self.config, force=True)
            self.assertEqual(filter_.call_count, 1)

    def history(self, days=30):
        path = self.root / "history.json"
        atomic_write(path, {"generated_at_utc": stamp(NOW), "source_id": "saved-OHLCV", "source_version": "fixture",
            "records": [{"symbol": SYMBOL, "market_id": "DOTUSDT", "requested_history_days": days,
                         "candles": [[int((NOW - timedelta(days=days)).timestamp() * 1000), 10, 11, 9, 10, 1]]}]})
        return path

    def test_history_hit_ttl_and_weaker_proof(self):
        manager.refresh_history(self.directory, self.history(), NOW, self.config)
        cache = manager.load_cache(self.directory)
        self.assertTrue(manager.history_hit(cache, SYMBOL, 30, NOW, self.config))
        self.assertFalse(manager.history_hit(cache, SYMBOL, 90, NOW, self.config))
        self.assertFalse(manager.history_hit(cache, SYMBOL, 30, NOW + timedelta(days=7), self.config))

    def test_explicit_history_refresh_bypasses_cached_proof(self):
        path = self.history()
        manager.refresh_history(self.directory, path, NOW, self.config)
        with patch.object(manager, "evaluate_market_history", side_effect=AssertionError("cached proof reused")):
            self.assertEqual(manager.refresh_history(self.directory, path, NOW, self.config)["cache_hits"], 1)
        with patch.object(manager, "evaluate_market_history", wraps=manager.evaluate_market_history) as evaluate:
            manager.refresh_history(self.directory, path, NOW, self.config, force=True)
            self.assertEqual(evaluate.call_count, 1)

    def test_identity_change_invalidates_history(self):
        manager.refresh_history(self.directory, self.history(), NOW, self.config)
        self.refresh(NOW, {SYMBOL: {"id": "NEW_DOT"}})
        self.assertNotIn(SYMBOL, manager.load_cache(self.directory)["history"])

    def test_cache_contains_no_dynamic_market_metrics(self):
        cache = self.directory / "market_universe_cache.json"
        text = cache.read_text()
        for key in ("spread_bps", "quote_volume", "volatility", "post_fill", "depth"):
            self.assertNotIn(key, text)

    def test_missing_history_proof_skips_when_campaign_requires_it(self):
        self.registry = Registry(self.root / "history_state")
        manager.init_campaign(self.registry, "campaign", NOW, 30, min_market_history_days=30)
        cache = manager.load_cache(self.directory)
        rows, identity, size = manager.prescreen_artifact(self.prescreen_path)
        result = manager.build_plan(self.registry.load(), "campaign", rows, identity, size, cache, NOW, 2)
        self.assertEqual(result["selected_symbols"], [])
        self.assertEqual(result["skipped_counts"], {"HISTORY_PROOF_MISSING_EXPIRED_OR_WEAKER": 4})

    def test_cli_plan_and_status_with_explicit_clock_and_temporary_state(self):
        plan_path, status_path = self.root / "plan.json", self.root / "status.json"
        common = ["--campaign-id", "campaign", "--state-dir", str(self.directory), "--now", stamp(NOW)]
        with redirect_stdout(StringIO()):
            self.assertEqual(manager.main(["plan", *common, "--prescreen", str(self.prescreen_path),
                "--batch-size", "2", "--output", str(plan_path), "--output-md", str(self.root / "plan.md")]), 0)
            self.assertEqual(manager.main(["status", *common, "--output", str(status_path)]), 0)
        self.assertEqual(json.loads(plan_path.read_text())["selected_symbols"], list(SYMBOLS[:2]))
        self.assertEqual(json.loads(status_path.read_text())["campaign_counts"]["distinct_symbols_planned"], 2)

    def test_cli_rejects_non_utc_clock(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            manager.main(["status", "--campaign-id", "campaign", "--state-dir", str(self.directory),
                          "--now", "2026-10-06T14:00:00+02:00"])

    def test_cli_outputs_cannot_overwrite_registry(self):
        before = self.registry.path.read_bytes()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            manager.main(["plan", "--campaign-id", "campaign", "--state-dir", str(self.directory), "--now", stamp(NOW),
                "--prescreen", str(self.prescreen_path), "--batch-size", "1", "--output", str(self.registry.path)])
        self.assertEqual(before, self.registry.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
