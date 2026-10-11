"""Real SQLite transactions and process death, using only isolated temporary DBs."""

from contextlib import closing, contextmanager
from dataclasses import FrozenInstanceError
from decimal import Decimal
import hashlib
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

from recovery.recovery_files import durable_journal as journal_module
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalCompatibilityError, JournalConflictError,
    JournalIntegrityError, JournalStorageError, JournalValidationError, SCHEMA_VERSION,
)
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import (
    RecoveryGate, RecoveryGateClosedError, RecoveryGateError,
    RecoveryState,
)
from recovery.recovery_tests.test_recovery_coordinator import (
    arguments, owner_snapshot, real_runtime,
)
from recovery.recovery_tests.test_recovery_gate import CLOSED_PHASES, move_to


ROOT = Path(__file__).resolve().parents[2]
CHILD_IMPORT = """
import json, os, sys
from recovery.recovery_files.durable_journal import DurableJournal
journal = DurableJournal(sys.argv[1])
"""


def append_record(journal, record_id="record-1", **overrides):
    values = dict(session_id="session-1", record_id=record_id,
                  event_type="PLACE_INTENT", correlation_id="decision-1",
                  payload={"symbol": "BTC/USDT", "price": "100.25", "quantity": "0.01"})
    values.update(overrides)
    return journal.append(**values)


