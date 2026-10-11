"""Real process crashes, native rollback and temporary SQLite exclusion."""

from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import session_config
from paper_execution.paper_files import oms_paper_adapter
from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalCompatibilityError, JournalIntegrityError, JournalStorageError,
)
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_files import sqlite_recovery as module
from recovery.recovery_files.sqlite_recovery import preflight_sqlite_recovery
from recovery.recovery_tests import test_history_inspection as history_fixture, test_state_bridge as bridge_fixture


ROOT = Path(__file__).resolve().parents[2]
HOT_MAGIC = bytes.fromhex("d9d505f920a163d7")
CRASH_WRITER = r'''
import json, os, sqlite3, sys
from pathlib import Path
path = Path(sys.argv[1])
connection = sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,isolation_level=None)
connection.execute("PRAGMA cache_size=2")
connection.execute("PRAGMA synchronous=EXTRA")
connection.execute("BEGIN IMMEDIATE")
payload = json.dumps({"uncommitted":"x"*16000},sort_keys=True,separators=(",",":"))
connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=1",(payload,))
for index in range(40):
    connection.execute("INSERT INTO journal_records (session_id,record_id,event_type,correlation_id,payload_json,schema_version) VALUES (?,?,?,?,?,1)",
        ("uncommitted",f"pending-{index}","UNCOMMITTED","pending",payload))
print(json.dumps({"in_transaction":connection.in_transaction}),flush=True)
os._exit(73)  # no COMMIT, ROLLBACK, connection.close or normal interpreter exit
'''


class SQLiteRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a01-sqlite-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def complete(self, name="journal", version=2):
        path = self.directory/f"{name}.sqlite3"
        with DurableJournal(path, storage_mode="DELETE") as journal:
            reference, values, _ = history_fixture.history(journal, version)
            rows = journal.read_records()
        return path, reference, bridge_fixture.state(values), rows

    def inspect(self, path, reference):
        return inspect_recovery_history(path, session_config(), verified_genesis=reference)

    def test_real_hot_journal_rollback_preserves_commits_and_read_only_inspection_v1_v2(self):
        for version in (1, 2):
            with self.subTest(version=version):
                path, reference, expected, rows = self.complete(f"crash-{version}",version)
                original = path.read_bytes()
                child = subprocess.run([sys.executable,"-B","-c",CRASH_WRITER,str(path)],cwd=ROOT,
                    capture_output=True,text=True,timeout=20)
                self.assertEqual(child.returncode,73,child.stderr)
                self.assertTrue(json.loads(child.stdout)["in_transaction"])
                sidecar = Path(str(path)+"-journal")
                data = sidecar.read_bytes()
                self.assertGreater(len(data),512)
                self.assertEqual(data[:8],HOT_MAGIC)
                self.assertGreater(int.from_bytes(data[8:12],"big"),0)
                self.assertNotEqual(path.read_bytes(),original,"uncommitted pages must have spilled to the database")
                dirty = path.read_bytes()
                with self.assertRaises(JournalStorageError) as caught:
                    self.inspect(path,reference)
                self.assertEqual(caught.exception.__cause__.sqlite_errorcode,sqlite3.SQLITE_READONLY_ROLLBACK)
                self.assertEqual(path.read_bytes(),dirty)
                self.assertEqual(sidecar.read_bytes(),data)
                # Recovery in another process: no owner or original writer remains.
                recovery = r'''
import json, sys
from recovery.recovery_files.sqlite_recovery import preflight_sqlite_recovery
preflight_sqlite_recovery(sys.argv[1])
print("RECOVERED")
'''
                result = subprocess.run([sys.executable,"-B","-c",recovery,str(path)],cwd=ROOT,
                    capture_output=True,text=True,timeout=20)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout.strip(),"RECOVERED")
                self.assertFalse(sidecar.exists(),"SQLite must resolve its own hot journal")
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as connection:
                    self.assertEqual(DurableJournal._read_checked(connection),rows)
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM journal_records WHERE record_id LIKE 'pending-%'").fetchone(),(0,))
                inspection = self.inspect(path,reference)
                self.assertEqual(inspection.candidate.read_snapshot()["owners"],expected)
                self.assertEqual(inspection.tail_records,())
                print("A01_HOT_JOURNAL "+json.dumps(dict(version=version,writer_exit=73,
                    header=data[:8].hex(),bytes=len(data),committed_records=len(rows),
                    read_only_before="SQLITE_READONLY_ROLLBACK",uncommitted_records_after=0)),flush=True)

    def test_clean_database_is_unchanged_and_has_no_application_writes_or_routing(self):
        path, reference, expected, rows = self.complete()
        original = path.read_bytes()
        trace, connections = [], []
        connect = sqlite3.connect
        def traced(*args,**kwargs):
            self.assertTrue(args[0].endswith("?mode=rw"))
            connection = connect(*args,**kwargs)
            connection.set_trace_callback(trace.append)
            connections.append(connection)
            return connection
        with patch.object(module.sqlite3,"connect",side_effect=traced), \
             patch.object(DurableJournal,"append",side_effect=AssertionError("append")), \
             patch.object(DurableJournal,"__init__",side_effect=AssertionError("initialization")), \
             patch.object(PaperExchange,"submit_place",side_effect=AssertionError("PLACE")), \
             patch.object(PaperExchange,"submit_cancel",side_effect=AssertionError("CANCEL")), \
             patch.object(PaperExchange,"advance_to",side_effect=AssertionError("advance")), \
             patch.object(oms_paper_adapter,"route_prepared_command",side_effect=AssertionError("route")):
            self.assertIsNone(preflight_sqlite_recovery(path))
        self.assertEqual(trace[0],"BEGIN EXCLUSIVE")
        self.assertEqual(trace[-1],"ROLLBACK")
        self.assertFalse(any(sql.lstrip().upper().startswith(("INSERT","UPDATE","DELETE","CREATE","ALTER","DROP","COMMIT")) for sql in trace))
        self.assertFalse(any("journal_mode" in sql.lower() or "=" in sql.lower().split("pragma")[-1]
                             for sql in trace if sql.lower().startswith("pragma")))
        self.assertEqual(path.read_bytes(),original)
        with self.assertRaises(sqlite3.ProgrammingError):
            connections[0].execute("SELECT 1")
        self.assertEqual(self.inspect(path,reference).candidate.read_snapshot()["owners"],expected)

    def test_missing_database_is_not_created(self):
        path = self.directory/"missing.sqlite3"
        with self.assertRaises(JournalStorageError) as caught:
            preflight_sqlite_recovery(path)
        self.assertEqual(caught.exception.__cause__.sqlite_errorcode,sqlite3.SQLITE_CANTOPEN)
        self.assertFalse(path.exists())
        self.assertEqual(tuple(self.directory.iterdir()),())

    def test_corrupt_database_is_rejected_without_artificial_repair(self):
        path = self.directory/"corrupt.sqlite3"
        path.write_bytes(b"not a SQLite database"*64)
        original = path.read_bytes()
        with self.assertRaises(JournalIntegrityError) as caught:
            preflight_sqlite_recovery(path)
        self.assertEqual(caught.exception.__cause__.sqlite_errorcode,sqlite3.SQLITE_NOTADB)
        self.assertEqual(path.read_bytes(),original)

    def test_schema_and_record_corruption_are_rejected_and_lock_released(self):
        for defect in ("schema","record"):
            with self.subTest(defect=defect):
                path, _, _, _ = self.complete(defect)
                with closing(sqlite3.connect(path)) as connection, connection:
                    connection.execute("PRAGMA user_version=2" if defect=="schema" else
                                       "UPDATE journal_records SET payload_json='invalid' WHERE sequence=1")
                original = path.read_bytes()
                with self.assertRaises(JournalCompatibilityError if defect=="schema" else JournalIntegrityError):
                    preflight_sqlite_recovery(path)
                self.assertEqual(path.read_bytes(),original)
                with closing(sqlite3.connect(path,timeout=0,isolation_level=None)) as connection:
                    connection.execute("BEGIN EXCLUSIVE")
                    connection.execute("ROLLBACK")

    def test_live_writer_in_another_process_causes_explicit_lock_failure(self):
        path, reference, expected, _ = self.complete()
        script = r'''
import sqlite3, sys
connection=sqlite3.connect(sys.argv[1],isolation_level=None)
connection.execute("BEGIN IMMEDIATE")
print("LOCKED",flush=True)
sys.stdin.readline()
connection.execute("ROLLBACK")
connection.close()
'''
        process = subprocess.Popen([sys.executable,"-B","-c",script,str(path)],cwd=ROOT,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(),"LOCKED")
            with self.assertRaises(JournalStorageError) as caught:
                preflight_sqlite_recovery(path)
            self.assertEqual(caught.exception.__cause__.sqlite_errorcode,sqlite3.SQLITE_BUSY)
            output, errors = process.communicate("release\n",timeout=10)
            self.assertEqual(process.returncode,0,errors)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=10)
        preflight_sqlite_recovery(path)
        self.assertEqual(self.inspect(path,reference).candidate.read_snapshot()["owners"],expected)

    def test_exclusive_lock_excludes_writers_during_validation_and_is_temporary(self):
        path, _, _, _ = self.complete()
        checked = DurableJournal._read_checked
        def verify(connection):
            with closing(sqlite3.connect(path,timeout=0,isolation_level=None)) as competitor:
                with self.assertRaises(sqlite3.OperationalError) as caught:
                    competitor.execute("BEGIN IMMEDIATE")
                self.assertEqual(caught.exception.sqlite_errorcode,sqlite3.SQLITE_BUSY)
            return checked(connection)
        with patch.object(DurableJournal,"_read_checked",side_effect=verify) as reader:
            preflight_sqlite_recovery(path)
        reader.assert_called_once()
        with closing(sqlite3.connect(path,timeout=0,isolation_level=None)) as competitor:
            competitor.execute("BEGIN IMMEDIATE")
            competitor.execute("ROLLBACK")

    def test_non_hot_sidecar_does_not_imply_transaction_recovery(self):
        path, reference, expected, _ = self.complete()
        # SQLite-produced PERSIST sidecar: zeroed header, no uncommitted tx.
        with closing(sqlite3.connect(path,isolation_level=None)) as connection:
            connection.execute("PRAGMA journal_mode=PERSIST")
            original_id = connection.execute("SELECT correlation_id FROM journal_records WHERE sequence=1").fetchone()[0]
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("UPDATE journal_records SET correlation_id='temporary' WHERE sequence=1")
            connection.execute("UPDATE journal_records SET correlation_id=? WHERE sequence=1",(original_id,))
            connection.execute("COMMIT")
            sidecar = Path(str(path)+"-journal")
            self.assertGreater(sidecar.stat().st_size,512)
            self.assertEqual(sidecar.read_bytes()[:8],b"\x00"*8)
            original = path.read_bytes()
            self.assertEqual(self.inspect(path,reference).candidate.read_snapshot()["owners"],expected)
            preflight_sqlite_recovery(path)
            self.assertEqual(path.read_bytes(),original)

    def test_preflight_never_authorizes_the_gate(self):
        path, _, _, _ = self.complete()
        owner = RecoveryCoordinator()
        preflight_sqlite_recovery(path)
        self.assertEqual(owner.state,RecoveryState.BOOT_SAFE)
        self.assertFalse(owner.is_open)
        with self.assertRaises(RecoveryGateError):
            owner.transition_to(RecoveryState.RUNNING)
