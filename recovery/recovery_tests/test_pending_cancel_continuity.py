"""D1.4B-1: a Paper-scheduled CANCEL outcome can be observed without new orders.

Native Clock-owned Recovery, QuoteEngine, Risk, OMS, PaperExchange, Accounting
and real SQLite; synthetic feed and Clock only. The pending request is never a
confirmation: reconciliation stays UNRESOLVED and Health stays UNAVAILABLE.
"""
from collections import Counter
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_files import risk_gate
from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_tests.test_causal_clock import observation
from integration.integration_tests.test_risk_paper_closed_loop import runtime as legacy_runtime
from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
from oms.oms_files.execution_response import ExecutionResponseType as Response
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EVENT_PRIORITY, EventQueue
from paper_execution.paper_files.oms_paper_adapter import create_paper_exchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType, PaperOrderStatus
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.durable_journal import JournalStorageError
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import ComparisonStatus as Status, reconcile_paper_state, verified_pending_cancels
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import cycle_samples, profile, timed_event, timed_market
from risk.risk_files.risk_models import (
    ControlInputs, HealthInputs, HealthSignal, HealthState, LatchPhase, RiskAction, UnavailablePolicy,
)

SYMBOL = 'ETH/USDT'
# After cycles 0-2: both CANCELs routed at F=1213, arrival 1547, effective 1577, F=1413.
CANCEL_ARRIVAL, CANCEL_EFFECTIVE, PENDING_FRONTIER = 1547, 1577, 1413


class Samples:
    """Existing synthetic Clock observations, six per started cycle."""
    def __init__(self):
        self.items = [observation(90)]

    def cycle(self, index):
        self.items = list(cycle_samples(100 + 200 * index))

    def __call__(self):
        return self.items.pop(0)


class PendingCancelContinuityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d14b1-')
        self.addCleanup(temporary.cleanup)
        self.domain = Path(temporary.name)

    def boot(self, name, *, timeout=1000, enabled=True):
        feed = FeedFixture()
        self.addCleanup(feed.close)
        owner, samples = RecoveryCoordinator(), Samples()
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        values = legacy_runtime('4', '600', '100')
        accounting = replace(values['accounting_state'], symbol=SYMBOL)
        config = values['risk_session'].risk_config
        # Declared synthetic cancel deadline; the native fixture keeps 100 ms.
        config = replace(config, cancel_pending_timeout=replace(config.cancel_pending_timeout, limit=timeout, enabled=enabled))
        for rule in ('stream_failure', 'reconciliation_mismatch', 'exchange_clock_anomaly'):  # health_fixture.runtime
            config = replace(config, **{rule: replace(getattr(config, rule), unavailable_policy=UnavailablePolicy.VETO_NEW_ORDERS)})
        session = start_risk_session(accounting, replace(values['market_state'], symbol=SYMBOL), config,
                                     values['risk_session'].latch)
        snapshot = initialize(owner, self.domain / name, timed_profile=profile(clock_sampler=samples),
            market_data_source=feed.driver, health_policy=POLICY, accounting_state=accounting, risk_session=session)
        self.feed, self.owner, self.samples, self.snapshot = feed, owner, samples, snapshot
        self.session = private_session(owner)
        return self.session

    def market(self, index, shift):
        source = self.feed.driver
        at = 100 + 200 * index
        source.clock_sampler = lambda: observation(at - 10)
        old = source.health_book().top
        bid, ask = round(99.95 + shift, 2), round(100.05 + shift, 2)
        nonce = source.orderbooks[SYMBOL]['nonce']
        send_depth(source, self.feed.client, nonce + 1, nonce + 3,
            bids=(((str(old[0]), '0'),) if old[0] != bid else ()) + ((str(bid), '10'),),
            asks=(((str(old[1]), '0'),) if old[1] != ask else ()) + ((str(ask), '10'),))
        drain(source)
        return replace(timed_market(at), best_bid=bid, best_ask=ask, bid_quantity=10.)

    def step(self, index, shift=0., events=(), kill=False, received=None, available=None, fault=None):
        market = self.market(index, shift)
        if fault:
            fault()
        self.samples.cycle(index)
        at = 100 + 200 * index
        timed = tuple(timed_event(event, received or at - 20, available or at - 15) for event in events)
        return self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(kill), market_events=timed)

    def pending(self, name='pending', **changes):
        """Cycles 0-2 of the D1.4B-0 reproducer: PLACE, ACK, then two ordinary CANCELs."""
        session = self.boot(name, **changes)
        self.step(0)
        self.step(1)
        step = self.step(2, .02).step
        commands = Counter(p.command.command_type.value for p in step.decision_result.oms_result.prepared_commands)
        self.assertEqual(commands, Counter(CANCEL=2))
        self.assertEqual(session.paper.current_time_ms, PENDING_FRONTIER)
        return session

    def report(self, session):
        inspection = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        return reconcile_paper_state(inspection, session.paper)

    def order(self, session, side):
        return next(o for o in session.store.orders_by_client_id.values() if o.side == side)

    def responses(self, session, kind):
        return [r for r in session.paper.execution_responses_snapshot() if r.response_type is kind]

    def fingerprint(self, session):
        return (records(session.path), session.paper.current_time_ms, session.paper.orders_snapshot(),
                session.paper.execution_responses_snapshot(), session.paper.event_queue.pending_events())

    def assert_quarantined(self, session, reason='CYCLE_FAILED'):
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        directory = Path(session.path).parent
        self.assertFalse(directory.joinpath('clean_halt.json').exists())
        marker = json.loads(directory.joinpath('quarantine.json').read_text())
        self.assertEqual(marker['reason'], reason)
        with self.assertRaises(fresh.FreshSessionError):
            initialize(RecoveryCoordinator(), self.domain / Path(session.path).parent.parent.name,
                timed_profile=profile(*cycle_samples(100)), market_data_source=self.feed.driver,
                health_policy=POLICY, empty=True)
        return marker

    def assert_coherent(self, session):
        """No duplicate fill/feedback; OMS, Paper and Accounting agree."""
        fills = self.responses(session, Response.FILL_RECEIVED)
        self.assertEqual(len({r.fill_id for r in fills}), len(fills))
        self.assertEqual(session.fills, frozenset(r.fill_id for r in fills))
        journal = Counter()
        for row in records(session.path):
            if row.event_type == 'PAPER_FEEDBACK_OBSERVED':
                for value in json.loads(row.payload_json)['execution_responses']:
                    journal[(value['response_type'], value['client_order_id'], value.get('fill_id'))] += 1
        self.assertTrue(all(count == 1 for count in journal.values()), journal)
        self.assertEqual(sum(journal.values()), len(session.paper.execution_responses_snapshot()))
        delta = Decimal(0)
        for paper in session.paper.orders_snapshot():
            oms = session.store.get_by_client_id(paper.client_order_id)
            self.assertEqual(Decimal(str(oms.filled_quantity)), Decimal(str(paper.filled_quantity)))
            delta += Decimal(str(paper.filled_quantity)) * (1 if paper.side == 'BID' else -1)
        self.assertEqual(session.accounting.base_quantity, Decimal('4') + delta)
        self.assertIs(self.report(session).global_status, Status.MATCH)

    def test_scheduled_cancel_is_an_expected_pending_never_a_confirmation(self):
        session = self.pending()
        report = self.report(session)
        self.assertIs(report.global_status, Status.UNRESOLVED)
        ids = tuple(sorted(o.client_order_id for o in session.store.active_orders(SYMBOL)))
        self.assertEqual(verified_pending_cancels(report), ids)
        for order in report.orders:
            codes = {c.code: c.status for c in order.checks}
            self.assertIs(codes['PREPARED_CANCEL_OUTCOME_UNKNOWN'], Status.UNRESOLVED)
            self.assertIs(codes['CANCEL_CONFIRMATION_SCHEDULED'], Status.MATCH)
            self.assertIs(order.status, Status.UNRESOLVED)
            self.assertIs(order.paper_order.status, PaperOrderStatus.CANCEL_PENDING)
            self.assertIsNone(order.paper_order.cancel_effective_at_ms)
        self.assertEqual(sorted((e.scheduled_at_ms, e.event_type.value) for e in session.paper.event_queue.pending_events()),
            [(CANCEL_ARRIVAL, 'CANCEL_ARRIVAL')] * 2 + [(CANCEL_EFFECTIVE, 'CANCEL_EFFECTIVE')] * 2)
        before = self.fingerprint(session)
        signal = session._reconciliation_health()
        self.assertEqual((signal.state, signal.cause), (HealthState.UNAVAILABLE, 'RECONCILIATION_CANCEL_PENDING'))
        self.assertEqual(self.fingerprint(session), before)
        self.assertTrue(all(o.cancel_pending and o.status is OrderStatus.OPEN for o in session.store.active_orders(SYMBOL)))
        self.assertFalse(self.responses(session, Response.CANCEL_CONFIRMED))

    def test_restricted_cycle_observes_confirmation_without_new_orders_then_resumes(self):
        session = self.pending()
        accounting = session.accounting
        step = self.step(3, .02).step
        risk = step.decision_result.risk_result.risk_decision
        self.assertIs(risk.action, RiskAction.VETO_NEW_ORDERS)
        self.assertIn('RECONCILIATION_UNAVAILABLE', risk.reason_codes)
        self.assertNotIn('CANCEL_PENDING_TIMEOUT', risk.reason_codes)
        self.assertTrue(step.decision_result.quote_decision is not None)
        self.assertFalse([p for p in step.decision_result.oms_result.prepared_commands
                          if p.command.command_type.value == 'PLACE'])
        confirmed = [r for r in step.feedback_result.remapped_responses if r.response_type is Response.CANCEL_CONFIRMED]
        self.assertEqual(len(confirmed), 2)
        self.assertTrue(all(r.processed_at_ms == CANCEL_EFFECTIVE for r in self.responses(session, Response.CANCEL_CONFIRMED)))
        self.assertEqual(session.accounting, accounting)
        self.assertFalse(session.store.active_orders(SYMBOL))
        self.assertTrue(all(o.status is OrderStatus.CANCELLED for o in session.store.orders_by_client_id.values()))
        rows = records(session.path)
        self.assertEqual(len(rows), 1 + 4 * 4)
        prepared = json.loads(rows[-3].payload_json)
        self.assertEqual(rows[-3].event_type, 'OMS_PREPARED_BATCH')
        self.assertEqual(prepared['commands'], [])
        self.assertIn('RECONCILIATION_UNAVAILABLE', prepared['risk']['decision']['reason_codes'])
        self.assertEqual(session._reconciliation_health().cause, 'CURRENT_RECONCILIATION_MATCH')
        self.assert_coherent(session)
        resumed = self.step(4).step
        self.assertIs(resumed.decision_result.risk_result.risk_decision.action, RiskAction.ALLOW)
        self.assertEqual(Counter(p.command.command_type.value for p in resumed.decision_result.oms_result.prepared_commands),
                         Counter(PLACE=2))
        self.assertIs(self.owner.state, RecoveryState.RUNNING)

    def test_full_fill_during_pending_cancel_is_answered_cancel_rejected_once(self):
        for at in (1500, 1560):  # before and after CANCEL_ARRIVAL, both before CANCEL_EFFECTIVE
            with self.subTest(trade_at=at):
                session = self.pending(f'full-{at}')
                bid = self.order(session, 'BID')
                trade = AggressiveTradeEvent(SYMBOL, 'SELL', 99., bid.original_quantity, at, f'full-{at}')
                step = self.step(3, .02, (trade,)).step
                kinds = Counter((r.response_type.value, r.client_order_id) for r in step.feedback_result.remapped_responses)
                ask = self.order(session, 'ASK')
                self.assertEqual(kinds, Counter({('FILL_RECEIVED', bid.client_order_id): 1,
                    ('CANCEL_REJECTED', bid.client_order_id): 1, ('CANCEL_CONFIRMED', ask.client_order_id): 1}))
                self.assertIs(self.order(session, 'BID').status, OrderStatus.FILLED)
                self.assertFalse(self.order(session, 'BID').cancel_pending)
                self.assertIs(self.order(session, 'ASK').status, OrderStatus.CANCELLED)
                self.assertEqual(session.accounting.base_quantity, Decimal('4') + Decimal(str(bid.original_quantity)))
                self.assert_coherent(session)
                self.assertIsNone(session.paper.event_queue.peek_next())

    def test_partial_fill_while_cancel_pending_keeps_explicit_residual(self):
        for cycle in (2, 3):  # observed before the pending reconciliation, or inside the restricted cycle
            with self.subTest(fill_cycle=cycle):
                session = self.boot(f'partial-{cycle}')
                self.step(0)
                self.step(1)
                trade = AggressiveTradeEvent(SYMBOL, 'SELL', 99., .4, 1300 if cycle == 2 else 1560, f'partial-{cycle}')
                self.step(2, .02, (trade,) if cycle == 2 else ())
                if cycle == 2:
                    report = self.report(session)
                    self.assertEqual(len(verified_pending_cancels(report)), 2)
                    self.assertIs(self.order(session, 'BID').status, OrderStatus.PARTIAL)
                    self.assertTrue(self.order(session, 'BID').cancel_pending)
                step = self.step(3, .02, (trade,) if cycle == 3 else ()).step
                self.assertEqual(sum(r.response_type is Response.CANCEL_CONFIRMED for r in step.feedback_result.remapped_responses), 2)
                bid = self.order(session, 'BID')
                self.assertEqual((bid.status, bid.filled_quantity, bid.cancel_pending), (OrderStatus.CANCELLED, .4, False))
                self.assertEqual(session.accounting.base_quantity, Decimal('4.4'))
                self.assertEqual(len(session.fills), 1)
                self.assert_coherent(session)
                with self.assertRaises(fresh.FreshSessionError):
                    self.owner.halt()  # residual inventory is explicit, never a clean halt
                self.assert_quarantined(session, 'HALT_NOT_CLEAN')

    def test_expired_or_undeclared_cancel_deadline_is_denied_without_advance(self):
        for name, changes in (('expired', dict(timeout=100)), ('undeclared', dict(enabled=False))):
            with self.subTest(name):
                session = self.pending(name, **changes)
                before = self.fingerprint(session)
                with self.assertRaisesRegex(fresh.FreshSessionError, 'timed Health denied') as caught:
                    self.step(3, .02)
                health = caught.exception.risk_inputs.health
                self.assertEqual(health.reconciliation.cause, 'RECONCILIATION_CANCEL_PENDING')
                self.assertEqual('CANCEL_PENDING_TIMEOUT' in caught.exception.risk_decision.reason_codes, name == 'expired')
                self.assertEqual(self.fingerprint(session), before)
                self.assertTrue(all(o.cancel_pending for o in session.store.active_orders(SYMBOL)))
                self.assertTrue(self.assert_quarantined(session)['paper_events_pending'])

    def test_missing_late_or_causally_invalid_evidence_denies_continuity(self):
        trade = AggressiveTradeEvent(SYMBOL, 'SELL', 99., .1, 1400, 'late')
        future = AggressiveTradeEvent(SYMBOL, 'SELL', 99., .1, 1600, 'unavailable')
        for name in ('missing', 'before_clock', 'late_event', 'unavailable_event', 'feed'):
            with self.subTest(name):
                session = self.pending(name)
                events, kwargs = (), {}
                queue = session.paper.event_queue
                if name == 'missing':
                    queue._events = [e for e in queue._events if not (e.event_type.value == 'CANCEL_EFFECTIVE'
                                     and e.client_order_id == self.order(session, 'BID').client_order_id)]
                elif name == 'before_clock':
                    queue._events = sorted((replace(e, scheduled_at_ms=PENDING_FRONTIER - 1) if e.event_type.value == 'CANCEL_EFFECTIVE'
                                     else e for e in queue._events), key=lambda e: (e.scheduled_at_ms, EVENT_PRIORITY[e.event_type], e.sequence_id))
                elif name == 'late_event':
                    events = (trade,)
                elif name == 'unavailable_event':
                    events, kwargs = (future,), dict(received=700 - 20, available=700 + 5)
                else:
                    kwargs = dict(fault=lambda: setattr(self.feed.driver, '_context_transport_healthy', False))
                if name in ('missing', 'before_clock'):
                    self.assertEqual(verified_pending_cancels(self.report(session)), ())
                before = self.fingerprint(session)
                with self.assertRaises((fresh.FreshSessionError, ValueError)) as caught:
                    self.step(3, .02, events, **kwargs)
                expected = dict(missing='RECONCILIATION_UNRESOLVED', before_clock='RECONCILIATION_MISMATCH').get(name)
                if expected:
                    self.assertEqual(caught.exception.risk_inputs.health.reconciliation.cause, expected)
                if name == 'feed':
                    self.assertIsNot(caught.exception.risk_inputs.health.stream_health.state, HealthState.OK)
                self.assertEqual(self.fingerprint(session), before)
                self.assertFalse(self.responses(session, Response.CANCEL_CONFIRMED))
                self.assert_quarantined(session)

    def test_divergent_owners_or_unobserved_fill_deny_continuity(self):
        for name in ('owners', 'unobserved_fill'):
            with self.subTest(name):
                session = self.pending(name)
                if name == 'owners':
                    session.accounting = replace(session.accounting, base_quantity=Decimal('5'))
                else:
                    session.paper.event_queue.schedule(1414, PaperEventType.MARKET_TRADE, None, PENDING_FRONTIER,
                        trade=AggressiveTradeEvent(SYMBOL, 'SELL', 99., .1, 1414, 'hidden'))
                    session.paper.advance_to(1414)  # Paper fill never journaled or applied
                report_cause = session._reconciliation_health().cause
                self.assertEqual(report_cause, 'CURRENT_OWNERS_DIFFER' if name == 'owners' else 'RECONCILIATION_UNRESOLVED')
                with self.assertRaises(fresh.FreshSessionError) as caught:
                    self.step(3, .02)
                self.assertNotEqual(caught.exception.risk_inputs.health.reconciliation.cause, 'RECONCILIATION_CANCEL_PENDING')
                if name == 'owners':
                    self.assertIs(caught.exception.risk_decision.action, RiskAction.HARD_STOP)
                self.assertFalse(self.responses(session, Response.CANCEL_CONFIRMED))
                self.assert_quarantined(session)

    def test_hard_stop_and_persistence_faults_during_pending_cancel_are_terminal(self):
        session = self.pending('kill')
        before = self.fingerprint(session)
        with self.assertRaises(fresh.FreshSessionError) as caught:
            self.step(3, .02, kill=True)
        self.assertIs(caught.exception.risk_decision.action, RiskAction.HARD_STOP)
        self.assertIs(session.risk.latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertEqual(self.fingerprint(session), before)
        self.assertTrue(self.assert_quarantined(session)['manual_stop_requested'])
        for boundary in ('OMS_PREPARED_BATCH', 'PAPER_FEEDBACK_OBSERVED', 'RECOVERY_STATE_CHECKPOINT'):
            with self.subTest(boundary):
                session = self.pending(boundary)
                original, error = session.journal.append, JournalStorageError('injected persistence failure')
                def append(*args, _boundary=boundary, **kwargs):
                    if kwargs['event_type'] == _boundary:
                        raise error
                    return original(*args, **kwargs)
                with patch.object(session.journal, 'append', side_effect=append):
                    with self.assertRaises(JournalStorageError):
                        self.step(3, .02)
                generated = self.responses(session, Response.CANCEL_CONFIRMED)
                self.assertEqual(len(generated), 0 if boundary == 'OMS_PREPARED_BATCH' else 2)
                applied = boundary == 'RECOVERY_STATE_CHECKPOINT'
                self.assertEqual(all(o.status is OrderStatus.CANCELLED for o in session.store.orders_by_client_id.values()), applied)
                self.assertEqual(len(records(session.path)), 13 + {'OMS_PREPARED_BATCH': 1}.get(boundary, 2 if boundary == 'PAPER_FEEDBACK_OBSERVED' else 3))
                marker = self.assert_quarantined(session)
                self.assertEqual(sum(r['response_type'] == 'CANCEL_CONFIRMED'
                                     for r in marker['session_snapshot']['execution_responses']), len(generated))

    def test_restricted_path_structurally_refuses_place_before_prepared(self):
        session = self.pending()
        evaluate = risk_gate.evaluate_risk
        healthy = HealthInputs(*(HealthSignal(HealthState.OK, 'TEST_ONLY') for _ in range(3)))
        def permissive(inputs, config):
            return evaluate(replace(inputs, health=healthy), config)  # simulates a loop Risk that would allow PLACE
        rows = records(session.path)
        with patch.object(risk_gate, 'evaluate_risk', permissive):
            with self.assertRaisesRegex(fresh.FreshSessionError, 'pending-cancel continuity cannot route new orders'):
                self.step(3, .02)
        self.assertEqual(records(session.path)[:-1], rows)
        self.assertEqual(records(session.path)[-1].event_type, 'RECOVERY_CYCLE_STARTED')
        self.assertEqual(len(session.paper.orders_snapshot()), 2)
        self.assertEqual(session.paper.current_time_ms, PENDING_FRONTIER)
        self.assert_quarantined(session)

    def test_crash_restart_and_halt_during_pending_claim_no_continuity(self):
        session = self.pending('halt')
        with self.assertRaises(fresh.FreshSessionError):
            self.owner.halt()
        marker = self.assert_quarantined(session, 'HALT_NOT_CLEAN')
        self.assertTrue(marker['paper_events_pending'])
        session = self.pending('crash')
        path, config, genesis, execution = session.path, session.risk.risk_config, session.genesis, session.fixed['execution_constraints']
        session._close()  # abrupt process loss: no marker, no certificate
        self.assertFalse(Path(path).parent.joinpath('quarantine.json').exists())
        with self.assertRaises(fresh.FreshSessionError):
            initialize(RecoveryCoordinator(), self.domain / 'crash', timed_profile=profile(*cycle_samples(100)),
                       market_data_source=self.feed.driver, health_policy=POLICY, empty=True)
        # A substitute Paper cannot inherit the pending request or its schedule.
        substitute = create_paper_exchange(SimulatedClock(PENDING_FRONTIER), EventQueue(), {SYMBOL: execution}, genesis.session_id)
        report = reconcile_paper_state(inspect_recovery_history(path, config, verified_genesis=genesis), substitute)
        self.assertIsNot(report.global_status, Status.MATCH)
        self.assertEqual(verified_pending_cancels(report), ())


if __name__ == '__main__':
    unittest.main()
