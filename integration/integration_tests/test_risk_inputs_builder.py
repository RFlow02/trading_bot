"""R3.4 exact proposal oracle, real adapter composition and snapshot boundaries."""

import ast
import copy
from contextlib import ExitStack
from dataclasses import fields, replace
from decimal import Decimal, Inexact, ROUND_CEILING, ROUND_DOWN, ROUND_UP, Rounded, getcontext, localcontext
from fractions import Fraction
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files import risk_inputs_builder as builder
from integration.integration_files.risk_accounting_inputs import build_position_inputs, build_session_inputs
from integration.integration_files.risk_inputs_builder import (
    build_health_inputs, build_proposed_order_notionals, build_risk_inputs,
)
from integration.integration_files.risk_market_inputs import build_market_inputs, build_mark_price
from integration.integration_files.risk_order_inputs import build_order_inputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from risk.risk_files.risk_models import (
    AgeReading, ControlInputs, HealthInputs, HealthSignal, HealthState, LatchPhase,
    Reading, RiskInputs, RiskLatch, SideNotionals, SignalStatus,
)


SYMBOL = "BTC/USDT"


def market_snapshot(**changes):
    return replace(MarketState(
        symbol=SYMBOL, local_timestamp_ms=1000,
        ticker_timestamp_ms=10, ticker_received_ms=990,
        depth_timestamp_ms=20, depth_received_ms=980,
        trade_timestamp_ms=30, trade_received_ms=970,
        best_bid=99.0, best_ask=101.0, bid_quantity=1.0, ask_quantity=1.0,
        bid_depth=100.0, ask_depth=100.0, buy_volume_5s=1.0, sell_volume_5s=1.0,
        volatility_bps=3.25, volatility_updated_ms=960,
    ), **changes)


def accounting_snapshot(**changes):
    values = dict(
        symbol=SYMBOL, base_quantity=Decimal("2.5"), quote_quantity=Decimal("100.125"),
        average_cost=Decimal("40"), realized_pnl=Decimal("-1.75"), fees_paid_quote=Decimal("0.25"),
    )
    values.update(changes)
    if values["base_quantity"] == 0 and "average_cost" not in changes:
        values["average_cost"] = None
    return AccountingState(**values)


def order_snapshot(client_order_id="open", **changes):
    values = dict(
        client_order_id=client_order_id, exchange_order_id="exchange-" + client_order_id,
        symbol=SYMBOL, side="BID", price=100.0, original_quantity=1.0, filled_quantity=0.0,
        status=OrderStatus.OPEN, cancel_pending=False, created_at_ms=4000, updated_at_ms=4700,
        last_exchange_event_ms=None,
    )
    values.update(changes)
    if values["status"] in (OrderStatus.PENDING_NEW, OrderStatus.REJECTED):
        values["exchange_order_id"] = None
    return OrderState(**values)


def cancel_entry(order, timestamp):
    actual = replace(order, cancel_pending=False, updated_at_ms=order.created_at_ms)
    prepared = PreparedCommand(
        command=ExecutionCommand(CommandType.CANCEL, None, actual),
        order=replace(actual, cancel_pending=True, updated_at_ms=timestamp),
    )
    return AuditEntry("cancel-" + str(timestamp), AuditEventType.COMMAND_PREPARED, timestamp,
                      prepared_command=prepared)


def desired(*orders):
    return DesiredOrderSet(SYMBOL, orders)


def proposal(side="BID", price=100.0, quantity=0.1):
    return DesiredOrder(SYMBOL, side, price, quantity)


def inputs_kwargs(**changes):
    cancel = order_snapshot("cancel", side="ASK", price=101.0, cancel_pending=True)
    values = dict(
        symbol=SYMBOL, evaluated_at_ms=5000, market_state=market_snapshot(),
        accounting_state=accounting_snapshot(),
        active_orders=(order_snapshot("pending", status=OrderStatus.PENDING_NEW, created_at_ms=4500), cancel),
        reject_timestamps_ms=(4800, 4200, 4800), audit_entries=(cancel_entry(cancel, 4500),),
        desired_orders=desired(proposal("BID", 99.0, 0.25), proposal("ASK", 101.0, 0.5)),
        latch=RiskLatch(LatchPhase.NORMAL, None, (), None), control=ControlInputs(False),
        baseline_realized_pnl=Decimal("3.25"), baseline_equity_quote=Reading.available(Decimal("200.75")),
    )
    values.update(changes)
    return values


