"""Phase B: maker-only arrival validation in PaperExchange and the closed loop."""
from dataclasses import replace
from decimal import Decimal as D
from functools import partial
import json
import unittest
from unittest.mock import patch

from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import create_paper_exchange
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent, BookLevelUpdate, MakerArrivalStatus, PaperEventType, PaperOrder, PaperOrderStatus,
    PlaceArrivalPolicy, TopOfBookUpdate,
)
from research.ER05_B_MULTIBAND_QUALIFICATION import scenario as b
from risk.risk_files.risk_models import ControlInputs, RiskAction

S = 'ETH/USDT'
MAKER = PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED
HISTORICAL = PlaceArrivalPolicy.HISTORICAL_REST


def exchange(policy=MAKER, max_age=1000):
    return PaperExchange(SimulatedClock(1000), EventQueue(), max_book_age_ms=max_age, amount_steps={S: .1},
                         execution_session_id='d3', place_arrival_policy=policy)


def put(ex, event):
    kind, key = ((PaperEventType.MARKET_TRADE, 'trade') if isinstance(event, AggressiveTradeEvent)
                 else (PaperEventType.TOP_OF_BOOK_UPDATE, 'top_of_book') if isinstance(event, TopOfBookUpdate)
                 else (PaperEventType.BOOK_UPDATE, 'book_update'))
    ex.event_queue.schedule(event.exchange_timestamp_ms, kind, None, ex.current_time_ms, **{key: event})


def place(ex, identity, side, price, quantity=1.):
    return ex.submit_place(identity, S, side, price, quantity, 10, 20)


def assessment(ex, identity):
    found = [a for a in ex.maker_arrival_assessments() if a.client_order_id == identity]
    assert len(found) == 1
    return found[0]


