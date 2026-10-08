"""R3.3 snapshot contracts, exact notional oracle and real OMS audit provenance."""

import ast
import copy
from dataclasses import replace
from decimal import Context, Decimal, Inexact, ROUND_CEILING, ROUND_DOWN, ROUND_UP, Rounded, getcontext, localcontext
from fractions import Fraction
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from integration.integration_files import risk_order_inputs
from integration.integration_files.risk_order_inputs import build_order_inputs
from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import PreparedCommand, prepare_cancel_command
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder
from oms.oms_files.order_state_machine import apply_fill, reject_cancel
from oms.oms_files.order_store import OrderStore
from risk.risk_files.risk_models import AgeReading, OrderInputs, Reading, SideNotionals, SignalStatus


SYMBOL = "BTC/USDT"
UNKNOWN_PROPOSAL = Reading.unavailable("QUOTE_UNAVAILABLE")


def order_snapshot(client_order_id="order-1", **changes):
    values = dict(
        client_order_id=client_order_id, exchange_order_id="exchange-" + client_order_id,
        symbol=SYMBOL, side="BID", price=100.0, original_quantity=1.0, filled_quantity=0.0,
        status=OrderStatus.OPEN, cancel_pending=False, created_at_ms=100, updated_at_ms=100,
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


def place_entry(order, timestamp):
    desired = DesiredOrder(order.symbol, order.side, order.price, order.original_quantity)
    prepared = PreparedCommand(
        command=ExecutionCommand(CommandType.PLACE, desired, None),
        order=replace(order, status=OrderStatus.PENDING_NEW, filled_quantity=0.0,
                      exchange_order_id=None, cancel_pending=False, created_at_ms=timestamp, updated_at_ms=timestamp),
    )
    return AuditEntry("place-" + str(timestamp), AuditEventType.COMMAND_PREPARED, timestamp,
                      prepared_command=prepared)


def inputs(orders=(), rejects=(), audit=(), proposed=UNKNOWN_PROPOSAL, now=1000, symbol=SYMBOL):
    return build_order_inputs(symbol, now, orders, rejects, audit, proposed)


def context_settings(context):
    return (context.prec, context.rounding, context.Emax, context.Emin, context.capitals,
            context.clamp, dict(context.traps), dict(context.flags))


class ActiveOrderInputsTests(unittest.TestCase):
    def assert_exact_notionals(self, orders, result):
        expected = {"BID": Fraction(0), "ASK": Fraction(0)}
        for order in orders:
            # Independent rational oracle for the public OMS Decimal(str(number)) contract.
            remaining = Fraction(str(order.original_quantity)) - Fraction(str(order.filled_quantity))
            expected[order.side] += remaining * Fraction(str(order.price))
        self.assertIs(result.active_notional_by_side.status, SignalStatus.AVAILABLE)
        for side in ("BID", "ASK"):
            self.assertIsInstance(result.active_notional_by_side.value[side], Decimal)
            self.assertEqual(Fraction(result.active_notional_by_side.value[side]), expected[side])
            self.assertGreaterEqual(result.active_notional_by_side.value[side], Decimal("0"))

    def test_empty_snapshot_has_known_zero_count_notionals_and_rejects(self):
        result = inputs()
        self.assertEqual(result, OrderInputs(
            Reading.available(0), Reading.available(SideNotionals(Decimal("0"), Decimal("0"))),
            UNKNOWN_PROPOSAL, Reading.available(()), AgeReading.available(None), AgeReading.available(None),
        ))

    def test_one_open_bid_has_exact_notional_and_known_zero_ask(self):
        result = inputs((order_snapshot(price=12.5, original_quantity=2.0),))
        self.assertEqual(result.active_order_count, Reading.available(1))
        self.assertEqual(result.active_notional_by_side, Reading.available(SideNotionals(Decimal("25"), Decimal("0"))))

    def test_one_open_ask_has_exact_notional_and_known_zero_bid(self):
        result = inputs((order_snapshot(side="ASK", price=12.5, original_quantity=2.0),))
        self.assertEqual(result.active_notional_by_side, Reading.available(SideNotionals(Decimal("0"), Decimal("25"))))

    def test_multiple_orders_on_both_sides_include_all_three_active_statuses(self):
        orders = (
            order_snapshot("bid-open", original_quantity=2.0),
            order_snapshot("bid-partial", status=OrderStatus.PARTIAL, original_quantity=1.0, filled_quantity=0.25),
            order_snapshot("ask-open", side="ASK", price=101.0, original_quantity=3.0),
            order_snapshot("ask-pending", side="ASK", status=OrderStatus.PENDING_NEW, price=102.0),
        )
        result = inputs(orders)
        self.assertEqual(result.active_order_count, Reading.available(4))
        self.assertEqual(result.active_notional_by_side, Reading.available(SideNotionals(Decimal("275"), Decimal("405"))))
        self.assert_exact_notionals(orders, result)

    def test_partial_fill_counts_remaining_quantity_instead_of_original(self):
        orders = (order_snapshot(status=OrderStatus.PARTIAL, price=0.1, original_quantity=1.0, filled_quantity=0.9),)
        result = inputs(orders)
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("0.01"))
        self.assert_exact_notionals(orders, result)

    def test_pending_new_still_counts_full_known_residual_notional(self):
        result = inputs((order_snapshot(status=OrderStatus.PENDING_NEW, original_quantity=2.0),))
        self.assertEqual(result.active_order_count, Reading.available(1))
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("200"))

    def test_cancel_pending_remains_active_even_without_provenance(self):
        result = inputs((order_snapshot(cancel_pending=True),))
        self.assertEqual(result.active_order_count, Reading.available(1))
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("100"))
        self.assertEqual(result.oldest_cancel_pending_age_ms, AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_high_digit_public_integer_operands_preserve_subtraction_product_and_sum(self):
        # OrderState accepts finite built-in int/float, not Decimal fixture operands.
        orders = (
            order_snapshot("large", status=OrderStatus.PARTIAL, price=10**80 + 7,
                           original_quantity=10**70 + 3, filled_quantity=1),
            order_snapshot("small", price=0.125, original_quantity=0.1),
            order_snapshot("ask", side="ASK", status=OrderStatus.PARTIAL,
                           original_quantity=10**80 + 1, filled_quantity=10**80, price=0.01),
        )
        result = inputs(orders)
        self.assert_exact_notionals(orders, result)
        self.assertGreater(len(result.active_notional_by_side.value.BID.as_tuple().digits), 30)
        self.assertEqual(result.active_notional_by_side.value.ASK, Decimal("0.01"))

    def test_float_lexemes_are_used_without_binary_float_arithmetic(self):
        orders = (order_snapshot(status=OrderStatus.PARTIAL, price=0.3, original_quantity=0.3, filled_quantity=0.1),)
        result = inputs(orders)
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("0.06"))
        self.assert_exact_notionals(orders, result)

    def test_float_remaining_quantity_property_is_not_read(self):
        orders = (order_snapshot(status=OrderStatus.PARTIAL, original_quantity=1e20, filled_quantity=0.1),)
        with patch.object(OrderState, "remaining_quantity", property(lambda _: (_ for _ in ()).throw(AssertionError("float residual")))):
            result = inputs(orders)
        self.assert_exact_notionals(orders, result)
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("9999999999999999999990"))

    def test_subnormal_float_operands_preserve_nonzero_exact_product(self):
        orders = (order_snapshot(price=5e-324, original_quantity=5e-324),)
        result = inputs(orders)
        self.assert_exact_notionals(orders, result)
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("2.5E-647"))

    def test_large_float_product_does_not_overflow_through_a_float(self):
        orders = (order_snapshot(price=1e308, original_quantity=1e308),)
        result = inputs(orders)
        self.assert_exact_notionals(orders, result)
        self.assertEqual(result.active_notional_by_side.value.BID, Decimal("1E616"))

    def test_sum_preserves_small_term_beside_large_notional_and_leading_carry(self):
        orders = (order_snapshot("large", price=10**50 - 1),
                  order_snapshot("carry", price=1), order_snapshot("small", price=5e-324))
        self.assert_exact_notionals(orders, inputs(orders))

    def test_ambient_precision_rounding_traps_limits_and_flags_cannot_change_result(self):
        orders = (
            order_snapshot("large", price=10**60 + 123, original_quantity=10**60 + 7),
            order_snapshot("residual", status=OrderStatus.PARTIAL, original_quantity=1e20, filled_quantity=0.1),
            order_snapshot("tiny", side="ASK", price=5e-324, original_quantity=5e-324),
        )
        expected = inputs(orders)
        for context in (
            Context(prec=1, rounding=ROUND_DOWN),
            Context(prec=2, rounding=ROUND_UP, Emax=1, Emin=-1, clamp=1, capitals=0),
            Context(prec=3, rounding=ROUND_CEILING, Emax=2, Emin=-2),
        ):
            for signal in context.traps:
                context.traps[signal] = True
            context.flags[Inexact] = True
            context.flags[Rounded] = True
            with self.subTest(context=str(context)), localcontext(context):
                caller = getcontext()
                before = context_settings(caller)
                actual = inputs(orders)
                self.assertEqual(actual, expected)
                self.assert_exact_notionals(orders, actual)
                self.assertIs(getcontext(), caller)
                self.assertEqual(context_settings(caller), before)


