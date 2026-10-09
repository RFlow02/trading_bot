"""Immutable historical data versus mutable isolated reconstruction owners."""

from dataclasses import asdict, fields, FrozenInstanceError, replace
from decimal import Decimal
import gc
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config
from oms.oms_files.order_store import OrderStore
from recovery.recovery_files.durable_journal import DurableJournal, _canonical_payload
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files import history_inspection as inspection, state_bridge as bridge, state_codec as codec
from recovery.recovery_files.history_inspection import HistoricalCandidate, inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_tests import test_history_inspection as history_fixture, test_state_bridge as bridge_fixture
from risk.risk_files.risk_models import Reading


ROOT = Path(__file__).resolve().parents[2]


class HistoricalCandidateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a01-candidate-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def complete(self, name="journal", version=2):
        path = self.directory/f"{name}.sqlite3"
        with DurableJournal(path) as journal:
            reference, values, _ = history_fixture.history(journal, version)
        return path, reference, values

    def inspect(self, path, reference):
        return inspect_recovery_history(path,session_config(),verified_genesis=reference)

    def test_all_fields_are_frozen_primitive_values_with_valid_content_digest(self):
        path, reference, _ = self.complete()
        candidate = self.inspect(path,reference).candidate
        self.assertIs(type(candidate),HistoricalCandidate)
        for field in fields(candidate):
            with self.subTest(field=field.name):
                self.assertIn(type(getattr(candidate,field.name)),(str,int))
                with self.assertRaises(FrozenInstanceError):
                    setattr(candidate,field.name,"changed")
        self.assertFalse(hasattr(candidate,"__dict__"))
        self.assertEqual(candidate.snapshot_sha256,codec.digest(candidate.read_snapshot()))
        self.assertEqual(candidate.session_id,reference.session_id)
        self.assertEqual(candidate.checkpoint_id,"checkpoint-3")
        self.assertEqual(candidate.covered_sequence,16)

    def test_no_mutable_owner_index_audit_generator_clock_or_owner_contract_is_exposed(self):
        path, reference, _ = self.complete()
        candidate = self.inspect(path,reference).candidate
        for name in ("order_store","orders_by_client_id","client_id_by_exchange_id","audit_trail",
                     "append","id_generator","next_id","local_time_guard","last_local_ms",
                     "accounting_state","risk_session","processed_fill_ids","fill_responses","advance_to"):
            with self.subTest(name=name):
                with self.assertRaises(AttributeError):
                    getattr(candidate,name)
        self.assertNotIsInstance(candidate,OrderStore)
        self.assertNotIsInstance(candidate,bridge.RestoredOwners)
        with self.assertRaises(AttributeError):
            bridge_fixture.restored_state(candidate)
        store = OrderStore()
        with self.assertRaisesRegex(ValueError,"OrderState"):
            store.add(candidate)
        self.assertEqual(store.orders_by_client_id,{})

    def test_consultation_copies_are_independent_for_every_nested_owner_and_registry(self):
        path, reference, _ = self.complete()
        candidate = self.inspect(path,reference).candidate
        original = candidate.snapshot_json
        first, second = candidate.read_snapshot(), candidate.read_snapshot()
        first["owners"]["orders"][0]["filled_quantity"] = {"type":"int","value":"999"}
        first["owners"]["exchange_index"].clear()
        first["owners"]["audit"].append({"event_type":"FORGED"})
        first["owners"]["accounting"]["quote_quantity"] = "0"
        first["owners"]["processed_fill_ids"].append("fake")
        first["owners"]["risk_session"]["latch"]["trigger_codes"].append("fake")
        first["owners"]["id_generator"]["next_sequence"] = 999
        first["owners"]["last_local_ms"] = 0
        first["fill_responses"].clear()
        first["risk_config"].clear()
        self.assertNotEqual(first,second)
        self.assertEqual(candidate.snapshot_json,original)
        self.assertEqual(candidate.read_snapshot(),second)
        self.assertEqual(self.inspect(path,reference).candidate,candidate)

    def test_complete_v1_v2_exact_bridge_state_registry_and_risk_configuration(self):
        for version in (1,2):
            with self.subTest(version=version):
                path, reference, values = self.complete(f"complete-{version}",version)
                candidate = self.inspect(path,reference).candidate
                restored = bridge.restore_owners(path,session_config(),verified_genesis=reference)
                snapshot = candidate.read_snapshot()
                self.assertEqual(snapshot["owners"],bridge_fixture.state(values))
                self.assertEqual(snapshot["owners"],bridge_fixture.restored_state(restored))
                self.assertEqual(snapshot["fill_responses"],[_response(item) for item in restored.fill_responses])
                self.assertEqual(snapshot["risk_config"],codec.config_payload(restored.risk_session.risk_config))
                self.assertEqual(candidate.snapshot_json,_canonical_payload(snapshot))
                self.assertEqual(len(snapshot["fill_responses"]),1)

    def test_each_pending_tail_keeps_exact_same_candidate_and_native_restore_refuses(self):
        for version in (1,2):
            for stage in ("started","prepared","feedback"):
                with self.subTest(version=version,stage=stage):
                    path, reference, values = self.complete(f"tail-{version}-{stage}",version)
                    before = self.inspect(path,reference).candidate
                    with DurableJournal(path) as journal:
                        if stage=="started":
                            bridge_fixture.begin(journal,reference,4)
                        elif stage=="feedback":
                            history_fixture.cycle(journal,reference,values,4,1250,commit=False)
                        else:
                            append = journal.append
                            def interrupted(**kwargs):
                                result = append(**kwargs)
                                if kwargs["event_type"]=="OMS_PREPARED_BATCH":
                                    raise SystemExit("prepared committed")
                                return result
                            with patch.object(journal,"append",side_effect=interrupted):
                                with self.assertRaises(SystemExit):
                                    history_fixture.cycle(journal,reference,values,4,1250,commit=False)
                        tail = journal.read_records()[17:]
                    after = self.inspect(path,reference)
                    self.assertEqual(after.candidate,before)
                    self.assertEqual(after.tail_records,tail)
                    with self.assertRaises(bridge.RecoveryIncompleteError):
                        bridge.restore_owners(path,session_config(),verified_genesis=reference)

    def test_mutable_rebuilder_owners_remain_internal_and_cannot_change_exported_data(self):
        path, reference, _ = self.complete()
        restore = inspection._restore_state
        captured = []
        def rebuild(*args,**kwargs):
            owners = restore(*args,**kwargs)
            captured.append(owners)
            return owners
        with patch.object(inspection,"_restore_state",side_effect=rebuild):
            candidate = self.inspect(path,reference).candidate
        self.assertEqual(len(captured),1)
        owners = captured[0]
        owners.order_store.orders_by_client_id.clear()
        owners.order_store.client_id_by_exchange_id.clear()
        owners.audit_trail.append(owners.audit_trail.entries()[-1])
        owners.id_generator.next_id()
        owners.local_time_guard.accept(owners.local_time_guard.last_local_ms + 1)
        self.assertEqual(self.inspect(path,reference).candidate,candidate)

    def test_invalid_metadata_mutable_values_noncanonical_snapshot_and_digest_are_rejected(self):
        path, reference, _ = self.complete()
        candidate = self.inspect(path,reference).candidate
        invalid = [dict(session_id=""),dict(session_id="bad\x00id"),dict(checkpoint_id=" "),
                   dict(covered_sequence=True),dict(covered_sequence=-1),dict(snapshot_json={}),
                   dict(snapshot_json="[]"),dict(snapshot_json="{}"),dict(snapshot_sha256=[]),
                   dict(snapshot_sha256="0"*64),dict(snapshot_json=json.dumps(candidate.read_snapshot(),indent=2))]
        for changes in invalid:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    replace(candidate,**changes)
        self.assertEqual(self.inspect(path,reference).candidate,candidate)

    def test_exact_decimals_baselines_large_counter_and_clock_are_preserved(self):
        path = self.directory/"exact.sqlite3"
        values = runtime()
        values["id_generator"].next_sequence = 2**53+1
        values["accounting_state"] = replace(values["accounting_state"],quote_quantity=Decimal("1000.00"))
        values["risk_session"] = replace(values["risk_session"],baseline_equity_quote=Reading.unavailable("MARK_UNAVAILABLE"))
        with DurableJournal(path) as journal:
            reference = bridge_fixture.genesis(journal,values)
            values, _ = history_fixture.cycle(journal,reference,values,0,1070)
        state = self.inspect(path,reference).candidate.read_snapshot()["owners"]
        self.assertEqual(state,bridge_fixture.state(values))
        self.assertEqual(state["accounting"]["quote_quantity"],"1000.00")
        self.assertEqual(state["id_generator"]["next_sequence"],2**53+1)
        self.assertEqual(state["risk_session"]["baseline_equity_quote"]["cause"],"MARK_UNAVAILABLE")
        self.assertEqual(state["last_local_ms"],5001)

    def test_cross_process_v1_v2_snapshot_digest_metadata_and_tail_are_identical(self):
        script = r'''
from dataclasses import asdict
import json, sys
from unittest.mock import patch
from integration.integration_tests.test_risk_paper_closed_loop import session_config
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files import oms_paper_adapter
from recovery.recovery_files.durable_journal import DurableJournal, JournalRecord
from recovery.recovery_files.history_inspection import inspect_recovery_history
reference = JournalRecord(**json.loads(sys.stdin.read()))
with patch.object(PaperExchange,"advance_to",side_effect=AssertionError("advance")), \
     patch.object(PaperExchange,"submit_place",side_effect=AssertionError("PLACE")), \
     patch.object(PaperExchange,"submit_cancel",side_effect=AssertionError("CANCEL")), \
     patch.object(oms_paper_adapter,"route_prepared_command",side_effect=AssertionError("route")), \
     patch.object(DurableJournal,"append",side_effect=AssertionError("append")):
    result = inspect_recovery_history(sys.argv[1],session_config(),verified_genesis=reference)
print(json.dumps(dict(candidate=asdict(result.candidate),tail=[asdict(r) for r in result.tail_records],status=result.tail_status.value)))
'''
        for version in (1,2):
            with self.subTest(version=version):
                path, reference, values = self.complete(f"process-{version}",version)
                with DurableJournal(path) as journal:
                    history_fixture.cycle(journal,reference,values,4,1250,commit=False)
                result = self.inspect(path,reference)
                expected = dict(candidate=asdict(result.candidate),tail=[asdict(r) for r in result.tail_records],
                                status=result.tail_status.value)
                del values, result
                gc.collect()
                child = subprocess.run([sys.executable,"-B","-c",script,str(path)],cwd=ROOT,
                    input=json.dumps(asdict(reference)),capture_output=True,text=True,timeout=20)
                self.assertEqual(child.returncode,0,child.stderr)
                self.assertEqual(json.loads(child.stdout),expected)

    def test_restore_returns_compatible_mutable_owners_without_authorizing_running(self):
        path, reference, _ = self.complete()
        owners = bridge.restore_owners(path,session_config(),verified_genesis=reference)
        self.assertIsInstance(owners,bridge.RestoredOwners)
        self.assertIsInstance(owners.order_store,OrderStore)
        before = owners.id_generator.next_sequence
        owners.id_generator.next_id()
        self.assertEqual(owners.id_generator.next_sequence,before+1)
        owner = RecoveryCoordinator()
        self.assertEqual(owner.state,RecoveryState.BOOT_SAFE)
        self.assertFalse(owner.is_open)
        with self.assertRaises(RecoveryGateError):
            owner.transition_to(RecoveryState.RUNNING)
