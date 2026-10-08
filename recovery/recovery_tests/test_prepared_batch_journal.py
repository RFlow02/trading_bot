"""Real Integration/Paper, committed SQLite visibility and process interruption."""

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
from queue import Queue, Empty
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from integration.integration_files import paper_decision_cycle as decision_module, risk_gate
from integration.integration_tests.test_risk_paper_closed_loop import (
    carry, decision, runtime, step,
)
from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.command_preparer import ClientOrderIdGenerator, prepare_place_command
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalConflictError, JournalStorageError, JournalValidationError,
)
from recovery.recovery_files.prepared_batch_journal import make_journal_before_route
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateClosedError, RecoveryGateError, RecoveryState
from recovery.recovery_tests.test_recovery_coordinator import arguments, owner_snapshot, real_runtime
from recovery.recovery_tests.test_recovery_gate import CLOSED_PHASES, move_to
from risk.risk_files.risk_models import (
    ControlInputs, LatchPhase, RiskAction, RiskDecision, RiskLatch, RuleResult, RuleStatus,
)


ROOT = Path(__file__).resolve().parents[2]


def decode_number(encoded):
    return int(encoded["value"]) if encoded["type"] == "int" else float.fromhex(encoded["value"])


def decode_order(encoded):
    values = dict(encoded)
    for name in ("price", "original_quantity", "filled_quantity"):
        values[name] = decode_number(values[name])
    values["status"] = OrderStatus(values["status"])
    return OrderState(**values)


def decode_risk(encoded):
    # Test-only DTO reconstruction, never restoration of a live runtime.
    values = dict(encoded)
    values["action"] = RiskAction[values["action"]]
    values["blocked_sides"] = frozenset(values["blocked_sides"])
    values["reason_codes"] = tuple(values["reason_codes"])
    values["unavailable_signals"] = tuple(values["unavailable_signals"])
    evaluation = []
    for encoded_rule in values["evaluation"]:
        rule = dict(encoded_rule)
        rule.update(status=RuleStatus(rule["status"]), action=RiskAction[rule["action"]],
                    blocked_sides=frozenset(rule["blocked_sides"]), unavailable_causes=tuple(rule["unavailable_causes"]))
        evaluation.append(RuleResult(**rule))
    values["evaluation"] = tuple(evaluation)
    latch = dict(values["next_latch"])
    latch.update(phase=LatchPhase(latch["phase"]), trigger_codes=tuple(latch["trigger_codes"]))
    values["next_latch"] = RiskLatch(**latch)
    return RiskDecision(**values)


class ObservedPaperExchange(PaperExchange):
    """Actual Paper implementation; observe or interrupt at submission boundaries."""

    def __init__(self):
        super().__init__(SimulatedClock(1000), EventQueue(), amount_steps={"BTC/USDT": 0.1}, execution_session_id="r36")
        self.submissions = []
        self.observe = lambda kind, client_id: None
        self.fail_at = None
        self.failure = None

    def before_submission(self, kind, client_id):
        self.observe(kind, client_id)
        self.submissions.append((kind, client_id))
        if self.fail_at == len(self.submissions):
            raise self.failure

    def submit_place(self, *args, **kwargs):
        self.before_submission("PLACE", kwargs["client_order_id"])
        return super().submit_place(*args, **kwargs)

    def submit_cancel(self, *args, **kwargs):
        self.before_submission("CANCEL", kwargs["client_order_id"])
        return super().submit_cancel(*args, **kwargs)


class PreparedBatchJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-r1d-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)
        self.coordinator = RecoveryCoordinator()

    def tearDown(self):
        self.assertIs(self.coordinator.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(self.coordinator.is_open)

    def values(self, multiple=True):
        values = runtime("4", "600", "100") if multiple else runtime()
        values["paper_exchange"] = ObservedPaperExchange()
        return values

    def hook(self, kind="decision", batch_id="batch-1", timestamp=5000, decision_id=None):
        return make_journal_before_route(
            self.journal, session_id="session-1", batch_id=batch_id,
            decision_id=decision_id or ("decision-5000" if kind == "decision" else "decision-0"),
            decision_processed_at_ms=timestamp,
        )

    def independent_records(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as reader:
            return reader.execute("SELECT record_id, payload_json FROM journal_records ORDER BY sequence").fetchall()

    def call(self, kind, values, **changes):
        return decision(values, **changes) if kind == "decision" else step(values, **changes)

    def cycle_result(self, kind, result):
        return result if kind == "decision" else result.decision_result

    def test_complete_batch_committed_and_independently_visible_before_first_route(self):
        for kind in ("decision", "closed_loop"):
            with self.subTest(boundary=kind):
                values = self.values()
                paper = values["paper_exchange"]
                batch_id = f"batch-{kind}"
                commit = self.hook(kind, batch_id)
                calls, order = [], []

                def before_route(batch, risk_result):
                    calls.append((batch, risk_result))
                    record = commit(batch, risk_result)
                    self.assertFalse(self.journal._connection.in_transaction)
                    order.append("COMMIT")
                    return record

                def observe(command_type, client_id):
                    rows = self.independent_records()
                    payload = json.loads(next(payload for identifier, payload in rows if identifier == batch_id))
                    self.assertEqual(len(payload["commands"]), 2)
                    self.assertEqual([item["order"]["client_order_id"] for item in payload["commands"]],
                                     [item.order.client_order_id for item in calls[0][0]])
                    order.append("ROUTE")

                paper.observe = observe
                result = self.call(kind, values, before_route=before_route)
                cycle = self.cycle_result(kind, result)
                self.assertEqual(order, ["COMMIT", "ROUTE", "ROUTE"])
                self.assertEqual(len(calls), 1)
                self.assertIs(calls[0][0], cycle.oms_result.prepared_commands)
                self.assertIs(calls[0][1], cycle.risk_result)
                self.assertEqual(len(cycle.routed_orders), 2)
                record = next(row for row in self.journal.read_records() if row.record_id == batch_id)
                self.assertEqual((record.session_id, record.event_type, record.correlation_id),
                                 ("session-1", "OMS_PREPARED_BATCH", cycle.risk_result.decision_id))
                payload = json.loads(record.payload_json)
                self.assertEqual(payload["batch_id"], batch_id)
                self.assertEqual(payload["decision_processed_at_ms"], 5000)
                self.assertEqual(decode_risk(payload["risk"]["decision"]), cycle.risk_result.risk_decision)
                for encoded, prepared in zip(payload["commands"], cycle.oms_result.prepared_commands):
                    self.assertEqual(decode_order(encoded["order"]), prepared.order)
                    self.assertEqual(encoded["command_type"], prepared.command.command_type.value)
                if kind == "closed_loop":
                    self.assertEqual(decode_risk(payload["risk"]["decision"]).next_latch, result.next_risk_session.latch)

    def test_cancel_batch_persists_original_and_latest_order_and_next_latch(self):
        values = self.values()
        values = carry(values, step(values))
        paper = values["paper_exchange"]
        paper.submissions.clear()
        seen = []
        commit = self.hook("closed_loop", decision_id="decision-1", timestamp=5002)

        def before_route(batch, risk_result):
            seen.append(batch)
            return commit(batch, risk_result)

        def observe(kind, client_id):
            payload = json.loads(self.independent_records()[0][1])
            self.assertEqual([item["command_type"] for item in payload["commands"]], ["CANCEL", "CANCEL"])
            self.assertEqual(payload["risk"]["decision"]["action"], "HARD_STOP")
            self.assertTrue(all(item["order"]["cancel_pending"] for item in payload["commands"]))

        paper.observe = observe
        result = step(values, index=1, target=1130, kill=True, before_route=before_route)
        self.assertEqual(len(seen), 1)
        self.assertEqual([kind for kind, _ in paper.submissions], ["CANCEL", "CANCEL"])
        payload = json.loads(self.journal.read_records()[0].payload_json)
        self.assertEqual(decode_risk(payload["risk"]["decision"]), result.decision_result.risk_result.risk_decision)
        for encoded, prepared in zip(payload["commands"], seen[0]):
            self.assertEqual(decode_order(encoded["actual_order"]), prepared.command.actual_order)
            self.assertEqual(decode_order(encoded["order"]), prepared.order)
            self.assertFalse(encoded["actual_order"]["cancel_pending"])
            self.assertTrue(encoded["order"]["cancel_pending"])

    def test_empty_batch_records_real_risk_decision_once(self):
        values = self.values()
        values["risk_control"] = ControlInputs(True)
        calls = []
        commit = self.hook()

        def before_route(batch, risk_result):
            calls.append(batch)
            return commit(batch, risk_result)

        result = decision(values, before_route=before_route)
        self.assertEqual(calls, [()])
        self.assertEqual(result.oms_result.prepared_commands, ())
        self.assertEqual(values["paper_exchange"].submissions, [])
        payload = json.loads(self.journal.read_records()[0].payload_json)
        self.assertEqual(payload["commands"], [])
        self.assertEqual(decode_risk(payload["risk"]["decision"]), result.risk_result.risk_decision)
        self.assertIs(result.risk_result.risk_decision.action, RiskAction.HARD_STOP)

    def test_real_journal_storage_failure_prevents_every_route_and_feedback(self):
        for kind in ("decision", "closed_loop"):
            with self.subTest(boundary=kind):
                # A separate real journal is needed because storage faults close it.
                path = self.directory / f"failure-{kind}.sqlite3"
                journal = DurableJournal(path)
                self.addCleanup(journal.close)
                journal._connection.execute("PRAGMA query_only = ON")
                values = self.values()
                paper = values["paper_exchange"]
                initial_risk = values["risk_session"]
                hook = make_journal_before_route(journal, session_id="session-1", batch_id="batch",
                    decision_id="decision-5000" if kind == "decision" else "decision-0", decision_processed_at_ms=5000)
                with self.assertRaises(JournalStorageError):
                    self.call(kind, values, before_route=hook)
                self.assertEqual(paper.submissions, [])
                self.assertIsNone(paper.event_queue.peek_next())
                self.assertEqual(paper.current_time_ms, 1000)
                self.assertTrue(paper.failed)
                self.assertEqual(values["id_generator"].next_sequence, 3)
                self.assertTrue(all(order.status is OrderStatus.PENDING_NEW
                                    for order in values["order_store"].active_orders("BTC/USDT")))
                self.assertEqual(len(values["order_store"].active_orders("BTC/USDT")), 2)
                self.assertTrue(values["audit_trail"].entries())
                self.assertIs(values["risk_session"], initial_risk)
                with DurableJournal(path) as reopened:
                    self.assertEqual(reopened.read_records(), ())
                sequence = values["id_generator"].next_sequence
                with self.assertRaisesRegex(RuntimeError, "run is invalid"):
                    self.call(kind, values, before_route=hook)
                self.assertEqual(values["id_generator"].next_sequence, sequence)

    def test_hook_exceptions_and_interrupts_propagate_original_and_fail_stop(self):
        for original in (RuntimeError("intent unavailable"), KeyboardInterrupt("interrupted"), SystemExit(9)):
            with self.subTest(error=type(original).__name__):
                values = self.values()
                calls = []

                def fail(batch, risk_result):
                    calls.append(batch)
                    raise original

                with self.assertRaises(type(original)) as caught:
                    decision(values, before_route=fail)
                self.assertIs(caught.exception, original)
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(calls[0]), 2)
                self.assertTrue(values["paper_exchange"].failed)
                self.assertEqual(values["paper_exchange"].submissions, [])
                self.assertEqual(self.journal.read_records(), ())

    def test_duplicate_batch_identity_refused_without_routing_or_replacement_id(self):
        first = self.values()
        decision(first, before_route=self.hook())
        confirmed = self.journal.read_records()
        for multiple in (True, False):
            with self.subTest(identical_content=multiple):
                values = self.values(multiple)
                with self.assertRaises(JournalConflictError):
                    decision(values, before_route=self.hook())
                self.assertEqual(values["paper_exchange"].submissions, [])
                self.assertTrue(values["paper_exchange"].failed)
                self.assertEqual(values["id_generator"].next_sequence, 3 if multiple else 2)
                self.assertEqual(self.journal.read_records(), confirmed)

    def test_routing_partial_failure_keeps_complete_intent_without_fictitious_outcome(self):
        values = self.values()
        paper = values["paper_exchange"]
        original = RuntimeError("second submission failed")
        paper.fail_at, paper.failure = 2, original
        with self.assertRaises(RuntimeError) as caught:
            decision(values, before_route=self.hook())
        self.assertIs(caught.exception, original)
        record = self.journal.read_records()[0]
        payload = json.loads(record.payload_json)
        self.assertEqual(len(payload["commands"]), 2)
        client_ids = [item["order"]["client_order_id"] for item in payload["commands"]]
        self.assertIsNotNone(paper.get_order(client_ids[0]))
        self.assertIsNone(paper.get_order(client_ids[1]))
        self.assertTrue(paper.failed)
        self.assertEqual(len(paper.submissions), 2)
        self.assertEqual(len(self.journal.read_records()), 1)
        self.assertEqual(set(payload), {"payload_version", "session_id", "batch_id", "decision_id",
                                       "decision_processed_at_ms", "commands", "risk"})
        self.assertTrue(all(item["order"]["status"] == "PENDING_NEW" for item in payload["commands"]))
        self.assertEqual(self.journal.read_records()[0], record)

    def test_confirmed_intent_can_remain_unrouted_when_callback_exits_after_commit(self):
        values = self.values()
        commit = self.hook()
        original = RuntimeError("caller stopped after commit")

        def stop_after_commit(batch, risk_result):
            commit(batch, risk_result)
            raise original

        with self.assertRaises(RuntimeError) as caught:
            decision(values, before_route=stop_after_commit)
        self.assertIs(caught.exception, original)
        self.assertEqual(len(self.journal.read_records()), 1)
        self.assertEqual(values["paper_exchange"].submissions, [])
        self.assertTrue(values["paper_exchange"].failed)

    def test_none_hook_preserves_real_legacy_results_and_every_owner(self):
        for kind in ("decision", "closed_loop"):
            for risk_enabled in (True, False):
                with self.subTest(boundary=kind, risk_enabled=risk_enabled):
                    first, second = runtime("4", "600", "100"), runtime("4", "600", "100")
                    if not risk_enabled:
                        for values in (first, second):
                            values["risk_session"] = None
                            values["risk_control"] = None
                    legacy = self.call(kind, first)
                    explicit = self.call(kind, second, before_route=None)
                    self.assertEqual(legacy, explicit)
                    self.assertEqual(owner_snapshot(first), owner_snapshot(second))
        self.assertEqual(self.journal.read_records(), ())

    def test_none_hook_preserves_original_exception_identity_and_boundaries(self):
        for kind in ("decision", "closed_loop"):
            for with_none in (False, True):
                for phase in ("quote", "post_oms"):
                    for error_type in (RuntimeError, KeyboardInterrupt, SystemExit):
                        with self.subTest(boundary=kind, explicit_none=with_none, phase=phase, error=error_type.__name__):
                            values = self.values()
                            original = error_type("original failure")
                            options = {"before_route": None} if with_none else {}
                            if phase == "quote":
                                target = patch.object(decision_module, "generate_quotes", side_effect=original)
                            else:
                                values["paper_exchange"].fail_at, values["paper_exchange"].failure = 1, original
                                target = patch.object(decision_module, "generate_quotes", wraps=decision_module.generate_quotes)
                            with target:
                                with self.assertRaises(error_type) as caught:
                                    self.call(kind, values, **options)
                            self.assertIs(caught.exception, original)
                            self.assertEqual(values["paper_exchange"].failed, phase == "post_oms")
                            self.assertEqual(values["id_generator"].next_sequence, 1 if phase == "quote" else 3)

    def test_legacy_mode_with_hook_records_risk_absence_explicitly(self):
        values = self.values()
        values.pop("risk_session")
        values.pop("risk_control")
        result = decision(values, before_route=self.hook())
        payload = json.loads(self.journal.read_records()[0].payload_json)
        self.assertIsNone(payload["risk"])
        self.assertIsNone(result.risk_result)
        self.assertEqual(len(payload["commands"]), 2)

    def test_serialization_preserves_ints_and_exact_float_bits_without_arithmetic(self):
        for index, (price, quantity) in enumerate(((2**53 + 1, 2**53 + 3), (0.1, 0.30000000000000004))):
            with self.subTest(price=price, quantity=quantity):
                command = ExecutionCommand(CommandType.PLACE, DesiredOrder("BTC/USDT", "BID", price, quantity), None)
                prepared = prepare_place_command(command, OrderStore(), ClientOrderIdGenerator("exact"), 5000)
                prepared = replace(prepared, order=replace(prepared.order, filled_quantity=-0.0))
                self.hook(batch_id=f"exact-{index}")((prepared,), None)
                encoded = json.loads(self.journal.read_records()[-1].payload_json)["commands"][0]
                decoded = decode_order(encoded["order"])
                for name in ("price", "original_quantity", "filled_quantity"):
                    expected, restored = getattr(prepared.order, name), getattr(decoded, name)
                    self.assertIs(type(expected), type(restored))
                    self.assertEqual(expected.hex() if type(expected) is float else expected,
                                     restored.hex() if type(restored) is float else restored)
                self.assertEqual(decode_number(encoded["desired_order"]["price"]), price)
                self.assertEqual(decode_number(encoded["desired_order"]["quantity"]), quantity)

    def test_real_synthetic_risk_error_and_latch_are_persisted(self):
        values = self.values()
        with patch.object(risk_gate, "evaluate_risk", side_effect=RuntimeError("test fault")):
            result = decision(values, before_route=self.hook())
        payload = json.loads(self.journal.read_records()[0].payload_json)
        self.assertEqual(payload["risk"]["error"], "evaluation: RuntimeError")
        self.assertEqual(decode_risk(payload["risk"]["decision"]), result.risk_result.risk_decision)
        self.assertIs(result.risk_result.risk_decision.action, RiskAction.HARD_STOP)

    def test_metadata_and_complete_batch_binding_reject_invalid_inputs(self):
        for changes in ({"session_id": ""}, {"batch_id": True}, {"decision_id": "\x00"},
                        {"decision_processed_at_ms": True}, {"decision_processed_at_ms": -1}):
            with self.subTest(changes=changes):
                arguments = dict(session_id="s", batch_id="b", decision_id="d", decision_processed_at_ms=5000)
                arguments.update(changes)
                with self.assertRaises(JournalValidationError):
                    make_journal_before_route(self.journal, **arguments)
        for changes in ({"decision_id": "different"}, {"decision_processed_at_ms": 5001}):
            with self.subTest(mismatch=changes):
                values = self.values()
                arguments = dict(session_id="s", batch_id="b", decision_id="decision-5000", decision_processed_at_ms=5000)
                arguments.update(changes)
                hook = make_journal_before_route(self.journal, **arguments)
                with self.assertRaises(JournalValidationError):
                    decision(values, before_route=hook)
                self.assertTrue(values["paper_exchange"].failed)
                self.assertEqual(values["paper_exchange"].submissions, [])
        values = self.values()

        def truncated_batch(batch, risk_result):
            return self.hook()(batch[:1], risk_result)

        with self.assertRaises(JournalValidationError):
            decision(values, before_route=truncated_batch)
        self.assertEqual(self.journal.read_records(), ())

    def test_coordinator_rejects_caller_journal_hooks_without_mutating_owners(self):
        for phase in CLOSED_PHASES:
            with self.subTest(phase=phase):
                owner = move_to(RecoveryCoordinator(), phase)
                values = real_runtime("cancel_pending")
                before = owner_snapshot(values)
                hook = self.hook("closed_loop", batch_id=phase.value)
                for supplied in (None, hook, lambda *args: None, True):
                    with self.subTest(callback=supplied):
                        with self.assertRaisesRegex(TypeError, "before_route"):
                            owner.run_paper_step(**arguments(values), before_route=supplied)
                self.assertEqual(owner_snapshot(values), before)
                self.assertIs(owner.state, phase)
                self.assertFalse(owner.is_open)
                with self.assertRaises(RecoveryGateError):
                    owner.transition_to(RecoveryState.RUNNING)
                self.assertEqual(self.journal.read_records(), ())

    def test_process_killed_after_commit_before_first_route_preserves_complete_intent(self):
        # The child owns a separate DB and real runtime; parent waits for a
        # handshake after successful commit and kills it while hook is blocked.
        path = self.directory / "process.sqlite3"
        script = """
import json, sys
from integration.integration_tests.test_risk_paper_closed_loop import runtime, decision
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.prepared_batch_journal import make_journal_before_route
values = runtime('4', '600', '100')
journal = DurableJournal(sys.argv[1])
commit = make_journal_before_route(journal, session_id='session-1', batch_id='batch-process',
    decision_id='decision-5000', decision_processed_at_ms=5000)
def before_route(batch, risk_result):
    record = commit(batch, risk_result)
    assert not journal._connection.in_transaction
    assert len(batch) == 2
    assert all(values['paper_exchange'].get_order(item.order.client_order_id) is None for item in batch)
    assert values['paper_exchange'].event_queue.peek_next() is None
    print('COMMITTED_UNROUTED', flush=True)
    sys.stdin.readline()
decision(values, before_route=before_route)
print('ROUTING_COMPLETED', flush=True)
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
                self.fail("child did not reach COMMIT-before-ROUTING boundary")
            self.assertEqual(message.strip(), "COMMITTED_UNROUTED")
            self.assertIsNone(process.poll())
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                rows = connection.execute("SELECT payload_json FROM journal_records").fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(len(json.loads(rows[0][0])["commands"]), 2)
            process.kill()
            stdout, stderr = process.communicate(timeout=30)
            self.assertNotEqual(process.returncode, 0)
            self.assertNotIn("ROUTING_COMPLETED", stdout)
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
            self.assertEqual(record.record_id, "batch-process")
            self.assertEqual(record.event_type, "OMS_PREPARED_BATCH")
            payload = json.loads(record.payload_json)
            self.assertEqual(len(payload["commands"]), 2)
            self.assertEqual([item["order"]["status"] for item in payload["commands"]], ["PENDING_NEW", "PENDING_NEW"])
