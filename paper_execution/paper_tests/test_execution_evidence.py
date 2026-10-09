"""Original in-memory Paper evidence, including interrupted response production."""

import copy
from dataclasses import FrozenInstanceError, fields
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import fill_events, schedule
from oms.oms_files.execution_response import ExecutionResponseType as ResponseType
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType, PaperOrderStatus


def venue(session="evidence"):
    return PaperExchange(SimulatedClock(1000), EventQueue(), amount_steps={"BTC/USDT": .1}, execution_session_id=session)


def place(paper, client_id="order", price=99.95, quantity=1.0):
    return paper.submit_place(client_id, "BTC/USDT", "BID", price, quantity, 40, 70)


def fill(paper, quantity=.4, at=1050):
    schedule({"paper_exchange":paper}, fill_events(quantity=quantity, at=at))


class PaperExecutionEvidenceTests(unittest.TestCase):
    def test_initial_empty_identity_and_read_only_properties(self):
        for session in (None, "evidence"):
            with self.subTest(session=session):
                paper = venue(session)
                self.assertEqual(paper.execution_session_id, session)
                self.assertEqual(paper.orders_snapshot(), ())
                self.assertEqual(paper.execution_responses_snapshot(), ())
                self.assertTrue(paper.execution_evidence_complete)
                for name in ("execution_session_id", "execution_evidence_complete"):
                    with self.assertRaises(AttributeError):
                        setattr(paper, name, True)

    def test_all_retained_orders_sorted_including_terminal_and_orphan(self):
        paper = venue()
        place(paper, "z-order")
        place(paper, "a-orphan", 90.0)
        paper.advance_to(1070)
        paper.submit_cancel("z-order", 30, 60)
        paper.advance_to(1130)
        orders = paper.orders_snapshot()
        self.assertEqual([o.client_order_id for o in orders], ["a-orphan", "z-order"])
        self.assertEqual(orders[1].status, PaperOrderStatus.REMOVED)
        self.assertIs(orders[1], paper.get_order("z-order"))
        with self.assertRaises(FrozenInstanceError):
            orders[0].filled_quantity = 9

    def test_response_generation_order_and_original_object_identity(self):
        paper = venue()
        place(paper)
        fill(paper)
        first = paper.advance_to(1070)
        paper.submit_cancel("order", 30, 60)
        last = paper.advance_to(1130)
        expected = first.execution_responses + last.execution_responses
        self.assertEqual([r.response_type for r in expected],
                         [ResponseType.FILL_RECEIVED, ResponseType.ORDER_ACCEPTED, ResponseType.CANCEL_CONFIRMED])
        self.assertEqual(paper.execution_responses_snapshot(), expected)
        for observed, original in zip(paper.execution_responses_snapshot(), expected):
            self.assertIs(observed, original)
            self.assertEqual({f.name:getattr(observed,f.name) for f in fields(observed)},
                             {f.name:getattr(original,f.name) for f in fields(original)})
        self.assertTrue(paper.execution_evidence_complete)

    def test_full_fill_and_cancel_rejection_preserved(self):
        paper = venue()
        place(paper)
        fill(paper, 1.0)
        paper.advance_to(1070)
        paper.submit_cancel("order",30,60)
        paper.advance_to(1130)
        responses = paper.execution_responses_snapshot()
        self.assertEqual(responses[-1].response_type, ResponseType.CANCEL_REJECTED)
        self.assertEqual(responses[-1].reason, "order_already_filled")
        self.assertEqual(paper.get_order("order").status, PaperOrderStatus.FILLED)
        self.assertTrue(paper.execution_evidence_complete)

    def test_direct_trade_and_multiple_crossed_orders_register_each_fill_once(self):
        paper = venue()
        place(paper, "better", 100.0, .4)
        place(paper, "lower", 99.95, .6)
        paper.advance_to(1070)
        paper.advance_to(1080)
        responses = paper.process_aggressive_trade(AggressiveTradeEvent("BTC/USDT","SELL",99.,1.,1080,"cross"))
        self.assertEqual([r.client_order_id for r in responses], ["better", "lower"])
        self.assertEqual(paper.execution_responses_snapshot()[-2:], responses)
        self.assertEqual(len(paper.execution_responses_snapshot()),4)
        self.assertEqual(len({r.fill_id for r in responses}),2)

    def test_f02_after_real_registration_before_advance_return_retains_response(self):
        for kind in ("ack", "fill", "cancel"):
            with self.subTest(kind=kind):
                paper = venue()
                place(paper)
                if kind=="fill":
                    fill(paper)
                    target, event_type = 1050, PaperEventType.MARKET_TRADE
                elif kind=="cancel":
                    paper.advance_to(1070)
                    paper.submit_cancel("order",30,60)
                    target, event_type = 1130, PaperEventType.CANCEL_EFFECTIVE
                else:
                    target, event_type = 1070, PaperEventType.ORDER_ACK
                before = len(paper.execution_responses_snapshot())
                original = paper._process_event
                failure = KeyboardInterrupt("after real response producer")
                def interrupt(event):
                    result = original(event)
                    if event.event_type is event_type:
                        raise failure
                    return result
                with patch.object(paper,"_process_event",side_effect=interrupt), self.assertRaises(KeyboardInterrupt) as caught:
                    paper.advance_to(target)
                self.assertIs(caught.exception,failure)
                self.assertTrue(paper.failed)
                self.assertTrue(paper.execution_evidence_complete)
                self.assertEqual(len(paper.execution_responses_snapshot()),before+1)
                with self.assertRaisesRegex(RuntimeError,"invalid"):
                    paper.advance_to(target)

    def test_fault_between_fill_state_write_and_id_generation_is_incomplete(self):
        paper = venue()
        place(paper)
        fill(paper)
        failure = KeyboardInterrupt("between real fill update and fill-ID generation")
        with patch.object(paper,"_next_fill_id_value",side_effect=failure), self.assertRaises(KeyboardInterrupt) as caught:
            paper.advance_to(1050)
        self.assertIs(caught.exception,failure)
        self.assertEqual(paper.get_order("order").filled_quantity,.4)
        self.assertEqual(paper.execution_responses_snapshot(),())
        self.assertFalse(paper.execution_evidence_complete)
        self.assertTrue(paper.failed)
        with self.assertRaisesRegex(RuntimeError,"incomplete"):
            paper._begin_execution_response()  # a later private invocation cannot clear the old gap
        self.assertFalse(paper.execution_evidence_complete)

    def test_ack_and_cancel_effect_without_registration_are_incomplete(self):
        for kind in ("ack","cancel"):
            with self.subTest(kind=kind):
                paper = venue()
                place(paper)
                target = 1070
                if kind=="cancel":
                    paper.advance_to(1070)
                    paper.submit_cancel("order",30,60)
                    target=1130
                before = paper.execution_responses_snapshot()
                failure = KeyboardInterrupt("state applied, before append")
                with patch.object(paper,"_record_execution_response",side_effect=failure), self.assertRaises(KeyboardInterrupt):
                    paper.advance_to(target)
                order = paper.get_order("order")
                self.assertEqual(order.acknowledged_at_ms if kind=="ack" else order.cancel_effective_at_ms,target)
                self.assertEqual(paper.execution_responses_snapshot(),before)
                self.assertFalse(paper.execution_evidence_complete)
                self.assertTrue(paper.failed)

    def test_fault_after_append_before_marker_close_remains_conservatively_incomplete(self):
        paper = venue()
        place(paper)
        fill(paper)
        failure = KeyboardInterrupt("after list append, before marker close")
        class InterruptedList(list):
            def append(self,value):
                super().append(value)
                raise failure
        paper._execution_responses = InterruptedList()  # fault injection into the real append
        with self.assertRaises(KeyboardInterrupt) as caught:
            paper.advance_to(1050)
        self.assertIs(caught.exception,failure)
        self.assertEqual(paper.get_order("order").filled_quantity,.4)
        self.assertEqual(paper.execution_responses_snapshot()[0].fill_quantity,.4)
        self.assertFalse(paper.execution_evidence_complete)
        self.assertTrue(paper.failed)

    def test_validation_before_effect_keeps_ledger_unchanged(self):
        paper = venue()
        place(paper)
        paper.advance_to(1070)
        before = paper.execution_responses_snapshot()
        with self.assertRaises(ValueError):
            paper._apply_fill("order",0,1070)
        self.assertEqual(paper.execution_responses_snapshot(),before)
        self.assertTrue(paper.execution_evidence_complete)

    def test_snapshots_are_nonmutating_and_old_views_do_not_grow(self):
        paper = venue()
        place(paper)
        def state():
            value = dict(vars(paper))
            for name in ("_clock", "_event_queue", "_book_state"):
                value[name] = vars(value[name])
            return copy.deepcopy(value)
        before = state()
        empty = paper.execution_responses_snapshot()
        orders = paper.orders_snapshot()
        self.assertEqual(state(),before)
        paper.advance_to(1070)
        self.assertEqual(empty,())
        self.assertIsNone(orders[0].acknowledged_at_ms)
        self.assertEqual(paper.orders_snapshot()[0].acknowledged_at_ms,1070)
        with self.assertRaises(FrozenInstanceError):
            paper.execution_responses_snapshot()[0].reason="changed"
