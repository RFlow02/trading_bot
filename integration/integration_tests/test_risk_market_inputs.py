"""Deterministic R3.1 snapshot/reading tests, without Risk policy or execution."""

import copy
from dataclasses import fields, replace
from decimal import Decimal, ROUND_DOWN, getcontext, localcontext
import unittest
from unittest.mock import patch

from integration.integration_files.risk_market_inputs import build_market_inputs, build_mark_price
from market_data.market_files.market_state import MarketState
from risk.risk_files.risk_models import MarketInputs, Reading, SignalStatus


AGE_SOURCES = (
    ("ticker_received_ms", "ticker_age_ms"),
    ("depth_received_ms", "depth_age_ms"),
    ("trade_received_ms", "trade_age_ms"),
    ("volatility_updated_ms", "volatility_age_ms"),
)


def state(**changes):
    return replace(MarketState(
        symbol="BTC/USDT", local_timestamp_ms=1000,
        ticker_timestamp_ms=10, ticker_received_ms=990,
        depth_timestamp_ms=20, depth_received_ms=980,
        trade_timestamp_ms=30, trade_received_ms=970,
        best_bid=99.0, best_ask=101.0, bid_quantity=1.0, ask_quantity=1.0,
        bid_depth=100.0, ask_depth=100.0, buy_volume_5s=1.0, sell_volume_5s=1.0,
        volatility_bps=3.25, volatility_updated_ms=960,
    ), **changes)