class PaperArrivalTests(unittest.TestCase):
    def test_policy_is_explicit_validated_and_historical_by_default(self):
        self.assertIs(PaperExchange(SimulatedClock(0), EventQueue(), amount_steps={S: .1}).place_arrival_policy, HISTORICAL)
        for invalid in (None, 'MAKER_ONLY_REJECT_CROSSED', True, 1):
            with self.assertRaises(ValueError):
                exchange(invalid)
        from oms.oms_files.order_normalizer import ExecutionConstraints
        from quote_engine.quote_files.quote_engine import InstrumentConstraints
        venue = {S: ExecutionConstraints(InstrumentConstraints(.01, 1.), .1, .1)}
        self.assertIs(create_paper_exchange(SimulatedClock(0), EventQueue(), venue, 's').place_arrival_policy, HISTORICAL)
        self.assertIs(create_paper_exchange(SimulatedClock(0), EventQueue(), venue, 's',
                                            place_arrival_policy=MAKER).place_arrival_policy, MAKER)

    def test_passive_bid_and_ask_are_accepted_and_rest(self):
        for policy in (MAKER, HISTORICAL):
            ex = exchange(policy)
            put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
            place(ex, 'bid', 'BID', 99.); place(ex, 'ask', 'ASK', 101.)
            responses = ex.advance_to(1020).execution_responses
            self.assertEqual([r.response_type for r in responses], [ExecutionResponseType.ORDER_ACCEPTED] * 2)
            for identity in ('bid', 'ask'):
                self.assertIs(ex.get_order(identity).status, PaperOrderStatus.RESTING)
                a = assessment(ex, identity)
                self.assertEqual((a.status, a.reason, a.rejected), (MakerArrivalStatus.PASSIVE, 'FRESH_TOP_PASSIVE', False))
                self.assertEqual((a.top_best_bid, a.top_best_ask, a.top_exchange_ms, a.arrival_at_ms), (99.5, 100.5, 1000, 1010))

    def test_crossed_and_locked_buy_and_sell_rejected_before_any_fill(self):
        cases = (('bid-cross', 'BID', 100.6, 'FRESH_TOP_CROSSED'), ('bid-lock', 'BID', 100.5, 'FRESH_TOP_LOCKED'),
                 ('ask-cross', 'ASK', 99.4, 'FRESH_TOP_CROSSED'), ('ask-lock', 'ASK', 99.5, 'FRESH_TOP_LOCKED'))
        for identity, side, price, reason in cases:
            with self.subTest(identity):
                ex = exchange(MAKER)
                put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
                place(ex, identity, side, price)
                self.assertEqual(ex.advance_to(1015).execution_responses, ())   # no report before the ACK time
                rejected = ex.get_order(identity)
                self.assertIs(rejected.status, PaperOrderStatus.REJECTED)
                self.assertEqual((rejected.exchange_order_id, rejected.arrival_at_ms, rejected.filled_quantity), (None, 1010, 0.))
                a = assessment(ex, identity)
                self.assertEqual((a.status, a.reason, a.rejected), (MakerArrivalStatus.CROSSED, reason, True))
                [report] = ex.advance_to(1020).execution_responses
                self.assertEqual((report.response_type, report.reason, report.exchange_order_id, report.processed_at_ms),
                                 (ExecutionResponseType.ORDER_REJECTED, 'post_only_would_cross', None, 1020))
                # Later trades through the rejected price never touch it.
                put(ex, AggressiveTradeEvent(S, 'SELL' if side == 'BID' else 'BUY', 98. if side == 'BID' else 102., 5., 1030, 't'))
                self.assertEqual(ex.advance_to(1030).execution_responses, ())
                self.assertEqual(ex.unmodeled_fill_opportunities(), ())
                self.assertIs(ex.get_order(identity).status, PaperOrderStatus.REJECTED)
                self.assertEqual(ex.get_order(identity).acknowledged_at_ms, 1020)
                with self.assertRaises(ValueError):
                    ex.submit_cancel(identity, 1, 2)

    def test_historical_policy_keeps_frozen_crossed_rest_and_trade_through_fill(self):
        ex = exchange(HISTORICAL)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
        place(ex, 'bid', 'BID', 100.6)
        [ack] = ex.advance_to(1020).execution_responses
        self.assertIs(ack.response_type, ExecutionResponseType.ORDER_ACCEPTED)
        order = ex.get_order('bid')
        self.assertEqual((order.status, order.queue_initialized), (PaperOrderStatus.RESTING, False))
        a = assessment(ex, 'bid')
        self.assertEqual((a.status, a.rejected, a.policy), (MakerArrivalStatus.CROSSED, False, HISTORICAL))
        put(ex, AggressiveTradeEvent(S, 'SELL', 100.5, 1., 1030, 't'))
        [fill] = ex.advance_to(1030).execution_responses
        self.assertEqual((fill.response_type, fill.fill_price), (ExecutionResponseType.FILL_RECEIVED, 100.6))

    def test_equal_timestamp_visible_and_later_update_is_a_race_not_a_reject(self):
        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
        put(ex, TopOfBookUpdate(S, 98.5, 98.9, 1010))     # same exchange ms as arrival: processed first
        place(ex, 'same-ms', 'BID', 99.)
        ex.advance_to(1020)
        self.assertEqual(assessment(ex, 'same-ms').reason, 'FRESH_TOP_CROSSED')
        self.assertIs(ex.get_order('same-ms').status, PaperOrderStatus.REJECTED)

        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
        put(ex, TopOfBookUpdate(S, 98.5, 98.9, 1011))     # after arrival: the order was passive when it arrived
        place(ex, 'race', 'BID', 99.)
        ex.advance_to(1020)
        self.assertEqual(assessment(ex, 'race').status, MakerArrivalStatus.PASSIVE)
        self.assertIs(ex.get_order('race').status, PaperOrderStatus.RESTING)
        put(ex, AggressiveTradeEvent(S, 'SELL', 98.5, .4, 1030, 't'))
        [fill] = ex.advance_to(1030).execution_responses       # resting matching rules are unchanged
        self.assertEqual((fill.fill_quantity, fill.fill_price), (.4, 99.))

    def test_missing_stale_and_ambiguous_evidence_is_recorded_not_invented(self):
        cases = []
        ex = exchange(MAKER)
        place(ex, 'no-top', 'BID', 99.); ex.advance_to(1020); cases.append((ex, 'no-top', 'TOP_UNAVAILABLE'))
        ex = exchange(MAKER, max_age=5)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000))
        place(ex, 'stale', 'BID', 101.); ex.advance_to(1020); cases.append((ex, 'stale', 'TOP_STALE'))
        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000)); put(ex, BookLevelUpdate(S, 'ASK', 99., 2., 1000))
        place(ex, 'same-ms-conflict', 'BID', 99.); ex.advance_to(1020)
        cases.append((ex, 'same-ms-conflict', 'SAME_MS_OPPOSITE_LEVEL_CONFLICT'))
        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100., 1000)); put(ex, BookLevelUpdate(S, 'ASK', 100., 0., 1005))
        place(ex, 'removed', 'BID', 100.2); ex.advance_to(1020)
        cases.append((ex, 'removed', 'CROSSING_TOP_LEVEL_REMOVED_AFTER_TOP'))
        for ex, identity, reason in cases:
            with self.subTest(reason):
                a = assessment(ex, identity)
                self.assertEqual((a.status, a.reason, a.rejected), (MakerArrivalStatus.UNVERIFIABLE, reason, False))
                self.assertIs(ex.get_order(identity).status, PaperOrderStatus.RESTING)

    def test_newer_opposite_level_is_crossing_evidence_and_empty_newer_level_is_not(self):
        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000)); put(ex, BookLevelUpdate(S, 'ASK', 99., 2., 1005))
        place(ex, 'newer', 'BID', 99.); ex.advance_to(1020)
        self.assertEqual((assessment(ex, 'newer').reason, ex.get_order('newer').status),
                         ('NEWER_OPPOSITE_LEVEL', PaperOrderStatus.REJECTED))
        ex = exchange(MAKER)
        put(ex, TopOfBookUpdate(S, 99.5, 100.5, 1000)); put(ex, BookLevelUpdate(S, 'ASK', 99., 0., 1005))
        place(ex, 'empty', 'BID', 99.); ex.advance_to(1020)
        self.assertEqual((assessment(ex, 'empty').status, ex.get_order('empty').status),
                         (MakerArrivalStatus.PASSIVE, PaperOrderStatus.RESTING))

    def test_rejected_paper_order_invariants(self):
        base = dict(client_order_id='r', exchange_order_id=None, symbol=S, side='BID', price=1., quantity=1.,
                    status=PaperOrderStatus.REJECTED, submitted_at_ms=0, arrival_at_ms=1, acknowledged_at_ms=None,
                    cancel_submitted_at_ms=None, cancel_arrival_at_ms=None, cancel_effective_at_ms=None)
        PaperOrder(**base)
        for change in (dict(exchange_order_id='x'), dict(arrival_at_ms=None), dict(filled_quantity=.5),
                       dict(cancel_submitted_at_ms=1), dict(queue_initialized=True)):
            with self.subTest(change):
                with self.assertRaises(ValueError):
                    PaperOrder(**{**base, **change})


