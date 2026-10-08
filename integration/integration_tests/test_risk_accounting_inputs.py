"""Deterministic R3.2 contracts, exact rational oracle and boundary checks."""

import ast
import copy
from dataclasses import replace
from decimal import (
    Context, Decimal, Inexact, ROUND_CEILING, ROUND_DOWN, ROUND_UP, Rounded,
    getcontext, localcontext,
)
from fractions import Fraction
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files import risk_accounting_inputs
from integration.integration_files.risk_accounting_inputs import (
    build_position_inputs, build_session_inputs, compute_equity_quote,
)
from integration.integration_files.risk_market_inputs import build_mark_price
from market_data.market_files.market_state import MarketState
from risk.risk_files.risk_models import AgeReading, PositionInputs, Reading, SessionInputs, SignalStatus


def accounting_snapshot(**changes):
    values = dict(
        symbol="BTC/USDT", base_quantity=Decimal("2.5"), quote_quantity=Decimal("100.125"),
        average_cost=Decimal("40"), realized_pnl=Decimal("-1.75"), fees_paid_quote=Decimal("0.25"),
    )
    values.update(changes)
    if values["base_quantity"] == 0 and "average_cost" not in changes:
        values["average_cost"] = None
    return AccountingState(**values)


def market_snapshot(**changes):
    return replace(MarketState(
        symbol="BTC/USDT", local_timestamp_ms=1000,
        ticker_timestamp_ms=10, ticker_received_ms=990,
        depth_timestamp_ms=20, depth_received_ms=980,
        trade_timestamp_ms=30, trade_received_ms=970,
        best_bid=99.0, best_ask=101.0, bid_quantity=1.0, ask_quantity=1.0,
        bid_depth=100.0, ask_depth=100.0, buy_volume_5s=1.0, sell_volume_5s=1.0,
        volatility_bps=3.25, volatility_updated_ms=960,
    ), **changes)


def context_settings(context):
    return (
        context.prec, context.rounding, context.Emax, context.Emin, context.capitals, context.clamp,
        dict(context.flags), dict(context.traps),
    )


