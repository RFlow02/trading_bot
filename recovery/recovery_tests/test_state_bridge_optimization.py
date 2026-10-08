"""Repeat the real R1-F contract tests with explicit v2 capture; test deltas."""

from contextlib import closing
from dataclasses import replace
import gc
import json
from pathlib import Path
from queue import Empty, Queue
import sqlite3
import subprocess
import sys
from threading import Thread
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config, fill_events
from recovery.recovery_files import state_bridge as bridge, state_codec as codec
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalCompatibilityError, JournalRecord,
)
from recovery.recovery_tests import test_state_bridge as legacy


def compact_checkpoint(journal, reference, values, result, index):
    return bridge.record_state_checkpoint(journal, session_config(), verified_genesis=reference,
        checkpoint_id=f"checkpoint-{index}", completed_step=result, payload_version=2,
        **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state", "processed_fill_ids",
                                          "risk_session", "id_generator", "local_time_guard")})


def compact_cycle(journal, reference, values, index, target, *, commit=True, **changes):
    values, result = legacy.cycle(journal, reference, values, index, target, commit=False, **changes)
    if commit:
        compact_checkpoint(journal, reference, values, result, index)
    return values, result


class StateBridgeCompactTests(legacy.StateBridgeTests):
    """The 17 original scenarios also exercise v2, without copying frozen logic.

    Only the test fixture's checkpoint selector is redirected to the REAL v2
    API. Paper, OMS, Risk, Accounting, SQLite and restoration remain real.
    Format-specific corruption and subprocess producer tests are overridden.
    """

    def setUp(self):
        super().setUp()
        selector = patch.object(legacy, "checkpoint", new=compact_checkpoint)
        selector.start()
        self.addCleanup(selector.stop)

    def test_checkpoint_corruption_and_coherently_rehashed_wrong_owner_state_are_rejected(self):
        reference, _, _ = legacy.history(self.journal)
        mutations = (
            lambda payload: payload["state"].update(owners_sha256="0" * 64),
            lambda payload: payload["state"]["audit"].update(from_entry=0),
            lambda payload: payload["state"]["audit"].update(to_entry=999),
            lambda payload: payload["state"]["audit"].update(entries=[]),
            lambda payload: payload["state"].update(accounting={}),
        )
        for index, mutation in enumerate(mutations):
            with self.subTest(mutation=index):
                path = self.copied(f"compact-state-{index}")
                self.alter(path, "checkpoint-2", mutation, recompute=True)
                with self.assertRaises(bridge.RecoveryStateError):
                    self.restore(reference, path)
        path = self.copied("compact-digest")
        self.alter(path, "checkpoint-3", lambda value: value.update(state_sha256="0" * 64))
        with self.assertRaises(bridge.RecoveryStateError):
            self.restore(reference, path)

    def test_real_process_death_before_and_after_checkpoint_commit(self):
        for before_commit in (False, True):
            with self.subTest(before_commit=before_commit):
                path = self.directory / f"crash-v2-{before_commit}.sqlite3"
                anchor = self.directory / f"anchor-v2-{before_commit}.json"
                script = """
import json, sys
from pathlib import Path
from integration.integration_tests.test_risk_paper_closed_loop import runtime
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_tests.test_state_bridge import genesis, record_payload, state
from recovery.recovery_tests.test_state_bridge_optimization import compact_cycle, compact_checkpoint
journal = DurableJournal(sys.argv[1])
values = runtime()
reference = genesis(journal, values)
Path(sys.argv[2]).write_text(json.dumps(record_payload(reference)), encoding='utf-8')
values, _ = compact_cycle(journal, reference, values, 0, 1070)
values, result = compact_cycle(journal, reference, values, 1, 1140, commit=False)
Path(sys.argv[2] + '.state').write_text(json.dumps(state(values)), encoding='utf-8')
if sys.argv[3] == 'before':
    def trace(sql):
        if sql == 'COMMIT':
            print('CHECKPOINT_PRECOMMIT', flush=True)
            sys.stdin.readline()
    journal._connection.set_trace_callback(trace)
compact_checkpoint(journal, reference, values, result, 1)
print('CHECKPOINT_COMMITTED', flush=True)
sys.stdin.readline()
"""
                process = subprocess.Popen([sys.executable, "-B", "-c", script, str(path), str(anchor),
                    "before" if before_commit else "after"], cwd=legacy.ROOT,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                messages = Queue()
                reader = Thread(target=lambda: messages.put(process.stdout.readline()), daemon=True)
                reader.start()
                try:
                    try:
                        message = messages.get(timeout=30)
                    except Empty:
                        self.fail("child did not reach real checkpoint COMMIT")
                    self.assertEqual(message.strip(), "CHECKPOINT_PRECOMMIT" if before_commit else "CHECKPOINT_COMMITTED")
                    self.assertIsNone(process.poll())
                    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                        count = connection.execute("SELECT count(*) FROM journal_records WHERE event_type='RECOVERY_STATE_CHECKPOINT'").fetchone()[0]
                        self.assertEqual(count, 1 if before_commit else 2)
                    process.kill()
                    _, stderr = process.communicate(timeout=30)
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
                    with self.assertRaises(bridge.RecoveryIncompleteError):
                        self.restore(reference, path)
                else:
                    self.assertEqual(legacy.restored_state(self.restore(reference, path)),
                                     json.loads(Path(str(anchor) + '.state').read_text(encoding="utf-8")))

    def test_incremental_prefix_is_bit_identical_to_original_canonical_root(self):
        legacy.history(self.journal)
        records = self.journal.read_records()
        prefix = bridge._PrefixDigest()
        for length in range(len(records) + 1):
            with self.subTest(prefix_length=length):
                original = codec.digest({"records": [legacy.record_payload(item) for item in records[:length]]})
                self.assertEqual(prefix.digest(), original)
                self.assertEqual(bridge._prefix_digest(records[:length]), original)
                if length < len(records):
                    prefix.add(records[length])
        # Canonical escaping, large sequence values and non-ASCII payloads too.
        record = JournalRecord(2**53 + 1, "session-è", "record", "EVENT", 'a"b', '{"text":"\\nè"}', 1)
        self.assertEqual(bridge._prefix_digest([record]), codec.digest({"records": [legacy.record_payload(record)]}))

    def test_all_audit_entries_are_persisted_once_including_wait_and_noop(self):
        values = runtime()
        reference = legacy.genesis(self.journal, values)
        for index in range(24):
            offset = 2.0 * ((index // 6) % 2)
            values["market_state"] = replace(values["market_state"], best_bid=99.95 + offset, best_ask=100.05 + offset)
            values, _ = compact_cycle(self.journal, reference, values, index, 1040 + 40 * index,
                                     events=fill_events() if index == 0 else (), kill=index >= 21)
        expected = legacy.state(values)
        persisted, next_entry = [], 0
        for record in self.journal.read_records():
            if record.event_type == "RECOVERY_STATE_CHECKPOINT":
                payload = json.loads(record.payload_json)
                self.assertEqual(payload["version"], 2)
                self.assertEqual(set(payload["state"]), {"audit", "owners_sha256"})
                delta = payload["state"]["audit"]
                self.assertEqual(delta["from_entry"], next_entry)
                persisted.extend(delta["entries"])
                next_entry += len(delta["entries"])
                self.assertEqual(delta["to_entry"], next_entry)
        self.assertEqual(persisted, expected["audit"])
        statuses = {entry["plan"]["status"] for entry in persisted if entry["plan"] is not None}
        self.assertTrue({"WAIT", "NOOP"} <= statuses, statuses)
        self.assertEqual(legacy.restored_state(self.restore(reference)), expected)
        anchor = legacy.record_payload(reference)
        self.journal.close()
        del values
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
with patch.object(PaperExchange, 'submit_place', side_effect=AssertionError('PLACE during restore')), \\
     patch.object(PaperExchange, 'submit_cancel', side_effect=AssertionError('CANCEL during restore')), \\
     patch.object(PaperExchange, 'advance_to', side_effect=AssertionError('advance during restore')), \\
     patch.object(oms_paper_adapter, 'route_prepared_command', side_effect=AssertionError('route during restore')):
    owners = restore_owners(sys.argv[1], session_config(), verified_genesis=reference)
    print(json.dumps(restored_state(owners), sort_keys=True))
"""
        process = subprocess.run([sys.executable, "-B", "-c", script, str(self.path)], cwd=legacy.ROOT,
                                 input=json.dumps(anchor), capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout), expected)

    def test_missing_duplicate_reordered_and_altered_delta_reject_even_after_rehash(self):
        values = runtime()
        reference = legacy.genesis(self.journal, values)
        values, _ = compact_cycle(self.journal, reference, values, 0, 1070, events=fill_events())
        mutations = {
            "missing": lambda entries: entries.pop(0),
            "duplicate": lambda entries: entries.insert(0, dict(entries[0])),
            "reordered": lambda entries: entries.reverse(),
            "altered": lambda entries: entries[0].update(recorded_at_ms=4999),
        }
        for name, change in mutations.items():
            with self.subTest(delta=name):
                path = self.copied(f"delta-{name}")
                def mutate(payload):
                    delta = payload["state"]["audit"]
                    change(delta["entries"])
                    delta["to_entry"] = delta["from_entry"] + len(delta["entries"])
                self.alter(path, "checkpoint-0", mutate, recompute=True)
                with self.assertRaises(bridge.RecoveryStateError):
                    self.restore(reference, path)
        self.assertEqual(legacy.restored_state(self.restore(reference)), legacy.state(values))

    def test_altered_noop_is_detected_by_full_owner_witness(self):
        values = runtime()
        reference = legacy.genesis(self.journal, values)
        values, _ = compact_cycle(self.journal, reference, values, 0, 1070)
        values, _ = compact_cycle(self.journal, reference, values, 1, 1140)
        path = self.copied("noop-rehashed")
        def mutate(payload):
            entry = next(item for item in payload["state"]["audit"]["entries"]
                         if item["plan"] is not None and not item["plan"]["commands"])
            entry["plan"]["reason"] += "_ALTERED"
        self.alter(path, "checkpoint-1", mutate, recompute=True)
        with self.assertRaisesRegex(bridge.RecoveryStateError, "frozen projection"):
            self.restore(reference, path)

    def test_delta_manifest_type_and_coverage_are_fail_closed(self):
        reference, _, _ = legacy.history(self.journal)
        for field, value in (("from_entry", True), ("to_entry", True), ("from_entry", -1),
                             ("to_entry", -1), ("entries", {})):
            with self.subTest(field=field, value=value):
                path = self.copied(f"manifest-{field}-{value}")
                self.alter(path, "checkpoint-3", lambda payload:
                           payload["state"]["audit"].update({field: value}), recompute=True)
                with self.assertRaises(bridge.RecoveryStateError):
                    self.restore(reference, path)

    def test_committed_audit_prefix_cannot_be_amended_by_next_capture(self):
        values = runtime()
        reference = legacy.genesis(self.journal, values)
        values, _ = compact_cycle(self.journal, reference, values, 0, 1070)
        values, _ = compact_cycle(self.journal, reference, values, 1, 1140)
        values, result = compact_cycle(self.journal, reference, values, 2, 1210, commit=False)
        # A changed commandless plan remains projectable but must not revise a committed prefix.
        entries = values["audit_trail"].entries()
        from oms.oms_files.audit_trail import AuditTrail
        altered = AuditTrail()
        found = False
        for entry in entries:
            if not found and entry.plan is not None and not entry.plan.commands and entry.decision_id == "decision-1":
                entry = replace(entry, plan=replace(entry.plan, reason=entry.plan.reason + "_ALTERED"))
                found = True
            altered.append(entry)
        self.assertTrue(found)
        before = self.journal.read_records()
        with self.assertRaisesRegex(bridge.RecoveryStateError, "committed audit prefix"):
            compact_checkpoint(self.journal, reference, dict(values, audit_trail=altered), result, 2)
        self.assertEqual(self.journal.read_records(), before)
        with self.assertRaises(bridge.RecoveryIncompleteError):
            self.restore(reference)

    def test_unknown_and_mixed_checkpoint_versions_are_explicit_compatibility_errors(self):
        reference, values, result = legacy.history(self.journal)
        for version in (True, 0, 3, "2", 1):
            with self.subTest(stored_version=version):
                path = self.copied(f"version-{version}")
                self.alter(path, "checkpoint-3", lambda payload: payload.update(version=version))
                with self.assertRaises(JournalCompatibilityError):
                    self.restore(reference, path)
        values, result = compact_cycle(self.journal, reference, values, 4, 1250, commit=False)
        before = self.journal.read_records()
        for version in (True, 0, 3, "2", 1):
            with self.subTest(write_version=version):
                with self.assertRaises(JournalCompatibilityError):
                    bridge.record_state_checkpoint(self.journal, session_config(), verified_genesis=reference,
                        checkpoint_id="checkpoint-4", completed_step=result, payload_version=version,
                        **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state",
                            "processed_fill_ids", "risk_session", "id_generator", "local_time_guard")})
                self.assertEqual(self.journal.read_records(), before)

    def test_v1_file_remains_readable_and_bytes_are_never_rewritten(self):
        path = self.directory / "legacy-v1.sqlite3"
        with DurableJournal(path) as journal:
            values = runtime()
            reference = legacy.genesis(journal, values)
            values, result = legacy.cycle(journal, reference, values, 0, 1070, commit=False, events=fill_events())
            bridge.record_state_checkpoint(journal, session_config(), verified_genesis=reference,
                checkpoint_id="checkpoint-0", completed_step=result,
                **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state",
                    "processed_fill_ids", "risk_session", "id_generator", "local_time_guard")})
            before = journal.read_records()
        bytes_before = path.read_bytes()
        self.assertEqual(legacy.restored_state(self.restore(reference, path)), legacy.state(values))
        self.assertEqual(path.read_bytes(), bytes_before)
        with DurableJournal(path) as journal:
            self.assertEqual(journal.read_records(), before)
            values, result = compact_cycle(journal, reference, values, 1, 1140, commit=False)
            with self.assertRaises(JournalCompatibilityError):
                compact_checkpoint(journal, reference, values, result, 1)
            self.assertEqual(journal.read_records()[:len(before)], before)

    def test_c05_partial_oms_or_accounting_application_refuses_any_candidate(self):
        for boundary in ("after_oms", "after_accounting"):
            with self.subTest(boundary=boundary):
                path = self.directory / f"partial-{boundary}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = legacy.genesis(journal, values)
                    values, _ = compact_cycle(journal, reference, values, 0, 1040, events=fill_events())
                    name = "apply_execution_response_with_audit" if boundary == "after_oms" else "apply_execution_result"
                    original = getattr(legacy.feedback_module, name)
                    failure = SystemExit(boundary)
                    def interrupted(*args, **kwargs):
                        original(*args, **kwargs)
                        raise failure
                    with patch.object(legacy.feedback_module, name, side_effect=interrupted):
                        with self.assertRaises(SystemExit) as caught:
                            compact_cycle(journal, reference, values, 1, 1070, commit=False)
                    self.assertIs(caught.exception, failure)
                    self.assertTrue(values["paper_exchange"].failed)
                    self.assertEqual(next(iter(values["order_store"].orders_by_client_id.values())).filled_quantity, 0.4)
                    self.assertEqual(values["accounting_state"].base_quantity, 0)
                    self.assertTrue(any(record.record_id == "feedback-1" for record in journal.read_records()))
                    with self.assertRaises(bridge.RecoveryIncompleteError):
                        self.restore(reference, path)