def maker_runtime(top=None):
    rt = b.runtime()
    rt['paper'] = create_paper_exchange(SimulatedClock(1000), EventQueue(), {S: rt['execution']}, 'er05d3',
                                        max_book_age_ms=1000, place_arrival_policy=MAKER)
    b.seed(rt)
    if top is not None:
        b.schedule(rt, TopOfBookUpdate(S, *top, 1005))   # after the decision, before arrival
    return rt


def loop(rt, label, at, end, captured=None):
    def hook(advance, local_ms):
        if captured is not None:
            captured['before'] = build_capital_cycle_snapshot(rt['accounting'], rt['store'], rt['fees'])
            captured['active'] = rt['store'].active_orders(S)
    result = run_paper_closed_loop_step(
        market_state=b.market(at, rt['shift']), accounting_state=rt['accounting'], processed_fill_ids=rt['fill_ids'],
        order_store=rt['store'], fee_schedule=rt['fees'], quote_config=rt['quotes'],
        instrument_constraints=rt['constraints'], execution_constraints=rt['execution'], inventory_config=rt['inventory'],
        id_generator=rt['generator'], audit_trail=rt['audit'], paper_exchange=rt['paper'], latency_config=rt['latency'],
        local_time_guard=rt['guard'], decision_id=f'd3-{label}', decision_processed_at_ms=at + 3000,
        feedback_processed_at_ms=end + 3000, target_exchange_ms=end, risk_session=rt['session'],
        risk_control=ControlInputs(False), before_apply_feedback=hook)
    rt['accounting'], rt['fill_ids'] = result.feedback_result.accounting_state, result.feedback_result.processed_fill_ids
    rt['session'] = result.next_risk_session
    return result


