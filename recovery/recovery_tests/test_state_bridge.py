"""Logical-owner differential restoration with real Paper, SQLite and processes."""

from contextlib import closing
from dataclasses import fields, replace
from decimal import Decimal, getcontext, localcontext
import gc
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
from integration.integration_tests.test_risk_paper_closed_loop import (
    carry, fill_events, runtime, schedule, session_config, step,
)
from oms.oms_files.audit_trail import AuditEntry, AuditEventType
from oms.oms_files.order_models import OrderState
from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import DurableJournal, JournalConflictError, JournalRecord, JournalStorageError
from recovery.recovery_files.feedback_batch_journal import make_journal_before_apply_feedback
from recovery.recovery_files.prepared_batch_journal import make_journal_before_route, _order
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_files.state_bridge import (
    RecoveryIncompleteError, RecoveryStateError, begin_recovery_cycle, record_session_genesis,
    record_state_checkpoint, restore_owners, _state,
)
from recovery.recovery_tests.test_recovery_coordinator import arguments, owner_snapshot
from risk.risk_files.risk_models import Reading


ROOT = Path(__file__).resolve().parents[2]


def record_payload(record):
    return dict(sequence=record.sequence, session_id=record.session_id, record_id=record.record_id,
                event_type=record.event_type, correlation_id=record.correlation_id,
                payload_json=record.payload_json, schema_version=record.schema_version)


def state(values):
    return _state(values["order_store"], values["audit_trail"], values["accounting_state"],
        values["processed_fill_ids"], values["risk_session"], values["id_generator"], values["local_time_guard"])


def restored_state(owners):
    return _state(owners.order_store, owners.audit_trail, owners.accounting_state, owners.processed_fill_ids,
                  owners.risk_session, owners.id_generator, owners.local_time_guard)


def genesis(journal, values):
    return record_session_genesis(journal, session_id="r1f-session", genesis_id="genesis",
        **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state", "processed_fill_ids",
                                          "risk_session", "fee_schedule", "id_generator", "local_time_guard")})


def begin(journal, reference, index):
    return begin_recovery_cycle(journal, session_config(), verified_genesis=reference,
        start_record_id=f"start-{index}", cycle_id=f"decision-{index}", intent_record_id=f"intent-{index}",
        feedback_record_id=f"feedback-{index}", decision_processed_at_ms=5000 + 2 * index,
        feedback_processed_at_ms=5001 + 2 * index)


def checkpoint(journal, reference, values, result, index):
    return record_state_checkpoint(journal, session_config(), verified_genesis=reference,
        checkpoint_id=f"checkpoint-{index}", completed_step=result,
        **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state", "processed_fill_ids",
                                          "risk_session", "id_generator", "local_time_guard")})


def cycle(journal, reference, values, index, target, *, kill=False, events=(), commit=True, **changes):
    begin(journal, reference, index)
    schedule(values, events)
    before_route = make_journal_before_route(journal, session_id=reference.session_id,
        batch_id=f"intent-{index}", decision_id=f"decision-{index}", decision_processed_at_ms=5000 + 2 * index)
    before_feedback = make_journal_before_apply_feedback(journal, session_id=reference.session_id,
        feedback_batch_id=f"feedback-{index}", observing_cycle_id=f"decision-{index}", feedback_processed_at_ms=5001 + 2 * index)
    result = step(values, index=index, target=target, kill=kill,
                  before_route=before_route, before_apply_feedback=before_feedback, **changes)
    values = carry(values, result)
    if commit:
        checkpoint(journal, reference, values, result, index)
    return values, result


def history(journal):
    values = runtime()
    reference = genesis(journal, values)
    values, _ = cycle(journal, reference, values, 0, 1040, events=fill_events())
    values, _ = cycle(journal, reference, values, 1, 1070)
    values, _ = cycle(journal, reference, values, 2, 1140, kill=True)
    values, result = cycle(journal, reference, values, 3, 1210)
    return reference, values, result


class StateBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-r1f-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)

    def restore(self, reference, path=None, config=None):
        return restore_owners(path or self.path, config or session_config(), verified_genesis=reference)

    def copied(self, name):
        path = self.directory / f"{name}.sqlite3"
        with closing(sqlite3.connect(path)) as target:
            self.journal._connection.backup(target)
        return path

    def alter(self, path, record_id, change, recompute=False):
        with closing(sqlite3.connect(path)) as connection, connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM journal_records WHERE record_id=?", (record_id,)).fetchone()[0])
            change(payload)
            if recompute:
                payload["state_sha256"] = codec.digest(payload["state"])
            encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            connection.execute("UPDATE journal_records SET payload_json=? WHERE record_id=?", (encoded, record_id))

    def test_full_differential_cross_process_after_original_owner_destruction(self):
        reference, values, result = history(self.journal)
        expected = state(values)
        self.assertTrue(any(entry.event_type is AuditEventType.ACTION_PLANNED and not entry.plan.commands
                            for entry in values["audit_trail"].entries()))
        self.assertEqual(values["accounting_state"].base_quantity, Decimal("0.4"))
        self.assertEqual(values["risk_session"].latch.phase.value, "HARD_STOP_DRAINED")
        self.assertEqual(values["processed_fill_ids"], frozenset({"paper:r36:fill-00000001"}))
        self.assertFalse(values["order_store"].active_orders("BTC/USDT"))
        for entry in values["audit_trail"].entries():
            encoded = codec.audit_payload(entry)
            self.assertEqual(set(encoded), {item.name for item in fields(AuditEntry)})
            self.assertEqual(codec.audit_entry(encoded), entry)
        for order in values["order_store"].orders_by_client_id.values():
            self.assertEqual(set(_order(order)), {item.name for item in fields(OrderState)})
        anchor = record_payload(reference)
        self.journal.close()
        del values, result
        gc.collect()
        script = """
import json, sys
from unittest.mock import patch
from integration.integration_tests.test_risk_paper_closed_loop import session_config
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files import oms_paper_adapter
from recovery.recovery_files.durable_journal import JournalRecord
from recovery.recovery_files.state_bridge import restore_owners
from recovery.recovery_tests.test_state_bridge import restored_state
reference = JournalRecord(**json.loads(sys.stdin.read()))
with patch.object(PaperExchange, 'submit_place', side_effect=AssertionError('PLACE during restore')), \
     patch.object(PaperExchange, 'submit_cancel', side_effect=AssertionError('CANCEL during restore')), \
     patch.object(PaperExchange, 'advance_to', side_effect=AssertionError('advance during restore')), \
     patch.object(oms_paper_adapter, 'route_prepared_command', side_effect=AssertionError('route during restore')):
    owners = restore_owners(sys.argv[1], session_config(), verified_genesis=reference)
    for response in owners.fill_responses:
        assert owners.audit_trail.resolve_response_decision_id(response) == 'decision-0'
    print(json.dumps(dict(state=restored_state(owners), fills=[item.fill_id for item in owners.fill_responses],
                         checkpoint_id=owners.checkpoint_id, covered_sequence=owners.covered_sequence), sort_keys=True))
"""
        process = subprocess.run([sys.executable, "-B", "-c", script, str(self.path)], cwd=ROOT,
            input=json.dumps(anchor), capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        actual = json.loads(process.stdout)
        self.assertEqual(actual["state"], expected)
        self.assertEqual(actual["fills"], expected["processed_fill_ids"])
        self.assertEqual(actual["checkpoint_id"], "checkpoint-3")
        self.assertEqual(actual["covered_sequence"], 16)

    def test_restored_owners_are_new_isolated_equal_and_gate_is_never_authorized(self):
        reference, values, _ = history(self.journal)
        before = owner_snapshot(values)
        first, second = self.restore(reference), self.restore(reference)
        self.assertEqual(restored_state(first), state(values))
        self.assertEqual(restored_state(first), restored_state(second))
        for name in ("order_store", "audit_trail", "id_generator", "local_time_guard"):
            self.assertIsNot(getattr(first, name), values[name])
            self.assertIsNot(getattr(first, name), getattr(second, name))
        owner = RecoveryCoordinator()
        with self.assertRaises(RecoveryGateError):
            owner.transition_to(RecoveryState.RUNNING)
        with self.assertRaises(RecoveryGateError):
            owner.run_paper_step(**arguments(values))
        self.assertEqual(owner_snapshot(values), before)

    def test_verified_genesis_and_checkpoint_are_mandatory_not_an_empty_default(self):
        values = runtime()
        reference = genesis(self.journal, values)
        for path in (self.path, self.directory / "absent.sqlite3"):
            with self.subTest(path=path):
                with self.assertRaises(RecoveryIncompleteError):
                    self.restore(reference, path)
        self.assertFalse((self.directory / "absent.sqlite3").exists())
        with self.assertRaises(RecoveryStateError):
            self.restore(replace(reference, session_id="fake"))
        with self.assertRaises(RecoveryStateError):
            self.restore(None)
        before = self.journal.read_records()
        with self.assertRaises(RecoveryStateError):
            genesis(self.journal, values)
        self.assertEqual(self.journal.read_records(), before)

    def test_checkpoint_requires_exact_carried_result_and_rejects_partial_owner_changes(self):
        values = runtime()
        reference = genesis(self.journal, values)
        values, result = cycle(self.journal, reference, values, 0, 1070, events=fill_events(), commit=False)
        original = state(values)
        for name, replacement in (("accounting_state", replace(values["accounting_state"])),
                                  ("risk_session", replace(values["risk_session"]))):
            with self.subTest(owner=name):
                changed = dict(values, **{name: replacement})
                with self.assertRaises(RecoveryStateError):
                    checkpoint(self.journal, reference, changed, result, 0)
        values["id_generator"].next_sequence += 1
        with self.assertRaises(RecoveryStateError):
            checkpoint(self.journal, reference, values, result, 0)
        values["id_generator"].next_sequence -= 1
        self.assertEqual(state(values), original)
        self.assertFalse(any(item.event_type == "RECOVERY_STATE_CHECKPOINT" for item in self.journal.read_records()))
        with self.assertRaises(RecoveryIncompleteError):
            self.restore(reference)

    def test_config_fingerprint_and_verified_initial_values_reject_incompatibility(self):
        reference, _, _ = history(self.journal)
        config = session_config()
        changed = replace(config, max_order_notional=replace(config.max_order_notional, limit=Decimal("151")))
        with self.assertRaisesRegex(RecoveryStateError, "RiskConfig"):
            self.restore(reference, config=changed)
        altered = self.copied("genesis-altered")
        self.alter(altered, "genesis", lambda payload: payload["initial_state"]["accounting"].update(quote_quantity="999"))
        with self.assertRaises(RecoveryStateError):
            self.restore(reference, altered)

    def test_checkpoint_corruption_and_coherently_rehashed_wrong_owner_state_are_rejected(self):
        reference, _, _ = history(self.journal)
        mutations = (
            lambda payload: payload["state"]["accounting"].update(quote_quantity="999"),
            lambda payload: payload["state"]["id_generator"].update(next_sequence=99),
            lambda payload: payload["state"].update(last_local_ms=0),
            lambda payload: payload["state"].update(processed_fill_ids=[]),
            lambda payload: payload["state"].update(exchange_index={}),
            lambda payload: payload["state"]["risk_session"]["latch"].update(
                phase="NORMAL", triggered_at_ms=None, trigger_codes=[]),
            lambda payload: payload["state"]["risk_session"].update(baseline_realized_pnl="123"),
            lambda payload: payload["state"]["audit"].pop(),
        )
        for index, mutation in enumerate(mutations):
            with self.subTest(mutation=index):
                path = self.copied(f"state-{index}")
                self.alter(path, "checkpoint-3", mutation, recompute=True)
                with self.assertRaises(RecoveryStateError):
                    self.restore(reference, path)
        path = self.copied("digest")
        self.alter(path, "checkpoint-3", lambda value: value.update(state_sha256="0" * 64))
        with self.assertRaises(RecoveryStateError):
            self.restore(reference, path)

    def test_missing_sequence_unknown_record_foreign_session_and_duplicate_checkpoint_reject(self):
        reference, _, _ = history(self.journal)
        for kind in ("gap", "unknown", "foreign", "duplicate"):
            with self.subTest(kind=kind):
                path = self.copied(kind)
                with closing(sqlite3.connect(path)) as connection, connection:
                    if kind == "gap":
                        connection.execute("DELETE FROM journal_records WHERE sequence=6")
                    elif kind == "unknown":
                        connection.execute("UPDATE journal_records SET event_type='UNKNOWN' WHERE sequence=6")
                    elif kind == "foreign":
                        connection.execute("UPDATE journal_records SET session_id='foreign' WHERE sequence=6")
                    else:
                        connection.execute("INSERT INTO journal_records(session_id,record_id,event_type,correlation_id,payload_json,schema_version) "
                            "SELECT session_id,'duplicate-checkpoint',event_type,correlation_id,payload_json,schema_version "
                            "FROM journal_records WHERE record_id='checkpoint-3'")
                with self.assertRaises(RecoveryStateError):
                    self.restore(reference, path)
        record = self.journal.read_records()[-1]
        with self.assertRaises(JournalConflictError):
            self.journal.append(session_id=record.session_id, record_id=record.record_id,
                event_type=record.event_type, correlation_id=record.correlation_id, payload=json.loads(record.payload_json))

    def test_every_successor_tail_is_refused_even_after_all_applications_completed(self):
        for boundary in ("started", "prepared", "observed", "applied"):
            with self.subTest(boundary=boundary):
                path = self.directory / f"tail-{boundary}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = genesis(journal, values)
                    values, _ = cycle(journal, reference, values, 0, 1070)
                    if boundary == "started":
                        begin(journal, reference, 1)
                    elif boundary == "applied":
                        values, _ = cycle(journal, reference, values, 1, 1140, commit=False)
                    else:
                        original = journal.append
                        def append(**kwargs):
                            record = original(**kwargs)
                            target = "OMS_PREPARED_BATCH" if boundary == "prepared" else "PAPER_FEEDBACK_OBSERVED"
                            if kwargs["event_type"] == target:
                                raise KeyboardInterrupt(boundary)
                            return record
                        with patch.object(journal, "append", side_effect=append):
                            with self.assertRaises(KeyboardInterrupt):
                                cycle(journal, reference, values, 1, 1140, commit=False)
                    with self.assertRaises(RecoveryIncompleteError):
                        self.restore(reference, path)

    def test_f02_real_partial_paper_advance_remains_unrecoverable_tail(self):
        values = runtime()
        reference = genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1040)
        paper = values["paper_exchange"]
        original = paper._process_event
        failure = SystemExit("inside advance")
        def process(event):
            original(event)
            raise failure
        with patch.object(paper, "_process_event", side_effect=process):
            with self.assertRaises(SystemExit) as caught:
                cycle(self.journal, reference, values, 1, 1070, commit=False)
        self.assertIs(caught.exception, failure)
        self.assertTrue(paper.failed)
        self.assertFalse(any(record.record_id == "feedback-1" for record in self.journal.read_records()))
        with self.assertRaises(RecoveryIncompleteError):
            self.restore(reference)

    def test_fill_id_payload_and_ownership_conflicts_prevent_checkpoint(self):
        for changed in ("quantity", "price", "exchange_time", "reason"):
            with self.subTest(changed=changed):
                path = self.directory / f"fill-{changed}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = genesis(journal, values)
                    paper = values["paper_exchange"]
                    original = paper.advance_to
                    def conflicting(target):
                        result = original(target)
                        fill, ack = result.execution_responses
                        changes = dict(quantity={"fill_quantity": 0.1}, price={"fill_price": 98.0},
                            exchange_time={"exchange_timestamp_ms": 1049}, reason={"reason": "different"})[changed]
                        return replace(result, execution_responses=(fill, replace(fill, **changes), ack))
                    with patch.object(paper, "advance_to", side_effect=conflicting):
                        values, result = cycle(journal, reference, values, 0, 1070, events=fill_events(), commit=False)
                    with self.assertRaisesRegex(RecoveryStateError, "global fill"):
                        checkpoint(journal, reference, values, result, 0)
                    self.assertEqual(values["accounting_state"].base_quantity, Decimal("0.4"))
                    with self.assertRaises(RecoveryIncompleteError):
                        self.restore(reference, path)

    def test_identical_duplicate_fill_uses_frozen_dedup_and_registry_across_batches(self):
        values = runtime()
        reference = genesis(self.journal, values)
        values, first = cycle(self.journal, reference, values, 0, 1070, events=fill_events())
        old_fill = first.feedback_result.advance_result.execution_responses[0]
        paper = values["paper_exchange"]
        original = paper.advance_to
        with patch.object(paper, "advance_to", side_effect=lambda target:
                replace(original(target), execution_responses=(replace(old_fill, processed_at_ms=target),))):
            values, _ = cycle(self.journal, reference, values, 1, 1140)
        restored = self.restore(reference)
        self.assertEqual(restored.accounting_state, first.feedback_result.accounting_state)
        self.assertEqual(len(restored.fill_responses), 1)
        self.assertEqual(restored.processed_fill_ids, first.feedback_result.processed_fill_ids)

    def test_global_fill_owner_conflicts_are_rejected_before_dedup_projection(self):
        reference, values, result = history(self.journal)
        original = state(values)
        for field in ("client_order_id", "exchange_order_id"):
            with self.subTest(field=field):
                path = self.copied(f"fill-owner-{field}")
                with closing(sqlite3.connect(path)) as connection, connection:
                    row = connection.execute("SELECT payload_json FROM journal_records WHERE record_id='feedback-1'").fetchone()
                    payload = json.loads(row[0])
                    fill = payload["execution_responses"][0]
                    payload["execution_responses"].insert(1, dict(fill, **{field: "another-owner"}))
                    connection.execute("UPDATE journal_records SET payload_json=? WHERE record_id='feedback-1'",
                                       (json.dumps(payload, sort_keys=True, separators=(",", ":")),))
                    connection.execute("DELETE FROM journal_records WHERE sequence >= 9")
                # Pending checkpoint validation reaches global identity checking,
                # before frozen OMS can discard a duplicate fill ID.
                with DurableJournal(path) as journal:
                    from recovery.recovery_files.state_bridge import _history, _restore_state
                    initial, batches, _, _ = _history(journal.read_records(), reference, session_config(), allow_pending=True)
                    with self.assertRaisesRegex(RecoveryStateError, "global fill identity/ownership"):
                        _restore_state(original, initial, batches, session_config(), reference.session_id, "candidate", 8)
                with self.assertRaises(RecoveryIncompleteError):
                    self.restore(reference, path)
        self.assertEqual(state(values), original)

    def test_original_unavailable_baseline_exact_decimals_and_large_id_counter_survive(self):
        for unavailable in (False, True):
            with self.subTest(unavailable=unavailable):
                path = self.directory / f"exact-{unavailable}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    values["id_generator"].next_sequence = 2**53 + 1
                    if unavailable:
                        values["risk_session"] = replace(values["risk_session"], baseline_equity_quote=Reading.unavailable("MARK_UNAVAILABLE"))
                    baseline = values["risk_session"].baseline_equity_quote
                    values["accounting_state"] = replace(values["accounting_state"], quote_quantity=Decimal("1000.00"))
                    reference = genesis(journal, values)
                    values, result = cycle(journal, reference, values, 0, 1070)
                    self.assertEqual(len(result.decision_result.oms_result.prepared_commands), 0 if unavailable else 1)
                restored = self.restore(reference, path)
                self.assertEqual(restored_state(restored), state(values))
                self.assertEqual(restored.id_generator.next_sequence, 2**53 + (1 if unavailable else 2))
                self.assertEqual(restored.accounting_state.quote_quantity.as_tuple(), Decimal("1000.00").as_tuple())
                self.assertEqual(restored.risk_session.baseline_equity_quote, baseline)
                self.assertEqual(restored.risk_session.baseline_realized_pnl, values["risk_session"].baseline_realized_pnl)

    def test_clock_context_indices_and_audit_provenance_are_verified_read_only(self):
        values = runtime()
        reference = genesis(self.journal, values)
        values, result = cycle(self.journal, reference, values, 0, 1070, commit=False)
        before = owner_snapshot(values)
        with localcontext() as context:
            context.prec = 17
            with self.assertRaisesRegex(RecoveryStateError, "context"):
                checkpoint(self.journal, reference, values, result, 0)
        order = next(iter(values["order_store"].orders_by_client_id.values()))
        values["order_store"].client_id_by_exchange_id[order.exchange_order_id] = "wrong"
        with self.assertRaises(RecoveryStateError):
            checkpoint(self.journal, reference, values, result, 0)
        values["order_store"].client_id_by_exchange_id[order.exchange_order_id] = order.client_order_id
        values["order_store"].orders_by_client_id["wrong-key"] = values["order_store"].orders_by_client_id.pop(order.client_order_id)
        with self.assertRaisesRegex(RecoveryStateError, "client index"):
            checkpoint(self.journal, reference, values, result, 0)
        values["order_store"].orders_by_client_id[order.client_order_id] = values["order_store"].orders_by_client_id.pop("wrong-key")
        self.assertEqual(owner_snapshot(values), before)
        checkpoint(self.journal, reference, values, result, 0)
        with localcontext() as context:
            context.prec = 17
            restored = self.restore(reference)
            self.assertEqual(getcontext().prec, 17)
        self.assertEqual(restored_state(restored), state(values))

    def test_checkpoint_commit_denial_and_lost_ack_are_not_fictitious_success(self):
        for ambiguous in (False, True):
            with self.subTest(ambiguous=ambiguous):
                path = self.directory / f"commit-{ambiguous}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = genesis(journal, values)
                    values, result = cycle(journal, reference, values, 0, 1070, commit=False)
                    if ambiguous:
                        failure = sqlite3.OperationalError("COMMIT acknowledgment lost")
                        class CommitOutcomeConnection(sqlite3.Connection):
                            def execute(connection, sql, *args):
                                outcome = super().execute(sql, *args)
                                if sql == "COMMIT":
                                    raise failure
                                return outcome
                        journal._connection.close()
                        journal._connection = sqlite3.connect(path, isolation_level=None, factory=CommitOutcomeConnection)
                        journal._connection.execute("PRAGMA journal_mode=DELETE")
                        journal._connection.execute("PRAGMA synchronous=EXTRA")
                    else:
                        journal._connection.set_authorizer(lambda action, first, *_:
                            sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT" else sqlite3.SQLITE_OK)
                    with self.assertRaises(JournalStorageError):
                        checkpoint(journal, reference, values, result, 0)
                if ambiguous:
                    self.assertEqual(restored_state(self.restore(reference, path)), state(values))
                else:
                    with self.assertRaises(RecoveryIncompleteError):
                        self.restore(reference, path)

    def test_real_process_death_before_and_after_checkpoint_commit(self):
        for before_commit in (False, True):
            with self.subTest(before_commit=before_commit):
                path = self.directory / f"crash-{before_commit}.sqlite3"
                anchor = self.directory / f"anchor-{before_commit}.json"
                script = """
import json, sys
from pathlib import Path
from integration.integration_tests.test_risk_paper_closed_loop import runtime
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_tests.test_state_bridge import genesis, cycle, checkpoint, record_payload
journal = DurableJournal(sys.argv[1])
values = runtime()
reference = genesis(journal, values)
Path(sys.argv[2]).write_text(json.dumps(record_payload(reference)), encoding='utf-8')
values, _ = cycle(journal, reference, values, 0, 1070)
values, result = cycle(journal, reference, values, 1, 1140, commit=False)
if sys.argv[3] == 'before':
    def trace(sql):
        if sql == 'COMMIT':
            print('CHECKPOINT_PRECOMMIT', flush=True)
            sys.stdin.readline()
    journal._connection.set_trace_callback(trace)
checkpoint(journal, reference, values, result, 1)
print('CHECKPOINT_COMMITTED', flush=True)
sys.stdin.readline()
"""
                process = subprocess.Popen([sys.executable, "-B", "-c", script, str(path), str(anchor),
                    "before" if before_commit else "after"], cwd=ROOT,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                messages = Queue()
                reader = Thread(target=lambda: messages.put(process.stdout.readline()), daemon=True)
                reader.start()
                try:
                    try:
                        message = messages.get(timeout=30)
                    except Empty:
                        self.fail("child did not reach checkpoint COMMIT boundary")
                    self.assertEqual(message.strip(), "CHECKPOINT_PRECOMMIT" if before_commit else "CHECKPOINT_COMMITTED")
                    self.assertIsNone(process.poll())
                    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                        count = connection.execute("SELECT count(*) FROM journal_records WHERE event_type='RECOVERY_STATE_CHECKPOINT'").fetchone()[0]
                        self.assertEqual(count, 1 if before_commit else 2)
                    process.kill()
                    stdout, stderr = process.communicate(timeout=30)
                    self.assertNotEqual(process.returncode, 0)
                    self.assertEqual(stderr, "")
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.communicate(timeout=30)
                    reader.join(timeout=5)
                    for stream in (process.stdin, process.stdout, process.stderr):
                        stream.close()
                reference = JournalRecord(**json.loads(anchor.read_text(encoding="utf-8")))
                if before_commit:
                    with self.assertRaises(RecoveryIncompleteError):
                        self.restore(reference, path)
                else:
                    self.assertEqual(self.restore(reference, path).checkpoint_id, "checkpoint-1")

    def test_informative_checkpoint_and_restore_cost_with_complete_audit(self):
        values = runtime()
        reference = genesis(self.journal, values)
        checkpoint_elapsed = []
        for index, target in enumerate((1040, 1070, 1140, 1210)):
            values, result = cycle(self.journal, reference, values, index, target,
                                  events=fill_events() if index == 0 else (), kill=index == 2, commit=False)
            start = perf_counter_ns()
            checkpoint(self.journal, reference, values, result, index)
            checkpoint_elapsed.append((perf_counter_ns() - start) / 1_000_000)
        sizes = [len(record.payload_json.encode("utf-8")) for record in self.journal.read_records()
                 if record.event_type == "RECOVERY_STATE_CHECKPOINT"]
        elapsed = []
        for _ in range(5):
            start = perf_counter_ns()
            restored = self.restore(reference)
            elapsed.append((perf_counter_ns() - start) / 1_000_000)
            self.assertEqual(restored_state(restored), state(values))
        print("R1F_MEASUREMENTS " + json.dumps(dict(checkpoint_payload_bytes=sizes,
            mean_capture_validate_commit_ms=round(sum(checkpoint_elapsed) / len(checkpoint_elapsed), 3),
            mean_restore_ms=round(sum(elapsed) / len(elapsed), 3), record_count=len(self.journal.read_records()),
            audit_entries=len(values["audit_trail"].entries())), sort_keys=True), flush=True)