class MarketBookTests(unittest.TestCase):
    def assert_invalid_numeric_book(self, bid, ask):
        snapshot = state(best_bid=bid, best_ask=ask)
        result = build_market_inputs(snapshot)
        self.assertEqual(result.book_valid, Reading.available(False))
        self.assertEqual(result.spread_bps, Reading.unavailable("NO_VALID_BOOK"))
        self.assertEqual(build_mark_price(snapshot), Reading.unavailable("NO_VALID_MARK"))
        self.assertNotEqual(result.spread_bps, Reading.available(Decimal("0")))
        self.assertNotEqual(build_mark_price(snapshot), Reading.available(Decimal("0")))

    def test_nominal_all_fields_available_with_exact_expected_values(self):
        snapshot = state()
        result = build_market_inputs(snapshot)
        self.assertEqual(result, MarketInputs(
            Reading.available(True), Reading.available(10), Reading.available(20),
            Reading.available(30), Reading.available(40), Reading.available(Decimal("200")),
            Reading.available(Decimal("3.25")),
        ))
        self.assertTrue(all(getattr(result, field.name).status is SignalStatus.AVAILABLE for field in fields(result)))
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("100")))

    def test_equal_bid_ask_invalid(self):
        self.assert_invalid_numeric_book(100.0, 100.0)

    def test_crossed_book_invalid(self):
        self.assert_invalid_numeric_book(101.0, 100.0)

    def test_zero_or_negative_bid_invalid(self):
        for bid in (0, 0.0, -0.0, -1):
            with self.subTest(bid=bid):
                self.assert_invalid_numeric_book(bid, 101.0)

    def test_zero_or_negative_ask_invalid(self):
        for ask in (0, 0.0, -0.0, -1):
            with self.subTest(ask=ask):
                self.assert_invalid_numeric_book(99.0, ask)

    def test_nan_in_either_side_invalid(self):
        self.assert_invalid_numeric_book(float("nan"), 101.0)
        self.assert_invalid_numeric_book(99.0, float("nan"))

    def test_positive_infinity_in_either_side_invalid(self):
        self.assert_invalid_numeric_book(float("inf"), 101.0)
        self.assert_invalid_numeric_book(99.0, float("inf"))

    def test_negative_infinity_in_either_side_invalid(self):
        self.assert_invalid_numeric_book(float("-inf"), 101.0)
        self.assert_invalid_numeric_book(99.0, float("-inf"))

    def test_nonnumeric_book_data_is_unavailable_without_exception(self):
        class FloatSubclass(float):
            pass
        for value in (None, "100", object(), True, False, Decimal("100"), [], FloatSubclass(100)):
            for side in ("best_bid", "best_ask"):
                with self.subTest(side=side, value=value):
                    snapshot = state(**{side: value})
                    result = build_market_inputs(snapshot)
                    self.assertEqual(result.book_valid, Reading.unavailable("INVALID_BOOK_DATA"))
                    self.assertEqual(result.spread_bps, Reading.unavailable("NO_VALID_BOOK"))
                    self.assertEqual(build_mark_price(snapshot), Reading.unavailable("NO_VALID_MARK"))

    def test_nonnumeric_member_takes_precedence_over_numeric_invalid_member(self):
        self.assertEqual(build_market_inputs(state(best_bid=float("nan"), best_ask=None)).book_valid,
                         Reading.unavailable("INVALID_BOOK_DATA"))

    def test_integer_prices_are_valid_numeric_observations(self):
        snapshot = state(best_bid=99, best_ask=101)
        self.assertEqual(build_market_inputs(snapshot).book_valid, Reading.available(True))
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("100")))

    def test_large_builtin_integers_do_not_hit_float_or_string_conversion_limits(self):
        snapshot = state(best_bid=10**5000, best_ask=2 * 10**5000)
        result = build_market_inputs(snapshot)
        self.assertEqual(result.book_valid, Reading.available(True))
        self.assertTrue(result.spread_bps.value.is_finite())
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("1.5e5000")))

    def test_very_small_positive_spread_remains_valid_and_nonzero(self):
        snapshot = state(best_bid=100.0, best_ask=100.00000000000001)
        result = build_market_inputs(snapshot)
        self.assertEqual(result.book_valid, Reading.available(True))
        self.assertGreater(result.spread_bps.value, Decimal("0"))
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("100.000000000000005")))

    def test_smallest_positive_float_prices_do_not_underflow_to_zero(self):
        snapshot = state(best_bid=5e-324, best_ask=1e-323)
        result = build_market_inputs(snapshot)
        self.assertEqual(result.book_valid, Reading.available(True))
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("7.5e-324")))
        self.assertGreater(result.spread_bps.value, Decimal("0"))
        self.assertTrue(result.spread_bps.value.is_finite())

    def test_large_finite_prices_do_not_overflow_through_float_geometry(self):
        snapshot = state(best_bid=1e308, best_ask=1.7e308)
        self.assertEqual(build_mark_price(snapshot), Reading.available(Decimal("1.35e308")))
        self.assertTrue(build_market_inputs(snapshot).spread_bps.value.is_finite())

    def test_mark_is_computed_after_decimal_conversion(self):
        self.assertEqual(build_mark_price(state(best_bid=0.1, best_ask=0.2)),
                         Reading.available(Decimal("0.15")))


