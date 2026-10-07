"""OMS-only PlaceGate regression tests; no Risk Gate, Paper or accounting adapters."""

import ast
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from oms.oms_files.action_planner import CommandType, PlanResult, PlanStatus
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.oms_engine import build_oms_plan, run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.place_gate import PlaceGate
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget, consume_place_budget
from oms.oms_tests.test_oms_engine import build_open_order, build_rejected_order, build_two_sided_desired

SYMBOL = 'BTC/USDT'
OMITTED = object()


def gate(*sides):
    return PlaceGate(frozenset(sides), 'RISK_TEST')


def by_side(plans):
    return {planned.action.desired_order.side: planned.plan for planned in plans}


def cycle(desired, store, *, placement_gate, generator=None, audit=None, time_ms=3000):
    return run_oms_cycle(desired, store, generator or ClientOrderIdGenerator('gate'),
                         audit or AuditTrail(), 'decision', time_ms, place_gate=placement_gate)


def budget(base, quote):
    return PreTradeCapitalBudget(SYMBOL, Decimal(base), Decimal(quote), Decimal('0'))


class PlaceGateValidationTests(unittest.TestCase):
    def test_valid_side_sets(self):
        for sides in (frozenset(), frozenset(('BID',)), frozenset(('ASK',)), frozenset(('BID', 'ASK'))):
            self.assertEqual(PlaceGate(sides, 'RISK_TEST').blocked_sides, sides)
        self.assertEqual(PlaceGate(frozenset(), 'X').reason, 'X')

    def test_blocked_sides_must_be_exact_frozenset(self):
        class DerivedFrozenSet(frozenset):
            pass
        for sides in (set(), {'BID'}, ['BID'], ('BID',), None, 'BID', DerivedFrozenSet(('BID',))):
            with self.subTest(sides=sides), self.assertRaises(ValueError):
                PlaceGate(sides, 'RISK_TEST')

    def test_unknown_or_non_string_members_rejected(self):
        for sides in (frozenset(('BUY',)), frozenset(('bid',)), frozenset((1,)),
                      frozenset((None,)), frozenset(('BID', False))):
            with self.assertRaises(ValueError):
                PlaceGate(sides, 'RISK_TEST')

    def test_reason_must_be_nonempty_ascii_code(self):
        for reason in ('', 'risk_test', ' RISK_TEST', 'RISK_TEST ', 'RISK TEST', 'RISK-TEST',
                       'RISK:TEST', 'RISK\nTEST', 'É', None, 1, b'RISK_TEST'):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                PlaceGate(frozenset(), reason)
        self.assertEqual(PlaceGate(frozenset(), 'CODE_0129').reason, 'CODE_0129')

    def test_value_object_is_frozen(self):
        value = gate('BID')
        with self.assertRaises(FrozenInstanceError):
            value.reason = 'OTHER'
        with self.assertRaises(FrozenInstanceError):
            value.blocked_sides = frozenset()

    def test_build_plan_invalid_gate_type_rejected(self):
        for invalid in ({}, [], set(), 'RISK', object()):
            with self.assertRaisesRegex(ValueError, 'place_gate'):
                build_oms_plan(build_two_sided_desired(), OrderStore(), place_gate=invalid)

    def test_cycle_invalid_gate_type_rejected_without_mutation(self):
        for invalid in ({}, [], set(), 'RISK', object()):
            store, generator, audit = OrderStore(), ClientOrderIdGenerator('gate'), AuditTrail()
            with self.assertRaisesRegex(ValueError, 'place_gate'):
                cycle(build_two_sided_desired(), store, placement_gate=invalid, generator=generator, audit=audit)
            self.assertEqual(store.active_orders(SYMBOL), ())
            self.assertEqual(generator.next_sequence, 1)
            self.assertEqual(audit.entries(), ())

    def test_public_signatures_have_final_optional_gate_after_capital_budget(self):
        for function in (build_oms_plan, run_oms_cycle):
            parameters = list(inspect.signature(function).parameters.values())
            self.assertEqual(parameters[-2].name, 'capital_budget')
            self.assertEqual(parameters[-1].name, 'place_gate')
            self.assertIsNone(parameters[-1].default)