class PendingNewAgeTests(unittest.TestCase):
    def test_no_pending_new_returns_available_none(self):
        self.assertEqual(inputs((order_snapshot(),)).oldest_pending_new_age_ms, AgeReading.available(None))

    def test_pending_new_age_exactly_zero_is_available_zero(self):
        order = order_snapshot(status=OrderStatus.PENDING_NEW, created_at_ms=1000, updated_at_ms=1000)
        result = inputs((order,)).oldest_pending_new_age_ms
        self.assertEqual(result, AgeReading.available(0))
        self.assertNotEqual(result, AgeReading.available(None))

    def test_one_pending_new_uses_local_creation_time(self):
        order = order_snapshot(status=OrderStatus.PENDING_NEW, created_at_ms=300, updated_at_ms=900,
                               last_exchange_event_ms=999999999)
        self.assertEqual(inputs((order,)).oldest_pending_new_age_ms, AgeReading.available(700))

    def test_multiple_pending_new_return_maximum_age(self):
        orders = (order_snapshot("young", status=OrderStatus.PENDING_NEW, created_at_ms=800, updated_at_ms=800),
                  order_snapshot("old", status=OrderStatus.PENDING_NEW, created_at_ms=200, updated_at_ms=900))
        self.assertEqual(inputs(orders).oldest_pending_new_age_ms, AgeReading.available(800))

    def test_future_pending_new_creation_is_clock_regression_without_clamp(self):
        order = order_snapshot(status=OrderStatus.PENDING_NEW, created_at_ms=1001, updated_at_ms=1001)
        self.assertEqual(inputs((order,)).oldest_pending_new_age_ms, AgeReading.unavailable("CLOCK_REGRESSION"))

    def test_one_future_pending_new_makes_whole_age_unavailable(self):
        orders = (order_snapshot("past", status=OrderStatus.PENDING_NEW),
                  order_snapshot("future", status=OrderStatus.PENDING_NEW, created_at_ms=1001, updated_at_ms=1001))
        for snapshot in (orders, orders[::-1]):
            with self.subTest(snapshot=snapshot):
                self.assertEqual(inputs(snapshot).oldest_pending_new_age_ms, AgeReading.unavailable("CLOCK_REGRESSION"))


