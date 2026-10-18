"""Exact saved-data replay and adversarial temporal semantics; no exchange or network."""
import copy
import contextlib
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research import markout_tolerance_diagnostic as diagnostic

SOURCE = Path(__file__).resolve().parents[2]/"docs/MARKOUT_TOLERANCE_COUNTERFACTUAL_V1/evidence/source_targeted.json"
SOURCE_SHA = "7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489"


def proxy(**changes):
    return dict(dict(fill_time=0.0, fill_price=100.0, entry_mid=100.0, side="BID"), **changes)


class TemporalTests(unittest.TestCase):
    def trace(self, mids, tolerance=.25, **changes):
        return diagnostic.temporal_trace([proxy(**changes)], mids, 1., tolerance)[0]

    def test_exact_inclusive_boundary_and_next_float_rejection(self):
        self.assertTrue(self.trace([[1.25, 101.]])["temporal_match"])
        self.assertFalse(self.trace([[math.nextafter(1.25, math.inf), 101.]])["temporal_match"])
        self.assertFalse(self.trace([[1.254, 101.]])["temporal_match"])

    def test_first_post_target_not_nearest_or_preceding_sample(self):
        r = self.trace([[.999, 900.], [1.2, 101.], [1.21, 200.]])
        self.assertEqual(r["candidate_index"], 1)
        self.assertEqual(r["gross_markout_bps"], 100.)
        self.assertEqual(r["available_at"], 1.2)

    def test_duplicate_timestamps_preserve_first_value(self):
        self.assertEqual(self.trace([[1., 101.], [1., 200.]])["gross_markout_bps"], 100.)

    def test_no_future_sample_and_empty_series_are_unavailable_not_zero(self):
        for mids in ([], [[.999, 101.]]):
            r = self.trace(mids)
            self.assertEqual(r["reason"], "NO_SAMPLE_AT_OR_AFTER_TARGET")
            self.assertIsNone(r["post_fill_move_bps"])
            self.assertIsNone(r["lag_ms"])

    def test_invalid_first_mid_never_skips_to_valid_later_mid(self):
        r = self.trace([[1.1, None], [1.2, 101.]])
        self.assertTrue(r["temporal_match"])
        self.assertEqual(r["candidate_index"], 0)
        self.assertEqual(r["reason"], "GROSS_MARKOUT_UNAVAILABLE")

    def test_missing_entry_mid_distinct_from_temporal_discard(self):
        r = self.trace([[1.1, 101.]], entry_mid=None)
        self.assertTrue(r["temporal_match"])
        self.assertEqual(r["reason"], "ENTRY_EDGE_UNAVAILABLE")
        self.assertIsNone(r["post_fill_move_bps"])

    def test_native_entry_edge_subtraction_and_ask_sign(self):
        bid = self.trace([[1., 103.]], entry_mid=102.)
        ask = self.trace([[1., 97.]], entry_mid=98., side="ASK")
        self.assertEqual(bid["post_fill_move_bps"], 100.)
        self.assertEqual(ask["post_fill_move_bps"], 100.)

    def test_millisecond_distribution_does_not_change_acceptance(self):
        lag = .2500000001
        r = self.trace([[1.+lag, 101.]])
        self.assertFalse(r["temporal_match"])
        self.assertGreater(r["lag_ms"], 250.)
        self.assertEqual(diagnostic.distribution([])["median"], None)
        self.assertEqual(diagnostic.distribution([1.,3.,5.])["median"], 3.)
        self.assertEqual(diagnostic.distribution([1.,3.,5.])["p95"], 5.)


class AcquiredDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(SOURCE.read_bytes())
        cls.result = diagnostic.analyze(cls.document)

    def test_original_input_bytes_and_complete_baseline_are_exact(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), SOURCE_SHA)
        self.assertTrue(self.result["baseline_verification"]["passed"])
        self.assertEqual(len(self.result["baseline_verification"]["checks"]), 7)
        self.assertTrue(all(c["exact"] and c["acquired_sha256"] == c["recomputed_sha256"]
                            for c in self.result["baseline_verification"]["checks"]))

    def test_all_forty_match_counts_and_raw_denominators(self):
        expected = {("IOTX/USDT",1.,"BID"):[0,4,5,5,5], ("IOTX/USDT",1.,"ASK"):[4,9,10,11,11],
                    ("IOTX/USDT",5.,"BID"):[0,0,3,6,6], ("IOTX/USDT",5.,"ASK"):[2,5,8,9,9],
                    ("ZK/USDT",1.,"BID"):[10,10,10,10,12], ("ZK/USDT",1.,"ASK"):[6,6,6,6,7],
                    ("ZK/USDT",5.,"BID"):[10,10,10,10,10], ("ZK/USDT",5.,"ASK"):[4,5,5,5,5]}
        raw = {("IOTX/USDT","BID"):8, ("IOTX/USDT","ASK"):14, ("ZK/USDT","BID"):13, ("ZK/USDT","ASK"):9}
        self.assertEqual(len(self.result["rows"]), 40)
        for key, counts in expected.items():
            rows = [r for r in self.result["rows"] if (r["symbol"],r["horizon_seconds"],r["side"]) == key]
            self.assertEqual([r["temporal_matches"] for r in rows], counts)
            for r in rows:
                self.assertEqual(r["raw_proxies"], raw[(key[0],key[2])])
                self.assertEqual(r["temporal_matches"]+r["temporal_discarded"],r["raw_proxies"])
                self.assertEqual(r["temporal_matches"],r["usable_post_fill_samples"])

    def test_quoted_iotx_bid_lags_reproduced_without_hiding_multisecond_holes(self):
        r = next(r for r in self.result["rows"] if r["symbol"] == "IOTX/USDT" and r["horizon_seconds"] == 1 and r["side"] == "BID")
        self.assertEqual([round(t["lag_ms"]) for t in r["trace"]],[336,392,344,4859,3361,2353,310,254])
        self.assertEqual(r["lag_exceeded"], 8)

    def test_negative_means_strictly_negative_and_empty_is_unavailable(self):
        for row in self.result["rows"]:
            usable = [r["post_fill_move_bps"] for r in row["trace"] if r["reason"] == "VALID"]
            if usable:
                self.assertEqual(row["post_fill_stats"]["negative_ratio"], sum(x<0 for x in usable)/len(usable))
                self.assertAlmostEqual(row["negative_percent"],100*sum(x<0 for x in usable)/len(usable),places=12)
            else:
                self.assertIsNone(row["post_fill_stats"])
                self.assertIsNone(row["negative_percent"])

    def test_feature_recovery_never_relaxes_coverage_or_actual_selector_horizon(self):
        self.assertEqual(self.result["selector_config"],self.document["configuration"]["selector_config"]["contents"])
        for scenario in self.result["selector_counterfactuals"]:
            for r in scenario["results"]:
                self.assertFalse(r["eligible"])
                self.assertFalse(r["rankable"])
                self.assertEqual(r["gate_results"]["coverage_ratio"]["status"],"FAIL")
                if r["symbol"] == "IOTX/USDT":
                    self.assertEqual(len(r["missing_ranking_features"]),2 if scenario["tolerance_ms"] == 250 else 0)

    def test_tampered_samples_profile_or_selector_stop_qualified_counterfactual(self):
        for kind in ("samples","profile","selector"):
            doc = copy.deepcopy(self.document)
            if kind == "samples":
                doc["targeted_research"]["sample_evidence"]["ZK/USDT"]["post_fill_move_samples"]["BID"]["1.0"][0] += 1
            elif kind == "profile":
                doc["profiles"][0]["coverage_ratio"] = 1.
            else:
                doc["selector_results"][0]["eligible"] = True
            r = diagnostic.analyze(doc)
            self.assertFalse(r["baseline_verification"]["passed"])
            self.assertEqual(r["rows"],[])
            self.assertIn("MISMATCH",r["status"])

    def test_no_mutation_of_input_and_domain_artifact_wrapper(self):
        before = diagnostic.canonical(self.document)
        wrapped = diagnostic.analyze(dict(schema="STARK_RESEARCH_REPORT_V1",payload=self.document))
        self.assertEqual(wrapped,self.result)
        self.assertEqual(before,diagnostic.canonical(self.document))

    def test_missing_raw_unsorted_series_and_invalid_numbers_rejected(self):
        for kind in ("missing","order","bool","huge"):
            doc = copy.deepcopy(self.document)
            b = doc["targeted_research"]["sample_evidence"]["IOTX/USDT"]["observation_buffer"]
            if kind == "missing":
                del b["mid_samples"]
            elif kind == "order":
                b["mid_samples"].reverse()
            else:
                b["fill_proxy_samples"][0]["fill_time"] = True if kind == "bool" else 10**1000
            with self.assertRaises(ValueError):
                diagnostic.analyze(doc)

    def test_original_lag_must_be_250_ms(self):
        doc = copy.deepcopy(self.document)
        doc["configuration"]["observation"]["markout_max_lag_seconds"] = .5
        with self.assertRaisesRegex(ValueError,"250 ms"):
            diagnostic.analyze(doc)

    def test_malformed_top_level_is_unavailable_without_attribute_error(self):
        for doc in ([], None, {"metadata":1}, {"payload":None}):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                diagnostic.analyze(doc)

    def test_cli_output_is_new_offline_input_is_preserved_and_json_is_strict(self):
        with tempfile.TemporaryDirectory(prefix="stark-markout-test-") as temporary:
            root = Path(temporary).resolve()
            assert root.parent == Path(tempfile.gettempdir()).resolve()
            output = root/"result"
            with patch("socket.socket.connect",side_effect=AssertionError("network forbidden")), \
                    patch("socket.getaddrinfo",side_effect=AssertionError("DNS forbidden")), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(diagnostic.main(["--input",str(SOURCE),"--output",str(output)]),0)
                self.assertEqual(diagnostic.main(["--input",str(SOURCE),"--output",str(output)]),2)
                invalid = root/"invalid.json"
                invalid.write_bytes(b'{"metadata":1,"metadata":2}')
                self.assertEqual(diagnostic.main(["--input",str(invalid),"--output",str(root/"invalid")]),2)
            result = json.loads((output/"diagnostic.json").read_bytes())
            self.assertEqual(result["provenance"]["input_sha256"],SOURCE_SHA)
            self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),SOURCE_SHA)
            self.assertIn("EXACT MATCH",(output/"diagnostic.md").read_text(encoding="utf-8"))