class PlaceGatePlanningTests(unittest.TestCase):
    def test_bid_blocked_ask_ready(self):
        desired, store = build_two_sided_desired(), OrderStore()
        baseline = by_side(build_oms_plan(desired, store))
        plans = by_side(build_oms_plan(desired, store, place_gate=gate('BID')))
        self.assertEqual(plans['BID'], PlanResult(PlanStatus.WAIT, (), 'risk_veto:RISK_TEST'))
        self.assertEqual(plans['ASK'], baseline['ASK'])

    def test_ask_blocked_bid_ready(self):
        desired, store = build_two_sided_desired(), OrderStore()
        baseline = by_side(build_oms_plan(desired, store))
        plans = by_side(build_oms_plan(desired, store, place_gate=gate('ASK')))
        self.assertEqual(plans['ASK'], PlanResult(PlanStatus.WAIT, (), 'risk_veto:RISK_TEST'))
        self.assertEqual(plans['BID'], baseline['BID'])

    def test_both_sides_blocked(self):
        plans = build_oms_plan(build_two_sided_desired(), OrderStore(), place_gate=gate('BID', 'ASK'))
        self.assertEqual(len(plans), 2)
        self.assertTrue(all(p.action.action_type is ActionType.PLACE for p in plans))
        self.assertTrue(all(p.plan == PlanResult(PlanStatus.WAIT, (), 'risk_veto:RISK_TEST') for p in plans))

    def test_gate_does_not_require_cooldown_clock(self):
        plans = by_side(build_oms_plan(build_two_sided_desired(), OrderStore(), now_ms=None, place_gate=gate('BID')))
        self.assertEqual(plans['BID'].reason, 'risk_veto:RISK_TEST')

    def test_keep_noop_unchanged_and_plan_build_does_not_mutate_store(self):
        store = OrderStore()
        actual = build_open_order(client_order_id='keep', exchange_order_id='ex-keep', side='BID', price=100.0)
        store.add(actual)
        desired = DesiredOrderSet(SYMBOL, (DesiredOrder(SYMBOL, 'BID', 100.0, 1.0),))
        expected = build_oms_plan(desired, store)
        self.assertEqual(build_oms_plan(desired, store, place_gate=gate('BID')), expected)
        self.assertEqual(expected[0].action.action_type, ActionType.KEEP)
        self.assertEqual(expected[0].plan.status, PlanStatus.NOOP)
        self.assertEqual(store.get_by_client_id('keep'), actual)

    def test_cancel_ready_unchanged(self):
        store = OrderStore()
        store.add(build_open_order(client_order_id='cancel', exchange_order_id='ex-cancel', side='BID', price=100.0))
        desired = DesiredOrderSet(SYMBOL, ())
        expected = build_oms_plan(desired, store)
        self.assertEqual(build_oms_plan(desired, store, place_gate=gate('BID', 'ASK')), expected)
        self.assertEqual(expected[0].plan.commands[0].command_type, CommandType.CANCEL)

    def test_pending_new_cancel_and_replace_waits_unchanged(self):
        original = build_open_order(client_order_id='pending', exchange_order_id='ex-pending', side='BID', price=100.0)
        pending = replace(original, status=OrderStatus.PENDING_NEW, exchange_order_id=None)
        for orders in ((), (DesiredOrder(SYMBOL, 'BID', 101.0, 1.0),)):
            store = OrderStore()
            store.add(pending)
            desired = DesiredOrderSet(SYMBOL, orders)
            expected = build_oms_plan(desired, store)
            self.assertEqual(build_oms_plan(desired, store, place_gate=gate('BID')), expected)
            self.assertEqual(expected[0].plan.reason, 'pending_new_exchange_ack')
            self.assertEqual(expected[0].plan.status, PlanStatus.WAIT)

    def test_cancel_pending_cancel_replace_and_keep_waits_unchanged(self):
        original = build_open_order(client_order_id='pending', exchange_order_id='ex-pending', side='BID', price=100.0)
        for orders in ((), (DesiredOrder(SYMBOL, 'BID', 101.0, 1.0),), (DesiredOrder(SYMBOL, 'BID', 100.0, 1.0),)):
            store = OrderStore()
            store.add(replace(original, cancel_pending=True))
            desired = DesiredOrderSet(SYMBOL, orders)
            expected = build_oms_plan(desired, store)
            self.assertEqual(build_oms_plan(desired, store, place_gate=gate('BID')), expected)
            self.assertEqual(expected[0].plan.status, PlanStatus.WAIT)
            self.assertEqual(expected[0].plan.commands, ())

    def test_existing_wait_place_is_not_gated(self):
        waiting = PlanResult(PlanStatus.WAIT, (), 'existing_wait')
        with patch('oms.oms_files.oms_engine.plan_action', return_value=waiting):
            plans = build_oms_plan(build_two_sided_desired(), OrderStore(), place_gate=gate('BID', 'ASK'))
        self.assertTrue(all(p.plan == waiting for p in plans))

    def test_gate_has_precedence_over_reject_cooldown(self):
        store = OrderStore()
        store.add(build_rejected_order(side='BID', rejected_at_ms=2000))
        store.add(build_rejected_order(side='ASK', rejected_at_ms=2000))
        plans = by_side(build_oms_plan(build_two_sided_desired(), store, now_ms=3000, place_gate=gate('BID')))
        self.assertEqual(plans['BID'].reason, 'risk_veto:RISK_TEST')
        self.assertEqual(plans['ASK'].reason, 'recent_reject_cooldown')
        self.assertEqual(plans['BID'].commands, ())
        self.assertEqual(plans['ASK'].commands, ())

    def test_blocked_place_does_not_enter_capital_allocation(self):
        funding = budget('1', '0')
        with patch('oms.oms_files.oms_engine.consume_place_budget', wraps=consume_place_budget) as allocate:
            plans = by_side(build_oms_plan(build_two_sided_desired(), OrderStore(), capital_budget=funding, place_gate=gate('BID')))
        self.assertEqual(plans['BID'].reason, 'risk_veto:RISK_TEST')
        self.assertEqual(plans['ASK'].status, PlanStatus.READY)
        self.assertEqual([call.args[1].side for call in allocate.call_args_list], ['ASK'])
        self.assertEqual(funding, budget('1', '0'))

    def test_blocked_unfunded_bid_does_not_make_unfunded_ask_fundable(self):
        plans = by_side(build_oms_plan(build_two_sided_desired(), OrderStore(), capital_budget=budget('0', '0'), place_gate=gate('BID')))
        self.assertEqual(plans['BID'].reason, 'risk_veto:RISK_TEST')
        self.assertEqual(plans['ASK'].reason, 'insufficient_available_balance')

    def test_blocked_ask_does_not_change_quote_pool_bid_funding(self):
        for quote, status, reason in (('0', PlanStatus.WAIT, 'insufficient_available_balance'), ('100', PlanStatus.READY, 'place_required')):
            plans = by_side(build_oms_plan(build_two_sided_desired(), OrderStore(), capital_budget=budget('0', quote), place_gate=gate('ASK')))
            self.assertEqual(plans['ASK'].reason, 'risk_veto:RISK_TEST')
            self.assertEqual(plans['BID'].status, status)
            self.assertEqual(plans['BID'].reason, reason)

    def test_all_ready_places_on_a_blocked_side_are_gated(self):
        orders = (DesiredOrder(SYMBOL, 'BID', 100.0, 1.0), DesiredOrder(SYMBOL, 'BID', 99.0, 1.0),
                  DesiredOrder(SYMBOL, 'ASK', 101.0, 1.0))
        with patch('oms.oms_files.oms_engine.consume_place_budget', wraps=consume_place_budget) as allocate:
            plans = build_oms_plan(DesiredOrderSet(SYMBOL, orders), OrderStore(), capital_budget=budget('1', '100'), place_gate=gate('BID'))
        self.assertEqual([p.plan.reason for p in plans if p.action.desired_order.side == 'BID'], ['risk_veto:RISK_TEST'] * 2)
        self.assertEqual([call.args[1].side for call in allocate.call_args_list], ['ASK'])