def context_settings(context):
    return (context.prec, context.rounding, context.Emax, context.Emin, context.capitals,
            context.clamp, dict(context.traps), dict(context.flags))


class ProposedNotionalsTests(unittest.TestCase):
    def assert_oracle(self, book, result):
        # Independent rational arithmetic over the public Decimal(str(number)) contract.
        expected = {"BID": Fraction(0), "ASK": Fraction(0)}
        for order in book.orders:
            expected[order.side] = max(expected[order.side], Fraction(str(order.price)) * Fraction(str(order.quantity)))
        self.assertIs(result.status, SignalStatus.AVAILABLE)
        for side in ("BID", "ASK"):
            self.assertIsInstance(result.value[side], Decimal)
            self.assertEqual(Fraction(result.value[side]), expected[side])

    def test_single_bid_has_known_zero_ask(self):
        result = build_proposed_order_notionals(SYMBOL, desired(proposal("BID", 12.5, 2.0)))
        self.assertEqual(result, Reading.available(SideNotionals(Decimal("25"), Decimal("0"))))

    def test_single_ask_has_known_zero_bid(self):
        result = build_proposed_order_notionals(SYMBOL, desired(proposal("ASK", 12.5, 2.0)))
        self.assertEqual(result, Reading.available(SideNotionals(Decimal("0"), Decimal("25"))))

    def test_multiple_same_side_use_maximum_not_sum(self):
        book = desired(proposal(price=10, quantity=1), proposal(price=10, quantity=2), proposal(price=5, quantity=3))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(result.value.BID, Decimal("20"))
        self.assertNotEqual(result.value.BID, Decimal("45"))
        self.assert_oracle(book, result)

    def test_both_sides_take_separate_single_order_maxima(self):
        book = desired(proposal("BID", 10, 1), proposal("BID", 10, 2),
                       proposal("ASK", 11, 2), proposal("ASK", 11, 3))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(result.value, SideNotionals(Decimal("20"), Decimal("33")))
        self.assert_oracle(book, result)

    def test_reversing_proposals_preserves_maxima(self):
        book = desired(proposal("ASK", 11, 3), proposal("BID", 10, 2), proposal("BID", 10, 1))
        self.assertEqual(build_proposed_order_notionals(SYMBOL, book),
                         build_proposed_order_notionals(SYMBOL, desired(*reversed(book.orders))))

    def test_present_empty_book_has_two_known_zeros(self):
        self.assertEqual(build_proposed_order_notionals(SYMBOL, desired()),
                         Reading.available(SideNotionals(Decimal("0"), Decimal("0"))))

    def test_absent_book_is_quote_unavailable_and_distinct_from_empty(self):
        result = build_proposed_order_notionals(SYMBOL, None)
        self.assertEqual(result, Reading.unavailable("QUOTE_UNAVAILABLE"))
        self.assertNotEqual(result, build_proposed_order_notionals(SYMBOL, desired()))

    def test_symbol_mismatch_is_value_error_even_for_empty_set(self):
        with self.assertRaises(ValueError):
            build_proposed_order_notionals(SYMBOL, DesiredOrderSet("ETH/USDT", ()))

    def test_invalid_symbols_are_rejected_even_without_quotes(self):
        class TextSubclass(str):
            pass
        for symbol in (None, 1, True, "", " BTC/USDT", "BTC/USDT ", TextSubclass(SYMBOL)):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                build_proposed_order_notionals(symbol, None)

    def test_wrong_desired_type_is_value_error_not_unknown(self):
        for book in ((), [], {}, proposal(), False):
            with self.subTest(book=book), self.assertRaises(ValueError):
                build_proposed_order_notionals(SYMBOL, book)

    def test_float_lexemes_produce_exact_decimal_product(self):
        book = desired(proposal(price=0.3, quantity=0.1))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(result.value.BID, Decimal("0.03"))
        self.assert_oracle(book, result)

    def test_smallest_positive_float_product_does_not_underflow_to_zero(self):
        book = desired(proposal(price=5e-324, quantity=5e-324))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(result.value.BID, Decimal("2.5e-647"))
        self.assert_oracle(book, result)

    def test_large_float_product_does_not_overflow_to_infinity(self):
        book = desired(proposal(price=1e308, quantity=1e308))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(result.value.BID, Decimal("1e616"))
        self.assert_oracle(book, result)

    def test_high_digit_valid_integer_products_are_exact(self):
        book = desired(proposal(price=10**80 + 7, quantity=10**70 + 3),
                       proposal("ASK", 123456789.12345679, 987654321.9876543))
        result = build_proposed_order_notionals(SYMBOL, book)
        self.assertGreater(len(result.value.BID.as_tuple().digits), 100)
        self.assertGreater(len(result.value.ASK.as_tuple().digits), 28)
        self.assert_oracle(book, result)

    def test_restrictive_caller_context_is_unchanged_and_does_not_affect_results(self):
        book = desired(proposal(price=5e-324, quantity=5e-324), proposal("ASK", 1e308, 1e308),
                       proposal(price=123456789.12345679, quantity=987654321.9876543))
        expected = build_proposed_order_notionals(SYMBOL, book)
        outer = context_settings(getcontext())
        for rounding in (ROUND_DOWN, ROUND_UP, ROUND_CEILING):
            with self.subTest(rounding=rounding), localcontext() as caller:
                caller.prec = 1
                caller.rounding = rounding
                caller.Emax, caller.Emin, caller.capitals, caller.clamp = 1, -1, 0, 1
                for signal in caller.traps:
                    caller.traps[signal] = True
                caller.flags[Inexact] = caller.flags[Rounded] = True
                before = context_settings(caller)
                self.assertEqual(build_proposed_order_notionals(SYMBOL, book), expected)
                self.assertEqual(build_proposed_order_notionals(SYMBOL, book), expected)
                self.assertEqual(context_settings(caller), before)
        self.assertEqual(context_settings(getcontext()), outer)
        self.assert_oracle(book, expected)

    def test_repeated_calls_do_not_mutate_normalized_orders_or_prices(self):
        book = desired(proposal(price=0.1, quantity=0.3), proposal("ASK", 101, 2))
        before = copy.deepcopy(book)
        first = build_proposed_order_notionals(SYMBOL, book)
        self.assertEqual(first, build_proposed_order_notionals(SYMBOL, book))
        self.assertEqual(book, before)
        self.assertEqual(tuple(type(order.price) for order in book.orders), (float, int))


