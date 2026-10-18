"""Saved-data replay, adversarial support geometry and fail-closed offline CLI."""
import contextlib
import copy
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research import coverage_integrity_diagnostic as d
from market_data.market_files.mexc_client import REQUIRED_READY_FIELDS, is_state_ready, is_state_fresh
from market_data.market_files.book_integrity import BookStatus, BookValidity

SOURCE = Path(__file__).resolve().parents[2]/"docs/MARKOUT_TOLERANCE_COUNTERFACTUAL_V1/evidence/source_targeted.json"


def series(rows):
    return {name: copy.deepcopy(rows) for name in d.SERIES}


class IntervalGeometryTests(unittest.TestCase):
    def metric(self, rows, start=0., end=2., gap=1., requested=2.):
        return d.coverage_metrics(series(rows), start, end, gap, requested)

    def test_inclusive_gap_boundary_and_next_float(self):
        for delta, expected in ((math.nextafter(1., 0.), math.nextafter(1., 0.)),
                                (1., 1.), (math.nextafter(1., math.inf), 0.)):
            self.assertEqual(self.metric([[0., 2.], [delta, 3.]])["native_included_seconds"], expected)

    def test_whole_gap_removed_not_just_excess(self):
        r = self.metric([[0., 1.], [1.01, 1.], [1.5, 1.]])
        self.assertEqual(r["native_included_seconds"], 1.5-1.01)
        self.assertEqual(r["channels"][d.SERIES[0]]["excluded_gap_seconds"], 1.01)

    def test_duplicate_timestamp_zero_duration_last_duplicate_starts_next_interval(self):
        r = self.metric([[0., None], [0., 2.], [1., 3.], [2., 4.]])
        self.assertEqual(r["native_included_seconds"], 2.)
        self.assertEqual(r["channels"][d.SERIES[0]]["duplicate_intervals"], 1)

    def test_unordered_timestamps_rejected_never_sorted(self):
        with self.assertRaisesRegex(ValueError, "unordered"):
            self.metric([[0., 1.], [1., 2.], [.5, 3.]])

    def test_nonfinite_or_boolean_timestamps_rejected(self):
        for t in (None, math.nan, math.inf, -math.inf, True, 10**1000):
            with self.subTest(t=str(t)), self.assertRaises(ValueError):
                self.metric([[0., 1.], [t, 2.]])

    def test_null_and_nonfinite_current_values_follow_native_skips(self):
        for value in (None, math.nan, math.inf, -math.inf, 10**1000):
            r = self.metric([[0., value], [1., 2.], [2., 3.]])
            self.assertEqual(r["native_included_seconds"], 1.)
            c = r["channels"][d.SERIES[0]]
            self.assertEqual(c["invalid_value_seconds"], 1.)
            if value is not None:
                self.assertFalse(c["profile_values_compatible"])

    def test_invalid_next_value_does_not_invalidate_current_hold(self):
        self.assertEqual(self.metric([[0., 2.], [1., None]])["native_included_seconds"], 1.)

    def test_boolean_and_string_values_are_malformed(self):
        for value in (True, "2"):
            with self.assertRaises(ValueError):
                self.metric([[0., value], [1., 2.]])

    def test_missing_empty_single_sample_have_no_duration(self):
        for rows in ([], [[1., 2.]]):
            r = self.metric(rows)
            self.assertEqual(r["native_included_seconds"], 0.)
            self.assertEqual(r["intersection_seconds"], 0.)
            self.assertIsNone(r["conditional_value_completeness_ratio"])
        with self.assertRaises(ValueError):
            self.metric(None)

    def test_missing_nonpositive_and_nonfinite_windows_rejected(self):
        for start, end in ((None, 2.), (0., None), (0., 0.), (2., 0.), (0., math.inf),
                           (-1e308, 1e308), (False, 2.)):
            with self.assertRaises(ValueError):
                self.metric([], start=start, end=end)

    def test_nonpositive_gap_and_requested_denominator_rejected(self):
        for value in (0., -1., None, math.nan, math.inf, True):
            with self.assertRaises(ValueError):
                self.metric([], gap=value)
            with self.assertRaises(ValueError):
                self.metric([], requested=value)

    def test_disjoint_supports_min_can_claim_positive_coverage_when_joint_zero(self):
        rows = {d.SERIES[0]: [[0., 1.], [1., None], [3., 1.]],
                d.SERIES[1]: [[0., None], [1., 1.], [2., None], [3., 1.]],
                d.SERIES[2]: [[0., None], [2., 1.], [3., 1.]]}
        r = d.coverage_metrics(rows, 0., 3., 1., 3.)
        self.assertEqual(r["native_coverage_ratio"], 1/3)
        self.assertEqual(r["intersection_coverage_ratio"], 0.)
        self.assertEqual(r["min_overstatement_seconds"], 1.)

    def test_partial_intersection_has_exact_support_duration(self):
        rows = {d.SERIES[0]: [[0., 1.], [2., 1.]],
                d.SERIES[1]: [[1., 1.], [3., 1.]],
                d.SERIES[2]: [[.5, 1.], [2.5, 1.]]}
        r = d.coverage_metrics(rows, 0., 3., 2., 3.)
        self.assertEqual(r["intersection_seconds"], 1.)
        self.assertEqual(r["min_overstatement_seconds"], 1.)

    def test_window_edges_inclusive_but_never_extrapolate(self):
        r = self.metric([[.25, 1.], [1.25, 1.]])
        self.assertEqual(r["native_included_seconds"], 1.)
        self.assertEqual(r["channels"][d.SERIES[0]]["boundary_unobserved_seconds"], 1.)
        for rows in ([[-.001, 1.], [1., 1.]], [[0., 1.], [2.001, 1.]]):
            with self.assertRaises(ValueError):
                self.metric(rows)

    def test_requested_denominator_only_differs_from_clipped_coverage(self):
        r = self.metric([[0., 1.], [1., 1.], [2., 1.]], requested=1.)
        self.assertEqual(r["native_coverage_ratio"], 1.)
        self.assertEqual(r["requested_denominator_only_ratio"], 2.)
        self.assertEqual(r["requested_anchored_intersection_ratio"], 1.)

    def test_conditioned_completeness_can_hide_large_gaps(self):
        r = self.metric([[0., 1.], [.1, 1.], [2., 1.]])
        self.assertEqual(r["native_coverage_ratio"], .05)
        self.assertEqual(r["conditional_value_completeness_ratio"], 1.)

    def test_loss_partition_does_not_double_count_invalid_long_gap(self):
        r = self.metric([[.25, None], [1.5, 1.], [2., 1.]])
        c = r["channels"][d.SERIES[0]]
        self.assertEqual(c["excluded_gap_seconds"], 1.25)
        self.assertEqual(c["finite_value_gap_loss_seconds"], 0.)
        self.assertEqual(sum(c[k] for k in ("included_seconds", "finite_value_gap_loss_seconds",
            "invalid_value_seconds", "boundary_unobserved_seconds")), 2.)

    def test_intersection_and_union_preserve_measure_not_overlap_count(self):
        self.assertEqual(d.union([(0., 1.), (.5, 2.), (2., 3.), (4., 5.)]), [(0., 3.), (4., 5.)])
        self.assertEqual(d.duration(d.intersect([(0., 1.), (1., 2.)], [(.5, 1.5)])), 1.)


class AcquiredCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document, cls.digest = d.load_evidence(SOURCE, d.SOURCE_SHA256)
        cls.result = d.analyze(cls.document)

    def test_original_hash_and_all_nine_canonical_baseline_checks(self):
        self.assertEqual(self.digest, d.SOURCE_SHA256)
        self.assertTrue(self.result["baseline_verification"]["passed"])
        self.assertEqual(len(self.result["baseline_verification"]["checks"]), 9)
        self.assertTrue(all(c["rebuilt_sha256"] == c["acquired_sha256"] for c in self.result["baseline_verification"]["checks"]))

    def test_baseline_times_losses_counts_and_synchronized_intersection(self):
        expected = [(475.9529993534088, 134.31200075149536, 33, 969, 231, 485),
                    (460.2449994087219, 150.02000069618225, 53, 958, 242, 568)]
        for p, (included, excluded, count, records, stale, repeated) in zip(self.result["pairs"], expected):
            r = p["baseline"]
            self.assertEqual(r["native_included_seconds"], included)
            self.assertEqual(r["intersection_seconds"], included)
            self.assertEqual(r["native_excluded_seconds"], excluded)
            self.assertEqual(r["window_seconds"], 610.2650001049042)
            self.assertEqual(p["diagnostics_as_recorded"]["recorded_samples"], records)
            self.assertEqual(p["diagnostics_as_recorded"]["skipped_not_fresh"], stale)
            self.assertEqual(p["snapshot_evidence"]["identical_consecutive_values"], repeated)
            self.assertTrue(p["snapshot_evidence"]["all_four_clocks_equal"])
            for c in r["channels"].values():
                self.assertEqual(c["excluded_gap_intervals"], count)
                self.assertEqual(c["excluded_gap_seconds"], excluded)
                self.assertEqual(c["invalid_value_seconds"], 0.)
                self.assertEqual(c["boundary_unobserved_seconds"], 0.)

    def test_all_ten_scenarios_exact_times_and_monotonic_sensitivity(self):
        expected = [[20., 475.9529993534088, 475.9529993534088, 482.0629994869232, 491.23899936676025],
                    [17., 460.2449994087219, 460.2449994087219, 471.396999835968, 486.63899993896484]]
        for p, times in zip(self.result["pairs"], expected):
            self.assertEqual([r["native_included_seconds"] for r in p["scenarios"]], times)
            for r in p["scenarios"]:
                self.assertEqual(r["min_overstatement_seconds"], 0.)
                self.assertEqual(r["intersection_seconds"], r["native_included_seconds"])

    def test_saved_profile_or_diagnostic_divergence_stops_all_sensitivity(self):
        for component in ("profiles", "observation_diagnostics", "selector_results"):
            doc = copy.deepcopy(self.document)
            if component == "profiles":
                doc[component][0]["coverage_ratio"] += .001
            elif component == "observation_diagnostics":
                doc[component]["IOTX/USDT"]["coverage_ratio"] += .001
            else:
                doc[component] = []
            r = d.analyze(doc)
            self.assertFalse(r["baseline_verification"]["passed"])
            self.assertEqual(r["pairs"], [])
            self.assertIn("interrotta", d.markdown(r))

    def test_no_mutation_and_reproducible_complete_output(self):
        before = d.canonical(self.document)
        self.assertEqual(d.canonical(self.result), d.canonical(d.analyze(self.document)))
        self.assertEqual(d.canonical(self.document), before)

    def test_unknown_freshness_and_schedule_are_unavailable_not_zero(self):
        for p in self.result["pairs"]:
            self.assertIsNone(p["attribution"]["ticker_stale"])
            self.assertIsNone(p["attribution"]["scheduling_seconds"])

    def test_invalid_count_or_missing_window_is_rejected(self):
        for kind in ("count", "rejected", "window", "cadence"):
            doc = copy.deepcopy(self.document)
            if kind == "count":
                doc["observation_diagnostics"]["IOTX/USDT"]["sample_attempts"] = 0
            elif kind == "rejected":
                doc["observation_diagnostics"]["IOTX/USDT"]["skipped_not_fresh"] = -1
            elif kind == "cadence":
                doc["configuration"]["observation"]["sample_interval_seconds"] = 0
            else:
                del doc["targeted_research"]["sample_evidence"]["IOTX/USDT"]["observation_buffer"]["window_end"]
            with self.assertRaises((ValueError, KeyError)):
                d.analyze(doc)