class PlaceGateCycleTests(unittest.TestCase):
    def test_blocked_bid_produces_no_place_or_pending_order_and_audits_wait(self):
        store, generator, audit = OrderStore(), ClientOrderIdGenerator('gate'), AuditTrail()
        result = cycle(build_two_sided_desired(), store, placement_gate=gate('BID'), generator=generator, audit=audit)
        self.assertEqual([p.command.command_type for p in result.prepared_commands], [CommandType.PLACE])
        self.assertEqual([p.order.side for p in result.prepared_commands], ['ASK'])
        self.assertEqual([o.side for o in store.active_orders(SYMBOL)], ['ASK'])
        self.assertEqual(result.prepared_commands[0].order.client_order_id, 'gate-00000001')
        self.assertEqual(result.prepared_commands[0].order.status, OrderStatus.PENDING_NEW)
        blocked = next(entry for entry in audit.entries() if entry.event_type is AuditEventType.ACTION_PLANNED and entry.action.desired_order.side == 'BID')
        self.assertEqual(blocked.plan, PlanResult(PlanStatus.WAIT, (), 'risk_veto:RISK_TEST'))

    def test_both_blocked_produces_no_store_insertions_or_id_consumption(self):
        store, generator, audit = OrderStore(), ClientOrderIdGenerator('gate'), AuditTrail()
        result = cycle(build_two_sided_desired(), store, placement_gate=gate('BID', 'ASK'), generator=generator, audit=audit)
        self.assertEqual(result.prepared_commands, ())
        self.assertEqual(store.orders_by_client_id, {})
        self.assertEqual(generator.next_sequence, 1)
        self.assertEqual(len(audit.entries()), 2)
        self.assertTrue(all(e.event_type is AuditEventType.ACTION_PLANNED and e.plan.reason == 'risk_veto:RISK_TEST' for e in audit.entries()))

    def test_resting_keep_and_independent_cancel_survive_blocked_new_place(self):
        store, generator, audit = OrderStore(), ClientOrderIdGenerator('gate'), AuditTrail()
        kept = build_open_order(client_order_id='keep', exchange_order_id='ex-keep', side='BID', price=100.0)
        cancelled = build_open_order(client_order_id='cancel', exchange_order_id='ex-cancel', side='ASK', price=105.0)
        store.add(kept)
        store.add(cancelled)
        desired = DesiredOrderSet(SYMBOL, (DesiredOrder(SYMBOL, 'BID', 100.0, 1.0), DesiredOrder(SYMBOL, 'BID', 99.0, 1.0)))
        result = cycle(desired, store, placement_gate=gate('BID', 'ASK'), generator=generator, audit=audit)
        self.assertEqual([p.command.command_type for p in result.prepared_commands], [CommandType.CANCEL])
        self.assertEqual(result.prepared_commands[0].order.client_order_id, 'cancel')
        self.assertEqual(store.get_by_client_id('keep'), kept)
        self.assertTrue(store.get_by_client_id('cancel').cancel_pending)
        self.assertEqual(set(store.orders_by_client_id), {'keep', 'cancel'})
        self.assertEqual(generator.next_sequence, 1)

    def test_replace_cancel_passes_and_later_place_is_gated(self):
        store, generator, audit = OrderStore(), ClientOrderIdGenerator('gate'), AuditTrail()
        actual = build_open_order(client_order_id='old', exchange_order_id='ex-old', side='BID', price=100.0)
        store.add(actual)
        desired = DesiredOrderSet(SYMBOL, (DesiredOrder(SYMBOL, 'BID', 101.0, 1.0),))
        first = cycle(desired, store, placement_gate=gate('BID'), generator=generator, audit=audit)
        self.assertEqual(first.planned_actions[0].action.action_type, ActionType.REPLACE)
        self.assertEqual(first.prepared_commands[0].command.command_type, CommandType.CANCEL)
        pending = store.get_by_client_id('old')
        self.assertTrue(pending.cancel_pending)
        # Same accepted-cancel transition convention as the existing OMS full-replace regression.
        store.update(replace(pending, status=OrderStatus.CANCELLED, cancel_pending=False,
                             updated_at_ms=3100, last_exchange_event_ms=3090))
        later = cycle(desired, store, placement_gate=gate('BID'), generator=generator, audit=audit, time_ms=3200)
        self.assertEqual(later.planned_actions[0].action.action_type, ActionType.PLACE)
        self.assertEqual(later.planned_actions[0].plan.reason, 'risk_veto:RISK_TEST')
        self.assertEqual(later.prepared_commands, ())
        self.assertEqual(store.active_orders(SYMBOL), ())
        self.assertEqual(generator.next_sequence, 1)