class RiskAccountingInputsTests(unittest.TestCase):
    def setUp(self):
        self.accounting = accounting_snapshot()
        self.mark = Reading.available(Decimal("100.5"))
        self.baseline_pnl = Decimal("3.25")
        self.baseline_equity = Reading.available(Decimal("200.75"))

    def outputs(self, accounting, mark):
        return (
            build_position_inputs(accounting, mark), compute_equity_quote(accounting, mark),
            build_session_inputs(accounting, mark, self.baseline_pnl, self.baseline_equity),
        )

    def assert_exact_equity(self, accounting, mark):
        expected = Fraction(accounting.quote_quantity) + Fraction(accounting.base_quantity) * Fraction(mark.value)
        equity = compute_equity_quote(accounting, mark)
        self.assertIs(equity.status, SignalStatus.AVAILABLE)
        self.assertIsInstance(equity.value, Decimal)
        self.assertEqual(Fraction(equity.value), expected)
        session = build_session_inputs(accounting, mark, self.baseline_pnl, self.baseline_equity)
        self.assertEqual(session.equity_quote, equity)
        return equity

    def test_nominal_position_preserves_total_decimal_inventory_and_mark_identity(self):
        result = build_position_inputs(self.accounting, self.mark)
        self.assertEqual(result, PositionInputs(
            Reading.available(Decimal("2.5")), Reading.available(Decimal("100.125")), self.mark,
        ))
        self.assertIs(result.base_quantity.value, self.accounting.base_quantity)
        self.assertIs(result.quote_quantity.value, self.accounting.quote_quantity)
        self.assertIs(result.mark_price, self.mark)

    def test_nominal_session_preserves_explicit_baselines_and_cumulative_pnl(self):
        result = build_session_inputs(self.accounting, self.mark, self.baseline_pnl, self.baseline_equity)
        self.assertEqual(result, SessionInputs(
            Decimal("3.25"), Reading.available(Decimal("-1.75")), self.baseline_equity,
            Reading.available(Decimal("351.375")),
        ))
        self.assertIs(result.baseline_realized_pnl, self.baseline_pnl)
        self.assertIs(result.baseline_equity_quote, self.baseline_equity)
        self.assertIs(result.realized_pnl.value, self.accounting.realized_pnl)

    def test_public_equity_helper_supplies_same_session_start_and_current_calculation(self):
        baseline = compute_equity_quote(self.accounting, self.mark)
        session = build_session_inputs(self.accounting, self.mark, self.accounting.realized_pnl, baseline)
        self.assertIs(session.baseline_equity_quote, baseline)
        self.assertEqual(session.equity_quote, baseline)
        changed = replace(self.accounting, quote_quantity=Decimal("101.125"))
        later = build_session_inputs(changed, self.mark, self.accounting.realized_pnl, baseline)
        self.assertIs(later.baseline_equity_quote, baseline)
        self.assertEqual(later.equity_quote, compute_equity_quote(changed, self.mark))
        self.assertEqual(later.equity_quote, Reading.available(Decimal("352.375")))

    def test_equity_matches_fraction_oracle_for_representative_decimals(self):
        for base, quote, mark in (
            ("0.1", "0.2", "0.3"), ("12.3456789", "98.7654321", "1.23456789"),
            ("1E-40", "1E-65", "9E-25"), ("7.0000", "13.000000", "3.125000"),
        ):
            with self.subTest(base=base, quote=quote, mark=mark):
                self.assert_exact_equity(accounting_snapshot(
                    base_quantity=Decimal(base), quote_quantity=Decimal(quote),
                ), Reading.available(Decimal(mark)))

    def test_high_digit_product_preserves_all_significant_digits(self):
        accounting = accounting_snapshot(
            base_quantity=Decimal("12345678901234567890123456789012345.67890123456789"),
            quote_quantity=Decimal("0"),
        )
        mark = Reading.available(Decimal("987654321098765432109876543210.9876543210987654321"))
        equity = self.assert_exact_equity(accounting, mark)
        self.assertGreater(len(equity.value.as_tuple().digits), 30)

    def test_high_digit_sum_preserves_alignment_and_leading_carry(self):
        accounting = accounting_snapshot(
            base_quantity=Decimal("99999999999999999999999999999999999"),
            quote_quantity=Decimal("0.123456789012345678901234567890123456789"),
        )
        self.assert_exact_equity(accounting, Reading.available(Decimal("9.99999999999999999999999999999999999")))
        self.assert_exact_equity(replace(accounting, quote_quantity=Decimal("1")),
                                 Reading.available(Decimal("1")))

    def test_widely_separated_exponents_preserve_small_sum_term(self):
        for base, quote, mark in (("1E+150", "1E-200", "3E+70"), ("2E-200", "1E+150", "7E-70")):
            with self.subTest(base=base):
                self.assert_exact_equity(accounting_snapshot(
                    base_quantity=Decimal(base), quote_quantity=Decimal(quote),
                ), Reading.available(Decimal(mark)))

    def test_trailing_zero_operands_are_exact_without_rounded_signal(self):
        accounting = accounting_snapshot(
            base_quantity=Decimal("123456789012345678901234567890.000000000000000000000"),
            quote_quantity=Decimal("0.0000000000000000000000000000000000001"),
        )
        self.assert_exact_equity(accounting, Reading.available(Decimal("123456789.00000000000000000000000")))

    def test_ambient_precision_rounding_exponent_limits_and_traps_do_not_affect_outputs(self):
        accounting = accounting_snapshot(
            base_quantity=Decimal("12345678901234567890123456789012345.123456789012345678901234567890"),
            quote_quantity=Decimal("0.00000000000000000000000000000000123"),
        )
        mark = Reading.available(Decimal("987654321098765432109876543210.9876543210987654321"))
        expected = self.outputs(accounting, mark)
        oracle = Fraction(accounting.quote_quantity) + Fraction(accounting.base_quantity) * Fraction(mark.value)
        contexts = (
            Context(prec=1, rounding=ROUND_DOWN),
            Context(prec=2, rounding=ROUND_UP, Emax=1, Emin=-1, clamp=1, capitals=0),
            Context(prec=3, rounding=ROUND_CEILING, Emax=2, Emin=-2),
        )
        for context in contexts:
            for signal in context.traps:
                context.traps[signal] = True
            with self.subTest(context=str(context)), localcontext(context):
                caller = getcontext()
                before = context_settings(caller)
                actual = self.outputs(accounting, mark)
                self.assertEqual(actual, expected)
                self.assertEqual(Fraction(actual[1].value), oracle)
                self.assertIs(getcontext(), caller)
                self.assertEqual(context_settings(getcontext()), before)

    def test_ambient_initially_set_flags_are_preserved_on_available_and_unavailable_paths(self):
        with localcontext(Context(prec=1, rounding=ROUND_DOWN, Emax=1, Emin=-1)):
            caller = getcontext()
            caller.flags[Inexact] = True
            caller.flags[Rounded] = True
            before = context_settings(caller)
            self.assertEqual(self.outputs(self.accounting, self.mark)[1], Reading.available(Decimal("351.375")))
            self.outputs(self.accounting, Reading.unavailable("INVALID_BOOK_DATA"))
            self.assertEqual(context_settings(caller), before)

    def test_small_product_is_exact_under_hostile_ambient_exponent_limits(self):
        accounting = accounting_snapshot(base_quantity=Decimal("1E-200"), quote_quantity=Decimal("1E-500"))
        mark = Reading.available(Decimal("3E-200"))
        with localcontext(Context(prec=1, Emax=1, Emin=-1)):
            for signal in getcontext().traps:
                getcontext().traps[signal] = True
            before = context_settings(getcontext())
            self.assert_exact_equity(accounting, mark)
            self.assertEqual(context_settings(getcontext()), before)

    def test_unavailable_mark_cause_is_preserved_in_position_and_normalized_only_for_equity(self):
        for cause in ("NO_VALID_MARK", "INVALID_BOOK_DATA", "NOT_YET_OBSERVED", "SOURCE_2_UNKNOWN"):
            with self.subTest(cause=cause):
                mark = Reading.unavailable(cause)
                position, equity, session = self.outputs(self.accounting, mark)
                self.assertIs(position.mark_price, mark)
                self.assertEqual(position.base_quantity, Reading.available(self.accounting.base_quantity))
                self.assertEqual(position.quote_quantity, Reading.available(self.accounting.quote_quantity))
                self.assertEqual(equity, Reading.unavailable("NO_VALID_MARK"))
                self.assertEqual(session.equity_quote, equity)

    def test_zero_base_and_unavailable_mark_does_not_infer_quote_only_equity(self):
        for quote in (Decimal("100.125"), Decimal("0")):
            with self.subTest(quote=quote):
                accounting = accounting_snapshot(base_quantity=Decimal("0"), quote_quantity=quote)
                position, equity, session = self.outputs(accounting, Reading.unavailable("INVALID_BOOK_DATA"))
                self.assertEqual(equity, Reading.unavailable("NO_VALID_MARK"))
                self.assertEqual(session.equity_quote, equity)
                self.assertIs(position.base_quantity.status, SignalStatus.AVAILABLE)

    def test_zero_base_and_valid_mark_returns_exact_quote(self):
        accounting = accounting_snapshot(base_quantity=Decimal("0E-70"),
                                          quote_quantity=Decimal("12345678901234567890.12345678901234567890"))
        self.assertEqual(self.assert_exact_equity(accounting, self.mark), Reading.available(accounting.quote_quantity))

    def test_zero_quote_returns_exact_product(self):
        accounting = replace(self.accounting, quote_quantity=Decimal("0"))
        self.assertEqual(self.assert_exact_equity(accounting, self.mark), Reading.available(Decimal("251.25")))

    def test_both_inventories_zero_are_available_zero_with_valid_mark(self):
        accounting = accounting_snapshot(base_quantity=Decimal("0"), quote_quantity=Decimal("0"))
        position, equity, session = self.outputs(accounting, self.mark)
        self.assertEqual(equity, Reading.available(Decimal("0")))
        self.assertIs(session.equity_quote.status, SignalStatus.AVAILABLE)
        self.assertEqual(position.base_quantity, Reading.available(Decimal("0")))
        self.assertEqual(position.quote_quantity, Reading.available(Decimal("0")))

    def test_negative_zero_positive_realized_pnl_pass_through_unchanged(self):
        for pnl in (Decimal("-123.456"), Decimal("0"), Decimal("123.456")):
            with self.subTest(pnl=pnl):
                accounting = replace(self.accounting, realized_pnl=pnl)
                session = build_session_inputs(accounting, self.mark, self.baseline_pnl, self.baseline_equity)
                self.assertEqual(session.realized_pnl, Reading.available(pnl))
                self.assertIs(session.realized_pnl.value, pnl)

    def test_negative_zero_positive_baseline_pnl_are_explicit_and_unchanged(self):
        for pnl in (Decimal("-123.456"), Decimal("0"), Decimal("123.456")):
            with self.subTest(pnl=pnl):
                session = build_session_inputs(self.accounting, self.mark, pnl, self.baseline_equity)
                self.assertIs(session.baseline_realized_pnl, pnl)

    def test_fees_paid_quote_does_not_change_any_adapter_output_or_subtract_again(self):
        expected = self.outputs(self.accounting, self.mark)
        for fees in (Decimal("0"), Decimal("1000.123456789")):
            with self.subTest(fees=fees):
                actual = self.outputs(replace(self.accounting, fees_paid_quote=fees), self.mark)
                self.assertEqual(actual, expected)
                self.assertEqual(actual[2].realized_pnl, Reading.available(Decimal("-1.75")))

    def test_different_positive_average_costs_do_not_change_any_adapter_output(self):
        expected = self.outputs(self.accounting, self.mark)
        for cost in (Decimal("0.00001"), Decimal("123456789012345678901234567890")):
            with self.subTest(cost=cost):
                self.assertEqual(self.outputs(replace(self.accounting, average_cost=cost), self.mark), expected)

    def test_zero_base_with_valid_none_average_cost_works(self):
        accounting = accounting_snapshot(base_quantity=Decimal("0"), average_cost=None)
        position, equity, session = self.outputs(accounting, self.mark)
        self.assertEqual(position.base_quantity, Reading.available(Decimal("0")))
        self.assertEqual(equity, Reading.available(accounting.quote_quantity))
        self.assertEqual(session.equity_quote, equity)

    def test_unavailable_baseline_equity_is_preserved_by_identity(self):
        for cause in ("NO_VALID_MARK", "NOT_YET_OBSERVED", "BASELINE_2_UNKNOWN"):
            with self.subTest(cause=cause):
                baseline = Reading.unavailable(cause)
                session = build_session_inputs(self.accounting, self.mark, self.baseline_pnl, baseline)
                self.assertIs(session.baseline_equity_quote, baseline)
                self.assertEqual(session.equity_quote, compute_equity_quote(self.accounting, self.mark))

    def test_available_zero_baseline_equity_is_preserved_and_distinct_from_unknown(self):
        baseline = Reading.available(Decimal("0"))
        session = build_session_inputs(self.accounting, self.mark, self.baseline_pnl, baseline)
        self.assertIs(session.baseline_equity_quote, baseline)
        self.assertIs(session.baseline_equity_quote.status, SignalStatus.AVAILABLE)
        self.assertNotEqual(session.baseline_equity_quote, Reading.unavailable("NO_VALID_MARK"))

    def test_all_public_parameters_are_required_without_defaults(self):
        for function in (build_position_inputs, compute_equity_quote, build_session_inputs):
            for parameter in inspect.signature(function).parameters.values():
                with self.subTest(function=function.__name__, parameter=parameter.name):
                    self.assertIs(parameter.default, inspect.Parameter.empty)

    def test_omitting_baseline_realized_pnl_raises_python_type_error(self):
        with self.assertRaises(TypeError):
            build_session_inputs(self.accounting, self.mark, baseline_equity_quote=self.baseline_equity)

    def test_omitting_baseline_equity_raises_python_type_error(self):
        with self.assertRaises(TypeError):
            build_session_inputs(self.accounting, self.mark, self.baseline_pnl)

    def test_invalid_baseline_realized_pnl_is_rejected_without_coercion(self):
        for value in (1, True, 1.0, "1", None, Decimal("NaN"), Decimal("sNaN"),
                      Decimal("Infinity"), Decimal("-Infinity")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_session_inputs(self.accounting, self.mark, value, self.baseline_equity)

    def test_constructible_invalid_available_marks_are_rejected_by_all_public_functions(self):
        for value in (1, True, False, (), Decimal("0"), Decimal("-0"), Decimal("-1")):
            with self.subTest(value=value):
                mark = Reading.available(value)
                for function in (build_position_inputs, compute_equity_quote):
                    with self.subTest(function=function.__name__), self.assertRaises(ValueError):
                        function(self.accounting, mark)
                with self.assertRaises(ValueError):
                    build_session_inputs(self.accounting, mark, self.baseline_pnl, self.baseline_equity)

    def test_reading_lower_layer_rejects_float_and_nonfinite_decimal_before_adapter(self):
        # The public Reading constructor rejects these first; never bypass frozen DTO validation.
        for value in (1.0, float("nan"), float("inf"), Decimal("NaN"), Decimal("sNaN"),
                      Decimal("Infinity"), Decimal("-Infinity")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Reading.available(value)

    def test_constructible_invalid_available_baseline_equity_is_rejected(self):
        for value in (1, True, False, (), Decimal("-1")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_session_inputs(self.accounting, self.mark, self.baseline_pnl, Reading.available(value))

    def test_wrong_accounting_types_raise_value_error_from_every_public_function(self):
        for accounting in (None, {}, object()):
            with self.subTest(accounting=accounting):
                for function in (build_position_inputs, compute_equity_quote):
                    with self.subTest(function=function.__name__), self.assertRaises(ValueError):
                        function(accounting, self.mark)
                with self.assertRaises(ValueError):
                    build_session_inputs(accounting, self.mark, self.baseline_pnl, self.baseline_equity)

    def test_wrong_mark_wrapper_types_raise_value_error_from_every_public_function(self):
        for mark in (None, Decimal("1"), {}, object()):
            with self.subTest(mark=mark):
                for function in (build_position_inputs, compute_equity_quote):
                    with self.subTest(function=function.__name__), self.assertRaises(ValueError):
                        function(self.accounting, mark)
                with self.assertRaises(ValueError):
                    build_session_inputs(self.accounting, mark, self.baseline_pnl, self.baseline_equity)

    def test_wrong_baseline_equity_wrapper_types_raise_value_error(self):
        for baseline in (None, Decimal("1"), {}, object()):
            with self.subTest(baseline=baseline), self.assertRaises(ValueError):
                build_session_inputs(self.accounting, self.mark, self.baseline_pnl, baseline)

    def test_optional_age_readings_cannot_substitute_for_mark_or_equity(self):
        for reading in (AgeReading.available(None), AgeReading.unavailable("NO_VALID_MARK")):
            with self.subTest(reading=reading):
                for function in (build_position_inputs, compute_equity_quote):
                    with self.subTest(function=function.__name__), self.assertRaises(ValueError):
                        function(self.accounting, reading)
                with self.assertRaises(ValueError):
                    build_session_inputs(self.accounting, reading, self.baseline_pnl, self.baseline_equity)
                with self.assertRaises(ValueError):
                    build_session_inputs(self.accounting, self.mark, self.baseline_pnl, reading)

    def test_invalid_unavailable_causes_are_rejected_by_reading_constructor(self):
        for cause in (None, "", "no_valid_mark", "INVALID-BOOK", " INVALID_BOOK", "CAUSÉ"):
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                Reading.unavailable(cause)

    def test_inputs_are_unchanged_after_available_unavailable_and_rejected_calls(self):
        unavailable = Reading.unavailable("INVALID_BOOK_DATA")
        inputs = (self.accounting, self.mark, self.baseline_equity, unavailable)
        before = copy.deepcopy(inputs)
        self.outputs(self.accounting, self.mark)
        self.outputs(self.accounting, unavailable)
        with self.assertRaises(ValueError):
            build_session_inputs(self.accounting, self.mark, 1, self.baseline_equity)
        self.assertEqual(inputs, before)

    def test_same_inputs_produce_identical_outputs_repeatedly(self):
        for mark in (self.mark, Reading.unavailable("NOT_YET_OBSERVED")):
            with self.subTest(mark=mark):
                self.assertEqual(self.outputs(self.accounting, mark), self.outputs(self.accounting, mark))

    def test_representative_available_unavailable_zero_outputs_satisfy_risk_dtos(self):
        for accounting in (self.accounting, accounting_snapshot(base_quantity=Decimal("0"), quote_quantity=Decimal("0"))):
            for mark in (self.mark, Reading.unavailable("NO_VALID_MARK")):
                for baseline in (self.baseline_equity, Reading.available(Decimal("0")), Reading.unavailable("NO_VALID_MARK")):
                    with self.subTest(accounting=accounting, mark=mark, baseline=baseline):
                        position = build_position_inputs(accounting, mark)
                        session = build_session_inputs(accounting, mark, self.baseline_pnl, baseline)
                        self.assertIsInstance(position, PositionInputs)
                        self.assertIsInstance(session, SessionInputs)
                        self.assertEqual(PositionInputs(**vars(position)), position)
                        self.assertEqual(SessionInputs(**vars(session)), session)

    def test_r31_valid_book_mark_feeds_all_r32_public_functions(self):
        mark = build_mark_price(market_snapshot())
        self.assertEqual(mark, Reading.available(Decimal("100")))
        position, equity, session = self.outputs(self.accounting, mark)
        self.assertIs(position.mark_price, mark)
        self.assertEqual(equity, Reading.available(Decimal("350.125")))
        self.assertEqual(session.equity_quote, equity)

    def test_r31_invalid_book_mark_keeps_equity_unavailable(self):
        for changes in (dict(best_bid=101.0, best_ask=100.0), dict(best_bid=None), dict(best_ask=float("nan"))):
            with self.subTest(changes=changes):
                mark = build_mark_price(market_snapshot(**changes))
                self.assertEqual(mark, Reading.unavailable("NO_VALID_MARK"))
                position, equity, session = self.outputs(self.accounting, mark)
                self.assertIs(position.mark_price, mark)
                self.assertEqual(equity, Reading.unavailable("NO_VALID_MARK"))
                self.assertEqual(session.equity_quote, equity)

    def test_no_clock_is_read_on_available_or_unavailable_paths(self):
        with patch("time.time", side_effect=AssertionError("clock read")), \
             patch("time.monotonic", side_effect=AssertionError("clock read")), \
             patch("time.monotonic_ns", side_effect=AssertionError("clock read")):
            self.assertEqual(self.outputs(self.accounting, self.mark)[1], Reading.available(Decimal("351.375")))
            self.assertEqual(self.outputs(self.accounting, Reading.unavailable("NO_VALID_MARK"))[1],
                             Reading.unavailable("NO_VALID_MARK"))


class RiskAccountingPrivateImportTests(unittest.TestCase):
    def test_adapter_does_not_import_private_application_names(self):
        # Narrow adapter guard; the existing Risk suite owns broad Risk purity checks.
        roots = {"accounting", "oms", "market_data", "quote_engine", "paper_execution"}
        tree = ast.parse(Path(risk_accounting_inputs.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in roots:
                self.assertFalse(any(part.startswith("_") for part in node.module.split(".")), node.module)
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("_") or alias.name == "*", alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in roots:
                        self.assertFalse(any(part.startswith("_") for part in alias.name.split(".")), alias.name)


if __name__ == "__main__":
    unittest.main()
