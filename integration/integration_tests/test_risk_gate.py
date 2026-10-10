"""Real Risk/OMS matrix and failure boundaries for the isolated R3.5 runner."""

import ast
import copy
from contextlib import ExitStack
from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files import risk_gate
from integration.integration_files.risk_gate import (
    DesiredOrdersUnavailableError, RiskOmsCycleResult, apply_risk_decision, run_risk_oms_cycle,
)
from integration.integration_files.risk_inputs_builder import build_risk_inputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.action_planner import CommandType, ExecutionCommand, PlanStatus
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator, PreparedCommand
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.place_gate import PlaceGate
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget, consume_place_budget
from risk.risk_files.risk_engine import evaluate_risk, synthesize_error_decision
from risk.risk_files.risk_models import (
    ControlInputs, HealthState, LatchPhase, Reading, RiskAction, RiskInputs, RiskLatch,
    RuleStatus, SIDES, SideNotionals, UnavailablePolicy,
)
from risk.risk_tests.helpers import config as risk_config_fixture, inputs as risk_inputs_fixture, latched


SYMBOL = "BTC/USDT"


def desired(*orders):
    return DesiredOrderSet(SYMBOL, orders)


def proposal(side="BID", price=9.0, quantity=0.5):
    return DesiredOrder(SYMBOL, side, price, quantity)


def order_snapshot(client_order_id="resting", **changes):
    values = dict(
        client_order_id=client_order_id, exchange_order_id="exchange-" + client_order_id,
        symbol=SYMBOL, side="BID", price=9.0, original_quantity=0.5, filled_quantity=0.0,
        status=OrderStatus.OPEN, cancel_pending=False, created_at_ms=950, updated_at_ms=980,
        last_exchange_event_ms=None,
    )
    values.update(changes)
    if values["status"] is OrderStatus.PENDING_NEW:
        values["exchange_order_id"] = None
    return OrderState(**values)


def cancel_entry(order):
    actual = replace(order, cancel_pending=False, updated_at_ms=950)
    prepared = PreparedCommand(ExecutionCommand(CommandType.CANCEL, None, actual),
                               replace(actual, cancel_pending=True, updated_at_ms=970))
    return AuditEntry("prior-cancel", AuditEventType.COMMAND_PREPARED, 970, prepared_command=prepared)


def market_snapshot(**changes):
    return replace(MarketState(
        symbol=SYMBOL, local_timestamp_ms=1000,
        ticker_timestamp_ms=10, ticker_received_ms=990, depth_timestamp_ms=20, depth_received_ms=980,
        trade_timestamp_ms=30, trade_received_ms=970, best_bid=9.9, best_ask=10.1,
        bid_quantity=1.0, ask_quantity=1.0, bid_depth=100.0, ask_depth=100.0,
        buy_volume_5s=1.0, sell_volume_5s=1.0, volatility_bps=3.0, volatility_updated_ms=960,
    ), **changes)


def accounting_snapshot(**changes):
    return replace(AccountingState(SYMBOL, Decimal("2"), Decimal("80"), Decimal("10"),
                                   Decimal("0"), Decimal("0")), **changes)


def cycle_kwargs(orders=(), **changes):
    store, audit = OrderStore(), AuditTrail()
    for order in orders:
        store.add(order)
        if order.cancel_pending:
            audit.append(cancel_entry(order))
    # Reuse the existing Risk fixture: all v1 rules enabled except the two
    # deliberately optional abnormal-market rules. All three unwired health
    # sources have the real RECORD_ONLY policy, not synthetic health OK.
    values = dict(
        symbol=SYMBOL, evaluated_at_ms=1000, decision_id="risk-cycle",
        market_state=market_snapshot(), accounting_state=accounting_snapshot(),
        active_orders=store.active_orders(SYMBOL), reject_timestamps_ms=(), audit_entries=audit.entries(),
        desired_orders=desired(proposal(), proposal("ASK", 11.0)),
        latch=RiskLatch(LatchPhase.NORMAL, None, (), None), control=ControlInputs(False),
        baseline_realized_pnl=Decimal("0"), baseline_equity_quote=Reading.available(Decimal("100")),
        risk_config=risk_config_fixture(), order_store=store,
        id_generator=ClientOrderIdGenerator("risk"), audit_trail=audit,
        capital_budget=PreTradeCapitalBudget(SYMBOL, Decimal("2"), Decimal("80"), Decimal("0")),
    )
    values.update(changes)
    return values


def decision_for(action=RiskAction.ALLOW, side="BID", pull=False, prior_latch=None):
    inputs = risk_inputs_fixture()
    if action is RiskAction.DEGRADE:
        notionals = SideNotionals(Decimal("11") if side == "BID" else Decimal("5"),
                                 Decimal("11") if side == "ASK" else Decimal("5"))
        inputs = replace(inputs, orders=replace(inputs.orders, max_proposed_order_notional_by_side=Reading.available(notionals)))
    elif action is RiskAction.VETO_NEW_ORDERS:
        inputs = replace(inputs, orders=replace(inputs.orders, active_order_count=Reading.available(5)))
    elif action is RiskAction.HARD_STOP:
        inputs = replace(inputs, control=ControlInputs(True))
    if pull:
        inputs = replace(inputs, market=replace(inputs.market, book_valid=Reading.available(False)))
    if prior_latch is not None:
        inputs = replace(inputs, latch=prior_latch)
    return evaluate_risk(inputs, risk_config_fixture())


def immutable_inputs(values):
    return {key: value for key, value in values.items() if key not in ("order_store", "id_generator", "audit_trail")}


def owners_state(values):
    store = values["order_store"]
    return (copy.deepcopy(store.orders_by_client_id), copy.deepcopy(store.client_id_by_exchange_id),
            values["id_generator"].next_sequence, values["audit_trail"].entries())