def compatibility_transcript(placement_gate=OMITTED, funding=None):
    """Independent deterministic owners for each omitted/None/empty-gate replay."""
    store, generator, audit = OrderStore(), ClientOrderIdGenerator('compat'), AuditTrail()
    desired = build_two_sided_desired()
    events = []

    def evaluate(now, book):
        kwargs = {} if placement_gate is OMITTED else {'place_gate': placement_gate}
        result = run_oms_cycle(book, store, generator, audit, f'decision-{now}', now, capital_budget=funding, **kwargs)
        events.append((result, tuple(sorted(store.orders_by_client_id.items())), audit.entries(), generator.next_sequence))

    evaluate(1000, desired)
    evaluate(1100, desired)
    for pending in store.active_orders(SYMBOL):
        store.update(replace(pending, status=OrderStatus.OPEN, exchange_order_id='exchange-' + pending.client_order_id,
                             updated_at_ms=1200, last_exchange_event_ms=1190))
    changed_desired = DesiredOrderSet(SYMBOL, (DesiredOrder(SYMBOL, 'BID', 99.0, 1.0), DesiredOrder(SYMBOL, 'ASK', 101.0, 1.0)))
    evaluate(1300, changed_desired)
    evaluate(1400, changed_desired)
    for order in store.active_orders(SYMBOL):
        if order.cancel_pending:
            store.update(replace(order, status=OrderStatus.CANCELLED, cancel_pending=False,
                                 updated_at_ms=1500, last_exchange_event_ms=1490))
    evaluate(1600, changed_desired)
    return tuple(events)