class OfflineCLITests(unittest.TestCase):
    def test_cli_replays_reproducibly_with_network_disabled(self):
        with tempfile.TemporaryDirectory() as tmp, patch("socket.socket", side_effect=AssertionError("network forbidden")), \
                patch("socket.getaddrinfo", side_effect=AssertionError("DNS forbidden")), contextlib.redirect_stdout(io.StringIO()):
            first, second = Path(tmp)/"first", Path(tmp)/"second"
            for output in (first, second):
                self.assertEqual(d.main(["--input", str(SOURCE), "--output", str(output)]), 0)
            for name in ("coverage.json", "coverage.md"):
                self.assertEqual((first/name).read_bytes(), (second/name).read_bytes())
            result = json.loads((first/"coverage.json").read_bytes())
            self.assertTrue(result["provenance"]["input_integrity_verified"])
            self.assertFalse(result["policy_changed"])
            self.assertEqual(d.main(["--input", str(SOURCE), "--output", str(first)]), 2)

    def test_altered_input_stops_before_analysis_or_output_creation(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path, output = Path(tmp)/"altered.json", Path(tmp)/"result"
            path.write_bytes(SOURCE.read_bytes()+b" ")
            with patch.object(d, "analyze", side_effect=AssertionError("must not analyze corrupt input")):
                self.assertEqual(d.main(["--input", str(path), "--output", str(output)]), 2)
            self.assertFalse(output.exists())

    def test_expected_digest_is_independent_and_well_formed(self):
        for digest in (None, "", "0"*64, "x"*64):
            with self.assertRaises(ValueError):
                d.load_evidence(SOURCE, digest)

    def test_strict_json_rejects_nonfinite_and_duplicate_keys_even_when_hash_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            for raw in (b'{"x":NaN}', b'{"x":1,"x":2}'):
                path = Path(tmp)/"invalid.json"
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    d.load_evidence(path, hashlib.sha256(raw).hexdigest())

    def test_invalid_document_types_are_controlled_cli_failure(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            for i, doc in enumerate((None, [], {"metadata": None}, {"payload": []})):
                path, output = Path(tmp)/f"input{i}.json", Path(tmp)/f"out{i}"
                raw = json.dumps(doc).encode()
                path.write_bytes(raw)
                self.assertEqual(d.main(["--input", str(path), "--output", str(output),
                    "--expected-sha256", hashlib.sha256(raw).hexdigest()]), 2)
                self.assertFalse(output.exists())


class FreshnessAuditContractTests(unittest.TestCase):
    """Critical distinctions used in the report, checked against unchanged native functions."""
    def raw(self):
        return dict({name: 1 for name in REQUIRED_READY_FIELDS}, ticker_received_ms=8000,
                    depth_received_ms=8000, flow_updated_ms=8000)

    def fresh(self, raw):
        return is_state_fresh(raw, 10000, 2000, 2000, 2000)

    def test_each_channel_inclusive_boundary_stale_and_negative_age(self):
        self.assertTrue(self.fresh(self.raw()))
        for clock in ("ticker_received_ms", "depth_received_ms", "flow_updated_ms"):
            for stamp in (7999, 10001, None):
                raw = self.raw()
                raw[clock] = stamp
                self.assertFalse(self.fresh(raw))

    def test_ready_and_fresh_are_distinct_and_trade_age_is_not_freshness_clock(self):
        raw = self.raw()
        self.assertTrue(is_state_ready(raw))
        self.assertTrue(self.fresh(raw))  # trade received time is 1 ms, much older than the channels
        raw["flow_updated_ms"] = None
        self.assertTrue(is_state_ready(raw))
        self.assertFalse(self.fresh(raw))

    def test_nonconsumable_book_fails_both_checks_and_counters_can_overlap(self):
        raw = self.raw()
        raw["_book_status"] = BookStatus(symbol="TEST/USDT", state=BookValidity.INVALID)
        self.assertFalse(is_state_ready(raw))
        self.assertFalse(self.fresh(raw))

    def test_cli_baseline_mismatch_emits_failure_evidence_without_scenarios(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            document = json.loads(SOURCE.read_bytes())
            document["profiles"][0]["coverage_ratio"] += .01
            raw = json.dumps(document).encode()
            path, output = Path(tmp)/"mismatch.json", Path(tmp)/"out"
            path.write_bytes(raw)
            self.assertEqual(d.main(["--input", str(path), "--output", str(output),
                "--expected-sha256", hashlib.sha256(raw).hexdigest()]), 2)
            result = json.loads((output/"coverage.json").read_bytes())
            self.assertEqual(result["pairs"], [])
            self.assertFalse(result["baseline_verification"]["passed"])


if __name__ == "__main__":
    unittest.main()