class ApplyRiskDecisionTests(unittest.TestCase):
    def setUp(self):
        self.book = desired(proposal(), proposal("ASK", 11.0))

    def test_allow_preserves_original_book_identity_without_place_gate(self):
        effective, gate = apply_risk_decision(decision_for(), self.book)
        self.assertIs(effective, self.book)
        self.assertIsNone(gate)

    def test_degrade_bid_preserves_book_and_blocks_only_bid(self):
        decision = decision_for(RiskAction.DEGRADE, "BID")
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertIs(effective, self.book)
        self.assertEqual(gate, PlaceGate(frozenset(("BID",)), decision.primary_reason))

    def test_degrade_ask_preserves_book_and_blocks_only_ask(self):
        decision = decision_for(RiskAction.DEGRADE, "ASK")
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertIs(effective, self.book)
        self.assertEqual(gate, PlaceGate(frozenset(("ASK",)), decision.primary_reason))

    def test_veto_without_pull_preserves_book_and_blocks_both_sides(self):
        decision = decision_for(RiskAction.VETO_NEW_ORDERS)
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertFalse(decision.cancel_resting)
        self.assertIs(effective, self.book)
        self.assertEqual(gate, PlaceGate(SIDES, decision.primary_reason))

    def test_veto_with_cancel_resting_empties_both_sides(self):
        decision = decision_for(RiskAction.VETO_NEW_ORDERS, pull=True)
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertTrue(decision.cancel_resting)
        self.assertFalse(decision.cancel_all)
        self.assertEqual(effective, desired())
        self.assertEqual(gate.blocked_sides, SIDES)

    def test_hard_stop_uses_empty_book_and_both_blocked_sides(self):
        decision = decision_for(RiskAction.HARD_STOP)
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertTrue(decision.cancel_all)
        self.assertEqual(effective, desired())
        self.assertEqual(gate, PlaceGate(SIDES, decision.primary_reason))

    def test_latched_hard_stop_still_cancels_without_manual_control(self):
        decision = decision_for(prior_latch=latched())
        effective, gate = apply_risk_decision(decision, self.book)
        self.assertIs(decision.action, RiskAction.HARD_STOP)
        self.assertEqual(effective, desired())
        self.assertEqual(gate.reason, "HARD_STOP_LATCHED")

    def test_cancel_all_remains_effective_when_cancel_resting_is_also_true(self):
        decision = decision_for(RiskAction.HARD_STOP, pull=True)
        self.assertTrue(decision.cancel_all and decision.cancel_resting)
        self.assertEqual(apply_risk_decision(decision, None), (desired(), PlaceGate(SIDES, decision.primary_reason)))

    def test_absent_book_with_cancel_all_becomes_explicit_empty_book(self):
        decision = decision_for(RiskAction.HARD_STOP)
        self.assertEqual(apply_risk_decision(decision, None)[0], desired())

    def test_absent_book_with_cancel_resting_becomes_explicit_empty_book(self):
        decision = decision_for(RiskAction.VETO_NEW_ORDERS, pull=True)
        self.assertEqual(apply_risk_decision(decision, None)[0], desired())

    def test_absent_book_without_cancellation_is_not_replaced_by_empty(self):
        for action in (RiskAction.ALLOW, RiskAction.DEGRADE, RiskAction.VETO_NEW_ORDERS):
            with self.subTest(action=action):
                decision = decision_for(action)
                effective, gate = apply_risk_decision(decision, None)
                self.assertIsNone(effective)
                self.assertEqual(gate, None if action is RiskAction.ALLOW else PlaceGate(decision.blocked_sides, decision.primary_reason))

    def test_present_empty_book_is_preserved_for_allow(self):
        book = desired()
        self.assertIs(apply_risk_decision(decision_for(), book)[0], book)

    def test_symbol_mismatch_is_rejected_even_when_risk_requests_cancellation(self):
        for decision in (decision_for(), decision_for(RiskAction.HARD_STOP)):
            with self.subTest(action=decision.action), self.assertRaises(ValueError):
                apply_risk_decision(decision, DesiredOrderSet("ETH/USDT", ()))

    def test_wrong_decision_or_book_types_are_value_errors(self):
        for invalid in (None, (), {}, True):
            with self.subTest(decision=invalid), self.assertRaises(ValueError):
                apply_risk_decision(invalid, self.book)
        for invalid in ((), {}, True, self.book.orders[0]):
            with self.subTest(book=invalid), self.assertRaises(ValueError):
                apply_risk_decision(decision_for(), invalid)

    def test_gate_uses_existing_primary_reason_without_altering_the_decision(self):
        decision = decision_for(RiskAction.VETO_NEW_ORDERS, pull=True)
        before = copy.deepcopy(decision)
        self.assertGreater(len(decision.reason_codes), 1)
        gate = apply_risk_decision(decision, self.book)[1]
        self.assertEqual(gate.reason, decision.primary_reason)
        self.assertIn(gate.reason, decision.reason_codes)
        self.assertRegex(gate.reason, r"\A[A-Z0-9_]+\Z")
        self.assertEqual(decision, before)

    def test_blocking_decision_without_reason_is_an_explicit_contract_error(self):
        decision = replace(decision_for(RiskAction.VETO_NEW_ORDERS), reason_codes=(), primary_reason=None)
        with self.assertRaisesRegex(ValueError, "existing reason code"):
            apply_risk_decision(decision, self.book)

    def test_invalid_ascii_reason_codes_are_rejected_by_the_real_risk_model(self):
        decision = decision_for(RiskAction.VETO_NEW_ORDERS)
        for reason in ("", "bad_reason", "BAD-REASON", " BAD_REASON", "REASÓN", "BAD:REASON"):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                replace(decision, reason_codes=(reason,), primary_reason=reason)

    def test_translation_is_deterministic_and_does_not_change_prices_or_quantities(self):
        book_before = copy.deepcopy(self.book)
        for action in RiskAction:
            with self.subTest(action=action):
                decision = decision_for(action)
                first = apply_risk_decision(decision, self.book)
                self.assertEqual(first, apply_risk_decision(decision, self.book))
                self.assertEqual(self.book, book_before)


