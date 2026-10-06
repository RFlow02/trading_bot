"""Pure saved-profile audit tests, independent of exchange/network imports."""
import contextlib
from copy import deepcopy
from dataclasses import asdict, replace
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from pair_selection.selector_files import pair_selector as selector
from research import audit_pair_selection_run1 as audit

CRITERIA = Path(__file__).resolve().parent / "fixtures/pair_selector_run1_criteria.txt"


def config():
    return selector.SelectorConfig(600, 0.6, 5, 0.8, 0.8, 1000000, 1.0, 5)


def profile(symbol="TEST/USDT"):
    times = list(range(0, 901, 100))
    counts = {side: {horizon: dict(count=20, median_markout_bps=0.0, negative_ratio=0.1)
                     for horizon in (1.0, 5.0)} for side in ("BID", "ASK")}
    return selector.build_pair_profile(
        symbol=symbol, window_start=0, window_end=900,
        spread_samples=list(zip(times, [10]*10)),
        bid_depth_samples=list(zip(times, [1600, 1500]*5)), ask_depth_samples=list(zip(times, [1700, 1500]*5)),
        returns=[1, -1, 1, -1, 1, -1], volatilities=[1, 1.2, 1.1],
        spread_threshold_bps=1, order_notional=10, max_depth_participation_ratio=0.01,
        volatility_thresholds_bps=[0.5, 1, 2], volatility_horizon_seconds=1,
        volatility_window_size=5, max_gap_seconds=100,
        markout_profile=deepcopy(counts), post_fill_move_profile=deepcopy(counts),
    )


class PureAuditTests(unittest.TestCase):
    def test_min_max_boundaries_and_unavailable_are_preserved(self):
        for evaluate in (selector.evaluate_min_gate, selector.evaluate_max_gate):
            self.assertEqual(evaluate("gate", 5, 5).status, "PASS")
            self.assertEqual(evaluate("gate", None, 5).status, "UNAVAILABLE")
        self.assertEqual(selector.evaluate_min_gate("gate", 4.99, 5).status, "FAIL")
        self.assertEqual(selector.evaluate_max_gate("gate", 5.01, 5).status, "FAIL")

    def test_depth_required_notional_and_weaker_side(self):
        built = profile()
        self.assertEqual(built.required_depth, 10/0.01)
        modified = replace(built, bid_depth_persistence_ratio=0.2, ask_depth_persistence_ratio=0.99,
                           two_sided_depth_persistence=selector.two_sided_min(0.2, 0.99))
        self.assertEqual(modified.two_sided_depth_persistence, 0.2)
        self.assertEqual(selector.evaluate_hard_gates(modified, config())["two_sided_depth_persistence"].status, "FAIL")
        self.assertIsNone(selector.two_sided_min(None, 0.99))

    def test_post_fill_count_uses_minimum_and_correct_horizon_not_gross_markout(self):
        built = profile()
        built.post_fill_move_profile["BID"][1.0]["count"] = 40
        built.post_fill_move_profile["ASK"][1.0]["count"] = 4
        built.post_fill_move_profile["ASK"][5.0]["count"] = 100
        gate = selector.evaluate_hard_gates(built, config())["post_fill_move_sample_count"]
        self.assertEqual(gate.observed, 4)
        self.assertEqual(gate.status, "FAIL")

    def test_json_numeric_horizon_keys_are_restored_without_mutating_input(self):
        record = json.loads(json.dumps(asdict(profile())))
        original = deepcopy(record)
        restored = audit.restore_profile(record)
        self.assertEqual(restored.post_fill_move_profile["BID"][1.0]["count"], 20)
        self.assertEqual(record, original)

    def test_manual_protocol_pass_and_exact_boundaries(self):
        built = replace(profile(), spread_p25_bps=5, spread_p50_bps=10)
        for side in ("BID", "ASK"):
            for horizon in (1.0, 5.0):
                built.post_fill_move_profile[side][horizon].update(count=10, median_markout_bps=-2.5, negative_ratio=0.5)
                built.markout_profile[side][horizon]["count"] = 10
        self.assertEqual(audit.manual_protocol(built)["classification"], "PASS")

    def test_manual_protocol_fail_at_five_seconds_weaker_side(self):
        built = profile()
        built.post_fill_move_profile["ASK"][5.0]["median_markout_bps"] = -3
        result = audit.manual_protocol(built)
        self.assertEqual(result["classification"], "FAIL")
        self.assertEqual(result["horizons"][1]["weaker_median_bps"], -3)

    def test_manual_negative_ratio_uses_worst_side(self):
        built = profile()
        built.post_fill_move_profile["BID"][1.0]["negative_ratio"] = 0.51
        self.assertEqual(audit.manual_protocol(built)["classification"], "FAIL")

    def test_manual_insufficient_samples_take_not_evaluable_precedence(self):
        built = profile()
        built.post_fill_move_profile["ASK"][1.0]["count"] = 4
        built.post_fill_move_profile["ASK"][5.0]["negative_ratio"] = 0.8
        result = audit.manual_protocol(built)
        self.assertEqual(result["classification"], "NOT_EVALUABLE")
        self.assertIn("FAIL", [row["status"] for row in result["reasons"]])

    def test_missing_metrics_are_not_zero_or_pass(self):
        built = replace(profile(), post_fill_move_profile=None)
        self.assertEqual(audit.manual_protocol(built)["classification"], "NOT_EVALUABLE")
        self.assertEqual(selector.evaluate_hard_gates(built, config())["post_fill_move_sample_count"].status, "UNAVAILABLE")


class FileAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.input = self.folder/"pair_selection.json"
        self.config = self.folder/"selector_config.json"
        self.criteria = self.folder/"selection_criteria.txt"
        self.config.write_text(json.dumps(asdict(config())), encoding="utf-8")
        self.criteria.write_bytes(CRITERIA.read_bytes())
        (self.folder/"exit_code.txt").write_text("0\n", encoding="utf-8")
        (self.folder/"terminal.log").write_text("offline fixture\n", encoding="utf-8")
        built = profile()
        live = [built.symbol, "MISSING/USDT"]
        observation = dict(sample_interval_seconds=100, sample_attempts=10, max_warmup_attempts=60,
                           max_ticker_age_ms=2000, max_depth_age_ms=2000, max_flow_age_ms=2000,
                           volatility_horizon_seconds=1, volatility_window_size=5, max_return_lag_seconds=0.25,
                           spread_threshold_bps=1, order_notional=10, max_depth_participation_ratio=0.01,
                           volatility_thresholds_bps=[0.5,1,2], max_gap_seconds=100,
                           markout_horizons=[1,5], markout_max_lag_seconds=0.25)
        self.data = dict(
            metadata=dict(format="pair_selector_live_runner_v1", status="PARTIAL", git_head="offline-fixture",
                          market_scope="PUBLIC MEXC SPOT ONLY", validated_mexc=dict(adapter="ValidatedMexc", book_policy="FAIL_STOP", transport_policy="FAIL_STOP", source_pins={})),
            configuration=dict(selector_config=dict(contents=asdict(config()), sha256=audit.sha256(self.config.read_bytes())),
                               requested_duration_seconds=1000, sample_interval_seconds=100, derived_sample_attempts=10,
                               prescreen=dict(prescreen_count=10,live_candidate_count=2,budget=10,min_quote_volume=500000,min_spread_bps=5,max_spread_bps=50), observation=observation),
            profiles=[asdict(built)], selector_results=[asdict(row) for row in selector.select_pairs([built], config())],
            live_observation_symbols=live,
            prescreen_candidates=[dict(symbol=symbol,spread_bps=10-index,quote_volume=600000,prescreen_rank=index+1,
                                       selected_for_live_observation=True, within_prescreen_count=True,
                                       status="SELECTED_FOR_OBSERVATION",exclusion_reason=None) for index,symbol in enumerate(live)],
            observation_diagnostics={built.symbol:dict(status="RANKED",sample_attempts=10,recorded_samples=10,
                                                       skipped_not_ready=0,skipped_not_fresh=0,coverage_ratio=built.coverage_ratio),
                                     live[1]:dict(status="WARMUP_FAILED",sample_attempts=0,recorded_samples=0,
                                                  warmup_attempts=60,warmup_last_ready=False,warmup_last_fresh=False)},
            pipeline_counts=dict(prescreen_candidate_count=2,live_observation_candidate_count=2,
                                 profiles_produced=1,selector_eligible_count=1,selector_rankable_count=1),
        )
        self.write_input()

    def write_input(self):
        self.input.write_text(json.dumps(self.data), encoding="utf-8")

    def run_audit(self):
        return audit.audit_files(self.input, self.config, self.criteria)

    def test_exact_gate_reconstruction_and_hashes(self):
        original = self.input.read_bytes()
        result = self.run_audit()
        self.assertEqual(result["verdict"]["gate_application_correctness"], "PASS")
        self.assertEqual(result["mismatches"], [])
        self.assertEqual(len(result["symbols"][0]["gates"]), 7)
        self.assertTrue(all(row["result"] == "MATCH" for row in result["symbols"][0]["gates"]))
        self.assertEqual(result["evidence"]["pair_selection.json"]["sha256"], audit.sha256(original))
        self.assertEqual(self.input.read_bytes(), original)

    def test_tampered_gate_status_is_a_blocker(self):
        self.data["selector_results"][0]["gate_results"]["two_sided_depth_persistence"]["status"] = "FAIL"
        self.write_input()
        result = self.run_audit()
        self.assertEqual(result["verdict"]["gate_application_correctness"], "BLOCKED_MISMATCH")
        self.assertTrue(any(row["path"].endswith("gate.two_sided_depth_persistence") for row in result["mismatches"]))

    def test_tampered_gate_observed_or_threshold_detected_even_if_status_same(self):
        self.data["selector_results"][0]["gate_results"]["coverage_ratio"]["threshold"] = 0.5
        self.write_input()
        self.assertTrue(any(row["path"].endswith("gate.coverage_ratio") for row in self.run_audit()["mismatches"]))

    def test_tampered_eligibility_does_not_promote_recomputed_rejection(self):
        built = replace(profile(), bid_depth_persistence_ratio=0.2, ask_depth_persistence_ratio=0.9,
                        two_sided_depth_persistence=0.2)
        self.data["profiles"] = [asdict(built)]
        self.data["selector_results"] = [asdict(row) for row in selector.select_pairs([built], config())]
        self.data["selector_results"][0].update(eligible=True, rankable=True)
        self.data["observation_diagnostics"]["TEST/USDT"]["status"] = "SELECTOR_REJECTED"
        self.data["pipeline_counts"].update(selector_eligible_count=0,selector_rankable_count=0)
        self.write_input()
        result = self.run_audit()
        self.assertEqual(result["verdict"]["gate_application_correctness"], "BLOCKED_MISMATCH")
        self.assertEqual(result["symbols"][0]["classification"], "SELECTOR_REJECTED")

    def test_depth_derivation_and_weaker_aggregation_tampering_detected(self):
        self.data["profiles"][0]["required_depth"] = 100
        self.data["profiles"][0]["two_sided_depth_persistence"] = 0.9
        self.write_input()
        paths = [row["path"] for row in self.run_audit()["mismatches"]]
        self.assertIn("TEST/USDT.required_depth", paths)
        self.assertIn("TEST/USDT.weaker_depth", paths)

    def test_missing_profile_is_not_selector_rejection(self):
        result = self.run_audit()["not_profiled"][0]
        self.assertFalse(result["selector_rejected"])
        self.assertEqual(result["classification"], "NOT_OBSERVABLE_UNDER_CURRENT_OBSERVER_CONTRACT")
        self.assertEqual(result["lifecycle"]["status"], "WARMUP_FAILED")

    def test_freshness_skips_distinct_from_selector_rejection(self):
        row = self.data["observation_diagnostics"]["TEST/USDT"]
        row.update(sample_attempts=12, skipped_not_fresh=2)
        self.data["configuration"]["requested_duration_seconds"] = 1200
        self.data["configuration"]["derived_sample_attempts"] = 12
        self.data["configuration"]["observation"]["sample_attempts"] = 12
        self.write_input()
        result = self.run_audit()["symbols"][0]
        self.assertEqual(result["classification"], "RANKED")
        self.assertEqual(result["observation"]["skipped_not_fresh"], 2)
        self.assertIn("per-channel ages were not saved", result["observation"]["freshness_interpretation"])

    def test_provenance_tampering_is_a_blocker(self):
        self.data["configuration"]["selector_config"]["sha256"] = "wrong"
        self.write_input()
        self.assertTrue(any(row["path"] == "selector_config.sha256" for row in self.run_audit()["mismatches"]))

    def test_protocol_changes_not_silently_interpreted(self):
        text = self.criteria.read_text(encoding="utf-8").replace("spread_p25_bps >= 5", "spread_p25_bps >= 6")
        self.criteria.write_text(text, encoding="utf-8")
        result = self.run_audit()
        self.assertEqual(result["verdict"]["gate_application_correctness"], "BLOCKED_MISMATCH")
        self.assertEqual(result["symbols"][0]["manual_protocol"]["classification"], "NOT_EVALUABLE")

    def test_deterministic_report_and_required_parameter_classes(self):
        self.assertEqual(self.run_audit(), self.run_audit())
        rows = {row["parameter"]:row for row in self.run_audit()["parameter_provenance"]}
        self.assertEqual(rows["min_two_sided_depth_persistence"]["classification"], "USER_FROZEN_RUN1")
        self.assertEqual(rows["max_depth_participation_ratio"]["classification"], "INHERITED_EXPLORATORY")
        self.assertEqual(rows["required_depth"]["classification"], "DERIVED")
        self.assertEqual(rows["adapter"]["classification"], "VALIDATED_INFRASTRUCTURE")

    def test_cli_writes_json_markdown_and_refuses_evidence_overwrite(self):
        output = self.folder/"audit.json"
        args = ["--input",str(self.input),"--selector-config",str(self.config),"--selection-criteria",str(self.criteria),"--output",str(output)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(args), 0)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["format"], audit.FORMAT)
        self.assertIn("Independent hard gates", output.with_suffix(".md").read_text(encoding="utf-8"))
        original = self.input.read_bytes()
        args[-1] = str(self.input)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            audit.main(args)
        self.assertEqual(self.input.read_bytes(), original)

    def test_import_does_not_load_ccxt_or_live_runner(self):
        text = subprocess.check_output([sys.executable, "-B", "-c",
            "import sys; import research.audit_pair_selection_run1; assert 'ccxt' not in sys.modules; assert 'research.run_pair_selection' not in sys.modules; print('offline')"], cwd=Path(__file__).resolve().parents[2], text=True)
        self.assertEqual(text.strip(), "offline")


if __name__ == "__main__":
    unittest.main()
