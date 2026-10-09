"""Historical candidate plus intact uncertain tail, with real owners and SQLite."""

from contextlib import closing
from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
import gc
import json
from pathlib import Path
import sqlite3
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter_ns
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config, fill_events
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from paper_execution.paper_files import oms_paper_adapter
from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_files import history_inspection as inspection_module, state_bridge as bridge, state_codec as codec
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalCompatibilityError, JournalIntegrityError, JournalRecord, JournalStorageError, _canonical_payload,
)
from recovery.recovery_files.history_inspection import RecoveryInspection, TailStatus, inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_tests import test_state_bridge as fixture
from recovery.recovery_tests.test_recovery_coordinator import owner_snapshot, arguments


ROOT = Path(__file__).resolve().parents[2]


def candidate_state(candidate):
    return candidate.read_snapshot()["owners"]


def checkpoint(journal, reference, values, result, index, version=2):
    return bridge.record_state_checkpoint(journal, session_config(), verified_genesis=reference,
        checkpoint_id=f"checkpoint-{index}", completed_step=result, payload_version=version,
        **{name: values[name] for name in ("order_store", "audit_trail", "accounting_state", "processed_fill_ids",
                                          "risk_session", "id_generator", "local_time_guard")})


def cycle(journal, reference, values, index, target, *, version=2, commit=True, **changes):
    values, result = fixture.cycle(journal, reference, values, index, target, commit=False, **changes)
    if commit:
        checkpoint(journal, reference, values, result, index, version)
    return values, result


def history(journal, version=2):
    values = runtime()
    reference = fixture.genesis(journal, values)
    for index, target in enumerate((1040, 1070, 1140, 1210)):
        values, result = cycle(journal, reference, values, index, target, version=version,
                              events=fill_events() if index == 0 else (), kill=index == 2)
    return reference, values, result


class HistoryInspectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a0-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)

    def inspect(self, reference, path=None, config=None):
        return inspect_recovery_history(path or self.path, config or session_config(), verified_genesis=reference)

    def copied(self, name):
        path = self.directory / f"{name}.sqlite3"
        with closing(sqlite3.connect(path)) as target:
            self.journal._connection.backup(target)
        return path

    def alter(self, path, record_id, mutate, rehash=False):
        with closing(sqlite3.connect(path)) as connection, connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM journal_records WHERE record_id=?", (record_id,)).fetchone()[0])
            mutate(payload)
            if rehash:
                payload["state_sha256"] = codec.digest(payload["state"])
            connection.execute("UPDATE journal_records SET payload_json=? WHERE record_id=?",
                               (_canonical_payload(payload), record_id))

    def test_complete_v1_and_v2_equal_original_restore_with_no_tail(self):
        for version in (1, 2):
            with self.subTest(version=version):
                path = self.directory / f"complete-{version}.sqlite3"
                with DurableJournal(path) as journal:
                    reference, values, _ = history(journal, version)
                result = self.inspect(reference, path)
                self.assertEqual(result.tail_status, TailStatus.COMPLETE_HISTORY)
                self.assertEqual(result.tail_records, ())
                self.assertEqual(result.unresolved_evidence, ())
                self.assertEqual(result.checkpoint_id, "checkpoint-3")
                self.assertEqual(result.covered_sequence, 16)
                self.assertEqual(candidate_state(result.candidate), fixture.state(values))
                self.assertEqual(candidate_state(result.candidate), fixture.restored_state(
                    bridge.restore_owners(path, session_config(), verified_genesis=reference)))

    def test_genesis_only_and_all_first_cycle_tails_never_create_a_candidate(self):
        for boundary in ("genesis", "started", "prepared", "observed"):
            with self.subTest(boundary=boundary):
                path = self.directory / f"first-{boundary}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = fixture.genesis(journal, values)
                    if boundary == "started":
                        fixture.begin(journal, reference, 0)
                    elif boundary == "observed":
                        values, _ = cycle(journal, reference, values, 0, 1070, commit=False)
                    elif boundary == "prepared":
                        original = journal.append
                        def interrupted(**kwargs):
                            record = original(**kwargs)
                            if kwargs["event_type"] == "OMS_PREPARED_BATCH":
                                raise KeyboardInterrupt("after prepared commit")
                            return record
                        with patch.object(journal, "append", side_effect=interrupted):
                            with self.assertRaises(KeyboardInterrupt):
                                cycle(journal, reference, values, 0, 1070, commit=False)
                    rows = journal.read_records()
                result = self.inspect(reference, path)
                self.assertIsNone(result.candidate)
                self.assertIsNone(result.checkpoint_id)
                self.assertIsNone(result.covered_sequence)
                self.assertEqual(result.tail_status, TailStatus.NO_COMPLETE_CHECKPOINT)
                self.assertEqual(result.tail_records, rows[1:])
                self.assertEqual(len(result.unresolved_evidence), 0 if boundary == "genesis" else 1)
                if boundary != "genesis":
                    self.assertEqual(result.unresolved_evidence[0].stage,
                        {"started": TailStatus.CYCLE_STARTED, "prepared": TailStatus.INTENT_PREPARED,
                         "observed": TailStatus.FEEDBACK_OBSERVED}[boundary])
                with self.assertRaises(bridge.RecoveryIncompleteError):
                    bridge.restore_owners(path, session_config(), verified_genesis=reference)

    def test_each_tail_stage_retains_exact_records_and_does_not_affect_candidate(self):
        for version in (1, 2):
            for boundary in ("started", "prepared", "observed"):
                with self.subTest(version=version, boundary=boundary):
                    path = self.directory / f"tail-{version}-{boundary}.sqlite3"
                    with DurableJournal(path) as journal:
                        values = runtime()
                        reference = fixture.genesis(journal, values)
                        values, _ = cycle(journal, reference, values, 0, 1040, version=version, events=fill_events())
                        expected = fixture.state(values)
                        if boundary == "started":
                            fixture.begin(journal, reference, 1)
                        elif boundary == "observed":
                            values, _ = cycle(journal, reference, values, 1, 1070, commit=False)
                        else:
                            original = journal.append
                            def interrupted(**kwargs):
                                record = original(**kwargs)
                                if kwargs["event_type"] == "OMS_PREPARED_BATCH":
                                    raise KeyboardInterrupt("prepared")
                                return record
                            with patch.object(journal, "append", side_effect=interrupted):
                                with self.assertRaises(KeyboardInterrupt):
                                    cycle(journal, reference, values, 1, 1070, commit=False)
                        tail = journal.read_records()[5:]
                        before = owner_snapshot(values)
                    result = self.inspect(reference, path)
                    self.assertEqual(result.tail_status, {"started": TailStatus.CYCLE_STARTED,
                        "prepared": TailStatus.INTENT_PREPARED, "observed": TailStatus.FEEDBACK_OBSERVED}[boundary])
                    self.assertEqual(result.tail_records, tail)
                    self.assertEqual(candidate_state(result.candidate), expected)
                    self.assertEqual(result.checkpoint_id, "checkpoint-0")
                    self.assertEqual(result.covered_sequence, 4)
                    self.assertEqual(owner_snapshot(values), before)
                    evidence = result.unresolved_evidence[0]
                    self.assertEqual(evidence.cycle_id, "decision-1")
                    self.assertEqual(evidence.intent_record_id, "intent-1")
                    self.assertEqual(evidence.feedback_record_id, "feedback-1")
                    self.assertEqual((evidence.decision_processed_at_ms, evidence.feedback_processed_at_ms), (5002, 5003))
                    with self.assertRaises(bridge.RecoveryIncompleteError):
                        bridge.restore_owners(path, session_config(), verified_genesis=reference)

    def test_main_historical_candidate_uncertain_tail_and_closed_gate_coexist(self):
        values = runtime()
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1040, events=fill_events())
        historical = fixture.state(values)
        values, pending = cycle(self.journal, reference, values, 1, 1070, commit=False)
        before = owner_snapshot(values)
        owner = RecoveryCoordinator()
        # The complete prefix has no responses. Any tail application would hit this trap.
        with patch.object(bridge, "apply_execution_response", side_effect=AssertionError("tail response applied")), \
             patch.object(bridge, "apply_execution_result", side_effect=AssertionError("tail accounted")):
            result = self.inspect(reference)
        self.assertEqual(candidate_state(result.candidate), historical)
        self.assertEqual(result.tail_status, TailStatus.FEEDBACK_OBSERVED)
        self.assertEqual(result.tail_records, self.journal.read_records()[5:])
        evidence = result.unresolved_evidence[0]
        self.assertEqual(evidence.observed_responses, pending.feedback_result.advance_result.execution_responses)
        self.assertEqual(len(evidence.observed_responses), 2)
        self.assertEqual(evidence.observed_responses[0].response_type, ExecutionResponseType.FILL_RECEIVED)
        self.assertEqual(candidate_state(result.candidate)["accounting"]["base_quantity"], "0")
        self.assertEqual(candidate_state(result.candidate)["processed_fill_ids"], [])
        self.assertEqual(values["accounting_state"].base_quantity, Decimal("0.4"))
        origin = [entry["decision_id"] for entry in candidate_state(result.candidate)["audit"]
                  if entry["prepared_command"] is not None
                  and entry["prepared_command"]["order"]["client_order_id"] == evidence.observed_responses[0].client_order_id]
        self.assertEqual(origin, ["decision-0"])
        self.assertEqual(evidence.feedback_processed_at_ms, 5003)
        self.assertNotEqual(evidence.observed_responses[0].processed_at_ms, 5003)
        self.assertEqual(owner.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(owner.is_open)
        with self.assertRaises(RecoveryGateError):
            owner.transition_to(RecoveryState.RUNNING)
        with self.assertRaises(RecoveryGateError):
            owner.run_paper_step(**arguments(values))
        self.assertEqual(owner_snapshot(values), before)
        self.assertFalse(any(field.name in {"authorized", "safe_to_run"} for field in fields(RecoveryInspection)))

    def test_prepared_place_and_cancel_evidence_preserve_exact_terms_and_ids(self):
        for command_type in ("PLACE", "CANCEL"):
            with self.subTest(command_type=command_type):
                path = self.directory / f"command-{command_type}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = fixture.genesis(journal, values)
                    index = 0
                    if command_type == "CANCEL":
                        values, _ = cycle(journal, reference, values, 0, 1070)
                        index = 1
                    original = journal.append
                    def interrupted(**kwargs):
                        record = original(**kwargs)
                        if kwargs["event_type"] == "OMS_PREPARED_BATCH":
                            raise SystemExit("prepared")
                        return record
                    with patch.object(journal, "append", side_effect=interrupted):
                        with self.assertRaises(SystemExit):
                            cycle(journal, reference, values, index, 1140, commit=False, kill=command_type == "CANCEL")
                    payload = json.loads(journal.read_records()[-1].payload_json)
                evidence = self.inspect(reference, path).unresolved_evidence[0]
                self.assertEqual(len(evidence.prepared_commands), 1)
                prepared = evidence.prepared_commands[0]
                self.assertEqual(prepared.command.command_type.value, command_type)
                self.assertEqual(codec.prepared_payload(prepared), payload["commands"][0])
                self.assertEqual(prepared.order.client_order_id, "r36-00000001")
                if command_type == "CANCEL":
                    self.assertIsNotNone(prepared.order.exchange_order_id)
                else:
                    self.assertIsNone(prepared.order.exchange_order_id)
                self.assertEqual(evidence.observed_responses, ())
                self.assertIsNone(evidence.final_time_ms)

    def test_f02_real_effects_without_returned_feedback_are_not_claimed_absent(self):
        values = runtime()
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1040, events=fill_events())
        expected = fixture.state(values)
        paper = values["paper_exchange"]
        original = paper._process_event
        failure = SystemExit("F02 after real Paper effect")
        def interrupted(event):
            original(event)
            raise failure
        with patch.object(paper, "_process_event", side_effect=interrupted):
            with self.assertRaises(SystemExit) as caught:
                cycle(self.journal, reference, values, 1, 1070, commit=False)
        self.assertIs(caught.exception, failure)
        self.assertTrue(paper.failed)
        self.assertEqual(paper.get_order("r36-00000001").filled_quantity, 0.4)
        result = self.inspect(reference)
        self.assertEqual(result.tail_status, TailStatus.INTENT_PREPARED)
        self.assertEqual(result.unresolved_evidence[0].observed_responses, ())
        self.assertEqual(candidate_state(result.candidate), expected)
        with self.assertRaises(bridge.RecoveryIncompleteError):
            bridge.restore_owners(self.path, session_config(), verified_genesis=reference)

    def test_checkpoint_commit_denial_and_lost_ack_resolve_only_visible_records(self):
        for committed in (False, True):
            with self.subTest(committed=committed):
                path = self.directory / f"ambiguous-{committed}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = fixture.genesis(journal, values)
                    values, _ = cycle(journal, reference, values, 0, 1040, events=fill_events())
                    prefix = fixture.state(values)
                    values, completed = cycle(journal, reference, values, 1, 1070, commit=False)
                    if committed:
                        failure = sqlite3.OperationalError("COMMIT ACK lost")
                        class LostAckConnection(sqlite3.Connection):
                            def execute(connection, sql, *args):
                                result = super().execute(sql, *args)
                                if sql == "COMMIT":
                                    raise failure
                                return result
                        journal._connection.close()
                        journal._connection = sqlite3.connect(path, isolation_level=None, factory=LostAckConnection)
                    else:
                        journal._connection.set_authorizer(lambda action, first, *_:
                            sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT" else sqlite3.SQLITE_OK)
                    with self.assertRaises(JournalStorageError):
                        checkpoint(journal, reference, values, completed, 1)
                result = self.inspect(reference, path)
                self.assertEqual(result.tail_status, TailStatus.COMPLETE_HISTORY if committed else TailStatus.FEEDBACK_OBSERVED)
                self.assertNotEqual(result.tail_status, TailStatus.COMMIT_AMBIGUOUS)
                self.assertEqual(result.checkpoint_id, "checkpoint-1" if committed else "checkpoint-0")
                self.assertEqual(candidate_state(result.candidate), fixture.state(values) if committed else prefix)
                with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                    count = connection.execute("SELECT count(*) FROM journal_records WHERE record_id='checkpoint-1'").fetchone()[0]
                    self.assertEqual(count, 1 if committed else 0)
                if not committed:
                    with self.assertRaises(bridge.RecoveryIncompleteError):
                        bridge.restore_owners(path, session_config(), verified_genesis=reference)

    def test_corrupt_or_foreign_tail_never_falls_back_to_valid_checkpoint(self):
        for kind in ("unknown", "foreign", "gap", "noncanonical", "schema"):
            with self.subTest(kind=kind):
                path = self.directory / f"corrupt-{kind}.sqlite3"
                with DurableJournal(path) as journal:
                    reference, values, _ = history(journal)
                    fixture.begin(journal, reference, 4)
                with closing(sqlite3.connect(path)) as connection, connection:
                    if kind == "unknown":
                        connection.execute("UPDATE journal_records SET event_type='UNKNOWN' WHERE sequence=18")
                    elif kind == "foreign":
                        connection.execute("UPDATE journal_records SET session_id='foreign' WHERE sequence=18")
                    elif kind == "gap":
                        connection.execute("DELETE FROM journal_records WHERE sequence=6")
                    elif kind == "schema":
                        connection.execute("PRAGMA user_version=2")
                    else:
                        connection.execute("UPDATE journal_records SET payload_json='{} ' WHERE sequence=18")
                with self.assertRaises((bridge.RecoveryStateError, JournalIntegrityError, JournalCompatibilityError)):
                    self.inspect(reference, path)

    def test_all_checkpoint_digests_and_audit_deltas_are_checked_before_return(self):
        reference, _, _ = history(self.journal)
        fixture.begin(self.journal, reference, 4)
        mutations = (
            ("checkpoint-0", lambda p: p.update(state_sha256="0"*64), False),
            ("checkpoint-1", lambda p: p["state"]["audit"].update(from_entry=0), True),
            ("checkpoint-2", lambda p: p["state"]["audit"]["entries"].pop(), True),
            ("checkpoint-3", lambda p: p["state"].update(owners_sha256="0"*64), True),
        )
        for index, (record_id, mutation, rehash) in enumerate(mutations):
            with self.subTest(record_id=record_id):
                path = self.copied(f"checkpoint-damage-{index}")
                self.alter(path, record_id, mutation, rehash)
                with self.assertRaises(bridge.RecoveryStateError):
                    self.inspect(reference, path)

    def test_malformed_tail_payloads_and_versions_are_rejected(self):
        values = runtime()
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1040, events=fill_events())
        values, _ = cycle(self.journal, reference, values, 1, 1070, commit=False)
        changes = (
            ("intent-1", lambda p: p.update(commands={})),
            ("intent-1", lambda p: p.update(payload_version=True)),
            ("intent-1", lambda p: p.update(extra="unknown")),
            ("intent-1", lambda p: p["risk"].update(error=7)),
            ("feedback-1", lambda p: p.update(version=2)),
            ("feedback-1", lambda p: p["execution_responses"][0]["fill_quantity"].update(value="invalid")),
            ("feedback-1", lambda p: p["execution_responses"][0].update(client_order_id="")),
            ("feedback-1", lambda p: p.update(final_time_ms=True)),
            ("feedback-1", lambda p: p["processed_event_metadata"].reverse()),
            ("feedback-1", lambda p: p["processed_event_metadata"][0].update(priority=99)),
        )
        for index, (record_id, change) in enumerate(changes):
            with self.subTest(record_id=record_id, change=index):
                path = self.copied(f"payload-{index}")
                self.alter(path, record_id, change)
                with self.assertRaises((bridge.RecoveryStateError, JournalCompatibilityError)):
                    self.inspect(reference, path)

    def test_global_fill_conflicts_in_tail_are_rejected_without_application(self):
        for field, replacement in (("fill_quantity",0.1), ("fill_price",98.0), ("exchange_timestamp_ms",1049),
                                   ("reason","altered"), ("client_order_id","another-client"), ("exchange_order_id","another-exchange")):
            with self.subTest(field=field):
                path = self.directory / f"fill-{field}.sqlite3"
                with DurableJournal(path) as journal:
                    values = runtime()
                    reference = fixture.genesis(journal, values)
                    values, first = cycle(journal, reference, values, 0, 1070, events=fill_events())
                    old_fill = first.feedback_result.advance_result.execution_responses[0]
                    paper = values["paper_exchange"]
                    original = paper.advance_to
                    def observed(target):
                        result = original(target)
                        return replace(result, execution_responses=(replace(old_fill, processed_at_ms=target, **{field:replacement}),))
                    with patch.object(paper, "advance_to", side_effect=observed):
                        if field in ("client_order_id", "exchange_order_id"):
                            with self.assertRaises(ValueError):
                                cycle(journal, reference, values, 1, 1140, commit=False)
                        else:
                            values, _ = cycle(journal, reference, values, 1, 1140, commit=False)
                    before = owner_snapshot(values)
                with self.assertRaisesRegex(bridge.RecoveryStateError,"global fill identity/ownership/payload"):
                    self.inspect(reference,path)
                self.assertEqual(owner_snapshot(values),before)

    def test_compatible_duplicate_fill_remains_unapplied_tail_evidence(self):
        values = runtime()
        reference = fixture.genesis(self.journal,values)
        values, first = cycle(self.journal,reference,values,0,1070,events=fill_events())
        expected = fixture.state(values)
        old_fill = first.feedback_result.advance_result.execution_responses[0]
        original = values["paper_exchange"].advance_to
        with patch.object(values["paper_exchange"],"advance_to",side_effect=lambda target:
                          replace(original(target),execution_responses=(replace(old_fill,processed_at_ms=target),))):
            values, _ = cycle(self.journal,reference,values,1,1140,commit=False)
        result = self.inspect(reference)
        self.assertEqual(candidate_state(result.candidate),expected)
        self.assertEqual(len(result.candidate.read_snapshot()["fill_responses"]),1)
        self.assertEqual(len(result.unresolved_evidence[0].observed_responses),1)
        self.assertEqual(result.unresolved_evidence[0].observed_responses[0].fill_id,old_fill.fill_id)

    def test_unknown_client_response_is_retained_as_evidence_without_adoption(self):
        values = runtime()
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1070)
        expected = fixture.state(values)
        original = values["paper_exchange"].advance_to
        orphan = ExecutionResponse(ExecutionResponseType.FILL_RECEIVED,"unknown-client","unknown-exchange",1140,
                                   1140,fill_id="unknown-fill",fill_quantity=0.1,fill_price=100.0)
        with patch.object(values["paper_exchange"],"advance_to",side_effect=lambda target:
                          replace(original(target),execution_responses=(orphan,))):
            with self.assertRaises(ValueError):
                cycle(self.journal,reference,values,1,1140,commit=False)
        result = self.inspect(reference)
        self.assertEqual(result.unresolved_evidence[0].observed_responses,(orphan,))
        self.assertEqual(candidate_state(result.candidate),expected)
        self.assertNotIn("unknown-client",[order["client_order_id"] for order in candidate_state(result.candidate)["orders"]])

    def test_candidate_equivalence_with_tail_cross_process_after_owner_destruction(self):
        reference, values, _ = history(self.journal)
        expected = fixture.state(values)
        values, _ = cycle(self.journal,reference,values,4,1250,commit=False)
        tail = [fixture.record_payload(item) for item in self.journal.read_records()[17:]]
        anchor = fixture.record_payload(reference)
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
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_tests.test_state_bridge import restored_state, record_payload
reference = JournalRecord(**json.loads(sys.stdin.read()))
with patch.object(PaperExchange,'submit_place',side_effect=AssertionError('PLACE')), \\
     patch.object(PaperExchange,'submit_cancel',side_effect=AssertionError('CANCEL')), \\
     patch.object(PaperExchange,'advance_to',side_effect=AssertionError('advance')), \\
     patch.object(oms_paper_adapter,'route_prepared_command',side_effect=AssertionError('route')):
    result = inspect_recovery_history(sys.argv[1],session_config(),verified_genesis=reference)
    print(json.dumps(dict(state=result.candidate.read_snapshot()["owners"],tail=[record_payload(r) for r in result.tail_records],
                         status=result.tail_status.value,checkpoint=result.checkpoint_id),sort_keys=True))
