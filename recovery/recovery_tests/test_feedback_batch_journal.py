"""Real feedback ingestion, independent SQLite readers and bounded crash probes."""

from contextlib import closing
from dataclasses import fields, replace
from decimal import Decimal
import inspect
import json
from pathlib import Path
from queue import Empty, Queue
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
from time import perf_counter_ns
import unittest
from unittest.mock import patch

from integration.integration_files import paper_feedback_cycle as feedback_module
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from integration.integration_tests.test_risk_paper_closed_loop import (
    carry, decision, fill_events, runtime, schedule, step,
)
from oms.oms_files.audit_trail import AuditEventType
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.event_queue import EVENT_PRIORITY
from paper_execution.paper_files.paper_exchange import AdvanceResult, PaperExchange
from paper_execution.paper_files.paper_models import PaperEventType, TopOfBookUpdate
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalConflictError, JournalStorageError, JournalValidationError,
)
from recovery.recovery_files.feedback_batch_journal import make_journal_before_apply_feedback
from recovery.recovery_files.prepared_batch_journal import make_journal_before_route
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateClosedError, RecoveryGateError, RecoveryState
from recovery.recovery_tests.test_recovery_coordinator import arguments, owner_snapshot, real_runtime
from recovery.recovery_tests.test_recovery_gate import CLOSED_PHASES, move_to


ROOT = Path(__file__).resolve().parents[2]


def feedback(values, target=1070, local=5001, **changes):
    supplied = {name: values[name] for name in (
        "paper_exchange", "local_time_guard", "order_store", "processed_fill_ids",
        "audit_trail", "accounting_state", "fee_schedule",
    )}
    supplied.update(target_exchange_ms=target, local_processed_at_ms=local)
    supplied.update(changes)
    return feedback_module.run_paper_feedback_cycle(**supplied)


def application_snapshot(values):
    # Assertion-only introspection; not a checkpoint or restore format.
    snapshot = owner_snapshot(values)
    return {key: value for key, value in snapshot.items() if key not in ("paper", "nested", "local_time")}


def decode_response(encoded):
    # Test-only round trip of a DTO, never applied to a recovered runtime.
    values = dict(encoded)
    values["response_type"] = ExecutionResponseType(values["response_type"])
    for name in ("fill_quantity", "fill_price"):
        value = values[name]
        if value is not None:
            values[name] = int(value["value"]) if value["type"] == "int" else float.fromhex(value["value"])
    return ExecutionResponse(**values)


class FeedbackBatchJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-r1e-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)
        self.coordinator = RecoveryCoordinator()

    def tearDown(self):
        self.assertIs(self.coordinator.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(self.coordinator.is_open)

    def hook(self, batch="feedback-1", cycle="observer-1", local=5001):
        return make_journal_before_apply_feedback(
            self.journal, session_id="session-1", feedback_batch_id=batch,
            observing_cycle_id=cycle, feedback_processed_at_ms=local,
        )

    def independent_records(self, path=None):
        with closing(sqlite3.connect((path or self.path).as_uri() + "?mode=ro", uri=True)) as reader:
            return reader.execute(
                "SELECT record_id, event_type, correlation_id, payload_json FROM journal_records ORDER BY sequence"
            ).fetchall()

    def prepared(self, multiple=False, fills=False):
        values = runtime("4", "600", "100") if multiple else runtime()
        if fills:
            schedule(values, fill_events(quantity=0.2, at=1050) + fill_events(quantity=0.3, at=1055))
        decision(values)
        return values

    def test_commit_visible_before_first_oms_and_accounting_on_both_real_paths(self):
        for closed_loop in (False, True):
            with self.subTest(closed_loop=closed_loop):
                values = runtime("4", "600", "100")
                if not closed_loop:
                    decision(values)
                batch = f"ordered-{closed_loop}"
                commit = self.hook(batch)
                calls, order = [], []
                real_oms = feedback_module.apply_execution_response_with_audit
                real_accounting = feedback_module.apply_execution_result

                def hook(result, local):
                    self.assertTrue(all(item.status is OrderStatus.PENDING_NEW
                                        for item in values["order_store"].active_orders("BTC/USDT")))
                    self.assertFalse(any(entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED
                                         for entry in values["audit_trail"].entries()))
                    record = commit(result, local)
                    self.assertFalse(self.journal._connection.in_transaction)
                    calls.append(result)
                    order.append("COMMIT")
                    return record

                def apply_oms(**kwargs):
                    rows = [row for row in self.independent_records() if row[0] == batch]
                    self.assertEqual(len(rows), 1)
                    payload = json.loads(rows[0][3])
                    self.assertEqual([decode_response(item) for item in payload["execution_responses"]],
                                     list(calls[0].execution_responses))
                    order.append("OMS")
                    return real_oms(**kwargs)

                def apply_accounting(*args):
                    order.append("ACCOUNTING")
                    return real_accounting(*args)

                with patch.object(feedback_module, "apply_execution_response_with_audit", side_effect=apply_oms), \
                        patch.object(feedback_module, "apply_execution_result", side_effect=apply_accounting):
                    result = step(values, before_apply_feedback=hook) if closed_loop else feedback(values, before_apply_feedback=hook)
                actual = result.feedback_result if closed_loop else result
                self.assertEqual(order, ["COMMIT", "OMS", "ACCOUNTING", "OMS", "ACCOUNTING"])
                self.assertEqual(len(calls), 1)
                self.assertIs(calls[0], actual.advance_result)
                record = next(row for row in self.journal.read_records() if row.record_id == batch)
                self.assertEqual((record.session_id, record.event_type, record.correlation_id, record.schema_version),
                                 ("session-1", "PAPER_FEEDBACK_OBSERVED", "observer-1", 1))

    def test_partial_multiple_fills_preserve_all_fields_order_and_raw_time(self):
        values = self.prepared(fills=True)
        result = feedback(values, before_apply_feedback=self.hook())
        payload = json.loads(self.journal.read_records()[0].payload_json)
        raw = result.advance_result.execution_responses
        self.assertEqual([item.response_type for item in raw],
                         [ExecutionResponseType.FILL_RECEIVED] * 2 + [ExecutionResponseType.ORDER_ACCEPTED])
        self.assertEqual([decode_response(item) for item in payload["execution_responses"]], list(raw))
        for encoded in payload["execution_responses"]:
            self.assertEqual(set(encoded), {field.name for field in fields(ExecutionResponse)})
        self.assertEqual([item.processed_at_ms for item in raw], [1050, 1055, 1070])
        self.assertTrue(all(item.processed_at_ms == 5001 for item in result.remapped_responses))
        self.assertEqual(payload["feedback_processed_at_ms"], 5001)
        self.assertEqual(result.accounting_state.base_quantity, Decimal("0.5"))
        self.assertEqual(len(result.processed_fill_ids), 2)
        self.assertIs(values["order_store"].active_orders("BTC/USDT")[0].status, OrderStatus.PARTIAL)

    def test_prior_cycle_responses_keep_observation_separate_from_audit_origin(self):
        values = runtime()
        values = carry(values, step(values, target=1000))
        schedule(values, fill_events())
        result = step(values, index=1, before_apply_feedback=self.hook(cycle="decision-1", local=5003))
        payload = json.loads(self.journal.read_records()[0].payload_json)
        self.assertEqual(payload["observing_cycle_id"], "decision-1")
        self.assertTrue(result.feedback_result.advance_result.execution_responses)
        receipts = [entry for entry in values["audit_trail"].entries()
                    if entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED]
        self.assertTrue(all(entry.decision_id == "decision-0" for entry in receipts))
        self.assertTrue(all("decision_id" not in item for item in payload["execution_responses"]))

    def test_real_cancel_confirmation_rejection_and_injected_order_rejection(self):
        values = runtime("4", "600", "100")
        values = carry(values, step(values))
        result = step(values, index=1, target=1140, kill=True,
                      before_apply_feedback=self.hook("cancel", "decision-1", 5003))
        raw = result.feedback_result.advance_result.execution_responses
        self.assertEqual([item.response_type for item in raw], [ExecutionResponseType.CANCEL_CONFIRMED] * 2)
        self.assertFalse(values["order_store"].active_orders("BTC/USDT"))
        values = self.prepared()
        real_advance = values["paper_exchange"].advance_to

        def rejected(target):
            # Paper has no native ORDER_REJECTED producer. Inject a valid DTO
            # into the returned real batch solely to exercise this contract.
            result = real_advance(target)
            response = replace(result.execution_responses[0], response_type=ExecutionResponseType.ORDER_REJECTED,
                               exchange_order_id=None, reason="synthetic rejection — contract probe")
            return replace(result, execution_responses=(response,))

        with patch.object(values["paper_exchange"], "advance_to", side_effect=rejected):
            result = feedback(values, before_apply_feedback=self.hook("reject"))
        self.assertIs(result.apply_results[0].order.status, OrderStatus.REJECTED)
        rows = self.journal.read_records()
        for row, responses in zip(rows, (raw, result.advance_result.execution_responses)):
            self.assertEqual([decode_response(item) for item in json.loads(row.payload_json)["execution_responses"]],
                             list(responses))
        values = runtime()
        values = carry(values, step(values))
        quantity = values["order_store"].active_orders("BTC/USDT")[0].original_quantity
        schedule(values, fill_events(quantity=quantity, at=1115))
        result = step(values, index=1, target=1140, kill=True,
                      before_apply_feedback=self.hook("cancel-reject", "decision-1", 5003))
        responses = result.feedback_result.advance_result.execution_responses
        self.assertEqual([item.response_type for item in responses],
                         [ExecutionResponseType.FILL_RECEIVED, ExecutionResponseType.CANCEL_REJECTED])
        self.assertEqual([decode_response(item) for item in json.loads(self.journal.read_records()[-1].payload_json)
                          ["execution_responses"]], list(responses))
        self.assertEqual(responses[-1].reason, "order_already_filled")

    def test_empty_batches_record_clock_and_processed_market_metadata(self):
        for with_events in (False, True):
            with self.subTest(with_events=with_events):
                values = runtime()
                if with_events:
                    schedule(values, fill_events())
                    top = TopOfBookUpdate("BTC/USDT", 99.0, 101.0, 1020)
                    values["paper_exchange"].event_queue.schedule(1020, PaperEventType.TOP_OF_BOOK_UPDATE,
                        None, 1000, top_of_book=top)
                result = feedback(values, before_apply_feedback=self.hook(str(with_events)))
                self.assertEqual(result.advance_result.execution_responses, ())
                payload = json.loads(self.journal.read_records()[-1].payload_json)
                self.assertEqual(payload["execution_responses"], [])
                self.assertEqual(payload["final_time_ms"], values["paper_exchange"].current_time_ms)
                events = result.advance_result.processed_events
                self.assertEqual(len(events), 3 if with_events else 0)
                for encoded, event in zip(payload["processed_event_metadata"], events):
                    self.assertEqual((encoded["scheduled_at_ms"], encoded["sequence_id"], encoded["priority"],
                                      encoded["event_type"], encoded["client_order_id"]),
                                     (event.scheduled_at_ms, event.sequence_id, EVENT_PRIORITY[event.event_type],
                                      event.event_type.value, event.client_order_id))
                    self.assertEqual(encoded["market_symbol"], "BTC/USDT")
                    self.assertEqual(encoded["market_exchange_timestamp_ms"], event.scheduled_at_ms)
                    self.assertEqual(encoded["trade_id"], None if event.trade is None else event.trade.trade_id)
                    self.assertNotIn("price", encoded)

    def test_f01_temporal_rejection_and_abort_before_advance_apply_no_feedback(self):
        values = self.prepared()
        values["local_time_guard"].accept(5001)
        before = owner_snapshot(values)
        with patch.object(values["paper_exchange"], "advance_to", wraps=values["paper_exchange"].advance_to) as advance:
            with self.assertRaises(ValueError):
                feedback(values, local=5000, before_apply_feedback=self.hook())
            advance.assert_not_called()
        self.assertEqual(owner_snapshot(values), before)
        failure = KeyboardInterrupt("before advance body")
        with patch.object(values["paper_exchange"], "advance_to", side_effect=failure):
            with self.assertRaises(KeyboardInterrupt) as caught:
                feedback(values, before_apply_feedback=self.hook())
        self.assertIs(caught.exception, failure)
        self.assertEqual(owner_snapshot(values), before)
        self.assertEqual(self.journal.read_records(), ())
        self.assertFalse(values["paper_exchange"].failed)

    def test_f02_failure_inside_real_advance_never_delivers_or_records_partial_batch(self):
        values = self.prepared()
        before = application_snapshot(values)
        paper = values["paper_exchange"]
        real_process = paper._process_event
        failure = SystemExit("after real Paper ACK mutation")

        def fail_inside(event):
            result = real_process(event)
            if event.event_type is PaperEventType.ORDER_ACK:
                raise failure
            return result

        with patch.object(paper, "_process_event", side_effect=fail_inside):
            with self.assertRaises(SystemExit) as caught:
                feedback(values, before_apply_feedback=self.hook())
        self.assertIs(caught.exception, failure)
        self.assertTrue(paper.failed)
        self.assertEqual(paper.current_time_ms, 1070)
        client_id = values["order_store"].active_orders("BTC/USDT")[0].client_order_id
        self.assertEqual(paper.get_order(client_id).acknowledged_at_ms, 1070)
        self.assertEqual(application_snapshot(values), before)
        self.assertEqual(self.journal.read_records(), ())

    def test_f03_real_journal_error_after_advance_has_zero_oms_accounting_application(self):
        values = self.prepared(fills=True)
        before = application_snapshot(values)
        self.journal._connection.execute("PRAGMA query_only=ON")
        commit, errors = self.hook(), []

        def hook(result, local):
            try:
                return commit(result, local)
            except BaseException as error:
                errors.append(error)
                raise

        with patch.object(feedback_module, "apply_execution_response_with_audit") as oms, \
                patch.object(feedback_module, "apply_execution_result") as accounting:
            with self.assertRaises(JournalStorageError) as caught:
                feedback(values, before_apply_feedback=hook)
        self.assertIs(caught.exception, errors[0])
        self.assertIsInstance(caught.exception.__cause__, sqlite3.Error)
        oms.assert_not_called()
        accounting.assert_not_called()
        self.assertEqual(application_snapshot(values), before)
        self.assertTrue(values["paper_exchange"].failed)
        self.assertEqual(values["paper_exchange"].current_time_ms, 1070)
        self.assertEqual(self.independent_records(), [])
        self.assertEqual(values["local_time_guard"].last_local_ms, 5001)

    def test_callback_errors_preserve_identity_and_invalidate_both_boundaries(self):
        for closed_loop in (False, True):
            for failure in (RuntimeError("callback"), KeyboardInterrupt("callback"), SystemExit("callback")):
                with self.subTest(closed_loop=closed_loop, failure=type(failure)):
                    values = runtime()
                    if not closed_loop:
                        decision(values)
                    before = application_snapshot(values) if not closed_loop else None

                    def hook(result, local):
                        raise failure

                    with patch.object(feedback_module, "apply_execution_response_with_audit") as oms, \
                            patch.object(feedback_module, "apply_execution_result") as accounting:
                        with self.assertRaises(type(failure)) as caught:
                            step(values, before_apply_feedback=hook) if closed_loop else feedback(values, before_apply_feedback=hook)
                    self.assertIs(caught.exception, failure)
                    oms.assert_not_called()
                    accounting.assert_not_called()
                    self.assertTrue(values["paper_exchange"].failed)
                    if before is not None:
                        self.assertEqual(application_snapshot(values), before)

    def test_f05_oms_and_accounting_interruptions_leave_durable_batch_and_partial_owners(self):
        for boundary in ("OMS", "Accounting"):
            with self.subTest(boundary=boundary):
                values = self.prepared(fills=True)
                original_accounting = values["accounting_state"]
                original_ids = values["processed_fill_ids"]
                failure = RuntimeError(boundary)
                calls, prior_accounting = [], []
                real_oms = feedback_module.apply_execution_response_with_audit
                real_accounting = feedback_module.apply_execution_result

                def apply_oms(**kwargs):
                    result = real_oms(**kwargs)
                    if boundary == "OMS":
                        raise failure
                    return result

                def apply_accounting(*args):
                    calls.append(args[1])
                    prior_accounting.append(args[0])
                    if len(calls) == 2:
                        raise failure
                    return real_accounting(*args)

                with patch.object(feedback_module, "apply_execution_response_with_audit", side_effect=apply_oms), \
                        patch.object(feedback_module, "apply_execution_result", side_effect=apply_accounting):
                    with self.assertRaises(RuntimeError) as caught:
                        feedback(values, before_apply_feedback=self.hook(boundary))
                self.assertIs(caught.exception, failure)
                self.assertTrue(values["paper_exchange"].failed)
                self.assertIs(values["accounting_state"], original_accounting)
                self.assertIs(values["processed_fill_ids"], original_ids)
                self.assertEqual(len(json.loads(self.journal.read_records()[-1].payload_json)["execution_responses"]), 3)
                order = values["order_store"].active_orders("BTC/USDT")[0]
                self.assertEqual(order.filled_quantity, 0.2 if boundary == "OMS" else 0.5)
                if boundary == "OMS":
                    self.assertEqual(calls, [])
                else:
                    self.assertEqual(prior_accounting[-1].base_quantity, Decimal("0.2"))
                    self.assertEqual(len(calls[-1].processed_fill_ids), 2)

    def test_f06_real_failed_commit_and_lost_ack_never_apply_or_retry(self):
        for lost_ack in (False, True):
            with self.subTest(lost_ack=lost_ack):
                path = self.directory / f"commit-{lost_ack}.sqlite3"
                with DurableJournal(path) as journal:
                    failure = sqlite3.OperationalError("injected lost COMMIT acknowledgment")
                    if lost_ack:
                        class CommitOutcomeConnection(sqlite3.Connection):
                            def execute(connection, sql, *args):
                                result = super().execute(sql, *args)
                                if sql == "COMMIT":
                                    raise failure
                                return result

                        journal._connection.close()
                        journal._connection = sqlite3.connect(path, isolation_level=None, factory=CommitOutcomeConnection)
                        journal._connection.execute("PRAGMA journal_mode=DELETE")
                        journal._connection.execute("PRAGMA synchronous=EXTRA")
                    else:
                        journal._connection.set_authorizer(lambda action, first, *_:
                            sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT"
                            else sqlite3.SQLITE_OK)
                    statements = []
                    journal._connection.set_trace_callback(statements.append)
                    hook = make_journal_before_apply_feedback(journal, session_id="s", feedback_batch_id="stable-f06",
                        observing_cycle_id="o", feedback_processed_at_ms=5001)
                    values = self.prepared(fills=True)
                    before = application_snapshot(values)
                    with self.assertRaises(JournalStorageError) as caught:
                        feedback(values, before_apply_feedback=hook)
                    if lost_ack:
                        self.assertIs(caught.exception.__cause__, failure)
                        self.assertEqual(statements.count("COMMIT"), 1)
                    self.assertEqual(sum(item.startswith("INSERT INTO journal_records") for item in statements), 1)
                    self.assertTrue(values["paper_exchange"].failed)
                    self.assertEqual(application_snapshot(values), before)
                    self.assertIsNone(journal._connection)
                with DurableJournal(path) as reopened:
                    records = reopened.read_records()
                    self.assertEqual(len(records), 1 if lost_ack else 0)
                    if records:
                        self.assertEqual(records[0].record_id, "stable-f06")

    def test_duplicate_batch_rejected_but_fill_identity_is_not_global_journal_dedup(self):
        result = feedback(self.prepared(fills=True), before_apply_feedback=self.hook())
        records = self.journal.read_records()
        with self.assertRaises(JournalConflictError):
            self.hook()(result.advance_result, 5001)
        self.assertEqual(self.journal.read_records(), records)
        values = self.prepared(fills=True)
        before = application_snapshot(values)
        with self.assertRaises(JournalConflictError):
            feedback(values, before_apply_feedback=self.hook())
        self.assertEqual(application_snapshot(values), before)
        self.assertTrue(values["paper_exchange"].failed)
        self.assertEqual(self.journal.read_records(), records)
        fill = result.advance_result.execution_responses[0]
        changed = replace(fill, fill_quantity=0.1)
        self.hook("other-batch")(AdvanceResult(1070, (), (fill, changed)), 5001)
        responses = json.loads(self.journal.read_records()[-1].payload_json)["execution_responses"]
        self.assertEqual(responses[0]["fill_id"], responses[1]["fill_id"])
        self.assertNotEqual(responses[0]["fill_quantity"], responses[1]["fill_quantity"])
        # Evidence is retained for future conflict checks, not accepted as
        # permission to replay. No second OMS dedup implementation exists here.

    def test_exact_numeric_response_round_trip_with_large_integers_and_floats(self):
        for number in (2**53 + 1, 0.1, float.fromhex("0x1.0000000000001p+0")):
            with self.subTest(number=number):
                response = ExecutionResponse(ExecutionResponseType.FILL_RECEIVED, "client", "exchange", 2**53 + 7,
                    exchange_timestamp_ms=2**53 + 5, fill_id="fill", fill_quantity=number, fill_price=number)
                self.hook(str(number))(AdvanceResult(2**53 + 9, (), (response,)), 5001)
                payload = json.loads(self.journal.read_records()[-1].payload_json)
                restored = decode_response(payload["execution_responses"][0])
                self.assertEqual(restored, response)
                self.assertIs(type(restored.fill_quantity), type(number))
                self.assertEqual(payload["final_time_ms"], 2**53 + 9)

    def test_validation_rejects_metadata_and_malformed_batch_without_append(self):
        base = dict(session_id="s", feedback_batch_id="b", observing_cycle_id="o", feedback_processed_at_ms=5001)
        for changes in ({"session_id": ""}, {"feedback_batch_id": "\x00"}, {"observing_cycle_id": True},
                        {"feedback_processed_at_ms": -1}, {"feedback_processed_at_ms": True}):
            with self.subTest(changes=changes):
                with self.assertRaises(JournalValidationError):
                    make_journal_before_apply_feedback(self.journal, **dict(base, **changes))
        with self.assertRaises(JournalValidationError):
            make_journal_before_apply_feedback(object(), **base)
        for result, local in ((object(), 5001), (AdvanceResult(1070, (), ()), 5002),
                              (AdvanceResult(True, (), ()), 5001), (AdvanceResult(1070, [], ()), 5001),
                              (AdvanceResult(1070, (object(),), ()), 5001), (AdvanceResult(1070, (), []), 5001),
                              (AdvanceResult(1070, (), (object(),)), 5001)):
            with self.subTest(result=result, local=local):
                with self.assertRaises(JournalValidationError):
                    self.hook()(result, local)
        self.assertEqual(self.journal.read_records(), ())

    def test_none_and_omitted_callbacks_preserve_real_legacy_and_risk_results(self):
        for closed_loop in (False, True):
            for enabled in (False, True):
                with self.subTest(closed_loop=closed_loop, risk_enabled=enabled):
                    omitted, explicit = runtime(), runtime()
                    for values in (omitted, explicit):
                        if not enabled:
                            values.update(risk_session=None, risk_control=None)
                        schedule(values, fill_events())
                        if not closed_loop:
                            decision(values)
                    call = step if closed_loop else feedback
                    expected = call(omitted)
                    actual = call(explicit, before_apply_feedback=None)
                    self.assertEqual(actual, expected)
                    self.assertEqual(owner_snapshot(explicit), owner_snapshot(omitted))

    def test_real_legacy_and_risk_paths_commit_intent_then_feedback_without_opening_gate(self):
        for enabled in (False, True):
            with self.subTest(risk_enabled=enabled):
                values = runtime()
                if not enabled:
                    values.update(risk_session=None, risk_control=None)
                before_route = make_journal_before_route(self.journal, session_id="session-1",
                    batch_id=f"intent-{enabled}", decision_id="decision-0", decision_processed_at_ms=5000)
                result = step(values, before_route=before_route,
                              before_apply_feedback=self.hook(f"observed-{enabled}", "decision-0"))
                records = self.journal.read_records()[-2:]
                self.assertEqual([item.event_type for item in records],
                                 ["OMS_PREPARED_BATCH", "PAPER_FEEDBACK_OBSERVED"])
                if enabled:
                    self.assertIs(result.next_risk_session.latch, result.decision_result.risk_result.risk_decision.next_latch)
                else:
                    self.assertIsNone(result.next_risk_session)
                self.assertIs(values["order_store"].active_orders("BTC/USDT")[0].status, OrderStatus.OPEN)
                self.assertEqual(self.coordinator.state, RecoveryState.BOOT_SAFE)

    def test_original_advance_and_response_errors_are_preserved_with_hook(self):
        values = self.prepared()
        failure = ValueError("advance preflight")
        with patch.object(values["paper_exchange"], "advance_to", side_effect=failure):
            with self.assertRaises(ValueError) as caught:
                feedback(values, before_apply_feedback=self.hook())
        self.assertIs(caught.exception, failure)
        self.assertEqual(self.journal.read_records(), ())
        failure = RuntimeError("response application")
        with patch.object(feedback_module, "apply_execution_response_with_audit", side_effect=failure):
            with self.assertRaises(RuntimeError) as caught:
                feedback(values, before_apply_feedback=self.hook())
        self.assertIs(caught.exception, failure)
        self.assertTrue(values["paper_exchange"].failed)
        self.assertEqual(len(self.journal.read_records()), 1)

    def test_gate_rejects_feedback_callback_and_remains_closed_for_ordinary_calls(self):
        for phase in CLOSED_PHASES:
            with self.subTest(phase=phase):
                owner = move_to(RecoveryCoordinator(), phase)
                values = real_runtime("cancel_pending")
                before = owner_snapshot(values)
                for callback in (None, self.hook(phase.value), True):
                    with self.subTest(callback=callback):
                        with self.assertRaisesRegex(TypeError, "before_apply_feedback"):
                            owner.run_paper_step(**arguments(values), before_apply_feedback=callback)
                with self.assertRaises(RecoveryGateClosedError):
                    owner.run_paper_step(**arguments(values))
                with self.assertRaises(RecoveryGateError):
                    owner.transition_to(RecoveryState.RUNNING)
                self.assertIs(owner.state, phase)
                self.assertFalse(owner.is_open)
                self.assertEqual(owner_snapshot(values), before)
        self.assertEqual(self.journal.read_records(), ())

    def test_feedback_hook_is_optional_final_parameter_on_both_integration_boundaries(self):
        for function in (feedback_module.run_paper_feedback_cycle, run_paper_closed_loop_step):
            with self.subTest(function=function.__name__):
                parameters = inspect.signature(function).parameters
                names = tuple(parameters)
                # Preserve all legacy and Clock parameters; only the closed loop adds Health.
                if function is run_paper_closed_loop_step:
                    self.assertEqual(names[-1], "health_inputs")
                    self.assertIs(parameters["health_inputs"].kind, inspect.Parameter.KEYWORD_ONLY)
                    self.assertIs(parameters["health_inputs"].default, None)
                    names = names[:-1]
                self.assertEqual(names[-1], "feedback_clock")
                self.assertIs(parameters["feedback_clock"].kind, inspect.Parameter.KEYWORD_ONLY)
                self.assertIs(parameters["feedback_clock"].default, None)
                self.assertEqual(names[-2], "before_apply_feedback")
                self.assertIs(parameters["before_apply_feedback"].default, None)

    def test_payload_size_and_mean_commit_cost_are_informative_only(self):
        measurements = {}
        for kind in ("idle", "market-only", "two-acks", "two-fills-and-ack"):
            samples, sizes = [], []
            for index in range(5):
                values = runtime("4", "600", "100") if kind == "two-acks" else runtime()
                if kind in ("market-only", "two-fills-and-ack"):
                    schedule(values, fill_events(quantity=0.2, at=1050) + fill_events(quantity=0.3, at=1055))
                if kind in ("two-acks", "two-fills-and-ack"):
                    decision(values)
                commit = self.hook(f"measure-{kind}-{index}")

                def timed(result, local):
                    start = perf_counter_ns()
                    record = commit(result, local)
                    samples.append((perf_counter_ns() - start) / 1_000_000)
                    sizes.append(len(record.payload_json.encode("utf-8")))

                feedback(values, before_apply_feedback=timed)
            self.assertEqual(len(samples), 5)
            measurements[kind] = dict(payload_bytes=sizes, mean_callback_commit_ms=round(sum(samples) / len(samples), 3))
        print("FEEDBACK_PAYLOAD_MEASUREMENTS " + json.dumps(measurements, sort_keys=True), flush=True)

    def test_f04_process_killed_after_commit_before_first_application(self):
        path = self.directory / "process.sqlite3"
        script = """
import sys
from integration.integration_tests.test_risk_paper_closed_loop import runtime, schedule, fill_events, step
from oms.oms_files.audit_trail import AuditEventType
from oms.oms_files.order_models import OrderStatus
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.feedback_batch_journal import make_journal_before_apply_feedback
values = runtime()
schedule(values, fill_events())
journal = DurableJournal(sys.argv[1])
commit = make_journal_before_apply_feedback(journal, session_id='s', feedback_batch_id='stable-f04',
    observing_cycle_id='decision-0', feedback_processed_at_ms=5001)
def hook(result, local):
    record = commit(result, local)
    assert not journal._connection.in_transaction
    assert len(result.execution_responses) == 2
    order = values['order_store'].active_orders('BTC/USDT')[0]
    assert order.status is OrderStatus.PENDING_NEW and order.filled_quantity == 0
    assert values['paper_exchange'].get_order(order.client_order_id).filled_quantity == .4
    assert not any(entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED for entry in values['audit_trail'].entries())
    assert values['accounting_state'].base_quantity == 0 and not values['processed_fill_ids']
    print('COMMITTED_UNAPPLIED', flush=True)
    sys.stdin.readline()
step(values, before_apply_feedback=hook)
print('APPLICATION_COMPLETED', flush=True)
"""
        process = subprocess.Popen([sys.executable, "-B", "-c", script, str(path)], cwd=ROOT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        messages = Queue()
        reader = Thread(target=lambda: messages.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            try:
                message = messages.get(timeout=30)
            except Empty:
                self.fail("child did not reach COMMIT-before-APPLICATION boundary")
            self.assertEqual(message.strip(), "COMMITTED_UNAPPLIED")
            self.assertIsNone(process.poll())
            rows = self.independent_records(path)
            self.assertEqual(len(rows), 1)
            payload = json.loads(rows[0][3])
            self.assertEqual([item["response_type"] for item in payload["execution_responses"]],
                             ["FILL_RECEIVED", "ORDER_ACCEPTED"])
            process.kill()
            stdout, stderr = process.communicate(timeout=30)
            self.assertNotEqual(process.returncode, 0)
            self.assertNotIn("APPLICATION_COMPLETED", stdout)
            self.assertEqual(stderr, "")
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=30)
            reader.join(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
        with DurableJournal(path) as reopened:
            record = reopened.read_records()[0]
            self.assertEqual(record.record_id, "stable-f04")
            self.assertEqual(record.event_type, "PAPER_FEEDBACK_OBSERVED")
            self.assertEqual(json.loads(record.payload_json), payload)