class RealRiskOmsTests(unittest.TestCase):
    def assert_no_place(self, result):
        self.assertTrue(all(command.command.command_type is CommandType.CANCEL for command in result.oms_result.prepared_commands))

    def test_allow_prepares_normal_places_without_an_artificial_gate(self):
        values = cycle_kwargs()
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.ALLOW)
        self.assertIsNone(result.place_gate)
        self.assertIs(result.original_desired_orders, values["desired_orders"])
        self.assertIs(result.effective_desired_orders, values["desired_orders"])
        self.assertEqual([command.command.command_type for command in result.oms_result.prepared_commands], [CommandType.PLACE] * 2)
        self.assertEqual(values["id_generator"].next_sequence, 3)
        self.assertEqual(len(values["order_store"].active_orders(SYMBOL)), 2)

    def test_degrade_bid_waits_while_ask_place_is_prepared(self):
        values = cycle_kwargs(accounting_state=accounting_snapshot(base_quantity=Decimal("4"), quote_quantity=Decimal("60")))
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.DEGRADE)
        self.assertEqual(result.place_gate.blocked_sides, frozenset(("BID",)))
        plans = {planned.action.desired_order.side: planned.plan for planned in result.oms_result.planned_actions}
        self.assertEqual(plans["BID"].status, PlanStatus.WAIT)
        self.assertEqual(plans["BID"].reason, "risk_veto:MAX_INVENTORY_EXCEEDED")
        self.assertEqual(plans["ASK"].status, PlanStatus.READY)
        self.assertEqual([command.order.side for command in result.oms_result.prepared_commands], ["ASK"])

    def test_degrade_ask_waits_while_bid_place_is_prepared(self):
        values = cycle_kwargs(accounting_state=accounting_snapshot(base_quantity=Decimal("0.5"), quote_quantity=Decimal("95")))
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.DEGRADE)
        self.assertEqual(result.place_gate.blocked_sides, frozenset(("ASK",)))
        self.assertEqual([command.order.side for command in result.oms_result.prepared_commands], ["BID"])
        self.assertIn("risk_veto:MIN_INVENTORY_BREACHED", tuple(planned.plan.reason for planned in result.oms_result.planned_actions))

    def test_veto_blocks_new_places_without_introducing_cancel_all(self):
        orders = tuple(order_snapshot(str(index), price=6.0 + index) for index in range(5))
        book = desired(*(proposal(order.side, order.price, order.original_quantity) for order in orders), proposal("ASK", 11.0))
        values = cycle_kwargs(orders, desired_orders=book)
        before = copy.deepcopy(values["order_store"].orders_by_client_id)
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertFalse(result.risk_decision.cancel_resting or result.risk_decision.cancel_all)
        self.assertIs(result.effective_desired_orders, book)
        self.assertEqual(result.oms_result.prepared_commands, ())
        self.assertEqual(values["order_store"].orders_by_client_id, before)
        self.assertEqual(values["id_generator"].next_sequence, 1)
        self.assertEqual(sum(planned.action.action_type is ActionType.KEEP for planned in result.oms_result.planned_actions), 5)
        self.assertEqual(result.oms_result.planned_actions[-1].plan.reason, "risk_veto:MAX_ACTIVE_ORDERS_EXCEEDED")

    def test_veto_allows_keep_and_the_strategic_cancel_without_extra_places(self):
        kept, cancelled = order_snapshot("keep"), order_snapshot("cancel", side="ASK", price=11.0)
        book = desired(proposal(), proposal(price=8.0))
        values = cycle_kwargs((kept, cancelled), desired_orders=book,
                              latch=RiskLatch(LatchPhase.NORMAL, None, (), 1100))
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertIs(result.effective_desired_orders, book)
        self.assertFalse(result.risk_decision.cancel_resting)
        self.assertEqual([command.order.client_order_id for command in result.oms_result.prepared_commands], ["cancel"])
        self.assert_no_place(result)
        self.assertEqual(values["order_store"].get_by_client_id("keep"), kept)
        self.assertTrue(values["order_store"].get_by_client_id("cancel").cancel_pending)
        self.assertEqual(values["id_generator"].next_sequence, 1)

    def test_veto_replace_prepares_only_the_existing_planners_cancel(self):
        values = cycle_kwargs((order_snapshot(),), desired_orders=desired(proposal(price=9.5)),
                              latch=RiskLatch(LatchPhase.NORMAL, None, (), 1100))
        result = run_risk_oms_cycle(**values)
        self.assertFalse(result.risk_decision.cancel_resting)
        self.assertEqual(result.oms_result.planned_actions[0].action.action_type, ActionType.REPLACE)
        self.assertEqual(result.oms_result.planned_actions[0].plan.reason, "replace_cancel_required")
        self.assertEqual(len(result.oms_result.prepared_commands), 1)
        self.assert_no_place(result)
        self.assertEqual(values["id_generator"].next_sequence, 1)

    def test_cancel_resting_cancels_open_and_partial_orders_on_both_sides(self):
        orders = (order_snapshot("bid"), order_snapshot("ask", side="ASK", price=11.0,
                                                      status=OrderStatus.PARTIAL, original_quantity=1.0, filled_quantity=0.5))
        values = cycle_kwargs(orders, market_state=market_snapshot(best_bid=10.2))
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertTrue(result.risk_decision.cancel_resting)
        self.assertFalse(result.risk_decision.cancel_all)
        self.assertEqual(result.effective_desired_orders, desired())
        self.assertEqual({command.order.client_order_id for command in result.oms_result.prepared_commands}, {"bid", "ask"})
        self.assert_no_place(result)

    def test_hard_stop_cancels_resting_orders_and_preserves_next_latch(self):
        values = cycle_kwargs((order_snapshot(), order_snapshot("ask", side="ASK", price=11.0)), control=ControlInputs(True))
        result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertTrue(result.risk_decision.cancel_all)
        self.assertEqual(result.place_gate.blocked_sides, SIDES)
        self.assertEqual(result.risk_decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertIn("MANUAL_KILL_SWITCH", result.risk_decision.next_latch.trigger_codes)
        self.assertEqual(len(result.oms_result.prepared_commands), 2)
        self.assert_no_place(result)
        self.assertEqual(values["latch"].phase, LatchPhase.NORMAL)

    def test_hard_stop_does_not_fake_cancel_for_pending_new(self):
        pending = order_snapshot(status=OrderStatus.PENDING_NEW)
        values = cycle_kwargs((pending,), control=ControlInputs(True))
        result = run_risk_oms_cycle(**values)
        self.assertEqual(result.oms_result.prepared_commands, ())
        self.assertEqual(result.oms_result.planned_actions[0].plan.status, PlanStatus.WAIT)
        self.assertEqual(result.oms_result.planned_actions[0].plan.reason, "pending_new_exchange_ack")
        self.assertEqual(values["order_store"].get_by_client_id(pending.client_order_id), pending)
        self.assertEqual(result.risk_decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)

    def test_hard_stop_does_not_repeat_cancel_already_pending(self):
        pending = order_snapshot(cancel_pending=True)
        values = cycle_kwargs((pending,), control=ControlInputs(True))
        result = run_risk_oms_cycle(**values)
        self.assertEqual(result.oms_result.prepared_commands, ())
        self.assertEqual(result.oms_result.planned_actions[0].plan.reason, "cancel_already_pending")
        self.assertEqual(values["order_store"].get_by_client_id(pending.client_order_id), pending)

    def test_blocked_places_do_not_enter_capital_allocation_or_consume_ids(self):
        values = cycle_kwargs(desired_orders=desired(proposal(quantity=2.0), proposal("ASK", 11.0, 2.0)))
        budget_before = copy.deepcopy(values["capital_budget"])
        with patch("oms.oms_files.oms_engine.consume_place_budget", wraps=consume_place_budget) as allocate:
            result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        allocate.assert_not_called()
        self.assertEqual(values["capital_budget"], budget_before)
        self.assertEqual(values["id_generator"].next_sequence, 1)
        self.assertEqual(values["order_store"].orders_by_client_id, {})
        self.assertTrue(all(planned.plan.reason == "risk_veto:MAX_ORDER_NOTIONAL_EXCEEDED" for planned in result.oms_result.planned_actions))

    def test_degrade_allocates_only_the_unblocked_place_and_passes_original_budget(self):
        values = cycle_kwargs(accounting_state=accounting_snapshot(base_quantity=Decimal("4"), quote_quantity=Decimal("60")))
        with patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms_call, \
                patch("oms.oms_files.oms_engine.consume_place_budget", wraps=consume_place_budget) as allocate:
            result = run_risk_oms_cycle(**values)
        self.assertIs(oms_call.call_args.kwargs["capital_budget"], values["capital_budget"])
        allocate.assert_called_once()
        self.assertEqual(allocate.call_args.args[1].side, "ASK")
        self.assertEqual(result.oms_result.prepared_commands[0].order.side, "ASK")

    def test_risk_veto_reason_reaches_the_real_oms_audit(self):
        values = cycle_kwargs(accounting_state=accounting_snapshot(base_quantity=Decimal("4"), quote_quantity=Decimal("60")))
        result = run_risk_oms_cycle(**values)
        blocked = next(entry for entry in values["audit_trail"].entries() if entry.plan is not None
                       and entry.plan.reason.startswith("risk_veto:"))
        self.assertEqual(blocked.event_type, AuditEventType.ACTION_PLANNED)
        self.assertEqual(blocked.plan.reason, "risk_veto:" + result.risk_decision.primary_reason)
        self.assertEqual(blocked.decision_id, result.decision_id)
        self.assertEqual({entry.event_type for entry in values["audit_trail"].entries()},
                         {AuditEventType.ACTION_PLANNED, AuditEventType.COMMAND_PREPARED, AuditEventType.ORDER_STATE_UPDATED})

    def test_unwired_health_is_reported_by_real_record_only_policy_without_ok(self):
        result = run_risk_oms_cycle(**cycle_kwargs())
        self.assertIs(result.risk_decision.action, RiskAction.ALLOW)
        for name in ("stream_health", "reconciliation", "exchange_clock_skew"):
            signal = getattr(result.risk_inputs.health, name)
            self.assertIs(signal.state, HealthState.UNAVAILABLE)
            self.assertEqual(signal.cause, "NOT_WIRED")
        for code in ("STREAM_FAILURE", "RECONCILIATION_MISMATCH", "EXCHANGE_CLOCK_ANOMALY"):
            rule = next(rule for rule in result.risk_decision.evaluation if rule.rule_code == code)
            self.assertIs(rule.status, RuleStatus.NOT_EVALUABLE)
            self.assertIs(rule.action, RiskAction.ALLOW)
            self.assertEqual(rule.unavailable_causes, ("NOT_WIRED",))
            self.assertIn(rule.unavailable_signal, result.risk_decision.unavailable_signals)

    def test_unwired_health_obeys_an_explicit_veto_unavailable_policy(self):
        config = risk_config_fixture()
        # Isolate only the documented unavailable-policy choice; no rules are disabled.
        config = replace(config, stream_failure=replace(config.stream_failure, unavailable_policy=UnavailablePolicy.VETO_NEW_ORDERS))
        result = run_risk_oms_cycle(**cycle_kwargs(risk_config=config))
        self.assertIs(result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertFalse(result.risk_decision.cancel_resting)
        self.assertEqual(result.place_gate.reason, "STREAM_HEALTH_UNAVAILABLE")
        self.assertEqual(result.oms_result.prepared_commands, ())

    def test_same_risk_cycle_clock_is_passed_to_oms_without_using_market_clock(self):
        values = cycle_kwargs(evaluated_at_ms=5000)
        with patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms_call:
            result = run_risk_oms_cycle(**values)
        self.assertEqual(oms_call.call_args.kwargs["processed_at_ms"], 5000)
        self.assertEqual(result.risk_inputs.market.ticker_age_ms, Reading.available(10))
        self.assertEqual(result.risk_decision.evaluated_at_ms, 5000)
        self.assertTrue(all(command.order.created_at_ms == 5000 for command in result.oms_result.prepared_commands))
        self.assertTrue(all(entry.recorded_at_ms == 5000 for entry in values["audit_trail"].entries()))

    def test_snapshots_and_safety_values_pass_to_r34_without_reacquisition_or_mutation(self):
        values = cycle_kwargs((order_snapshot(),))
        before = copy.deepcopy(immutable_inputs(values))
        with patch.object(risk_gate, "build_risk_inputs", wraps=build_risk_inputs) as build_call, \
                patch.object(risk_gate, "evaluate_risk", wraps=evaluate_risk) as evaluate_call:
            result = run_risk_oms_cycle(**values)
        for name, value in build_call.call_args.kwargs.items():
            self.assertIs(value, values[name])
        self.assertIs(evaluate_call.call_args.args[0], result.risk_inputs)
        self.assertIs(evaluate_call.call_args.args[1], values["risk_config"])
        self.assertEqual(immutable_inputs(values), before)

    def test_result_preserves_full_decision_and_oms_result_without_command_filtering(self):
        values = cycle_kwargs()
        captured = {}
        def evaluate(*args):
            captured["decision"] = evaluate_risk(*args)
            return captured["decision"]
        def oms(**kwargs):
            captured["oms"] = run_oms_cycle(**kwargs)
            return captured["oms"]
        with patch.object(risk_gate, "evaluate_risk", side_effect=evaluate), \
                patch.object(risk_gate, "run_oms_cycle", side_effect=oms):
            result = run_risk_oms_cycle(**values)
        self.assertIs(result.risk_decision, captured["decision"])
        self.assertIs(result.oms_result, captured["oms"])
        self.assertEqual(len(result.risk_decision.evaluation), 22)
        self.assertEqual(result.risk_decision.next_latch.last_evaluated_at_ms, 1000)
        self.assertEqual(tuple(field.name for field in fields(result)),
                         ("decision_id", "risk_inputs", "risk_decision", "original_desired_orders",
                          "effective_desired_orders", "place_gate", "oms_result", "risk_error"))
        self.assertIsNone(result.risk_error)
        with self.assertRaises(FrozenInstanceError):
            result.risk_decision = decision_for(RiskAction.HARD_STOP)

    def test_normal_flow_calls_build_evaluate_gate_and_oms_once_in_order(self):
        events = []
        def record(name, function):
            def call(*args, **kwargs):
                events.append(name)
                return function(*args, **kwargs)
            return call
        with ExitStack() as stack:
            for name, function in (("build_risk_inputs", build_risk_inputs), ("evaluate_risk", evaluate_risk),
                                   ("apply_risk_decision", apply_risk_decision), ("run_oms_cycle", run_oms_cycle)):
                stack.enter_context(patch.object(risk_gate, name, side_effect=record(name, function)))
            run_risk_oms_cycle(**cycle_kwargs())
        self.assertEqual(events, ["build_risk_inputs", "evaluate_risk", "apply_risk_decision", "run_oms_cycle"])

    def test_missing_explicit_budget_does_not_enable_oms_legacy_funding(self):
        for budget in (None, {}, 0):
            with self.subTest(budget=budget), patch.object(risk_gate, "run_oms_cycle") as oms_call, \
                    patch.object(risk_gate, "synthesize_error_decision") as synthetic:
                with self.assertRaisesRegex(ValueError, "PreTradeCapitalBudget"):
                    run_risk_oms_cycle(**cycle_kwargs(capital_budget=budget))
                oms_call.assert_not_called()
                synthetic.assert_not_called()


class NoQuoteTests(unittest.TestCase):
    def test_present_empty_book_allow_calls_normal_oms_cancel_path(self):
        book = desired()
        result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),), desired_orders=book))
        self.assertIs(result.risk_decision.action, RiskAction.ALLOW)
        self.assertIs(result.effective_desired_orders, book)
        self.assertIsNone(result.place_gate)
        self.assertEqual(len(result.oms_result.prepared_commands), 1)
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)

    def test_none_with_manual_kill_evaluates_once_and_calls_oms_once_for_cancel(self):
        values = cycle_kwargs((order_snapshot(),), desired_orders=None, control=ControlInputs(True))
        with patch.object(risk_gate, "evaluate_risk", wraps=evaluate_risk) as evaluate_call, \
                patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms_call:
            result = run_risk_oms_cycle(**values)
        evaluate_call.assert_called_once()
        oms_call.assert_called_once()
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertEqual(result.risk_inputs.orders.max_proposed_order_notional_by_side, Reading.unavailable("QUOTE_UNAVAILABLE"))
        self.assertIsNone(result.original_desired_orders)
        self.assertEqual(result.effective_desired_orders, desired())
        self.assertEqual(result.place_gate.blocked_sides, SIDES)
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)
        self.assertEqual(result.risk_decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)

    def test_none_with_prior_hard_stop_latch_cancels_without_manual_kill(self):
        prior = latched()
        result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),), desired_orders=None, latch=prior))
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertFalse(result.risk_inputs.control.manual_kill_switch)
        self.assertEqual(result.effective_desired_orders, desired())
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)
        self.assertEqual(result.risk_decision.next_latch.triggered_at_ms, prior.triggered_at_ms)

    def test_none_with_hard_stop_from_session_loss_cancels(self):
        result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),), desired_orders=None,
                                                  accounting_state=accounting_snapshot(realized_pnl=Decimal("-6"))))
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertIn("SESSION_REALIZED_LOSS_LIMIT", result.risk_decision.reason_codes)
        self.assertFalse(result.risk_inputs.control.manual_kill_switch)
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)

    def test_none_with_cancel_resting_works_without_a_quote_decision(self):
        result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),), desired_orders=None,
                                                  market_state=market_snapshot(best_bid=10.2)))
        self.assertTrue(result.risk_decision.cancel_resting)
        self.assertFalse(result.risk_decision.cancel_all)
        self.assertEqual(result.effective_desired_orders, desired())
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)

    def test_none_without_cancellation_is_controlled_and_has_no_oms_mutation_or_synthesis(self):
        config = risk_config_fixture()
        # One explicit policy variation permits ALLOW with missing proposed
        # notional; every rule remains enabled as in the existing fixture.
        record_quote = replace(config, max_order_notional=replace(config.max_order_notional, unavailable_policy=UnavailablePolicy.RECORD_ONLY))
        variants = (
            {"risk_config": record_quote},  # ALLOW, no cancellation
            {"risk_config": record_quote, "accounting_state": accounting_snapshot(base_quantity=Decimal("4"), quote_quantity=Decimal("60"))},
            {"risk_config": config},  # VETO on QUOTE_UNAVAILABLE, no pull
        )
        for changes in variants:
            with self.subTest(changes=changes):
                values = cycle_kwargs((order_snapshot(),), desired_orders=None, **changes)
                before = owners_state(values)
                with patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms_call, \
                        patch.object(risk_gate, "evaluate_risk", wraps=evaluate_risk) as evaluate_call, \
                        patch.object(risk_gate, "synthesize_error_decision", wraps=synthesize_error_decision) as synthetic:
                    with self.assertRaisesRegex(DesiredOrdersUnavailableError, "DESIRED_ORDERS_UNAVAILABLE"):
                        run_risk_oms_cycle(**values)
                evaluate_call.assert_called_once()
                oms_call.assert_not_called()
                synthetic.assert_not_called()
                self.assertEqual(owners_state(values), before)

    def test_drained_latch_with_no_quote_stays_drained_without_fake_reconciliation(self):
        prior = latched(LatchPhase.HARD_STOP_DRAINED)
        result = run_risk_oms_cycle(**cycle_kwargs(desired_orders=None, latch=prior))
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertIs(result.risk_decision.next_latch.phase, LatchPhase.HARD_STOP_DRAINED)
        self.assertIn("RECONCILIATION_UNAVAILABLE", result.risk_decision.reason_codes)
        self.assertEqual(result.oms_result.prepared_commands, ())