class HealthInputsTests(unittest.TestCase):
    def test_all_three_signals_are_unavailable_with_exact_not_wired_cause(self):
        result = build_health_inputs()
        self.assertIsInstance(result, HealthInputs)
        for field in fields(result):
            with self.subTest(field=field.name):
                self.assertEqual(getattr(result, field.name), HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED"))
                self.assertIsNot(getattr(result, field.name).state, HealthState.OK)

    def test_health_is_deterministic_and_valid_for_risk_model(self):
        first = build_health_inputs()
        self.assertEqual(first, build_health_inputs())
        self.assertEqual(replace(first), first)


class CompositionTests(unittest.TestCase):
    def test_nominal_complete_inputs_match_all_direct_adapter_calls(self):
        values = inputs_kwargs()
        mark = build_mark_price(values["market_state"])
        proposed = build_proposed_order_notionals(SYMBOL, values["desired_orders"])
        expected = RiskInputs(
            symbol=SYMBOL, evaluated_at_ms=values["evaluated_at_ms"], latch=values["latch"], control=values["control"],
            market=build_market_inputs(values["market_state"]),
            position=build_position_inputs(values["accounting_state"], mark),
            session=build_session_inputs(values["accounting_state"], mark,
                                         values["baseline_realized_pnl"], values["baseline_equity_quote"]),
            orders=build_order_inputs(SYMBOL, values["evaluated_at_ms"], values["active_orders"],
                                      values["reject_timestamps_ms"], values["audit_entries"], proposed),
            health=build_health_inputs(),
        )
        result = build_risk_inputs(**values)
        self.assertIsInstance(result, RiskInputs)
        for field in fields(expected):
            with self.subTest(field=field.name):
                self.assertEqual(getattr(result, field.name), getattr(expected, field.name))
        # Explicit reconstruction exercises the Risk-owned typed input boundary.
        self.assertEqual(replace(result), expected)
        self.assertEqual(result.position.mark_price, Reading.available(Decimal("100")))
        self.assertEqual(result.session.equity_quote, Reading.available(Decimal("350.125")))
        self.assertEqual(result.session.realized_pnl, Reading.available(Decimal("-1.75")))
        self.assertEqual(result.orders.active_order_count, Reading.available(2))
        self.assertEqual(result.orders.active_notional_by_side.value, SideNotionals(Decimal("100"), Decimal("101")))

    def test_mark_is_built_once_and_the_same_reading_is_used_for_position_and_session(self):
        values = inputs_kwargs()
        with patch.object(builder, "build_mark_price", wraps=build_mark_price) as mark_call, \
                patch.object(builder, "build_position_inputs", wraps=build_position_inputs) as position_call, \
                patch.object(builder, "build_session_inputs", wraps=build_session_inputs) as session_call:
            result = build_risk_inputs(**values)
        mark_call.assert_called_once_with(values["market_state"])
        mark = position_call.call_args.args[1]
        self.assertIs(mark, session_call.call_args.args[1])
        self.assertIs(mark, result.position.mark_price)

    def test_proposal_reading_and_original_snapshot_tuples_pass_directly_to_r33(self):
        values = inputs_kwargs()
        proposed = build_proposed_order_notionals(SYMBOL, values["desired_orders"])
        with patch.object(builder, "build_proposed_order_notionals", return_value=proposed) as proposals_call, \
                patch.object(builder, "build_order_inputs", wraps=build_order_inputs) as orders_call:
            result = build_risk_inputs(**values)
        proposals_call.assert_called_once_with(SYMBOL, values["desired_orders"])
        self.assertEqual(orders_call.call_count, 1)
        for index, name in ((2, "active_orders"), (3, "reject_timestamps_ms"), (4, "audit_entries")):
            self.assertIs(orders_call.call_args.args[index], values[name])
        self.assertIs(orders_call.call_args.args[5], proposed)
        self.assertIs(result.orders.max_proposed_order_notional_by_side, proposed)
        self.assertIs(result.orders.recent_reject_timestamps_ms.value, values["reject_timestamps_ms"])

    def test_adapter_outputs_are_preserved_by_identity(self):
        values = inputs_kwargs()
        actual = build_risk_inputs(**values)
        adapters = {"market": "build_market_inputs", "position": "build_position_inputs",
                    "session": "build_session_inputs", "orders": "build_order_inputs", "health": "build_health_inputs"}
        with ExitStack() as stack:
            for field, function in adapters.items():
                stack.enter_context(patch.object(builder, function, return_value=getattr(actual, field)))
            result = build_risk_inputs(**values)
        for field in adapters:
            self.assertIs(getattr(result, field), getattr(actual, field))

    def test_baselines_controls_and_non_normal_latch_are_preserved_by_identity(self):
        latch = RiskLatch(LatchPhase.REQUIRES_SAFE_RESTART, 100, ("MANUAL_KILL",), 9000)
        values = inputs_kwargs(latch=latch, control=ControlInputs(True))
        result = build_risk_inputs(**values)
        self.assertIs(result.latch, latch)
        self.assertIs(result.control, values["control"])
        self.assertIs(result.session.baseline_realized_pnl, values["baseline_realized_pnl"])
        self.assertIs(result.session.baseline_equity_quote, values["baseline_equity_quote"])
        # Latch clock regression is policy, not a reason for the builder to replace a latch.
        self.assertEqual(result.evaluated_at_ms, 5000)
        self.assertEqual(result.latch.last_evaluated_at_ms, 9000)

    def test_manual_kill_without_desired_book_produces_valid_inputs_without_policy_execution(self):
        values = inputs_kwargs(control=ControlInputs(True), desired_orders=None)
        with patch("risk.risk_files.risk_engine.evaluate_risk", side_effect=AssertionError("unexpected Risk evaluation")), \
                patch("risk.risk_files.risk_engine.synthesize_error_decision", side_effect=AssertionError("unexpected error policy")):
            result = build_risk_inputs(**values)
        self.assertIsInstance(result, RiskInputs)
        self.assertIs(result.control, values["control"])
        self.assertTrue(result.control.manual_kill_switch)
        self.assertEqual(result.orders.max_proposed_order_notional_by_side, Reading.unavailable("QUOTE_UNAVAILABLE"))

    def test_absent_desired_book_without_manual_kill_remains_unknown(self):
        result = build_risk_inputs(**inputs_kwargs(desired_orders=None))
        self.assertFalse(result.control.manual_kill_switch)
        self.assertEqual(result.orders.max_proposed_order_notional_by_side, Reading.unavailable("QUOTE_UNAVAILABLE"))

    def test_present_empty_desired_book_retains_known_zero_proposals(self):
        result = build_risk_inputs(**inputs_kwargs(desired_orders=desired()))
        self.assertEqual(result.orders.max_proposed_order_notional_by_side,
                         Reading.available(SideNotionals(Decimal("0"), Decimal("0"))))

    def test_invalid_book_propagates_missing_mark_and_equity_without_fallback(self):
        for market in (market_snapshot(best_bid=None), market_snapshot(best_bid=102),
                       market_snapshot(best_ask=float("nan"))):
            with self.subTest(book=(market.best_bid, market.best_ask)):
                result = build_risk_inputs(**inputs_kwargs(market_state=market))
                self.assertEqual(result.position.mark_price, Reading.unavailable("NO_VALID_MARK"))
                self.assertEqual(result.session.equity_quote, Reading.unavailable("NO_VALID_MARK"))
                self.assertEqual(result.market.spread_bps, Reading.unavailable("NO_VALID_BOOK"))

    def test_zero_base_with_invalid_book_does_not_invent_quote_only_equity(self):
        result = build_risk_inputs(**inputs_kwargs(market_state=market_snapshot(best_bid=None),
                                                  accounting_state=accounting_snapshot(base_quantity=Decimal("0"))))
        self.assertEqual(result.session.equity_quote, Reading.unavailable("NO_VALID_MARK"))

    def test_missing_volatility_propagates_r31_unknown(self):
        result = build_risk_inputs(**inputs_kwargs(market_state=market_snapshot(volatility_bps=None, volatility_updated_ms=None)))
        self.assertEqual(result.market.volatility_bps, Reading.unavailable("NOT_YET_OBSERVED"))
        self.assertEqual(result.market.volatility_age_ms, Reading.unavailable("NOT_YET_OBSERVED"))

    def test_dirty_market_data_remains_readings_not_structural_exceptions(self):
        market = market_snapshot(best_bid="99", volatility_bps="3", ticker_received_ms=True,
                                 depth_received_ms=None, trade_received_ms=1001)
        result = build_risk_inputs(**inputs_kwargs(market_state=market))
        self.assertEqual(result.market, build_market_inputs(market))
        self.assertEqual(result.market.book_valid, Reading.unavailable("INVALID_BOOK_DATA"))
        self.assertEqual(result.market.volatility_bps, Reading.unavailable("INVALID_VOLATILITY"))
        self.assertEqual(result.market.ticker_age_ms, Reading.unavailable("INVALID_TIMESTAMP"))
        self.assertEqual(result.market.depth_age_ms, Reading.unavailable("NOT_YET_OBSERVED"))
        self.assertEqual(result.market.trade_age_ms, Reading.unavailable("CLOCK_REGRESSION"))

    def test_unavailable_baseline_is_preserved_even_with_valid_current_equity(self):
        baseline = Reading.unavailable("NO_VALID_MARK")
        result = build_risk_inputs(**inputs_kwargs(baseline_equity_quote=baseline))
        self.assertIs(result.session.baseline_equity_quote, baseline)
        self.assertEqual(result.session.equity_quote, Reading.available(Decimal("350.125")))

    def test_explicit_zero_baselines_are_valid_and_never_inferred_from_current_state(self):
        values = inputs_kwargs(baseline_realized_pnl=Decimal("0"), baseline_equity_quote=Reading.available(Decimal("0")))
        result = build_risk_inputs(**values)
        self.assertIs(result.session.baseline_realized_pnl, values["baseline_realized_pnl"])
        self.assertIs(result.session.baseline_equity_quote, values["baseline_equity_quote"])
        self.assertNotEqual(result.session.baseline_equity_quote, result.session.equity_quote)

    def test_no_active_orders_has_known_zero_count_and_available_none_ages(self):
        result = build_risk_inputs(**inputs_kwargs(active_orders=(), audit_entries=()))
        self.assertEqual(result.orders.active_order_count, Reading.available(0))
        self.assertEqual(result.orders.active_notional_by_side.value, SideNotionals(Decimal("0"), Decimal("0")))
        self.assertEqual(result.orders.oldest_pending_new_age_ms, AgeReading.available(None))
        self.assertEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.available(None))

    def test_missing_cancel_audit_propagates_no_cancel_provenance(self):
        result = build_risk_inputs(**inputs_kwargs(audit_entries=()))
        self.assertEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.unavailable("NO_CANCEL_PROVENANCE"))
        self.assertNotEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.available(0))

    def test_foreign_symbol_audit_is_filtered_by_r33_not_rejected_globally(self):
        values = inputs_kwargs()
        # Same client ID but another symbol must not replace this order's provenance.
        foreign = replace(values["active_orders"][1], symbol="ETH/USDT")
        values["audit_entries"] += (cancel_entry(foreign, 4900),)
        result = build_risk_inputs(**values)
        self.assertEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.available(500))
        values["audit_entries"] = (cancel_entry(foreign, 4900),)
        self.assertEqual(build_risk_inputs(**values).orders.oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_market_and_order_ages_use_separate_clock_domains(self):
        result = build_risk_inputs(**inputs_kwargs())
        self.assertEqual(result.market.ticker_age_ms, Reading.available(10))
        self.assertEqual(result.market.depth_age_ms, Reading.available(20))
        self.assertEqual(result.orders.oldest_pending_new_age_ms, AgeReading.available(500))
        self.assertEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.available(500))
        later = build_risk_inputs(**inputs_kwargs(evaluated_at_ms=6000))
        self.assertEqual(later.market, result.market)
        self.assertEqual(later.orders.oldest_pending_new_age_ms, AgeReading.available(1500))
        self.assertEqual(later.orders.oldest_cancel_pending_age_ms, AgeReading.available(1500))

    def test_market_clock_later_than_risk_clock_does_not_create_implicit_bridge(self):
        result = build_risk_inputs(**inputs_kwargs(evaluated_at_ms=0, active_orders=(), audit_entries=()))
        self.assertEqual(result.market.ticker_age_ms, Reading.available(10))
        self.assertEqual(result.market.depth_age_ms, Reading.available(20))
        self.assertEqual(result.evaluated_at_ms, 0)

    def test_future_oms_timestamp_propagates_r33_clock_regression_only(self):
        result = build_risk_inputs(**inputs_kwargs(evaluated_at_ms=4400))
        self.assertEqual(result.orders.oldest_pending_new_age_ms, AgeReading.unavailable("CLOCK_REGRESSION"))
        self.assertEqual(result.orders.oldest_cancel_pending_age_ms, AgeReading.unavailable("CLOCK_REGRESSION"))
        self.assertEqual(result.market.ticker_age_ms, Reading.available(10))

    def test_repeat_composition_is_deterministic_without_mutating_any_input(self):
        values = inputs_kwargs()
        before = copy.deepcopy(values)
        first = build_risk_inputs(**values)
        self.assertEqual(first, build_risk_inputs(**values))
        self.assertEqual(values, before)

    def test_complete_composition_does_not_depend_on_restrictive_decimal_context(self):
        values = inputs_kwargs(desired_orders=desired(proposal(price=1e308, quantity=1e308)))
        expected = build_risk_inputs(**values)
        with localcontext() as caller:
            caller.prec, caller.rounding, caller.Emax, caller.Emin = 1, ROUND_UP, 1, -1
            for signal in caller.traps:
                caller.traps[signal] = True
            caller.flags[Inexact] = True
            before = context_settings(caller)
            self.assertEqual(build_risk_inputs(**values), expected)
            self.assertEqual(context_settings(caller), before)