class PlaceGateCompatibilityTests(unittest.TestCase):
    def test_plan_none_and_empty_gate_equal_omitted(self):
        for funding in (None, budget('0', '0'), budget('1', '100')):
            store = OrderStore()
            store.add(build_rejected_order(side='BID', rejected_at_ms=2000))
            desired = build_two_sided_desired()
            expected = build_oms_plan(desired, store, now_ms=3000, capital_budget=funding)
            self.assertEqual(build_oms_plan(desired, store, now_ms=3000, capital_budget=funding, place_gate=None), expected)
            self.assertEqual(build_oms_plan(desired, store, now_ms=3000, capital_budget=funding, place_gate=gate()), expected)

    def test_cycle_none_has_identical_plans_commands_store_audit_and_client_ids(self):
        self.assertEqual(compatibility_transcript(None), compatibility_transcript())

    def test_cycle_empty_gate_has_identical_plans_commands_store_audit_and_client_ids(self):
        self.assertEqual(compatibility_transcript(gate()), compatibility_transcript())

    def test_cycle_none_and_empty_gate_preserve_capital_behavior(self):
        for funding in (budget('0', '0'), budget('1', '100')):
            expected = compatibility_transcript(funding=funding)
            self.assertEqual(compatibility_transcript(None, funding), expected)
            self.assertEqual(compatibility_transcript(gate(), funding), expected)


def risk_imports(source):
    errors = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            errors.extend(alias.name for alias in node.names if alias.name.split('.')[0] == 'risk')
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split('.')[0] == 'risk':
                errors.append(node.module)
            elif node.module is None:
                errors.extend(alias.name for alias in node.names if alias.name == 'risk')
    return errors


class PlaceGateDependencyTests(unittest.TestCase):
    def test_no_oms_production_file_imports_risk(self):
        for path in (Path(__file__).resolve().parents[1] / 'oms_files').glob('*.py'):
            with self.subTest(path=path.name):
                self.assertEqual(risk_imports(path.read_text(encoding='utf-8')), [])

    def test_dependency_guard_detects_imports_without_substring_false_positives(self):
        for source in ('import risk', 'import risk.risk_files.risk_engine as engine', 'from risk import RiskDecision',
                       'from risk.risk_files import risk_engine', 'from . import risk'):
            self.assertTrue(risk_imports(source))
        self.assertEqual(risk_imports('from oms.oms_files.place_gate import PlaceGate\nreason="risk_veto:X"'), [])