class CancelPendingAgeTests(unittest.TestCase):
    def test_no_cancel_pending_returns_available_none_even_with_historical_cancel(self):
        order = order_snapshot()
        self.assertEqual(inputs((order,), audit=(cancel_entry(order, 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.available(None))

    def test_valid_cancel_provenance_uses_recorded_time(self):
        order = order_snapshot(cancel_pending=True, updated_at_ms=900, last_exchange_event_ms=888888888)
        self.assertEqual(inputs((order,), audit=(cancel_entry(order, 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.available(800))

    def test_cancel_age_zero_is_distinct_from_none_and_unknown(self):
        order = order_snapshot(cancel_pending=True)
        result = inputs((order,), audit=(cancel_entry(order, 1000),)).oldest_cancel_pending_age_ms
        self.assertEqual(result, AgeReading.available(0))
        self.assertNotEqual(result, AgeReading.available(None))
        self.assertNotEqual(result, AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_multiple_cancel_pending_orders_return_max_age_per_distinct_client_id(self):
        first, second = order_snapshot("first", cancel_pending=True), order_snapshot("second", side="ASK", cancel_pending=True)
        audit = (cancel_entry(first, 200), cancel_entry(second, 600))
        self.assertEqual(inputs((second, first), audit=audit).oldest_cancel_pending_age_ms, AgeReading.available(800))

    def test_latest_cancel_is_selected_separately_for_each_order(self):
        first, second = order_snapshot("first", cancel_pending=True), order_snapshot("second", cancel_pending=True)
        audit = (cancel_entry(first, 200), cancel_entry(second, 300), cancel_entry(first, 900))
        self.assertEqual(inputs((first, second), audit=audit).oldest_cancel_pending_age_ms, AgeReading.available(700))

    def test_missing_cancel_provenance_does_not_fall_back_to_order_timestamps(self):
        order = order_snapshot(cancel_pending=True, updated_at_ms=1000, last_exchange_event_ms=200)
        self.assertEqual(inputs((order,)).oldest_cancel_pending_age_ms, AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_one_missing_provenance_makes_whole_cancel_age_unavailable(self):
        first, second = order_snapshot("first", cancel_pending=True), order_snapshot("second", cancel_pending=True)
        self.assertEqual(inputs((first, second), audit=(cancel_entry(first, 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_audit_of_different_client_id_does_not_supply_provenance(self):
        order = order_snapshot(cancel_pending=True)
        self.assertEqual(inputs((order,), audit=(cancel_entry(order_snapshot("other"), 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_same_client_id_for_different_symbol_does_not_supply_provenance(self):
        order = order_snapshot(cancel_pending=True)
        other = replace(order, symbol="ETH/USDT")
        self.assertEqual(inputs((order,), audit=(cancel_entry(other, 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_place_audit_is_never_used_as_cancel_provenance(self):
        order = order_snapshot(cancel_pending=True)
        self.assertEqual(inputs((order,), audit=(place_entry(order, 200),)).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_non_command_prepared_event_with_cancel_payload_is_not_provenance(self):
        order = order_snapshot(cancel_pending=True)
        entry = replace(cancel_entry(order, 200), event_type=AuditEventType.ORDER_STATE_UPDATED, order_state=order)
        self.assertEqual(inputs((order,), audit=(entry,)).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_latest_compatible_cancel_ignores_later_place_and_foreign_order_events(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200), cancel_entry(order, 400), place_entry(order, 700),
                 cancel_entry(order_snapshot("other"), 900))
        self.assertEqual(inputs((order,), audit=audit).oldest_cancel_pending_age_ms, AgeReading.available(600))

    def test_future_latest_cancel_provenance_is_clock_regression(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200), cancel_entry(order, 1001))
        self.assertEqual(inputs((order,), audit=audit).oldest_cancel_pending_age_ms, AgeReading.unavailable("CLOCK_REGRESSION"))

    def test_one_future_cancel_makes_whole_age_unavailable(self):
        first, second = order_snapshot("first", cancel_pending=True), order_snapshot("second", cancel_pending=True)
        self.assertEqual(inputs((first, second), audit=(cancel_entry(first, 200), cancel_entry(second, 1001))).oldest_cancel_pending_age_ms,
                         AgeReading.unavailable("CLOCK_REGRESSION"))

    def test_missing_provenance_takes_precedence_over_future_for_another_order(self):
        first, second = order_snapshot("missing", cancel_pending=True), order_snapshot("future", cancel_pending=True)
        for orders in ((first, second), (second, first)):
            with self.subTest(orders=orders):
                self.assertEqual(inputs(orders, audit=(cancel_entry(second, 1001),)).oldest_cancel_pending_age_ms,
                                 AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_irrelevant_future_cancel_does_not_invalidate_known_pending_cancel(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200), cancel_entry(order_snapshot("other"), 2000))
        self.assertEqual(inputs((order,), audit=audit).oldest_cancel_pending_age_ms, AgeReading.available(800))

    def test_fill_after_cancel_updates_order_timestamp_but_not_cancel_age(self):
        order = order_snapshot()
        entry = cancel_entry(order, 200)
        pending = entry.prepared_command.order
        filled = apply_fill(pending, 0.25, 900, exchange_timestamp_ms=99999999)
        self.assertEqual(filled.status, OrderStatus.PARTIAL)
        self.assertTrue(filled.cancel_pending)
        self.assertEqual(filled.updated_at_ms, 900)
        before, after = inputs((pending,), audit=(entry,)), inputs((filled,), audit=(entry,))
        self.assertEqual(before.oldest_cancel_pending_age_ms, AgeReading.available(800))
        self.assertEqual(after.oldest_cancel_pending_age_ms, before.oldest_cancel_pending_age_ms)
        self.assertEqual(after.active_notional_by_side.value.BID, Decimal("75"))

    def test_real_cancel_reject_retry_uses_new_command_prepared_entry(self):
        store, trail = OrderStore(), AuditTrail()
        original = order_snapshot()
        store.add(original)
        first = prepare_cancel_command(ExecutionCommand(CommandType.CANCEL, None, original), store, 200)
        trail.append(AuditEntry("first", AuditEventType.COMMAND_PREPARED, 200, prepared_command=first))
        rejected = reject_cancel(first.order, 300)
        store.update(rejected)
        self.assertEqual(inputs(store.active_orders(SYMBOL), audit=trail.entries()).oldest_cancel_pending_age_ms,
                         AgeReading.available(None))
        second = prepare_cancel_command(ExecutionCommand(CommandType.CANCEL, None, rejected), store, 700)
        trail.append(AuditEntry("retry", AuditEventType.COMMAND_PREPARED, 700, prepared_command=second))
        result = inputs(store.active_orders(SYMBOL), audit=trail.entries())
        self.assertEqual(result.oldest_cancel_pending_age_ms, AgeReading.available(300))


class RejectHistoryAndProposalTests(unittest.TestCase):
    def test_known_empty_reject_history_is_available_empty_tuple(self):
        self.assertEqual(inputs().recent_reject_timestamps_ms, Reading.available(()))

    def test_one_reject_is_preserved(self):
        self.assertEqual(inputs(rejects=(700,)).recent_reject_timestamps_ms, Reading.available((700,)))

    def test_multiple_rejects_preserve_caller_order_and_same_millisecond_duplicates(self):
        history = (700, 100, 700, 900)
        result = inputs(rejects=history)
        self.assertEqual(result.recent_reject_timestamps_ms, Reading.available(history))
        self.assertIs(result.recent_reject_timestamps_ms.value, history)

    def test_no_window_retention_or_future_timestamp_filter_is_applied(self):
        history = (0, 1, 999, 1000, 1001, 10**20)
        self.assertEqual(inputs(rejects=history).recent_reject_timestamps_ms, Reading.available(history))

    def test_existing_store_api_supplies_all_rejects_separately_from_active_orders(self):
        store = OrderStore()
        for order in (order_snapshot("active"),
                      order_snapshot("old-reject", status=OrderStatus.REJECTED, created_at_ms=0, updated_at_ms=0),
                      order_snapshot("new-reject", status=OrderStatus.REJECTED, updated_at_ms=900),
                      order_snapshot("other-symbol", symbol="ETH/USDT", status=OrderStatus.REJECTED)):
            store.add(order)
        active = store.active_orders(SYMBOL)
        history = tuple(order.updated_at_ms for order in store.rejected_since(SYMBOL, 0))
        result = inputs(active, rejects=history)
        self.assertEqual(result.active_order_count, Reading.available(1))
        self.assertCountEqual(result.recent_reject_timestamps_ms.value, (0, 900))

    def test_available_proposed_notionals_are_validated_and_preserved_by_identity(self):
        proposed = Reading.available(SideNotionals(Decimal("123.456"), Decimal("0")))
        self.assertIs(inputs(proposed=proposed).max_proposed_order_notional_by_side, proposed)

    def test_unavailable_proposed_reading_is_preserved_without_zero_substitution(self):
        for cause in ("QUOTE_UNAVAILABLE", "NOT_YET_OBSERVED"):
            with self.subTest(cause=cause):
                proposed = Reading.unavailable(cause)
                result = inputs(proposed=proposed).max_proposed_order_notional_by_side
                self.assertIs(result, proposed)
                self.assertNotEqual(result, Reading.available(SideNotionals(Decimal("0"), Decimal("0"))))


class OrderInputContractTests(unittest.TestCase):
    def test_wrong_symbol_types_empty_or_untrimmed_values_raise_value_error(self):
        for symbol in (None, 1, True, "", " ", " BTC/USDT", "BTC/USDT "):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                inputs(symbol=symbol)

    def test_evaluated_at_requires_builtin_nonnegative_integer(self):
        class IntSubclass(int):
            pass
        for now in (None, True, 1.0, "1000", -1, Decimal("1000"), IntSubclass(1000)):
            with self.subTest(now=now), self.assertRaises(ValueError):
                inputs(now=now)
        self.assertEqual(inputs(now=0).oldest_pending_new_age_ms, AgeReading.available(None))

    def test_all_snapshots_require_actual_immutable_tuples(self):
        class TupleSubclass(tuple):
            pass
        for name in ("orders", "rejects", "audit"):
            for value in (None, [], {}, object(), TupleSubclass()):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    inputs(**{name: value})

    def test_active_snapshot_elements_must_be_order_states(self):
        for value in (None, {}, object(), "order"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inputs((value,))

    def test_audit_snapshot_elements_must_be_audit_entries(self):
        for value in (None, {}, object(), order_snapshot()):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inputs(audit=(value,))

    def test_reject_timestamps_require_builtin_nonnegative_integers(self):
        class IntSubclass(int):
            pass
        for value in (None, True, False, 1.0, "1", Decimal("1"), -1, IntSubclass(1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inputs(rejects=(value,))

    def test_active_order_of_another_symbol_is_rejected(self):
        with self.assertRaises(ValueError):
            inputs((order_snapshot(symbol="ETH/USDT"),))

    def test_duplicate_client_ids_are_rejected_as_incoherent_snapshot(self):
        order = order_snapshot()
        with self.assertRaises(ValueError):
            inputs((order, order))

    def test_terminal_order_states_are_rejected_in_active_snapshot(self):
        for status, filled in ((OrderStatus.FILLED, 1.0), (OrderStatus.CANCELLED, 0.0), (OrderStatus.REJECTED, 0.0)):
            with self.subTest(status=status), self.assertRaises(ValueError):
                inputs((order_snapshot(status=status, filled_quantity=filled),))

    def test_invalid_proposed_wrapper_or_constructible_content_is_rejected(self):
        for proposed in (None, {}, Decimal("1"), object(), Reading.available(1), Reading.available(True),
                         Reading.available(Decimal("1")), Reading.available(()),
                         AgeReading.available(None), AgeReading.unavailable("QUOTE_UNAVAILABLE")):
            with self.subTest(proposed=proposed), self.assertRaises(ValueError):
                inputs(proposed=proposed)

    def test_lower_models_reject_negative_nonfinite_or_wrong_numeric_values(self):
        for changes in (dict(price=Decimal("1")), dict(price=True), dict(price=float("inf")),
                        dict(original_quantity=-1.0), dict(filled_quantity=-1.0), dict(filled_quantity=2.0)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                order_snapshot(**changes)
        with self.assertRaises(ValueError):
            SideNotionals(Decimal("-1"), Decimal("0"))

    def test_malformed_nested_prepared_command_raises_value_error(self):
        entry = cancel_entry(order_snapshot(), 200)
        for command in (None, {}, object()):
            malformed = replace(entry, prepared_command=replace(entry.prepared_command, command=command))
            with self.subTest(command=command), self.assertRaises(ValueError):
                inputs(audit=(malformed,))

    def test_malformed_nested_prepared_order_raises_value_error(self):
        entry = cancel_entry(order_snapshot(), 200)
        for order in (None, {}, object()):
            malformed = replace(entry, prepared_command=replace(entry.prepared_command, order=order))
            with self.subTest(order=order), self.assertRaises(ValueError):
                inputs(audit=(malformed,))

    def test_cancel_command_and_prepared_order_with_different_identity_are_rejected(self):
        entry = cancel_entry(order_snapshot(), 200)
        malformed = replace(entry, prepared_command=replace(entry.prepared_command, order=order_snapshot("other")))
        with self.assertRaises(ValueError):
            inputs(audit=(malformed,))

    def test_all_public_parameters_are_required(self):
        for parameter in inspect.signature(build_order_inputs).parameters.values():
            with self.subTest(parameter=parameter.name):
                self.assertIs(parameter.default, inspect.Parameter.empty)

    def test_snapshot_and_audit_objects_are_not_mutated(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200),)
        rejects = (900, 100, 900)
        proposed = Reading.available(SideNotionals(Decimal("100"), Decimal("200")))
        snapshots = ((order,), audit, rejects, proposed)
        before = copy.deepcopy(snapshots)
        result = inputs(snapshots[0], rejects, audit, proposed)
        self.assertEqual(snapshots, before)
        self.assertIs(result.max_proposed_order_notional_by_side, proposed)
        self.assertIs(result.recent_reject_timestamps_ms.value, rejects)

    def test_identical_call_is_deterministic_and_active_order_permutation_does_not_change_metrics(self):
        first, second = order_snapshot("first", cancel_pending=True), order_snapshot("second", side="ASK", status=OrderStatus.PENDING_NEW)
        audit = (cancel_entry(first, 200),)
        result = inputs((first, second), rejects=(100, 100, 900), audit=audit)
        self.assertEqual(result, inputs((first, second), rejects=(100, 100, 900), audit=audit))
        self.assertEqual(result, inputs((second, first), rejects=(100, 100, 900), audit=audit))

    def test_representative_results_construct_valid_order_inputs_and_age_readings(self):
        pending = order_snapshot(status=OrderStatus.PENDING_NEW)
        cancel = order_snapshot(cancel_pending=True)
        for orders, audit in (((), ()), ((pending,), ()), ((cancel,), ()), ((cancel,), (cancel_entry(cancel, 200),))):
            with self.subTest(orders=orders, audit=audit):
                result = inputs(orders, audit=audit)
                self.assertIsInstance(result, OrderInputs)
                self.assertIsInstance(result.oldest_pending_new_age_ms, AgeReading)
                self.assertIsInstance(result.oldest_cancel_pending_age_ms, AgeReading)
                self.assertEqual(OrderInputs(**vars(result)), result)

    def test_adapter_reads_no_clock(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200),)
        with patch("time.time", side_effect=AssertionError("clock")), \
             patch("time.monotonic", side_effect=AssertionError("clock")), \
             patch("time.monotonic_ns", side_effect=AssertionError("clock")):
            self.assertEqual(inputs((order,), audit=audit).oldest_cancel_pending_age_ms, AgeReading.available(800))
            self.assertEqual(inputs((order,)).oldest_cancel_pending_age_ms, AgeReading.unavailable("NO_CANCEL_PROVENANCE"))

    def test_adapter_does_not_query_store_or_audit_trail(self):
        order = order_snapshot(cancel_pending=True)
        audit = (cancel_entry(order, 200),)
        with patch.object(OrderStore, "active_orders", side_effect=AssertionError("store")), \
             patch.object(OrderStore, "rejected_since", side_effect=AssertionError("store")), \
             patch.object(OrderStore, "get_by_client_id", side_effect=AssertionError("store")), \
             patch.object(AuditTrail, "entries", side_effect=AssertionError("audit trail")):
            self.assertEqual(inputs((order,), audit=audit).active_order_count, Reading.available(1))

    def test_adapter_imports_only_approved_public_models_and_decimal_conversion(self):
        # Narrow adapter guard; existing Risk purity tests already forbid integration imports in risk/.
        allowed = {
            "decimal": {"Context", "Decimal", "DivisionByZero", "Inexact", "InvalidOperation", "MAX_EMAX",
                        "MIN_EMIN", "Overflow", "ROUND_HALF_EVEN", "Rounded", "localcontext"},
            "common.quantities": {"to_decimal"},
            "oms.oms_files.action_planner": {"CommandType", "ExecutionCommand"},
            "oms.oms_files.audit_trail": {"AuditEntry", "AuditEventType"},
            "oms.oms_files.order_models": {"OrderState", "OrderStatus"},
            "risk.risk_files.risk_models": {"AgeReading", "OrderInputs", "Reading", "SideNotionals",
                                          "validate_int", "validate_reading", "validate_text"},
        }
        tree = ast.parse(Path(risk_order_inputs.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, ast.Import)
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertIn(node.module, allowed)
                self.assertTrue({alias.name for alias in node.names} <= allowed[node.module])


if __name__ == "__main__":
    unittest.main()