class MarketAgeTests(unittest.TestCase):
    def test_equal_source_and_local_timestamp_has_zero_age(self):
        for source, age in AGE_SOURCES:
            with self.subTest(source=source):
                self.assertEqual(getattr(build_market_inputs(state(**{source: 1000})), age), Reading.available(0))

    def test_source_one_unit_before_local_has_age_one(self):
        for source, age in AGE_SOURCES:
            with self.subTest(source=source):
                self.assertEqual(getattr(build_market_inputs(state(**{source: 999})), age), Reading.available(1))

    def test_source_one_unit_after_local_is_clock_regression_without_clamp(self):
        baseline = build_market_inputs(state())
        for source, age in AGE_SOURCES:
            with self.subTest(source=source):
                result = build_market_inputs(state(**{source: 1001}))
                self.assertEqual(result, replace(baseline, **{age: Reading.unavailable("CLOCK_REGRESSION")}))
                self.assertNotEqual(getattr(result, age), Reading.available(0))

    def test_missing_source_affects_only_its_age(self):
        baseline = build_market_inputs(state())
        for source, age in AGE_SOURCES:
            with self.subTest(source=source):
                result = build_market_inputs(state(**{source: None}))
                self.assertEqual(result, replace(baseline, **{age: Reading.unavailable("NOT_YET_OBSERVED")}))

    def test_invalid_source_timestamps_are_unavailable_without_exception(self):
        class IntSubclass(int):
            pass
        baseline = build_market_inputs(state())
        for value in (True, False, 990.0, "990", -1, object(), IntSubclass(990)):
            for source, age in AGE_SOURCES:
                with self.subTest(source=source, value=value):
                    result = build_market_inputs(state(**{source: value}))
                    self.assertEqual(result, replace(baseline, **{age: Reading.unavailable("INVALID_TIMESTAMP")}))

    def test_invalid_local_timestamp_makes_all_ages_unavailable(self):
        baseline = build_market_inputs(state())
        expected = replace(baseline, **{age: Reading.unavailable("INVALID_TIMESTAMP") for _, age in AGE_SOURCES})
        for value in (True, False, 1000.0, "1000", None, -1, object()):
            with self.subTest(value=value):
                self.assertEqual(build_market_inputs(state(local_timestamp_ms=value)), expected)

    def test_invalid_local_timestamp_has_precedence_over_missing_sources(self):
        result = build_market_inputs(state(local_timestamp_ms=None, **{source: None for source, _ in AGE_SOURCES}))
        self.assertTrue(all(getattr(result, age) == Reading.unavailable("INVALID_TIMESTAMP") for _, age in AGE_SOURCES))

    def test_zero_timestamp_is_valid_not_missing(self):
        result = build_market_inputs(state(local_timestamp_ms=0, **{source: 0 for source, _ in AGE_SOURCES}))
        self.assertTrue(all(getattr(result, age) == Reading.available(0) for _, age in AGE_SOURCES))

    def test_exchange_timestamps_do_not_affect_local_ages_or_mark(self):
        snapshot = state()
        altered = replace(snapshot, ticker_timestamp_ms=10**15, depth_timestamp_ms=None, trade_timestamp_ms=-1)
        self.assertEqual(build_market_inputs(altered), build_market_inputs(snapshot))
        self.assertEqual(build_mark_price(altered), build_mark_price(snapshot))


class MarketVolatilityTests(unittest.TestCase):
    def test_absent_volatility_is_not_yet_observed(self):
        self.assertEqual(build_market_inputs(state(volatility_bps=None)).volatility_bps,
                         Reading.unavailable("NOT_YET_OBSERVED"))

    def test_zero_volatility_is_available_and_distinct_from_none(self):
        for value in (0, 0.0, -0.0):
            with self.subTest(value=value):
                result = build_market_inputs(state(volatility_bps=value)).volatility_bps
                self.assertEqual(result, Reading.available(Decimal("0")))
                self.assertNotEqual(result, build_market_inputs(state(volatility_bps=None)).volatility_bps)

    def test_dirty_volatility_unavailable_without_exception(self):
        for value in (-1, -0.01, float("nan"), float("inf"), float("-inf"), "3.25", True, False,
                      Decimal("3.25"), object()):
            with self.subTest(value=value):
                result = build_market_inputs(state(volatility_bps=value))
                self.assertEqual(result.volatility_bps, Reading.unavailable("INVALID_VOLATILITY"))
                self.assertEqual(result.volatility_age_ms, Reading.available(40))

    def test_positive_integer_volatility_is_converted_to_decimal(self):
        self.assertEqual(build_market_inputs(state(volatility_bps=3)).volatility_bps, Reading.available(Decimal("3")))

    def test_volatility_value_and_observation_age_are_independent(self):
        unobserved_time = build_market_inputs(state(volatility_bps=0.0, volatility_updated_ms=None))
        self.assertEqual(unobserved_time.volatility_bps, Reading.available(Decimal("0")))
        self.assertEqual(unobserved_time.volatility_age_ms, Reading.unavailable("NOT_YET_OBSERVED"))
        unobserved_value = build_market_inputs(state(volatility_bps=None))
        self.assertEqual(unobserved_value.volatility_age_ms, Reading.available(40))