class FailureBoundaryTests(unittest.TestCase):
    def assert_fail_closed(self, phase):
        values = cycle_kwargs((order_snapshot(),))
        with ExitStack() as stack:
            spies = {}
            for name, function in (("build_risk_inputs", build_risk_inputs), ("evaluate_risk", evaluate_risk),
                                   ("apply_risk_decision", apply_risk_decision), ("run_oms_cycle", run_oms_cycle),
                                   ("synthesize_error_decision", synthesize_error_decision)):
                spies[name] = stack.enter_context(patch.object(risk_gate, name, side_effect=RuntimeError(phase)
                                                               if name == phase else None, wraps=None if name == phase else function))
            result = run_risk_oms_cycle(**values)
        spies["synthesize_error_decision"].assert_called_once_with(SYMBOL, 1000, values["latch"])
        spies["run_oms_cycle"].assert_called_once()
        spies[phase].assert_called_once()
        self.assertLessEqual(spies["evaluate_risk"].call_count, 1)
        self.assertLessEqual(spies["apply_risk_decision"].call_count, 1)
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertTrue(result.risk_decision.cancel_all)
        self.assertEqual(result.risk_decision.blocked_sides, SIDES)
        self.assertEqual(result.place_gate.reason, "RISK_EVALUATION_ERROR")
        self.assertIn("RISK_EVALUATION_ERROR", result.risk_decision.reason_codes)
        self.assertEqual(result.risk_decision.evaluation, ())
        self.assertEqual(result.effective_desired_orders, desired())
        self.assertEqual([command.command.command_type for command in result.oms_result.prepared_commands], [CommandType.CANCEL])
        self.assertEqual(values["id_generator"].next_sequence, 1)
        self.assertIs(result.original_desired_orders, values["desired_orders"])
        if phase == "build_risk_inputs":
            self.assertIsNone(result.risk_inputs)
            spies["evaluate_risk"].assert_not_called()
            spies["apply_risk_decision"].assert_not_called()
        else:
            self.assertIsInstance(result.risk_inputs, RiskInputs)
        return result

    def test_build_failure_synthesizes_hard_stop_with_no_risk_inputs(self):
        self.assert_fail_closed("build_risk_inputs")

    def test_evaluation_failure_preserves_built_inputs_and_synthesizes_hard_stop(self):
        self.assert_fail_closed("evaluate_risk")

    def test_gate_failure_does_not_retry_the_broken_translator(self):
        self.assert_fail_closed("apply_risk_decision")

    def test_missing_blocking_reason_activates_fail_closed_instead_of_inventing_a_code(self):
        decision = replace(decision_for(RiskAction.VETO_NEW_ORDERS), reason_codes=(), primary_reason=None)
        with patch.object(risk_gate, "evaluate_risk", return_value=decision):
            result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),)))
        self.assertIsInstance(result.risk_inputs, RiskInputs)
        self.assertEqual(result.place_gate.reason, "RISK_EVALUATION_ERROR")
        self.assertEqual(result.risk_decision.evaluation, ())

    def test_error_decision_preserves_an_advanced_prior_latch_without_reset(self):
        prior = latched(LatchPhase.REQUIRES_SAFE_RESTART)
        before = copy.deepcopy(prior)
        with patch.object(risk_gate, "evaluate_risk", side_effect=RuntimeError("injected")):
            result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),), latch=prior))
        self.assertIs(result.risk_decision.next_latch.phase, prior.phase)
        self.assertEqual(result.risk_decision.next_latch.triggered_at_ms, prior.triggered_at_ms)
        self.assertEqual(result.risk_decision.next_latch.trigger_codes, prior.trigger_codes + ("RISK_EVALUATION_ERROR",))
        self.assertEqual(prior, before)

    def test_keyboard_interrupt_and_system_exit_during_any_risk_phase_propagate(self):
        for phase in ("build_risk_inputs", "evaluate_risk", "apply_risk_decision"):
            for error in (KeyboardInterrupt("interrupt"), SystemExit("exit")):
                with self.subTest(phase=phase, error=type(error).__name__):
                    values = cycle_kwargs((order_snapshot(),))
                    before = owners_state(values)
                    with patch.object(risk_gate, phase, side_effect=error), \
                            patch.object(risk_gate, "run_oms_cycle") as oms_call, \
                            patch.object(risk_gate, "synthesize_error_decision") as synthetic:
                        with self.assertRaises(type(error)) as caught:
                            run_risk_oms_cycle(**values)
                    self.assertIs(caught.exception, error)
                    oms_call.assert_not_called()
                    synthetic.assert_not_called()
                    self.assertEqual(owners_state(values), before)

    def test_synthesis_failure_propagates_without_oms_or_false_recovery(self):
        error = RuntimeError("synthesis failed")
        with patch.object(risk_gate, "build_risk_inputs", side_effect=RuntimeError("initial")), \
                patch.object(risk_gate, "synthesize_error_decision", side_effect=error), \
                patch.object(risk_gate, "run_oms_cycle") as oms_call:
            with self.assertRaises(RuntimeError) as caught:
                run_risk_oms_cycle(**cycle_kwargs())
        self.assertIs(caught.exception, error)
        oms_call.assert_not_called()

    def test_emergency_mapping_failure_propagates_without_retrying_gate_or_oms(self):
        error = ValueError("emergency mapping failed")
        with patch.object(risk_gate, "apply_risk_decision", side_effect=RuntimeError("normal gate failed")) as gate_call, \
                patch.object(risk_gate, "_emergency_mapping", side_effect=error), \
                patch.object(risk_gate, "run_oms_cycle") as oms_call:
            with self.assertRaises(ValueError) as caught:
                run_risk_oms_cycle(**cycle_kwargs())
        self.assertIs(caught.exception, error)
        gate_call.assert_called_once()
        oms_call.assert_not_called()

    def test_invalid_synthetic_allow_decision_is_not_treated_as_restored_safety(self):
        with patch.object(risk_gate, "evaluate_risk", side_effect=RuntimeError("injected")), \
                patch.object(risk_gate, "synthesize_error_decision", return_value=decision_for()), \
                patch.object(risk_gate, "run_oms_cycle") as oms_call:
            with self.assertRaisesRegex(ValueError, "error HARD_STOP"):
                run_risk_oms_cycle(**cycle_kwargs())
        oms_call.assert_not_called()

    def test_invalid_constructor_return_is_treated_as_failed_construction(self):
        with patch.object(risk_gate, "build_risk_inputs", return_value=None), \
                patch.object(risk_gate, "evaluate_risk") as evaluate_call:
            result = run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),)))
        evaluate_call.assert_not_called()
        self.assertIsNone(result.risk_inputs)
        self.assertIs(result.risk_decision.action, RiskAction.HARD_STOP)

    def test_wrong_symbol_or_timestamp_from_evaluator_fails_closed_for_the_original_cycle(self):
        for decision in (replace(decision_for(), symbol="ETH/USDT"), replace(decision_for(), evaluated_at_ms=999)):
            with self.subTest(decision=decision), patch.object(risk_gate, "evaluate_risk", return_value=decision):
                result = run_risk_oms_cycle(**cycle_kwargs())
                self.assertEqual(result.risk_decision.symbol, SYMBOL)
                self.assertEqual(result.risk_decision.evaluated_at_ms, 1000)
                self.assertEqual(result.place_gate.reason, "RISK_EVALUATION_ERROR")

    def test_oms_error_without_mutation_propagates_and_is_not_resynthesized_or_retried(self):
        error = RuntimeError("OMS failed")
        with patch.object(risk_gate, "run_oms_cycle", side_effect=error) as oms_call, \
                patch.object(risk_gate, "synthesize_error_decision") as synthetic:
            with self.assertRaises(RuntimeError) as caught:
                run_risk_oms_cycle(**cycle_kwargs())
        self.assertIs(caught.exception, error)
        oms_call.assert_called_once()
        synthetic.assert_not_called()

    def test_oms_error_in_synthetic_cancel_path_is_not_retried_or_resynthesized(self):
        error = RuntimeError("emergency OMS failed")
        with patch.object(risk_gate, "apply_risk_decision", side_effect=RuntimeError("gate failed")) as gate_call, \
                patch.object(risk_gate, "synthesize_error_decision", wraps=synthesize_error_decision) as synthetic, \
                patch.object(risk_gate, "run_oms_cycle", side_effect=error) as oms_call:
            with self.assertRaises(RuntimeError) as caught:
                run_risk_oms_cycle(**cycle_kwargs((order_snapshot(),)))
        self.assertIs(caught.exception, error)
        gate_call.assert_called_once()
        synthetic.assert_called_once()
        oms_call.assert_called_once()
        self.assertEqual(oms_call.call_args.kwargs["desired"], desired())
        self.assertEqual(oms_call.call_args.kwargs["place_gate"], PlaceGate(SIDES, "RISK_EVALUATION_ERROR"))

    def test_real_builder_symbol_error_uses_error_protocol_without_altering_snapshots(self):
        values = cycle_kwargs((order_snapshot(),), market_state=market_snapshot(symbol="ETH/USDT"))
        before = copy.deepcopy(immutable_inputs(values))
        result = run_risk_oms_cycle(**values)
        self.assertIsNone(result.risk_inputs)
        self.assertEqual(result.place_gate.reason, "RISK_EVALUATION_ERROR")
        self.assertEqual(result.effective_desired_orders.symbol, SYMBOL)
        self.assertEqual(immutable_inputs(values), before)
        self.assertEqual(result.oms_result.prepared_commands[0].command.command_type, CommandType.CANCEL)

    def test_oms_exception_after_real_partial_mutation_propagates_without_second_oms(self):
        self.assert_partial_mutation_propagates(RuntimeError("OMS audit failed"))

    def test_oms_interrupt_and_exit_after_real_partial_mutation_propagate_without_retry(self):
        for error in (KeyboardInterrupt("OMS interrupt"), SystemExit("OMS exit")):
            with self.subTest(error=type(error).__name__):
                self.assert_partial_mutation_propagates(error)

    def assert_partial_mutation_propagates(self, error):
        values = cycle_kwargs()
        append = values["audit_trail"].append
        calls = []
        def fail_after_preparation(entry):
            calls.append(entry)
            if len(calls) == 2:
                raise error
            return append(entry)
        with patch.object(values["audit_trail"], "append", side_effect=fail_after_preparation), \
                patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms_call, \
                patch.object(risk_gate, "synthesize_error_decision") as synthetic:
            with self.assertRaises(type(error)) as caught:
                run_risk_oms_cycle(**values)
        self.assertIs(caught.exception, error)
        oms_call.assert_called_once()
        synthetic.assert_not_called()
        self.assertEqual(values["id_generator"].next_sequence, 2)
        self.assertEqual(len(values["order_store"].active_orders(SYMBOL)), 1)
        self.assertIs(values["order_store"].active_orders(SYMBOL)[0].status, OrderStatus.PENDING_NEW)
        self.assertEqual(len(values["audit_trail"].entries()), 1)
        self.assertEqual(calls[-1].event_type, AuditEventType.COMMAND_PREPARED)