class ClosedLoopRejectTests(unittest.TestCase):
    def test_reject_lifecycle_reserves_accounting_audit_and_risk_observation(self):
        rt = maker_runtime(top=(97.5, 98.))       # BID 99 crosses, BID 98 locks, BID 97 passive
        captured = {}
        first = loop(rt, 'initial', 1000, 1020, captured)
        placed = {p.order.price: p.order for p in first.decision_result.oms_result.prepared_commands}
        self.assertEqual(sorted(placed), [97., 98., 99.])
        # Reservations of every PLACE stay until the reject report is applied.
        self.assertEqual(len(captured['active']), 3)
        reserved = sum(D(str(o.original_quantity)) * D(str(o.price)) * (1 + rt['fees'].maker_rate) for o in placed.values())
        self.assertEqual(captured['before'].pre_trade_capital_budget.quote_quantity, D('1000') - reserved)
        statuses = {o.price: rt['store'].get_by_client_id(o.client_order_id).status for o in placed.values()}
        self.assertEqual(statuses, {97.: OrderStatus.OPEN, 98.: OrderStatus.REJECTED, 99.: OrderStatus.REJECTED})
        reports = [r for r in first.feedback_result.remapped_responses if r.response_type is ExecutionResponseType.ORDER_REJECTED]
        self.assertEqual(sorted(r.client_order_id for r in reports), sorted(placed[p].client_order_id for p in (98., 99.)))
        self.assertTrue(all(r.reason == 'post_only_would_cross' and r.processed_at_ms == 4020 for r in reports))
        self.assertEqual(rt['accounting'].quote_quantity, D('1000'))
        self.assertEqual(rt['accounting'].base_quantity, D('0'))
        self.assertEqual(rt['fill_ids'], frozenset())
        after = build_capital_cycle_snapshot(rt['accounting'], rt['store'], rt['fees']).pre_trade_capital_budget
        keep = placed[97.]
        self.assertEqual(after.quote_quantity, D('1000') - D(str(keep.original_quantity)) * D('97') * (1 + rt['fees'].maker_rate))
        self.assertGreaterEqual(after.quote_quantity, 0)
        audit = [e for e in rt['audit'].entries() if e.execution_response is not None
                 and e.execution_response.response_type is ExecutionResponseType.ORDER_REJECTED]
        self.assertEqual(len(audit), 2)
        # Next decision: Risk observes the two rejects through the existing
        # OrderStore path; OMS reject cooldown blocks new BID PLACEs.
        second = loop(rt, 'after-reject', 1020, 1040)
        inputs = second.decision_result.risk_result.risk_inputs
        self.assertEqual(inputs.orders.recent_reject_timestamps_ms.value, (4020, 4020))
        reasons = [p.plan.reason for p in second.decision_result.oms_result.planned_actions
                   if p.action.desired_order is not None and p.action.desired_order.side == 'BID'
                   and p.action.action_type.value == 'PLACE']
        self.assertTrue(reasons and all(r == 'recent_reject_cooldown' for r in reasons))
        self.assertFalse(rt['paper'].failed)

    def test_three_rejects_trigger_existing_reject_burst_veto(self):
        rt = maker_runtime(top=(96.5, 97.))       # every BID crosses or locks
        loop(rt, 'initial', 1000, 1020)
        self.assertEqual(sorted(o.status.value for o in rt['store'].orders_by_client_id.values()), ['REJECTED'] * 3)
        second = loop(rt, 'burst', 1020, 1040)
        decision = second.decision_result.risk_result.risk_decision
        self.assertIs(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertIn('REJECT_BURST', decision.reason_codes)
        self.assertEqual(second.decision_result.oms_result.prepared_commands, ())

    def test_projected_guard_stays_active_in_maker_only_runs(self):
        rt = maker_runtime()
        rt['inventory'] = replace(rt['inventory'], max_base_ratio=.2, target_base_ratio=.1)
        result = loop(rt, 'guarded', 1000, 1020)
        self.assertIsNotNone(result.decision_result.oms_result.projected_inventory)
        self.assertLess(sum(p.order.original_quantity for p in result.decision_result.oms_result.prepared_commands), 3.)
        self.assertTrue(all(a.status is MakerArrivalStatus.PASSIVE for a in rt['paper'].maker_arrival_assessments()))

    def test_valid_keep_cancel_partial_and_cancel_race_flows_are_unchanged(self):
        def run(fixture, policy):
            factory = partial(create_paper_exchange, place_arrival_policy=policy)
            with patch.object(b, 'create_paper_exchange', factory):
                rt = fixture()
            self.assertIs(rt['paper'].place_arrival_policy, policy)
            return rt
        for fixture in (b.recycled, b.cancel_race):
            with self.subTest(fixture.__name__):
                maker, historical = run(fixture, MAKER), run(fixture, HISTORICAL)
                self.assertEqual(json.dumps(maker['trace'], sort_keys=True, default=str),
                                 json.dumps(historical['trace'], sort_keys=True, default=str))
                assessments = maker['paper'].maker_arrival_assessments()
                self.assertTrue(assessments)
                self.assertTrue(all(a.status is MakerArrivalStatus.PASSIVE and not a.rejected for a in assessments))
                self.assertTrue(any(o.status is OrderStatus.PARTIAL or o.filled_quantity > 0
                                    for o in maker['store'].orders_by_client_id.values()))
                self.assertFalse(any(o.status is OrderStatus.REJECTED for o in maker['store'].orders_by_client_id.values()))
                b.check_capital(maker)


if __name__ == '__main__':
    unittest.main()