@contextmanager
def sql_connection(path):
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            yield connection


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DurableJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-r1c-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "journal.sqlite3"
        self.gate = RecoveryGate()
        self.coordinator = RecoveryCoordinator()

    def tearDown(self):
        # Every journal test, including faults and process termination, leaves
        # the real Gate and Coordinator closed with their original state.
        for owner in (self.gate, self.coordinator):
            self.assertIs(owner.state, RecoveryState.BOOT_SAFE)
            self.assertFalse(owner.is_open)

    def open_journal(self, path=None):
        journal = DurableJournal(self.path if path is None else path)
        self.addCleanup(journal.close)
        return journal

    def child(self, script):
        result = subprocess.run([sys.executable, "-B", "-c", CHILD_IMPORT + script, str(self.path)],
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_event_write_read_and_deterministic_payload(self):
        journal = self.open_journal()
        self.assertEqual(journal.read_records(), ())
        record = append_record(journal, payload={"z": [True, None, 1.5], "a": {"é": "valore"}})
        self.assertEqual(record.sequence, 1)
        self.assertEqual(record.schema_version, SCHEMA_VERSION)
        self.assertEqual(record.payload_json, '{"a":{"\\u00e9":"valore"},"z":[true,null,1.5]}')
        self.assertEqual(journal.read_records(), (record,))
        with self.assertRaises(FrozenInstanceError):
            record.sequence = 3

    def test_order_is_persistent_and_sequence_continues_across_sessions(self):
        journal = self.open_journal()
        records = tuple(append_record(journal, identifier) for identifier in ("z", "a", "m"))
        self.assertEqual(journal.read_records(), records)
        journal.close()
        reopened = self.open_journal()
        last = append_record(reopened, "next", session_id="session-2")
        self.assertEqual([row.sequence for row in reopened.read_records()], [1, 2, 3, 4])
        self.assertEqual(reopened.read_records(), records + (last,))

    def test_equivalent_object_key_order_serializes_identically(self):
        journal = self.open_journal()
        first = append_record(journal, "one", payload={"b": {"z": 2, "a": 1}, "a": []})
        second = append_record(journal, "two", payload={"a": [], "b": {"a": 1, "z": 2}})
        self.assertEqual(first.payload_json, second.payload_json)

    def test_reopen_preserves_every_field_and_payload_snapshot(self):
        payload = {"order": {"price": "0.100000000000000001"}}
        with self.open_journal() as journal:
            record = append_record(journal, payload=payload)
            payload["order"]["price"] = "changed"
        reopened = self.open_journal()
        self.assertEqual(reopened.read_records(), (record,))
        self.assertEqual(json.loads(record.payload_json)["order"]["price"], "0.100000000000000001")

    def test_all_duplicate_identities_rejected_without_overwrite(self):
        journal = self.open_journal()
        first = append_record(journal)
        journal.close()
        journal = self.open_journal()
        for changes in ({}, {"payload": {"different": True}}, {"session_id": "session-2"},
                        {"event_type": "CANCEL_INTENT"}, {"correlation_id": "decision-2"}):
            with self.subTest(changes=changes):
                with self.assertRaises(JournalConflictError):
                    append_record(journal, **changes)
                self.assertEqual(journal.read_records(), (first,))
                self.assertFalse(journal._connection.in_transaction)
        self.assertEqual(append_record(journal, "next").sequence, 2)

    def test_invalid_identifiers_do_not_start_transaction_or_consume_sequence(self):
        journal = self.open_journal()
        for name in ("session_id", "record_id", "event_type", "correlation_id"):
            for invalid in (None, True, 1, "", " \t", "bad\x00id", "\ud800"):
                with self.subTest(name=name, invalid=repr(invalid)):
                    with self.assertRaises(JournalValidationError):
                        append_record(journal, **{name: invalid})
                    self.assertFalse(journal._connection.in_transaction)
                    self.assertEqual(journal.read_records(), ())
        self.assertEqual(append_record(journal).sequence, 1)

    def test_invalid_json_rejected_before_mutation(self):
        cyclic = {}
        cyclic["self"] = cyclic
        journal = self.open_journal()
        for payload in (None, [], "text", {1: "key"}, {"x": (1, 2)}, {"x": Decimal("1")},
                        {"x": float("nan")}, {"x": float("inf")}, {"x": "\ud800"}, cyclic):
            with self.subTest(payload=repr(payload)):
                with self.assertRaises(JournalValidationError):
                    append_record(journal, payload=payload)
                self.assertFalse(journal._connection.in_transaction)
                self.assertEqual(journal.read_records(), ())
        self.assertEqual(append_record(journal).sequence, 1)

    def test_success_is_returned_only_after_commit_is_visible(self):
        journal = self.open_journal()
        observed = []

        def before_sql(statement):
            if statement == "COMMIT":
                with sql_connection(self.path) as reader:
                    observed.append(reader.execute("SELECT count(*) FROM journal_records").fetchone()[0])

        journal._connection.set_trace_callback(before_sql)
        record = append_record(journal)
        self.assertEqual(observed, [0])
        self.assertFalse(journal._connection.in_transaction)
        with sql_connection(self.path) as reader:
            self.assertEqual(reader.execute("SELECT record_id FROM journal_records").fetchall(), [(record.record_id,)])

    def test_failed_commit_rolls_back_insert_and_sequence(self):
        journal = self.open_journal()
        confirmed = append_record(journal, "confirmed")
        statements = []
        journal._connection.set_trace_callback(statements.append)

        def deny_commit(action, arg1, arg2, database, source):
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION and arg1 == "COMMIT" else sqlite3.SQLITE_OK

        journal._connection.set_authorizer(deny_commit)
        with self.assertRaises(JournalStorageError):
            append_record(journal, "uncommitted")
        self.assertTrue(any(statement.startswith("INSERT INTO") for statement in statements))
        self.assertIn("ROLLBACK", statements)
        with self.assertRaises(JournalStorageError):
            journal.read_records()
        reopened = self.open_journal()
        self.assertEqual(reopened.read_records(), (confirmed,))
        self.assertEqual(append_record(reopened, "next").sequence, 2)

    def test_real_storage_write_failure_has_no_success_or_partial_record(self):
        journal = self.open_journal()
        confirmed = append_record(journal)
        journal._connection.execute("PRAGMA query_only = ON")
        with self.assertRaises(JournalStorageError):
            append_record(journal, "denied")
        self.assertIsNone(journal._connection)
        self.assertEqual(self.open_journal().read_records(), (confirmed,))

    def test_incompatible_versions_rejected_without_rewriting_database(self):
        journal = self.open_journal()
        append_record(journal)
        journal.close()
        for version in (0, 2, -1):
            with self.subTest(version=version):
                with sql_connection(self.path) as connection:
                    connection.execute(f"PRAGMA user_version = {version}")
                before = fingerprint(self.path)
                with self.assertRaises(JournalCompatibilityError):
                    DurableJournal(self.path)
                self.assertEqual(fingerprint(self.path), before)

    def test_unknown_schema_and_existing_empty_file_are_not_initialized(self):
        for kind in ("empty", "foreign", "extra_table", "extra_trigger", "changed_table"):
            with self.subTest(kind=kind):
                path = self.directory / f"{kind}.sqlite3"
                if kind == "empty":
                    path.touch()
                elif kind == "foreign":
                    with sql_connection(path) as connection:
                        connection.execute("CREATE TABLE unrelated (value TEXT)")
                        connection.execute("PRAGMA user_version = 1")
                else:
                    journal = self.open_journal(path)
                    journal.close()
                    with sql_connection(path) as connection:
                        if kind == "extra_table":
                            connection.execute("CREATE TABLE sqliteX_hidden (value TEXT)")
                        elif kind == "extra_trigger":
                            connection.execute("CREATE TRIGGER unexpected AFTER INSERT ON journal_records BEGIN SELECT 1; END")
                        else:
                            connection.execute("ALTER TABLE journal_records ADD COLUMN extra TEXT")
                before = fingerprint(path)
                with self.assertRaises(JournalCompatibilityError):
                    DurableJournal(path)
                self.assertEqual(fingerprint(path), before)

    def test_invalid_stored_payload_and_identifiers_rejected(self):
        for column, invalid in (("payload_json", "not-json"), ("payload_json", '{"z":1, "a":2}'),
                                ("payload_json", '{"x":NaN}'), ("payload_json", '[]'),
                                ("payload_json", '{"x":1,"x":2}'), ("session_id", "\t"),
                                ("correlation_id", "bad\x00id"), ("schema_version", 2)):
            with self.subTest(column=column, invalid=invalid):
                path = self.directory / f"invalid-{column}-{len(list(self.directory.iterdir()))}.sqlite3"
                journal = self.open_journal(path)
                append_record(journal)
                journal.close()
                with sql_connection(path) as connection:
                    connection.execute("PRAGMA ignore_check_constraints = ON")
                    connection.execute(f"UPDATE journal_records SET {column} = ?", (invalid,))
                before = fingerprint(path)
                with self.assertRaises(JournalIntegrityError):
                    DurableJournal(path)
                self.assertEqual(fingerprint(path), before)

    def test_existing_data_validation_is_full_on_read_not_append(self):
        for operation in ("read", "append"):
            with self.subTest(operation=operation):
                path = self.directory / f"later-{operation}.sqlite3"
                journal = self.open_journal(path)
                append_record(journal)
                with sql_connection(path) as connection:
                    connection.execute("UPDATE journal_records SET payload_json = 'invalid'")
                if operation == "append":
                    self.assertEqual(append_record(journal, "next").sequence, 2)
                with self.assertRaises(JournalIntegrityError):
                    journal.read_records()
                self.assertIsNone(journal._connection)
                with sql_connection(path) as connection:
                    self.assertEqual(connection.execute("SELECT count(*) FROM journal_records").fetchone(),
                                     (2 if operation == "append" else 1,))
                with self.assertRaises(JournalIntegrityError):
                    DurableJournal(path)

    def test_other_sqlite_constraints_are_integrity_errors_with_rollback(self):
        # Inject one invalid value after input validation; SQLite constraints
        # and transaction/rollback are real, including an existing record ID.
        for name, target, injected, overrides, code in (
            ("not_null", "_canonical_payload", None, {}, sqlite3.SQLITE_CONSTRAINT_NOTNULL),
            ("not_null_existing_id", "_canonical_payload", None, {"record_id": "confirmed"}, sqlite3.SQLITE_CONSTRAINT_NOTNULL),
            ("check", "_validate_text", None, {"session_id": ""}, sqlite3.SQLITE_CONSTRAINT_CHECK),
        ):
            with self.subTest(constraint=name):
                path = self.directory / f"constraint-{name}.sqlite3"
                journal = self.open_journal(path)
                confirmed = append_record(journal, "confirmed")
                statements = []
                journal._connection.set_trace_callback(statements.append)
                with patch.object(journal_module, target, return_value=injected):
                    with self.assertRaises(JournalIntegrityError) as caught:
                        append_record(journal, **dict({"record_id": "invalid"}, **overrides))
                self.assertEqual(caught.exception.__cause__.sqlite_errorcode, code)
                self.assertIn("ROLLBACK", statements)
                self.assertIsNone(journal._connection)
                reopened = self.open_journal(path)
                self.assertEqual(reopened.read_records(), (confirmed,))
                self.assertEqual(append_record(reopened, "next").sequence, 2)

    def test_append_rejects_changed_schema_without_scanning_records(self):
        journal = self.open_journal()
        confirmed = append_record(journal)
        with sql_connection(self.path) as connection:
            connection.execute("PRAGMA user_version = 2")
        with self.assertRaises(JournalCompatibilityError):
            append_record(journal, "next")
        self.assertIsNone(journal._connection)
        with sql_connection(self.path) as connection:
            self.assertEqual(connection.execute("SELECT record_id FROM journal_records").fetchall(), [(confirmed.record_id,)])

    def test_append_sql_work_does_not_scan_growing_journal(self):
        counts = []
        for size in (0, 10, 100, 1000):
            with self.subTest(size=size):
                journal = self.open_journal(self.directory / f"scaling-{size}.sqlite3")
                for index in range(size):
                    append_record(journal, f"seed-{index}")
                statements = []
                journal._connection.set_trace_callback(statements.append)
                with patch.object(DurableJournal, "_read_checked", side_effect=AssertionError("full scan during append")):
                    record = append_record(journal, "measured")
                journal._connection.set_trace_callback(None)
                counts.append(len(statements))
                self.assertEqual(record.sequence, size + 1)
                self.assertFalse(any("integrity_check" in sql.lower() or "from journal_records" in sql.lower()
                                     for sql in statements))
                self.assertEqual(len(journal.read_records()), size + 1)
                self.assertEqual(journal.read_records()[-1], record)
        self.assertEqual(counts, [5, 5, 5, 5])

    def test_corrupt_file_and_unavailable_path_raise_explicit_storage_error(self):
        corrupt = self.directory / "corrupt.sqlite3"
        corrupt.write_bytes(b"not a SQLite database" * 20)
        for path in (corrupt, self.directory, self.directory / "missing" / "journal.sqlite3"):
            with self.subTest(path=path):
                with self.assertRaises(JournalStorageError):
                    DurableJournal(path)
        self.assertEqual(corrupt.read_bytes(), b"not a SQLite database" * 20)

    def test_ephemeral_or_invalid_paths_rejected(self):
        for path in ("", ":memory:", None, True, b"database", "bad\x00path", "\ud800"):
            with self.subTest(path=path):
                with self.assertRaises(JournalValidationError):
                    DurableJournal(path)

    def test_sqlite_durability_settings_are_verified_on_every_open(self):
        for mode, sync in (("DELETE", 3), ("WAL", 2)):
            path = self.directory / (mode + ".sqlite3")
            for reopen in (False, True):
                with self.subTest(mode=mode, reopen=reopen):
                    journal = DurableJournal(path, storage_mode=mode if not reopen else None)
                    self.addCleanup(journal.close)
                    self.assertEqual(journal._connection.execute("PRAGMA journal_mode").fetchone(), (mode.lower(),))
                    self.assertEqual(journal._connection.execute("PRAGMA synchronous").fetchone(), (sync,))
                    self.assertIsNone(journal._connection.isolation_level)
                    self.assertFalse(journal._connection.in_transaction)
                    journal.close()

    def test_context_close_closed_operations_and_reinitialization_rejected(self):
        journal = self.open_journal()
        with self.assertRaises(JournalStorageError):
            journal.__init__(self.directory / "other.sqlite3")
        with journal:
            confirmed = append_record(journal)
        journal.close()
        for operation in (journal.read_records, lambda: append_record(journal), journal.__enter__):
            with self.subTest(operation=operation):
                with self.assertRaises(JournalStorageError):
                    operation()
        self.assertFalse((self.directory / "other.sqlite3").exists())
        self.assertEqual(self.open_journal().read_records(), (confirmed,))

    def test_separate_process_commit_exit_and_restart_preserve_records(self):
        # os._exit skips context managers and connection cleanup AFTER append.
        self.child("""
journal.append(session_id='session-1', record_id='child-1', event_type='PLACE_INTENT',
               correlation_id='decision-1', payload={'quantity': '0.01'})
os._exit(0)
""")
        first = self.open_journal()
        original = first.read_records()
        self.assertEqual([row.record_id for row in original], ["child-1"])
        first.close()
        output = self.child("""
before = journal.read_records()
assert before[0].record_id == 'child-1'
journal.append(session_id='session-1', record_id='child-2', event_type='EVENT',
               correlation_id='decision-2', payload={'nested': {'b': 2, 'a': 1}})
print(json.dumps([row.sequence for row in journal.read_records()]), flush=True)
journal.close()
""")
        self.assertEqual(json.loads(output), [1, 2])
        rows = self.open_journal().read_records()
        self.assertEqual(rows[0], original[0])
        self.assertEqual(rows[1].payload_json, '{"nested":{"a":1,"b":2}}')

    def test_process_killed_after_insert_before_commit_has_no_confirmed_record(self):
        journal = DurableJournal(self.path, storage_mode="DELETE")
        self.addCleanup(journal.close)
        confirmed = append_record(journal, "confirmed")
        journal.close()
        script = CHILD_IMPORT + """
# Force cache spill during INSERT, exercising rollback of database pages too.
journal._connection.execute('PRAGMA cache_size = 8')
def pause_before_commit(statement):
    if statement == 'COMMIT':
        assert journal._connection.in_transaction
        assert journal._connection.execute("SELECT count(*) FROM journal_records").fetchone()[0] == 2
        print('INSERTED_NOT_COMMITTED', flush=True)
        sys.stdin.readline()
journal._connection.set_trace_callback(pause_before_commit)
journal.append(session_id='session-1', record_id='interrupted', event_type='PLACE_INTENT',
               correlation_id='decision-2', payload={'large': 'x' * 200000})
print('APPEND_RETURNED', flush=True)
"""
        process = subprocess.Popen([sys.executable, "-B", "-c", script, str(self.path)], cwd=ROOT,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True)
        messages = Queue()
        reader = Thread(target=lambda: messages.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            try:
                message = messages.get(timeout=30)
            except Empty:
                self.fail("child did not reach the pre-COMMIT boundary")
            self.assertEqual(message.strip(), "INSERTED_NOT_COMMITTED")
            self.assertIsNone(process.poll())
            self.assertTrue(Path(str(self.path) + "-journal").exists())
            process.kill()  # Real process termination; no Python rollback/close.
            stdout, stderr = process.communicate(timeout=30)
            self.assertNotEqual(process.returncode, 0)
            self.assertNotIn("APPEND_RETURNED", stdout)
            self.assertEqual(stderr, "")
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=30)
            reader.join(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
        reopened = self.open_journal()
        self.assertEqual(reopened.read_records(), (confirmed,))
        self.assertEqual(append_record(reopened, "next").sequence, 2)

    def test_journal_operations_preserve_gate_and_all_real_execution_owners(self):
        for phase in CLOSED_PHASES:
            with self.subTest(phase=phase):
                owner = move_to(RecoveryCoordinator(), phase)
                gate = move_to(RecoveryGate(), phase)
                values = real_runtime("cancel_pending")
                before = owner_snapshot(values)
                path = self.directory / f"{phase.value}.sqlite3"
                journal = self.open_journal(path)
                append_record(journal)
                journal.read_records()
                with self.assertRaises(JournalConflictError):
                    append_record(journal, payload={"changed": True})
                journal.close()
                journal = self.open_journal(path)
                journal.read_records()
                journal._connection.execute("PRAGMA query_only = ON")
                with self.assertRaises(JournalStorageError):
                    append_record(journal, "denied")
                self.assertIs(owner.state, phase)
                self.assertIs(gate.state, phase)
                self.assertFalse(owner.is_open)
                self.assertFalse(gate.is_open)
                with self.assertRaises(RecoveryGateClosedError):
                    owner.run_paper_step(**arguments(values))
                with self.assertRaises(RecoveryGateError):
                    gate.transition_to(RecoveryState.RUNNING)
                self.assertEqual(owner_snapshot(values), before)
