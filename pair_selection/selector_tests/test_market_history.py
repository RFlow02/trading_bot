"""Pure maturity proof contracts: no exchange, network or inferred listing date."""

from decimal import Decimal
import json
import unittest

from pair_selection.selector_files.market_history import (
    DAY_MS, evaluate_market_history, market_history_configuration, validate_min_market_history_days,
)

REFERENCE = 1_800_000_123_456
DAYS = 30
CUTOFF = REFERENCE - DAYS * DAY_MS


def candle(timestamp=CUTOFF):
    return [timestamp, 10, 12, 9, 11, 5]


class MarketHistoryTests(unittest.TestCase):
    def test_none_disables_and_positive_integer_is_accepted(self):
        self.assertIsNone(validate_min_market_history_days(None))
        self.assertIsNone(validate_min_market_history_days(30))

    def test_zero_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_min_market_history_days(0)

    def test_negative_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_min_market_history_days(-1)

    def test_float_noninteger_and_wrong_types_are_rejected(self):
        for value in (30.0, 30.5, "30", Decimal(30)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_min_market_history_days(value)

    def test_bool_is_rejected(self):
        for value in (True, False):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_min_market_history_days(value)

    def test_exactly_at_cutoff_passes(self):
        result = evaluate_market_history([candle()], REFERENCE, DAYS)
        self.assertEqual(result["history_gate_status"], "PASS_HISTORY_PROVEN")
        self.assertEqual(result["proof_candle_open_ms"], CUTOFF)

    def test_older_than_cutoff_passes(self):
        result = evaluate_market_history([candle(CUTOFF - DAY_MS)], REFERENCE, DAYS)
        self.assertEqual(result["history_gate_status"], "PASS_HISTORY_PROVEN")
        self.assertEqual(result["oldest_returned_candle_open_ms"], CUTOFF - DAY_MS)

    def test_only_newer_candles_are_unavailable_without_claiming_new_listing(self):
        result = evaluate_market_history([candle(CUTOFF + 1)], REFERENCE, DAYS)
        self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
        self.assertIsNone(result["proof_candle_open_ms"])
        self.assertIsNotNone(result["failure_reason"])
        self.assertNotIn("PAIR_TOO_NEW", json.dumps(result))

    def test_empty_history_is_unavailable(self):
        result = evaluate_market_history([], REFERENCE, DAYS)
        self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
        self.assertEqual(result["candle_count_returned"], 0)
        self.assertIsNone(result["oldest_returned_candle_open_ms"])

    def test_response_must_be_a_sequence_of_candles(self):
        for response in (None, {}, "candles", 123, iter([candle()])):
            with self.subTest(response=repr(response)):
                result = evaluate_market_history(response, REFERENCE, DAYS)
                self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
                self.assertIsNone(result["candle_count_returned"])

    def test_malformed_candle_cannot_pass_even_beside_valid_old_candle(self):
        for invalid in (None, {}, "candle", [CUTOFF], candle() + [0]):
            with self.subTest(invalid=invalid):
                result = evaluate_market_history([candle(), invalid], REFERENCE, DAYS)
                self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
                self.assertIsNone(result["proof_candle_open_ms"])
                self.assertEqual(result["candle_count_returned"], 2)

    def test_timestamp_validation_is_strict_and_integer_like(self):
        for timestamp in (None, True, "1800000000000", 0, -1, CUTOFF + .5,
                          float("nan"), float("inf"), REFERENCE + 1, 10 ** 500):
            with self.subTest(timestamp=timestamp):
                result = evaluate_market_history([candle(timestamp)], REFERENCE, DAYS)
                self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
        result = evaluate_market_history([candle(float(CUTOFF))], REFERENCE, DAYS)
        self.assertEqual(result["proof_candle_open_ms"], CUTOFF)
        self.assertIs(type(result["proof_candle_open_ms"]), int)

    def test_invalid_ohlcv_values_cannot_prove_history(self):
        for index, value in ((1, 0), (2, -1), (3, None), (4, True), (5, -1),
                             (1, float("nan")), (5, float("inf")), (2, 8), (3, 11), (4, "11")):
            with self.subTest(index=index, value=value):
                invalid = candle(); invalid[index] = value
                self.assertEqual(evaluate_market_history([invalid], REFERENCE, DAYS)["history_gate_status"], "AGE_UNAVAILABLE")

    def test_zero_volume_is_not_an_extra_liquidity_gate(self):
        valid = candle(); valid[5] = 0
        self.assertEqual(evaluate_market_history([valid], REFERENCE, DAYS)["history_gate_status"], "PASS_HISTORY_PROVEN")

    def test_order_is_not_assumed_and_oldest_is_not_listing_date(self):
        response = [candle(CUTOFF + DAY_MS), candle(CUTOFF - DAY_MS), candle()]
        first = evaluate_market_history(response, REFERENCE, DAYS)
        self.assertEqual(first, evaluate_market_history(list(reversed(response)), REFERENCE, DAYS))
        self.assertEqual(first["proof_candle_open_ms"], CUTOFF - DAY_MS)
        self.assertFalse(any("listing" in key for key in first))

    def test_configuration_contains_exact_provenance_and_narrow_window(self):
        config = market_history_configuration(REFERENCE, DAYS)
        self.assertEqual(config["evidence_method"], "MEXC_PUBLIC_1D_KLINE_LOWER_BOUND")
        self.assertEqual(config["reference_time_ms"], REFERENCE)
        self.assertEqual(config["cutoff_time_ms"], CUTOFF)
        self.assertEqual(config["request_since_ms"], (CUTOFF // DAY_MS - 1) * DAY_MS)
        self.assertEqual(config["request_end_time_ms"], CUTOFF + 1)
        self.assertEqual(config["request_limit"], 2)
        self.assertFalse(config["automatic_pagination"])
        self.assertTrue(config["reference_time_utc"].endswith(".456+00:00"))
        self.assertTrue(config["cutoff_time_utc"].endswith(".456+00:00"))
        self.assertIn("not an exact listing timestamp", config["source_semantics"])
        self.assertIn("official MEXC Spot listing announcement", config["source_semantics"])
        self.assertIn("does not scrape", config["source_semantics"])

    def test_invalid_global_reference_and_disabled_evaluator_fail_visibly(self):
        for reference in (None, True, REFERENCE / 1.0, 0, -1, 10 ** 500):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                market_history_configuration(reference, DAYS)
        with self.assertRaises(ValueError):
            evaluate_market_history([candle()], REFERENCE, None)
        with self.assertRaises(ValueError):
            market_history_configuration(DAY_MS, DAYS)