class ValidationAndPurityTests(unittest.TestCase):
    def assert_rejected_unchanged(self, values):
        before = copy.deepcopy(values)
        with self.assertRaises(ValueError):
            build_risk_inputs(**values)
        self.assertEqual(values, before)

    def test_market_symbol_mismatch_is_value_error_without_mutation(self):
        self.assert_rejected_unchanged(inputs_kwargs(market_state=market_snapshot(symbol="ETH/USDT")))

    def test_accounting_symbol_mismatch_is_value_error_without_mutation(self):
        self.assert_rejected_unchanged(inputs_kwargs(accounting_state=accounting_snapshot(symbol="ETH/USDT")))

    def test_desired_symbol_mismatch_is_value_error_without_mutation(self):
        self.assert_rejected_unchanged(inputs_kwargs(desired_orders=DesiredOrderSet("ETH/USDT", ())))

    def test_active_order_symbol_mismatch_is_value_error_without_mutation(self):
        self.assert_rejected_unchanged(inputs_kwargs(active_orders=(order_snapshot(symbol="ETH/USDT"),)))

    def test_wrong_requested_symbol_and_timestamp_types_are_value_errors(self):
        class IntSubclass(int):
            pass
        for name, invalid in (
            ("symbol", (None, "", " BTC/USDT", True, 5)),
            ("evaluated_at_ms", (None, True, -1, 5.0, "5", IntSubclass(5))),
        ):
            for value in invalid:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    build_risk_inputs(**inputs_kwargs(**{name: value}))

    def test_wrong_snapshot_control_latch_and_desired_types_are_value_errors(self):
        for name in ("market_state", "accounting_state", "latch", "control", "desired_orders"):
            for value in ({}, (), False, "wrong") + (() if name == "desired_orders" else (None,)):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    build_risk_inputs(**inputs_kwargs(**{name: value}))

    def test_snapshot_histories_require_actual_tuples_and_typed_elements(self):
        class TupleSubclass(tuple):
            pass
        for name in ("active_orders", "reject_timestamps_ms", "audit_entries"):
            for value in (None, [], {}, "", (None,), (False,), TupleSubclass()):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    build_risk_inputs(**inputs_kwargs(**{name: value}))

    def test_reject_timestamps_are_nonnegative_builtin_integers_without_filtering(self):
        class IntSubclass(int):
            pass
        for value in (-1, True, 1.0, "1", IntSubclass(1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_risk_inputs(**inputs_kwargs(reject_timestamps_ms=(value,)))
        timestamps = (6000, 0, 4800, 4800)
        result = build_risk_inputs(**inputs_kwargs(reject_timestamps_ms=timestamps))
        self.assertIs(result.orders.recent_reject_timestamps_ms.value, timestamps)

    def test_baseline_pnl_requires_finite_decimal_and_accepts_any_sign(self):
        for value in (None, 0, True, 0.0, "0", Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_risk_inputs(**inputs_kwargs(baseline_realized_pnl=value))
        pnl = Decimal("-123.25")
        self.assertIs(build_risk_inputs(**inputs_kwargs(baseline_realized_pnl=pnl)).session.baseline_realized_pnl, pnl)

    def test_baseline_equity_requires_nonnegative_decimal_reading(self):
        invalid = (None, Decimal("0"), Reading.available(0), Reading.available(True), Reading.available(()),
                   Reading.available(Decimal("-1")), AgeReading.available(None), AgeReading.unavailable("NOT_YET_OBSERVED"))
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_risk_inputs(**inputs_kwargs(baseline_equity_quote=value))

    def test_r33_active_status_duplicate_and_audit_structural_validation_is_preserved(self):
        order = order_snapshot()
        invalid = (
            {"active_orders": (replace(order, status=OrderStatus.CANCELLED),)},
            {"active_orders": (order, order)},
            {"audit_entries": (AuditEntry("broken", AuditEventType.COMMAND_PREPARED, 4500,
                                          prepared_command=PreparedCommand(None, order)),)},
        )
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                build_risk_inputs(**inputs_kwargs(**changes))

    def test_structural_validation_precedes_adapter_work(self):
        with patch.object(builder, "build_market_inputs", side_effect=AssertionError("adapter should not run")):
            for changes in ({"latch": None}, {"control": None}, {"baseline_realized_pnl": 0},
                            {"baseline_equity_quote": None}, {"active_orders": []},
                            {"market_state": market_snapshot(symbol="ETH/USDT")}):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    build_risk_inputs(**inputs_kwargs(**changes))

    def test_keyword_only_signature_requires_every_argument_with_no_defaults_except_optional_health(self):
        parameters = dict(inspect.signature(build_risk_inputs).parameters)
        self.assertEqual(tuple(parameters), tuple(inputs_kwargs()) + ("health_inputs",))
        health = parameters.pop("health_inputs")
        self.assertIs(health.kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertIs(health.default, None)
        for parameter in parameters.values():
            self.assertIs(parameter.kind, inspect.Parameter.KEYWORD_ONLY)
            self.assertIs(parameter.default, inspect.Parameter.empty)
        for name in parameters:
            values = inputs_kwargs()
            del values[name]
            with self.subTest(missing=name), self.assertRaises(TypeError):
                build_risk_inputs(**values)
        with self.assertRaises(TypeError):
            build_risk_inputs(*inputs_kwargs().values())

    def test_no_clock_store_audit_network_file_or_log_access_during_composition(self):
        values = inputs_kwargs(control=ControlInputs(True), desired_orders=None)
        with ExitStack() as stack:
            for target in ("time.time", "time.monotonic", "time.perf_counter", "socket.socket", "builtins.open", "builtins.print"):
                stack.enter_context(patch(target, side_effect=AssertionError("unexpected side effect: " + target)))
            for kind, method in ((OrderStore, "active_orders"), (OrderStore, "rejected_since"),
                                 (OrderStore, "get_by_client_id"), (OrderStore, "get_by_exchange_id"),
                                 (AuditTrail, "entries"), (AuditTrail, "entries_for_decision")):
                stack.enter_context(patch.object(kind, method, side_effect=AssertionError("unexpected snapshot acquisition")))
            result = build_risk_inputs(**values)
        self.assertIsInstance(result, RiskInputs)

    def test_production_dependencies_use_only_public_models_conversion_and_adapters(self):
        source = Path(builder.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        allowed = {
            "decimal", "common.quantities", "accounting.accounting_files.accounting_models",
            "market_data.market_files.market_state", "oms.oms_files.audit_trail",
            "oms.oms_files.order_models", "oms.oms_files.order_normalizer", "risk.risk_files.risk_models",
            "integration.integration_files.risk_accounting_inputs",
            "integration.integration_files.risk_market_inputs", "integration.integration_files.risk_order_inputs",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("Use the explicit public snapshot/model imports")
            if isinstance(node, ast.ImportFrom):
                self.assertIn(node.module, allowed)
                self.assertEqual(node.level, 0)
                self.assertTrue(all(not name.name.startswith("_") and name.name != "*" for name in node.names))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, ("open", "print", "eval", "exec", "__import__", "evaluate_risk",
                                              "synthesize_error_decision", "PlaceGate", "OrderStore", "AuditTrail"))


if __name__ == "__main__":
    unittest.main()