class ContractTests(unittest.TestCase):
    def test_runner_signature_is_keyword_only_and_has_no_defaults_except_optional_health(self):
        parameters = dict(inspect.signature(run_risk_oms_cycle).parameters)
        self.assertEqual(tuple(parameters), tuple(cycle_kwargs()) + ("health_inputs",))
        health = parameters.pop("health_inputs")
        self.assertIs(health.kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertIs(health.default, None)
        for parameter in parameters.values():
            self.assertIs(parameter.kind, inspect.Parameter.KEYWORD_ONLY)
            self.assertIs(parameter.default, inspect.Parameter.empty)
        for name in parameters:
            values = cycle_kwargs()
            del values[name]
            with self.subTest(missing=name), self.assertRaises(TypeError):
                run_risk_oms_cycle(**values)

    def test_independent_identical_cycles_are_deterministic(self):
        left, right = cycle_kwargs(), cycle_kwargs()
        self.assertEqual(run_risk_oms_cycle(**left), run_risk_oms_cycle(**right))
        self.assertEqual(owners_state(left), owners_state(right))

    def test_runner_does_not_read_clock_network_quote_engine_or_normalizer(self):
        values = cycle_kwargs(control=ControlInputs(True), desired_orders=None)
        with ExitStack() as stack:
            for target in ("time.time", "time.monotonic", "socket.socket", "builtins.open",
                           "quote_engine.quote_files.quote_engine.generate_quotes",
                           "oms.oms_files.order_normalizer.normalize_quote_decision"):
                stack.enter_context(patch(target, side_effect=AssertionError("unexpected acquisition: " + target)))
            result = run_risk_oms_cycle(**values)
        self.assertIsInstance(result, RiskOmsCycleResult)

    def test_production_gate_has_no_direct_mutation_and_oms_call_is_outside_risk_catch(self):
        tree = ast.parse(Path(risk_gate.__file__).read_text(encoding="utf-8"))
        runner = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_risk_oms_cycle")
        tries = [node for node in runner.body if isinstance(node, ast.Try)]
        self.assertEqual(len(tries), 1)
        self.assertEqual(len(tries[0].handlers), 1)
        self.assertEqual(tries[0].handlers[0].type.id, "Exception")
        calls = [node for node in ast.walk(runner) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "run_oms_cycle"]
        self.assertEqual(len(calls), 1)
        self.assertNotIn(calls[0], list(ast.walk(tries[0])))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertFalse(node.module.startswith(("paper_execution", "quote_engine", "replay", "research")))
                self.assertTrue(all(not name.name.startswith("_") and name.name != "*" for name in node.names))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                self.assertNotIn(node.func.attr, ("active_orders", "rejected_since", "entries", "append", "update", "add", "next_id"))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, ("prepare_place_command", "prepare_cancel_command", "generate_quotes", "normalize_quote_decision"))


if __name__ == "__main__":
    unittest.main()