"""
        process = subprocess.run([sys.executable,"-B","-c",script,str(self.path)],cwd=ROOT,
                                 input=json.dumps(anchor),capture_output=True,text=True,timeout=30)
        self.assertEqual(process.returncode,0,process.stderr)
        actual = json.loads(process.stdout)
        self.assertEqual(actual["state"],expected)
        self.assertEqual(actual["tail"],tail)
        self.assertEqual(actual["status"],"T03")
        self.assertEqual(actual["checkpoint"],"checkpoint-3")

    def test_no_routing_append_retry_or_original_owner_mutation_on_any_outcome(self):
        reference, values, _ = history(self.journal)
        values, _ = cycle(self.journal,reference,values,4,1250,commit=False)
        before = owner_snapshot(values)
        data = self.path.read_bytes()
        with patch.object(PaperExchange,"submit_place",side_effect=AssertionError("PLACE")), \
             patch.object(PaperExchange,"submit_cancel",side_effect=AssertionError("CANCEL")), \
             patch.object(PaperExchange,"advance_to",side_effect=AssertionError("advance")), \
             patch.object(oms_paper_adapter,"route_prepared_command",side_effect=AssertionError("route")), \
             patch.object(DurableJournal,"append",side_effect=AssertionError("append")):
            first = self.inspect(reference)
            second = self.inspect(reference)
        self.assertEqual(self.path.read_bytes(),data)
        self.assertEqual(owner_snapshot(values),before)
        self.assertIsNot(first.candidate,second.candidate)
        self.assertFalse(hasattr(first.candidate,"order_store"))
        self.assertEqual(candidate_state(first.candidate),candidate_state(second.candidate))
        with self.assertRaises(FrozenInstanceError):
            first.tail_status = TailStatus.COMPLETE_HISTORY
        with self.assertRaises(FrozenInstanceError):
            first.unresolved_evidence[0].cycle_id = "changed"

    def test_config_genesis_and_missing_database_are_rejected_without_creation(self):
        reference, _, _ = history(self.journal)
        config = session_config()
        changed = replace(config,max_order_notional=replace(config.max_order_notional,limit=Decimal("151")))
        for anchor,cfg in ((None,config),(replace(reference,session_id="fake"),config),(reference,changed)):
            with self.subTest(anchor=anchor,config=cfg):
                with self.assertRaises(bridge.RecoveryStateError):
                    self.inspect(anchor,config=cfg)
        absent = self.directory / "absent.sqlite3"
        with self.assertRaises(bridge.RecoveryIncompleteError):
            self.inspect(reference,absent)
        self.assertFalse(absent.exists())

    def test_inspection_uses_one_streaming_scan_one_prefix_projection_and_read_only_sqlite(self):
        reference, values, _ = history(self.journal)
        values, _ = cycle(self.journal,reference,values,4,1250,commit=False)
        original_connect = sqlite3.connect
        seen = []
        def connect(*args,**kwargs):
            seen.append((args,kwargs))
            return original_connect(*args,**kwargs)
        with patch.object(inspection_module.sqlite3,"connect",side_effect=connect), \
             patch.object(DurableJournal,"_read_checked",wraps=DurableJournal._read_checked) as checked_read, \
             patch.object(inspection_module,"_history",wraps=inspection_module._history) as scan, \
             patch.object(inspection_module,"_restore_state",wraps=inspection_module._restore_state) as projection, \
             patch.object(bridge,"_prefix_digest",side_effect=AssertionError("nested prefix digest")):
            result = self.inspect(reference)
        self.assertEqual(len(seen),1)
        self.assertTrue(seen[0][0][0].endswith("?mode=ro"))
        scan.assert_called_once()
        checked_read.assert_called_once()
        projection.assert_called_once()
        self.assertEqual(len(projection.call_args.args[2]),4)
        self.assertEqual(result.tail_status,TailStatus.FEEDBACK_OBSERVED)

    def test_informative_inspection_cost_against_restore_of_same_40_cycle_prefix(self):
        values = runtime()
        reference = fixture.genesis(self.journal,values)
        for index in range(40):
            offset = 2.0*((index//6)%2)
            values["market_state"] = replace(values["market_state"],best_bid=99.95+offset,best_ask=100.05+offset)
            values, _ = cycle(self.journal,reference,values,index,1040+40*index,
                              events=fill_events() if index==0 else (),kill=index>=37)
        prefix = self.copied("performance-prefix")
        values, _ = cycle(self.journal,reference,values,40,2670,commit=False)
        elapsed = {"restore":[],"inspect_complete":[],"inspect_tail":[]}
        for _ in range(3):
            for label in elapsed:
                start = perf_counter_ns()
                if label=="restore":
                    candidate = bridge.restore_owners(prefix,session_config(),verified_genesis=reference)
                else:
                    candidate = self.inspect(reference,prefix if label=="inspect_complete" else self.path).candidate
                elapsed[label].append((perf_counter_ns()-start)/1e6)
                actual = fixture.restored_state(candidate) if label=="restore" else candidate_state(candidate)
                self.assertEqual(actual,candidate_state(self.inspect(reference,prefix).candidate))
        print("A0_INSPECTION_MEASUREMENTS "+json.dumps(dict(cycles=40,repetitions=3,
            raw_ms=elapsed,median_ms={key:statistics.median(value) for key,value in elapsed.items()}),sort_keys=True),flush=True)

    def test_start_declared_ids_cannot_reuse_a_previous_record_or_each_other(self):
        reference, _, _ = history(self.journal)
        fixture.begin(self.journal, reference, 4)
        for value in ("intent-0", "feedback-0", "start-4", "feedback-4"):
            with self.subTest(declared_intent=value):
                path = self.copied(f"reused-{value}")
                self.alter(path, "start-4", lambda payload: payload.update(intent_record_id=value))
                with self.assertRaises(bridge.RecoveryStateError):
                    self.inspect(reference, path)

    def test_exact_numbers_original_baselines_and_large_counter_survive_inspection(self):
        from risk.risk_files.risk_models import Reading
        values = runtime()
        values["id_generator"].next_sequence = 2**53 + 1
        values["accounting_state"] = replace(values["accounting_state"], quote_quantity=Decimal("1000.00"))
        values["risk_session"] = replace(values["risk_session"], baseline_equity_quote=Reading.unavailable("MARK_UNAVAILABLE"))
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1070)
        expected = fixture.state(values)
        fixture.begin(self.journal, reference, 1)
        result = self.inspect(reference)
        self.assertEqual(candidate_state(result.candidate), expected)
        self.assertEqual(candidate_state(result.candidate)["id_generator"]["next_sequence"], 2**53 + 1)
        self.assertEqual(Decimal(candidate_state(result.candidate)["accounting"]["quote_quantity"]).as_tuple(), Decimal("1000.00").as_tuple())
        self.assertEqual(candidate_state(result.candidate)["risk_session"]["baseline_equity_quote"], codec.session_payload(values["risk_session"])["baseline_equity_quote"])

    def test_unsealed_semantically_valid_change_is_not_claimed_authentic_or_applied(self):
        # Deliberate observability limit: R1-E's unsealed record has no own hash.
        values = runtime()
        reference = fixture.genesis(self.journal, values)
        values, _ = cycle(self.journal, reference, values, 0, 1040, events=fill_events())
        expected = fixture.state(values)
        values, _ = cycle(self.journal, reference, values, 1, 1070, commit=False)
        path = self.copied("unsealed-valid-change")
        self.alter(path, "feedback-1", lambda payload:
                   payload["execution_responses"][0].update(reason="SEMANTICALLY_VALID_CHANGED_REASON"))
        result = self.inspect(reference, path)
        self.assertEqual(result.tail_status, TailStatus.FEEDBACK_OBSERVED)
        self.assertEqual(candidate_state(result.candidate), expected)
        self.assertEqual(result.unresolved_evidence[0].observed_responses[0].reason, "SEMANTICALLY_VALID_CHANGED_REASON")

    def test_empty_feedback_cannot_regress_the_previously_observed_paper_clock(self):
        reference, values, _ = history(self.journal)
        values, _ = cycle(self.journal, reference, values, 4, 1250, commit=False)
        path = self.copied("regressed-empty-feedback")
        payload = json.loads(self.journal.read_records()[-1].payload_json)
        self.assertEqual(payload["execution_responses"], [])
        self.assertEqual(payload["processed_event_metadata"], [])
        self.alter(path, "feedback-4", lambda value: value.update(final_time_ms=1209))
        with self.assertRaisesRegex(bridge.RecoveryStateError, "Paper feedback clock regressed"):
            self.inspect(reference, path)