class MarketAdapterContractTests(unittest.TestCase):
    def test_wrong_input_type_raises_value_error_for_both_functions(self):
        for value in (None, {}, object(), "MarketState", []):
            for function in (build_market_inputs, build_mark_price):
                with self.subTest(value=value, function=function.__name__), self.assertRaisesRegex(ValueError, "MarketState"):
                    function(value)

    def test_market_state_subclass_is_accepted(self):
        class StateSubclass(MarketState):
            pass
        snapshot = StateSubclass(**vars(state()))
        self.assertEqual(build_market_inputs(snapshot), build_market_inputs(state()))

    def test_market_state_is_not_mutated(self):
        for snapshot in (state(), state(best_ask=None, ticker_received_ms=None, volatility_bps=float("inf"))):
            before = copy.deepcopy(vars(snapshot))
            build_market_inputs(snapshot)
            build_mark_price(snapshot)
            self.assertEqual(vars(snapshot), before)

    def test_repeated_calls_are_identical(self):
        for snapshot in (state(), state(best_bid=1, best_ask=2), state(best_bid=None, depth_received_ms=1001)):
            self.assertEqual(build_market_inputs(snapshot), build_market_inputs(snapshot))
            self.assertEqual(build_mark_price(snapshot), build_mark_price(snapshot))

    def test_spread_and_mark_are_independent_of_ambient_precision(self):
        snapshot = state(best_bid=1, best_ask=2)
        results = []
        for precision in (2, 9, 28, 70):
            with localcontext() as context:
                getcontext().prec = precision
                results.append((build_market_inputs(snapshot), build_mark_price(snapshot)))
                self.assertEqual(context.prec, precision)
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0][0].spread_bps.value, Decimal("6666.666666666666666666666666666667"))
        self.assertEqual(results[0][1].value, Decimal("1.5"))

    def test_ambient_rounding_exponent_limits_traps_and_flags_are_preserved(self):
        snapshot = state(best_bid=1e308, best_ask=1.7e308)
        expected = build_market_inputs(snapshot), build_mark_price(snapshot)
        with localcontext() as context:
            context.prec = 2
            context.rounding = ROUND_DOWN
            context.Emax, context.Emin = 9, -9
            for signal in context.traps:
                context.traps[signal] = True
            before = context.copy()
            self.assertEqual((build_market_inputs(snapshot), build_mark_price(snapshot)), expected)
            self.assertEqual(context.prec, before.prec)
            self.assertEqual(context.rounding, before.rounding)
            self.assertEqual((context.Emax, context.Emin), (before.Emax, before.Emin))
            self.assertEqual(context.traps, before.traps)
            self.assertEqual(context.flags, before.flags)

    def test_no_wall_or_monotonic_clock_is_read(self):
        with patch("time.time", side_effect=AssertionError("clock read")), patch("time.monotonic_ns", side_effect=AssertionError("clock read")):
            self.assertEqual(build_market_inputs(state()).ticker_age_ms, Reading.available(10))
            self.assertEqual(build_mark_price(state()), Reading.available(Decimal("100")))

    def test_dirty_states_always_construct_valid_risk_market_inputs(self):
        for snapshot in (state(best_bid=None), state(best_bid=float("nan")), state(local_timestamp_ms=None),
                         state(depth_received_ms="bad"), state(trade_received_ms=1001), state(volatility_bps=-1),
                         state(volatility_updated_ms=None, volatility_bps=None)):
            with self.subTest(snapshot=snapshot):
                result = build_market_inputs(snapshot)
                self.assertIsInstance(result, MarketInputs)
                self.assertEqual(replace(result), result)


if __name__ == "__main__":
    unittest.main()
