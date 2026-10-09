"""Paper-produced facts versus verified SQLite observations; no operational adoption."""

from contextlib import closing, ExitStack
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config, fill_events
from oms.oms_files.execution_response import ExecutionResponseType as ResponseType
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import create_paper_exchange
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PaperEventType, PaperOrderStatus
from recovery.recovery_files import state_bridge as bridge, state_codec as codec
from recovery.recovery_files.durable_journal import DurableJournal, JournalStorageError, _canonical_payload
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.history_inspection import inspect_recovery_history, TailStatus
from recovery.recovery_files.paper_reconciliation import reconcile_paper_state, ComparisonStatus as Status
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_tests import test_history_inspection as h
from recovery.recovery_tests.test_recovery_coordinator import owner_snapshot, arguments


def codes(checks, status=None):
    return {v.code for v in checks if status is None or v.status is status}


class AuthoritativePaperEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a2-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory/"journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)
        self.values = runtime()
        self.values["paper_exchange"] = create_paper_exchange(SimulatedClock(1000), EventQueue(),
            {"BTC/USDT":self.values["execution_constraints"]},"shared-a2")
        self.reference = bridge.record_session_genesis(self.journal,session_id="shared-a2",genesis_id="genesis",
            **{name:self.values[name] for name in ("order_store","audit_trail","accounting_state","processed_fill_ids",
                "risk_session","fee_schedule","id_generator","local_time_guard")})

    def cycle(self,index,target,**changes):
        self.values,result = h.cycle(self.journal,self.reference,self.values,index,target,**changes)
        return result

    def inspect(self):
        return inspect_recovery_history(self.path,session_config(),verified_genesis=self.reference)

    def reconcile(self,inspection=None,paper=None):
        return reconcile_paper_state(inspection or self.inspect(),paper or self.values["paper_exchange"])

    def test_sufficient_complete_evidence_resolves_global_match_before_and_after_ack(self):
        for index,target in enumerate((1040,1070)):
            with self.subTest(target=target):
                self.cycle(index,target)
                report = self.reconcile()
                self.assertEqual(report.global_status,Status.MATCH)
                self.assertEqual(report.orders[0].status,Status.MATCH)
                self.assertEqual(report.last_confirmed_final_time_ms,target)
                self.assertEqual(report.paper_execution_session_id,"shared-a2")
                self.assertTrue(report.paper_execution_evidence_complete)
                self.assertEqual(report.orphan_order_ids,())
                self.assertNotIn("PAPER_FILL_HISTORY_NOT_PUBLIC",codes(report.checks))
                self.assertFalse(codes(report.checks,Status.UNRESOLVED))

    def test_partial_full_and_cancel_race_ledgers_match_verified_history(self):
        self.cycle(0,1070,events=fill_events())
        self.assertEqual(self.reconcile().global_status,Status.MATCH)
        self.cycle(1,1140,kill=True,events=fill_events(quantity=.6,at=1130))
        report = self.reconcile()
        self.assertEqual(report.global_status,Status.MATCH)
        self.assertEqual(report.orders[0].paper_order.status,PaperOrderStatus.FILLED)
        self.assertEqual([v.response.response_type for v in report.paper_responses],
                         [ResponseType.FILL_RECEIVED,ResponseType.ORDER_ACCEPTED,ResponseType.FILL_RECEIVED,ResponseType.CANCEL_REJECTED])
        self.assertTrue(all(v.status is Status.MATCH for v in report.paper_responses))
        self.assertEqual(self.values["accounting_state"].base_quantity,Decimal("1.0"))

    def test_confirmed_cancel_original_response_and_terminal_inventory_match(self):
        self.cycle(0,1070)
        self.cycle(1,1140,kill=True)
        report = self.reconcile()
        self.assertEqual(report.global_status,Status.MATCH)
        self.assertEqual(report.orders[0].paper_order.status,PaperOrderStatus.REMOVED)
        response = report.paper_responses[-1].response
        self.assertEqual(response.response_type,ResponseType.CANCEL_CONFIRMED)
        self.assertEqual(response.processed_at_ms,1130)
        self.assertIsNone(response.exchange_timestamp_ms)
        self.assertEqual(report.paper_responses[-1].durable_observations[0].processed_at_ms,5003)

    def test_session_none_or_legacy_different_labels_cannot_create_binding(self):
        self.cycle(0,1070)
        for session in (None,"different-execution"):
            with self.subTest(session=session):
                paper = PaperExchange(SimulatedClock(1000),EventQueue(),
                    amount_steps={"BTC/USDT":self.values["execution_constraints"].amount_step},
                    execution_session_id=session)
                order = self.values["order_store"].orders_by_client_id["r36-00000001"]
                paper.submit_place(order.client_order_id,order.symbol,order.side,order.price,order.original_quantity,40,70)
                paper.advance_to(1070)
                report = self.reconcile(paper=paper)
                self.assertEqual(report.global_status,Status.UNRESOLVED)
                self.assertIn("SESSION_BINDING_NOT_ATTESTED",codes(report.checks,Status.UNRESOLVED))
                self.assertEqual(report.session_id,"shared-a2")
                self.assertEqual(report.paper_execution_session_id,session)

    def test_client_id_prefix_is_not_used_for_session_binding(self):
        self.cycle(0,1070)
        report = self.reconcile()
        self.assertTrue(report.orders[0].client_order_id.startswith("r36-"))
        self.assertEqual(report.paper_execution_session_id,"shared-a2")
        self.assertIn("SESSION_ID_MATCH",codes(report.checks,Status.MATCH))

    def test_one_cancel_observation_cannot_cover_two_generated_responses(self):
        self.cycle(0,1070,events=fill_events())
        self.cycle(1,1140,kill=True,events=fill_events(quantity=.6,at=1130))
        paper = self.values["paper_exchange"]
        paper.event_queue.schedule(1140,PaperEventType.CANCEL_EFFECTIVE,"r36-00000001",1140)
        paper.advance_to(1140)  # actual duplicate rejection, outside reconciliation
        report = self.reconcile()
        self.assertEqual(len(report.paper_responses),5)
        self.assertTrue(all(v.status is Status.MATCH for v in report.paper_responses[:-1]))
        self.assertEqual(report.paper_responses[-1].durable_observations,())
        self.assertEqual(report.paper_responses[-1].status,Status.UNRESOLVED)
        self.assertEqual(report.global_status,Status.UNRESOLVED)

    def test_confirmed_cutoff_is_covered_feedback_not_later_tail_or_local_clock(self):
        self.cycle(0,1040)
        before = self.inspect().candidate
        self.cycle(1,1070,commit=False)
        inspection = self.inspect()
        self.assertEqual(inspection.candidate,before)
        self.assertEqual(inspection.candidate.last_confirmed_final_time_ms,1040)
        self.assertEqual(inspection.unresolved_evidence[0].final_time_ms,1070)
        report = self.reconcile(inspection)
        self.assertEqual(report.last_confirmed_final_time_ms,1040)
        self.assertEqual(report.historical_local_time_ms,5001)
        self.assertEqual(report.known_exchange_lower_bound_ms,1070)
        self.assertEqual(report.tail_status,TailStatus.FEEDBACK_OBSERVED)
        self.assertEqual(report.global_status,Status.UNRESOLVED)

    def test_v1_v2_cutoff_and_sqlite_records_remain_unchanged_by_inspection(self):
        for version in (1,2):
            with self.subTest(version=version):
                path = self.directory/f"v{version}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    values["paper_exchange"] = create_paper_exchange(SimulatedClock(1000),EventQueue(),
                        {"BTC/USDT":values["execution_constraints"]},"shared-a2")
                    reference = bridge.record_session_genesis(journal,session_id="shared-a2",genesis_id="genesis",
                        **{name:values[name] for name in ("order_store","audit_trail","accounting_state","processed_fill_ids",
                            "risk_session","fee_schedule","id_generator","local_time_guard")})
                    values,_ = h.cycle(journal,reference,values,0,1070,version=version)
                    before = journal.read_records()
                    inspection = inspect_recovery_history(path,session_config(),verified_genesis=reference)
                    self.assertEqual(inspection.candidate.last_confirmed_final_time_ms,1070)
                    self.assertEqual(journal.read_records(),before)
                    self.assertEqual(reconcile_paper_state(inspection,values["paper_exchange"]).global_status,Status.MATCH)
                    self.assertEqual(json.loads(before[-1].payload_json)["version"],version)

    def test_empty_feedback_cutoff_and_later_exchange_advance_are_significant(self):
        self.cycle(0,1070)
        result = self.cycle(1,1140)
        self.assertEqual(result.feedback_result.advance_result.execution_responses,())
        inspection = self.inspect()
        self.assertEqual(inspection.candidate.last_confirmed_final_time_ms,1140)
        self.assertEqual(self.reconcile(inspection).global_status,Status.MATCH)
        self.values["paper_exchange"].advance_to(1150)  # setup, never inside reconciliation
        report = self.reconcile(inspection)
        self.assertEqual(report.global_status,Status.UNRESOLVED)
        self.assertIn("EXCHANGE_ADVANCED_AFTER_FEEDBACK",codes(report.checks,Status.UNRESOLVED))

    def test_legacy_in_memory_snapshot_remains_accepted_without_fictitious_cutoff(self):
        self.cycle(0,1070)
        inspection = self.inspect()
        data = inspection.candidate.read_snapshot()
        data.pop("last_confirmed_final_time_ms")
        old = replace(inspection.candidate,snapshot_json=_canonical_payload(data),snapshot_sha256=codec.digest(data))
        self.assertIsNone(old.last_confirmed_final_time_ms)
        report = self.reconcile(replace(inspection,candidate=old))
        self.assertIsNone(report.last_confirmed_final_time_ms)
        self.assertEqual(report.global_status,Status.UNRESOLVED)
        self.assertIn("CONFIRMED_FEEDBACK_FINAL_TIME_NOT_IN_CANDIDATE",codes(report.checks,Status.UNRESOLVED))

    def test_invalid_cutoff_and_digest_changes_are_rejected(self):
        self.cycle(0,1070)
        candidate = self.inspect().candidate
        for value in (None,True,-1,"1070"):
            with self.subTest(value=value):
                data = candidate.read_snapshot()
                data["last_confirmed_final_time_ms"] = value
                with self.assertRaisesRegex(bridge.RecoveryStateError,"cutoff"):
                    replace(candidate,snapshot_json=_canonical_payload(data),snapshot_sha256=codec.digest(data))
        data = candidate.read_snapshot()
        data["last_confirmed_final_time_ms"] = 1071
        with self.assertRaisesRegex(bridge.RecoveryStateError,"digest"):
            replace(candidate,snapshot_json=_canonical_payload(data))

    def test_f02_real_fill_retained_without_sqlite_feedback_and_without_accounting(self):
        self.cycle(0,1040,events=fill_events())
        paper = self.values["paper_exchange"]
        original = paper._process_event
        failure = KeyboardInterrupt("real F02 after original response registration")
        def interrupt(event):
            result = original(event)
            if event.event_type is PaperEventType.MARKET_TRADE:
                raise failure
            return result
        with patch.object(paper,"_process_event",side_effect=interrupt),self.assertRaises(KeyboardInterrupt) as caught:
            self.cycle(1,1070,commit=False)
        self.assertIs(caught.exception,failure)
        original_fill = paper.execution_responses_snapshot()[0]
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM journal_records WHERE record_id='feedback-1'").fetchone()[0],0)
        inspection = self.inspect()
        before = owner_snapshot(self.values)
        report = self.reconcile(inspection)
        self.assertEqual(owner_snapshot(self.values),before)
        self.assertTrue(report.paper_failed)
        self.assertTrue(report.paper_execution_evidence_complete)
        evidence = report.paper_responses[0]
        self.assertIs(evidence.response,original_fill)
        self.assertEqual(evidence.response.fill_id,"paper:shared-a2:fill-00000001")
        self.assertEqual(evidence.durable_observations,())
        self.assertIn("PAPER_GENERATED_NOT_DURABLY_OBSERVED",codes(evidence.checks,Status.UNRESOLVED))
        self.assertNotIn("FILL_PAYLOAD_MISSING",codes(report.orders[0].checks))
        self.assertEqual(Decimal(report.orders[0].unexplained_paper_fill_quantity),Decimal(".4"))
        self.assertEqual(self.values["accounting_state"].base_quantity,Decimal("0"))
        self.assertEqual(report.global_status,Status.UNRESOLVED)

    def test_real_mutation_before_recording_is_explicitly_incomplete(self):
        self.cycle(0,1040,events=fill_events())
        paper = self.values["paper_exchange"]
        failure = KeyboardInterrupt("real state changed before fill-ID or response")
        with patch.object(paper,"_next_fill_id_value",side_effect=failure),self.assertRaises(KeyboardInterrupt):
            self.cycle(1,1070,commit=False)
        self.assertEqual(paper.get_order("r36-00000001").filled_quantity,.4)
        report = self.reconcile()
        self.assertTrue(report.paper_failed)
        self.assertFalse(report.paper_execution_evidence_complete)
        self.assertEqual(report.paper_responses,())
        self.assertIn("PAPER_RESPONSE_RECORDING_COMPLETE",codes(report.checks,Status.UNRESOLVED))
        self.assertIn("FILL_PAYLOAD_MISSING",codes(report.orders[0].checks,Status.UNRESOLVED))
        self.assertIn("PAPER_GENERATED_CUMULATIVE",codes(report.orders[0].checks,Status.UNRESOLVED))
        self.assertEqual(report.global_status,Status.UNRESOLVED)

    def test_append_before_marker_close_does_not_certify_completeness(self):
        self.cycle(0,1040,events=fill_events())
        paper = self.values["paper_exchange"]
        class InterruptedList(list):
            def append(self,value):
                super().append(value)
                raise KeyboardInterrupt("append completed but marker not closed")
        paper._execution_responses = InterruptedList()
        with self.assertRaises(KeyboardInterrupt):
            self.cycle(1,1070,commit=False)
        report = self.reconcile()
        self.assertFalse(report.paper_execution_evidence_complete)
        self.assertEqual(report.paper_responses[0].response.fill_quantity,.4)
        self.assertEqual(report.global_status,Status.UNRESOLVED)

    def test_journal_failure_after_advance_is_not_mislabelled_as_undelivered(self):
        self.cycle(0,1040,events=fill_events())
        failure = JournalStorageError("feedback COMMIT unavailable")
        append = self.journal.append
        def fail(**kwargs):
            if kwargs["event_type"]=="PAPER_FEEDBACK_OBSERVED":
                raise failure
            return append(**kwargs)
        with patch.object(self.journal,"append",side_effect=fail),self.assertRaises(JournalStorageError) as caught:
            self.cycle(1,1070,commit=False)
        self.assertIs(caught.exception,failure)
        report = self.reconcile()
        self.assertEqual(len(report.paper_responses),2)
        self.assertTrue(report.paper_execution_evidence_complete)
        self.assertTrue(report.paper_failed)
        self.assertTrue(all(not e.durable_observations for e in report.paper_responses))
        self.assertTrue(all("PAPER_GENERATED_NOT_DURABLY_OBSERVED" in codes(e.checks) for e in report.paper_responses))
        self.assertEqual(self.values["accounting_state"].base_quantity,Decimal("0"))
        self.assertFalse(any("undelivered" in f.name for f in fields(report)))

    def test_independent_sqlite_cross_check_preserves_all_nine_raw_response_fields(self):
        first = self.cycle(0,1070,events=fill_events())
        before = owner_snapshot(self.values)
        with closing(sqlite3.connect(self.path)) as connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM journal_records WHERE record_id='feedback-0'").fetchone()[0])
        raw = tuple(codec.response(v) for v in payload["execution_responses"])
        self.assertEqual(raw,first.feedback_result.advance_result.execution_responses)
        self.assertEqual(raw,self.values["paper_exchange"].execution_responses_snapshot())
        report = self.reconcile()
        self.assertEqual([_response(v.response) for v in report.paper_responses],payload["execution_responses"])
        self.assertTrue(all(len(_response(v.response))==9 for v in report.paper_responses))
        self.assertEqual(owner_snapshot(self.values),before)

    def test_global_fill_payload_and_ownership_conflicts_with_paper_are_rejected(self):
        self.cycle(0,1070,events=fill_events())
        paper = self.values["paper_exchange"]
        original = paper.execution_responses_snapshot()
        fill = original[0]
        for changes in (dict(fill_quantity=.5),dict(fill_price=90.),dict(client_order_id="other"),
                        dict(exchange_order_id="other-exchange"),dict(exchange_timestamp_ms=1051),dict(reason="changed")):
            with self.subTest(changes=changes),patch.object(paper,"execution_responses_snapshot",return_value=(replace(fill,**changes),)+original[1:]):
                with self.assertRaisesRegex(bridge.RecoveryStateError,"incompatible global fill"):
                    self.reconcile()

    def test_compatible_delivery_duplicates_match_one_generated_fill(self):
        first = self.cycle(0,1070,events=fill_events())
        fill = first.feedback_result.advance_result.execution_responses[0]
        paper = self.values["paper_exchange"]
        advance = paper.advance_to
        def duplicate(target):
            result = advance(target)  # actual empty Paper advance
            return replace(result,execution_responses=(fill,fill))
        with patch.object(paper,"advance_to",side_effect=duplicate):
            self.cycle(1,1140,commit=False)
        report = self.reconcile()
        generated = next(v for v in report.paper_responses if v.response.fill_id)
        self.assertEqual(len(generated.durable_observations),3)
        self.assertEqual(generated.status,Status.MATCH)
        self.assertEqual(Decimal(report.orders[0].durable_fill_quantity),Decimal(".4"))
        self.assertEqual(len([r for r in paper.execution_responses_snapshot() if r.fill_id]),1)
        self.assertEqual(self.values["accounting_state"].base_quantity,Decimal(".4"))

    def test_orphan_inventory_complete_including_terminal_with_no_adoption(self):
        self.cycle(0,1070)
        paper = self.values["paper_exchange"]
        paper.submit_place("orphan", "BTC/USDT","BID",90.,1.,40,70)
        paper.advance_to(1140)
        paper.submit_cancel("orphan",30,60)
        paper.advance_to(1200)
        before = owner_snapshot(self.values)
        report = self.reconcile()
        self.assertEqual(report.orphan_order_ids,("orphan",))
        orphan = next(o for o in report.orders if o.client_order_id=="orphan")
        self.assertEqual(orphan.paper_order.status,PaperOrderStatus.REMOVED)
        self.assertIsNone(orphan.historical_order)
        self.assertIn("PAPER_ORPHAN",codes(report.checks,Status.UNRESOLVED))
        self.assertIn("PAPER_ORDER_INVENTORY_COMPLETE",codes(report.checks,Status.MATCH))
        self.assertNotIn("orphan",self.values["order_store"].orders_by_client_id)
        self.assertEqual(owner_snapshot(self.values),before)

    def test_missing_durable_response_in_complete_paper_ledger_is_mismatch(self):
        self.cycle(0,1070)
        # Inject a contradictory public observation; the actual native Paper/journal remain real.
        with patch.object(self.values["paper_exchange"],"execution_responses_snapshot",return_value=()):
            report = self.reconcile()
        self.assertEqual(report.global_status,Status.MISMATCH)
        self.assertIn("DURABLE_RESPONSE_NOT_IN_PAPER",codes(report.checks,Status.MISMATCH))

    def test_exchange_regression_against_empty_confirmed_feedback_is_mismatch(self):
        self.cycle(0,1040)
        paper = create_paper_exchange(SimulatedClock(1000),EventQueue(),
            {"BTC/USDT":self.values["execution_constraints"]},"shared-a2")
        report = self.reconcile(paper=paper)
        self.assertEqual(report.last_confirmed_final_time_ms,1040)
        self.assertEqual(report.global_status,Status.MISMATCH)
        self.assertIn("EXCHANGE_CLOCK_LOWER_BOUND",codes(report.checks,Status.MISMATCH))

    def test_report_deep_immutability_and_native_response_references_are_safe(self):
        self.cycle(0,1070,events=fill_events())
        report = self.reconcile()
        def immutable(value):
            self.assertNotIsInstance(value,(dict,list,set,EventQueue))
            if is_dataclass(value):
                self.assertTrue(type(value).__dataclass_params__.frozen)
                for f in fields(value):
                    immutable(getattr(value,f.name))
            elif isinstance(value,tuple):
                for item in value:
                    immutable(item)
        immutable(report)
        with self.assertRaises(FrozenInstanceError):
            report.paper_responses[0].response.fill_price=0
        with self.assertRaises(FrozenInstanceError):
            report.paper_execution_evidence_complete=True

    def test_even_global_match_cannot_authorize_coordinator_and_preserves_owners(self):
        self.cycle(0,1070)
        report = self.reconcile()
        self.assertEqual(report.global_status,Status.MATCH)
        owner = RecoveryCoordinator()
        before = owner_snapshot(self.values)
        for value in (report,True,RecoveryState.RUNNING):
            with self.subTest(value=type(value).__name__),self.assertRaises(RecoveryGateError):
                owner.transition_to(value)
        with self.assertRaises(RecoveryGateError):
            owner.run_paper_step(**arguments(self.values))
        self.assertEqual(owner.state,RecoveryState.BOOT_SAFE)
        self.assertEqual(owner_snapshot(self.values),before)

    def test_no_routing_recording_advance_journal_io_or_owner_mutation(self):
        self.cycle(0,1040,events=fill_events())
        self.cycle(1,1070,commit=False)
        inspection = self.inspect()
        before = owner_snapshot(self.values)
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        paper = self.values["paper_exchange"]
        with ExitStack() as stack:
            for target,names in ((paper,("advance_to","submit_place","submit_cancel","invalidate_run",
                                       "_begin_execution_response","_record_execution_response")),
                                 (paper.event_queue,("schedule","pop_next")),
                                 (DurableJournal,("append","_read_checked")),
                                 (bridge,("apply_execution_response","apply_execution_result","restore_owners"))):
                for name in names:
                    stack.enter_context(patch.object(target,name,side_effect=AssertionError(f"forbidden {name}")))
            result = self.reconcile(inspection)
        self.assertEqual(result.global_status,Status.UNRESOLVED)
        self.assertEqual(owner_snapshot(self.values),before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),digest)
