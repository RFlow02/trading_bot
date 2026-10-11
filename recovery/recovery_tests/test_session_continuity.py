"""Verified economic succession and compact checkpoints on real Paper/SQLite."""

from dataclasses import asdict, replace
from decimal import Decimal
import inspect
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from integration.integration_files import paper_decision_cycle as decision
from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_tests.test_risk_paper_closed_loop import runtime, fill_events
from quote_engine.quote_files.quote_engine import QuoteDecision, QuoteLevel
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files import fresh_session as fresh, session_lineage as lineage, state_codec as codec, durable_journal as journal_policy
from recovery.recovery_files.durable_journal import DurableJournal, JournalCompatibilityError, _canonical_payload
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import ComparisonStatus, reconcile_paper_state
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_files.session_ownership import SessionLease
from recovery.recovery_files.state_bridge import record_state_checkpoint, restore_owners, _state
from recovery.recovery_tests.test_supervised_session import ROOT, initialize, cycle, market_at, private_session, records
from risk.risk_files.risk_models import LatchPhase, RiskLatch


def with_accounting(accounting):
    values = runtime()
    session = start_risk_session(accounting, values["market_state"], values["risk_session"].risk_config,
                                RiskLatch(LatchPhase.NORMAL, None, (), None))
    return dict(accounting_state=accounting, risk_session=session)


def economic_session(owner, root, accounting):
    """Real full buy/sell with one controlled, validated quote-output fixture.

    The generated strategy caps ASK by mid notional, leaving grid dust on a
    full close. For succession accounting we supply one explicit QuoteDecision
    selling exactly the available base. Real OMS funding/Risk/Paper/Accounting
    and checkpoint projection validate it; it is not a claim about strategy
    output. No Accounting mutation, fabricated profit or production change.
    """
    values = runtime()
    config = replace(values["quote_config"], bid_target_notional=100.1, ask_target_notional=100.1)
    inventory = replace(values["inventory_config"], k_skew_strength=0., min_base_ratio=0., max_base_ratio=1.)
    snapshot = initialize(owner, root, quote_config=config, inventory_config=inventory, **with_accounting(accounting))
    first = cycle(owner, events=fill_events(quantity=1.))
    assert first.feedback_result.accounting_state.base_quantity == Decimal("1.0")
    quote = QuoteDecision(True, "BTC/USDT", 100., 10., (),
                          (QuoteLevel("ASK", 1, 100.05, 100.05, 5.),), "controlled_close_fixture")
    sell = fill_events("ASK", 1., 1120)
    with patch.object(decision, "generate_quotes", return_value=quote):
        second = cycle(owner, 1070, 1140, events=sell)
    assert second.feedback_result.accounting_state.base_quantity == 0
    stale = replace(market_at(1140), ticker_received_ms=0)
    final = cycle(owner, 1140, 1210, market_state=stale)
    owner.halt()
    assert owner.session_snapshot.quarantine_reason is None
    return snapshot, final.feedback_result.accounting_state


def evidence(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}


def legacy_session(owner, root):
    """Generate native A.3 v1 output; only the three version changes are undone.

    Real genesis/checkpoint/clean validators remain installed. This recreates
    the old format, not a retroactive certificate in an operational domain.
    """
    save, checkpoint = fresh._save_new, record_state_checkpoint
    def old_certificate(path, payload):
        if path.name == "clean_halt.json":
            payload = dict(payload, version=1)
            payload.pop("lineage_sha256")
        return save(path, payload)
    def old_checkpoint(*args, **kwargs):
        return checkpoint(*args, **dict(kwargs, payload_version=1))
    with patch.object(journal_policy, "NEW_JOURNAL_MODE", "DELETE"), \
         patch.object(fresh, "register_session", side_effect=lambda root, links, raw, genesis: lineage._link(genesis, None)), \
         patch.object(fresh, "record_state_checkpoint", side_effect=old_checkpoint), \
         patch.object(fresh, "_save_new", side_effect=old_certificate):
        snapshot = initialize(owner, root, empty=True)
        cycle(owner)
        owner.halt()
    return snapshot


class SessionTestSupport(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a31-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "domain"

    def owner(self):
        owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(owner)._close() if private_session(owner) is not None else None)
        return owner

    def clean(self, root=None, **changes):
        owner = self.owner()
        snapshot = initialize(owner, root or self.root, empty=True, **changes)
        owner.halt()
        return snapshot

    def denied(self, root=None, **changes):
        root = root or self.root
        directories = set(root.glob("session-*"))
        owner = self.owner()
        with self.assertRaises((fresh.FreshSessionError, ValueError)):
            initialize(owner, root, empty=True, **changes)
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertFalse(owner.is_open)
        self.assertEqual(set(root.glob("session-*")), directories)
        with self.assertRaises(RecoveryGateError):
            cycle(owner)

    def links(self):
        return [json.loads(line) for line in (self.root / lineage.LINEAGE_FILE).read_text().splitlines()]

    def write_links(self, links):
        (self.root / lineage.LINEAGE_FILE).write_bytes(lineage._encoded(links))


class SessionContinuityTests(SessionTestSupport):

    def test_regression_three_sessions_compare_only_immediate_predecessor_complete_accounting(self):
        initial = runtime()["accounting_state"]
        a = self.owner()
        first = initialize(a, self.root, empty=True)
        a.halt()
        b = self.owner()
        second, changed = economic_session(b, self.root, initial)
        self.assertNotEqual(codec.accounting_payload(changed), codec.accounting_payload(initial))
        self.assertEqual(changed.base_quantity, 0)
        self.assertLess(changed.realized_pnl, 0)
        self.assertGreater(changed.fees_paid_quote, 0)
        c = self.owner()
        third = initialize(c, self.root, empty=True, **with_accounting(changed))
        c.halt()
        self.assertEqual(len({first.session_id, second.session_id, third.session_id}), 3)
        self.assertEqual(json.loads(third.state_json)["accounting"], codec.accounting_payload(changed))

    def test_authoritative_order_ignores_uuid_sort_and_preserves_all_old_bytes(self):
        accounting = runtime()["accounting_state"]
        snapshots = []
        old = {}
        prefix = b""
        # Chronology deliberately differs from lexical UUID order.
        for index, identity in enumerate(("f" * 32, "1" * 32, "9" * 32)):
            with self.subTest(index=index), patch.object(fresh, "uuid4", return_value=UUID(hex=identity)):
                owner = self.owner()
                if index == 0:
                    snapshot = initialize(owner, self.root, empty=True)
                    owner.halt()
                else:
                    snapshot, accounting = economic_session(owner, self.root, accounting)
                snapshots.append(snapshot)
                for directory, unchanged in old.items():
                    self.assertEqual(evidence(directory), unchanged)
                raw = (self.root / lineage.LINEAGE_FILE).read_bytes()
                self.assertTrue(raw.startswith(prefix))
                prefix = raw
                directory = Path(snapshot.journal_path).parent
                old[directory] = evidence(directory)
        self.assertEqual([link["session_id"] for link in self.links()], [s.session_id for s in snapshots])
        self.clean(**with_accounting(accounting))
        for directory, unchanged in old.items():
            self.assertEqual(evidence(directory), unchanged)

    def test_complete_accounting_mismatch_is_denied_not_only_quote_balance(self):
        self.clean()
        initial = runtime()["accounting_state"]
        for change in (dict(quote_quantity=Decimal("999")), dict(realized_pnl=Decimal("-1")),
                       dict(fees_paid_quote=Decimal("1"))):
            with self.subTest(change=change):
                self.denied(**with_accounting(replace(initial, **change)))

    def test_changed_risk_and_fee_configuration_are_denied_before_registration(self):
        self.clean()
        values = runtime()
        for change in (dict(fee_schedule=replace(values["fee_schedule"], maker_rate=Decimal(".002"))),
                       dict(risk_session=replace(values["risk_session"], risk_config=replace(
                           values["risk_session"].risk_config, hard_stop_unresolved_after_ms=999)))):
            with self.subTest(change=change):
                before = (self.root / lineage.LINEAGE_FILE).read_bytes()
                self.denied(**change)
                self.assertEqual((self.root / lineage.LINEAGE_FILE).read_bytes(), before)

    def test_new_identity_and_configuration_are_bound_to_genesis_under_lease(self):
        a, b = self.clean(), self.clean()
        self.assertNotEqual(a.session_id, b.session_id)
        links = self.links()
        self.assertEqual(links[1]["predecessor_id"], a.session_id)
        self.assertEqual(links[1]["genesis_sha256"], codec.digest(asdict(records(b.journal_path)[0])))
        for snapshot in (a, b):
            certificate = json.loads((Path(snapshot.journal_path).parent / "clean_halt.json").read_text())
            self.assertEqual(certificate["version"], 2)
            self.assertEqual(certificate["lineage_sha256"], codec.digest(next(
                link for link in links if link["session_id"] == snapshot.session_id)))

    def test_single_verified_legacy_v1_is_anchored_without_rewriting_evidence(self):
        old = legacy_session(self.owner(), self.root)
        old_directory = Path(old.journal_path).parent
        before = evidence(old_directory)
        self.assertFalse((self.root / lineage.LINEAGE_FILE).exists())
        genesis = records(old.journal_path)[0]
        restored = restore_owners(old.journal_path, runtime()["risk_session"].risk_config, verified_genesis=genesis)
        self.assertEqual(restored.accounting_state, runtime()["accounting_state"])
        self.assertEqual(json.loads(records(old.journal_path)[-1].payload_json)["version"], 1)
        new = self.clean()
        self.assertEqual(self.links()[1]["predecessor_id"], old.session_id)
        self.clean()
        self.assertEqual(evidence(old_directory), before)
        self.assertNotEqual(old.session_id, new.session_id)

    def test_multiple_unordered_legacy_sessions_refused_without_retroactive_chronology(self):
        legacy_session(self.owner(), self.root)
        other = legacy_session(self.owner(), self.root.parent / "other")
        shutil.copytree(Path(other.journal_path).parent, self.root / Path(other.journal_path).parent.name)
        before = {directory: evidence(directory) for directory in self.root.glob("session-*")}
        self.denied()
        self.assertFalse((self.root / lineage.LINEAGE_FILE).exists())
        # Even invented links cannot certify two previously unordered legacy sessions.
        roots = [records(directory / "journal.sqlite3")[0] for directory in before]
        self.write_links((lineage._link(roots[0], None), lineage._link(roots[1], roots[0].session_id)))
        self.denied()
        for directory, unchanged in before.items():
            self.assertEqual(evidence(directory), unchanged)

    def test_missing_lineage_of_one_modern_session_is_not_treated_as_legacy(self):
        self.clean()
        (self.root / lineage.LINEAGE_FILE).unlink()
        self.denied()
        self.assertFalse((self.root / lineage.LINEAGE_FILE).exists())

    def test_empty_partial_noncanonical_or_invalid_lineage_denies(self):
        self.clean()
        path = self.root / lineage.LINEAGE_FILE
        original = path.read_bytes()
        for broken in (b"", original[:-1], b"{broken}\n", b"\xff\n", b"null\n",
                       b"[]\n", original.replace(b'"version":1', b'"version":true'),
                       original.replace(b'"version":1', b'"version":2'), original + b"\n",
                       original.replace(b'"version":1', b'"version": 1')):
            with self.subTest(broken=broken):
                path.write_bytes(broken)
                self.denied()
                self.assertEqual(path.read_bytes(), broken)
        path.write_bytes(original)
        self.clean()

    def test_fork_skip_reorder_duplicate_unknown_or_genesis_change_denies(self):
        for _ in range(3):
            self.clean()
        original = self.links()
        variants = {
            "fork": [*original[:2], dict(original[2], predecessor_id=original[0]["session_id"])],
            "skip": [original[0], dict(original[2], predecessor_id=original[0]["session_id"])],
            "order": list(reversed(original)),
            "duplicate": [*original, original[-1]],
            "extra": [*original, dict(original[-1], session_id="f" * 32, predecessor_id=original[-1]["session_id"])],
            "missing": original[:-1],
            "genesis": [dict(original[0], genesis_sha256="0" * 64), *original[1:]],
            "schema": [dict(original[0], extra=True), *original[1:]],
        }
        for name, links in variants.items():
            with self.subTest(name=name):
                self.write_links(links)
                self.denied()
        self.write_links(original)
        self.clean()

    def test_partial_or_altered_clean_certificate_denies(self):
        snapshot = self.clean()
        path = Path(snapshot.journal_path).parent / "clean_halt.json"
        original = json.loads(path.read_text())
        for altered in ({}, dict(original, version=True), dict(original, lineage_sha256="0" * 64),
                        {key: value for key, value in original.items() if key != "lineage_sha256"}):
            with self.subTest(altered=altered):
                path.write_text(_canonical_payload(altered))
                self.denied()

    def test_quarantined_intermediate_session_cannot_be_skipped(self):
        a, b, c = self.clean(), self.clean(), self.clean()
        marker = Path(b.journal_path).parent / "quarantine.json"
        marker.write_text('{"reason":"uncertain"}')
        original = (self.root / lineage.LINEAGE_FILE).read_bytes()
        self.denied()
        self.assertEqual((self.root / lineage.LINEAGE_FILE).read_bytes(), original)
        links = self.links()
        self.write_links([links[0], dict(links[2], predecessor_id=a.session_id)])
        self.denied()
        self.assertTrue(marker.exists())
        self.assertTrue(Path(c.journal_path).exists())

    def test_historical_tail_or_post_halt_journal_change_denies_all_successors(self):
        first, second = self.clean(), self.clean()
        with DurableJournal(first.journal_path) as journal:
            journal.append(session_id=first.session_id, record_id="foreign-tail", event_type="UNKNOWN",
                           correlation_id="foreign", payload={})
        self.denied()
        self.assertTrue(Path(second.journal_path).exists())

    def test_historical_full_accounting_gap_denied_even_with_coherent_individual_sessions(self):
        first = self.clean()
        different = replace(runtime()["accounting_state"], realized_pnl=Decimal("-1"))
        independent = self.clean(self.root.parent / "independent", **with_accounting(different))
        destination = self.root / Path(independent.journal_path).parent.name
        shutil.copytree(Path(independent.journal_path).parent, destination)
        # Individually valid independent histories do not constitute continuity.
        # Forge only the lineage witness in this negative fixture, never P&L.
        new_link = lineage._link(records(independent.journal_path)[0], first.session_id)
        self.write_links([*self.links(), new_link])
        certificate = destination / "clean_halt.json"
        value = json.loads(certificate.read_text())
        certificate.write_text(_canonical_payload(dict(value, lineage_sha256=codec.digest(new_link))))
        self.denied(**with_accounting(different))

    def test_real_active_order_fill_exposure_and_hard_stop_remain_quarantined(self):
        for kind in ("active", "fill", "hard_stop", "unresolved_tail"):
            with self.subTest(kind=kind):
                root = self.root / kind
                self.clean(root)
                owner = self.owner()
                initial = initialize(owner, root)
                if kind == "unresolved_tail":
                    private_session(owner)._close()  # process-equivalent abandoned fresh session
                else:
                    cycle(owner, events=fill_events() if kind == "fill" else ())
                    if kind == "hard_stop":
                        cycle(owner, 1070, 1130, kill=True)
                    else:
                        with self.assertRaises(fresh.FreshSessionError):
                            owner.halt()
                self.denied(root)
                self.assertTrue(records(initial.journal_path))

    def test_identity_collision_preserves_lineage_and_old_journal(self):
        first = self.clean()
        before = evidence(Path(first.journal_path).parent)
        raw = (self.root / lineage.LINEAGE_FILE).read_bytes()
        owner = self.owner()
        with patch.object(fresh, "uuid4", return_value=UUID(hex=first.session_id)):
            with self.assertRaises(FileExistsError):
                initialize(owner, self.root, empty=True)
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertEqual(evidence(Path(first.journal_path).parent), before)
        self.assertEqual((self.root / lineage.LINEAGE_FILE).read_bytes(), raw)


class SupervisedCheckpointV2Tests(SessionTestSupport):
    def test_three_consecutive_v2_checkpoints_restore_inspect_and_reconcile_full_audit(self):
        owner = self.owner()
        initial = initialize(owner, self.root)
        for index in range(3):
            with self.subTest(index=index):
                cycle(owner, 1000 + index * 70, 1070 + index * 70,
                      events=fill_events(quantity=.2, at=1050) if index == 0 else ())
                owned = private_session(owner)
                rows = records(initial.journal_path)
                checkpoints = [json.loads(row.payload_json) for row in rows if row.event_type == "RECOVERY_STATE_CHECKPOINT"]
                self.assertEqual([value["version"] for value in checkpoints], [2] * (index + 1))
                audit, offset = [], 0
                for value in checkpoints:
                    delta = value["state"]["audit"]
                    self.assertEqual(delta["from_entry"], offset)
                    audit.extend(delta["entries"])
                    offset = delta["to_entry"]
                    self.assertEqual(offset, len(audit))
                self.assertEqual(audit, json.loads(owner.session_snapshot.state_json)["audit"])
                restored = restore_owners(initial.journal_path, owned.risk.risk_config, verified_genesis=owned.genesis)
                restored_state = _state(restored.order_store, restored.audit_trail, restored.accounting_state,
                    restored.processed_fill_ids, restored.risk_session, restored.id_generator, restored.local_time_guard)
                self.assertEqual(restored_state, json.loads(owner.session_snapshot.state_json))
                inspection = inspect_recovery_history(initial.journal_path, owned.risk.risk_config, verified_genesis=owned.genesis)
                self.assertFalse(inspection.tail_records)
                self.assertEqual(inspection.candidate.read_snapshot()["owners"], restored_state)
                self.assertIs(reconcile_paper_state(inspection, owned.paper).global_status, ComparisonStatus.MATCH)
                self.assertEqual(checkpoints[-1]["state"]["owners_sha256"], codec.digest(restored_state))

    def test_v2_is_explicit_after_carry_public_default_remains_v1(self):
        self.assertEqual(inspect.signature(record_state_checkpoint).parameters["payload_version"].default, 1)
        owner = self.owner()
        initialize(owner, self.root)
        original = fresh.record_state_checkpoint
        def checked(*args, **kwargs):
            owned = private_session(owner)
            result = kwargs["completed_step"]
            self.assertEqual(kwargs["payload_version"], 2)
            self.assertIs(owned.accounting, result.feedback_result.accounting_state)
            self.assertIs(owned.fills, result.feedback_result.processed_fill_ids)
            self.assertIs(owned.risk, result.next_risk_session)
            return original(*args, **kwargs)
        with patch.object(fresh, "record_state_checkpoint", side_effect=checked):
            cycle(owner, events=fill_events())

    def test_mix_attempt_refused_leaves_carried_state_and_unresolved_tail_quarantined(self):
        owner = self.owner()
        initial = initialize(owner, self.root)
        original = fresh.record_state_checkpoint
        with patch.object(fresh, "record_state_checkpoint", side_effect=lambda *args, **kwargs:
                          original(*args, **dict(kwargs, payload_version=1))):
            cycle(owner, events=fill_events())
        with self.assertRaises(JournalCompatibilityError):
            cycle(owner, 1070, 1140)
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertEqual(owner.session_snapshot.quarantine_reason, "CYCLE_FAILED")
        self.assertEqual(owner.session_snapshot.completed_cycles, 1)
        self.assertEqual([json.loads(row.payload_json)["version"] for row in records(initial.journal_path)
                          if row.event_type == "RECOVERY_STATE_CHECKPOINT"], [1])
        self.denied()

    def test_v2_error_before_or_after_commit_preserves_failure_and_quarantine(self):
        for committed in (False, True):
            with self.subTest(committed=committed):
                root = self.root / str(committed)
                owner = self.owner()
                initial = initialize(owner, root)
                owned = private_session(owner)
                original = owned.journal.append
                failure = KeyboardInterrupt("checkpoint interruption")
                def interrupted(**kwargs):
                    if kwargs["event_type"] == "RECOVERY_STATE_CHECKPOINT":
                        self.assertEqual(kwargs["payload"]["version"], 2)
                        if committed:
                            original(**kwargs)
                        raise failure
                    return original(**kwargs)
                with patch.object(owned.journal, "append", side_effect=interrupted):
                    with self.assertRaises(KeyboardInterrupt) as caught:
                        cycle(owner, events=fill_events())
                self.assertIs(caught.exception, failure)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertEqual(owner.session_snapshot.completed_cycles, 0)
                self.assertEqual(json.loads(owner.session_snapshot.state_json)["accounting"]["base_quantity"], "0.4")
                self.assertEqual(sum(row.event_type == "RECOVERY_STATE_CHECKPOINT" for row in records(initial.journal_path)), int(committed))
                self.denied(root)


class LineageFaultTests(SessionTestSupport):
    def test_first_index_creation_failure_leaves_genesis_unresolved_and_gate_closed(self):
        failure = OSError("first index write failed")
        path_open = Path.open
        class InterruptedFile:
            def __init__(self, output): self.output = output
            def __enter__(self): return self
            def __exit__(self, *args): self.output.close()
            def __getattr__(self, name): return getattr(self.output, name)
            def write(self, data):
                self.output.write(data[:len(data) // 2])
                self.output.flush()
                raise failure
        def interrupted(path, *args, **kwargs):
            output = path_open(path, *args, **kwargs)
            return InterruptedFile(output) if path.name == lineage.LINEAGE_FILE and args == ("xb",) else output
        owner = self.owner()
        with patch.object(Path, "open", interrupted):
            with self.assertRaises(OSError) as caught:
                initialize(owner, self.root, empty=True)
        self.assertIs(caught.exception, failure)
        self.assertIs(owner.state, RecoveryState.HALTED)
        new = next(self.root.glob("session-*"))
        self.assertEqual([r.event_type for r in records(new / "journal.sqlite3")], ["SESSION_GENESIS"])
        self.assertFalse((new / "clean_halt.json").exists())
        raw = (self.root / lineage.LINEAGE_FILE).read_bytes()
        self.assertTrue(raw)
        self.assertFalse(raw.endswith(b"\n"))
        self.denied()
        self.assertEqual((self.root / lineage.LINEAGE_FILE).read_bytes(), raw)

    def test_registration_error_before_and_after_real_confirmed_write_no_retry(self):
        for confirmed in (False, True):
            with self.subTest(confirmed=confirmed):
                root = self.root / str(confirmed)
                old = self.clean(root)
                before = evidence(Path(old.journal_path).parent)
                raw = (root / lineage.LINEAGE_FILE).read_bytes()
                calls = []
                failure = SystemExit("registration interruption")
                original = fresh.register_session
                def interrupted(*args):
                    calls.append(args)
                    if confirmed:
                        original(*args)
                    raise failure
                owner = self.owner()
                with patch.object(fresh, "register_session", side_effect=interrupted):
                    with self.assertRaises(SystemExit) as caught:
                        initialize(owner, root, empty=True)
                self.assertIs(caught.exception, failure)
                self.assertEqual(len(calls), 1)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertFalse(owner.is_open)
                self.assertEqual(evidence(Path(old.journal_path).parent), before)
                self.assertTrue((root / lineage.LINEAGE_FILE).read_bytes().startswith(raw))
                self.assertEqual(len((root / lineage.LINEAGE_FILE).read_bytes().splitlines()), 1 + int(confirmed))
                new = next(path for path in root.glob("session-*") if path != Path(old.journal_path).parent)
                self.assertEqual([r.event_type for r in records(new / "journal.sqlite3")], ["SESSION_GENESIS"])
                self.assertTrue((new / "quarantine.json").exists())
                self.denied(root)

    def test_partial_real_file_write_preserves_old_prefix_and_denies_reopening(self):
        old = self.clean()
        before = evidence(Path(old.journal_path).parent)
        raw = (self.root / lineage.LINEAGE_FILE).read_bytes()
        path_open = Path.open
        failure = OSError("partial lineage write")
        class InterruptedFile:
            def __init__(self, output): self.output = output
            def __enter__(self): return self
            def __exit__(self, *args): self.output.close()
            def __getattr__(self, name): return getattr(self.output, name)
            def write(self, data):
                self.output.write(data[:len(data) // 2])
                self.output.flush()
                raise failure
        def interrupted(path, *args, **kwargs):
            output = path_open(path, *args, **kwargs)
            return InterruptedFile(output) if path.name == lineage.LINEAGE_FILE and args == ("r+b",) else output
        owner = self.owner()
        with patch.object(Path, "open", interrupted):
            with self.assertRaises(OSError) as caught:
                initialize(owner, self.root, empty=True)
        self.assertIs(caught.exception, failure)
        self.assertIs(owner.state, RecoveryState.HALTED)
        broken = (self.root / lineage.LINEAGE_FILE).read_bytes()
        self.assertTrue(broken.startswith(raw))
        self.assertGreater(len(broken), len(raw))
        self.assertFalse(broken.endswith(b"\n"))
        self.denied()
        self.assertEqual(evidence(Path(old.journal_path).parent), before)
        self.assertEqual((self.root / lineage.LINEAGE_FILE).read_bytes(), broken)

    def test_changed_or_missing_index_before_append_never_recreates_or_overwrites(self):
        for change in ("missing", "changed"):
            with self.subTest(change=change):
                root = self.root / change
                old = self.clean(root)
                path = root / lineage.LINEAGE_FILE
                raw = path.read_bytes()
                original = fresh.register_session
                def changed(*args):
                    if change == "missing":
                        path.unlink()
                    else:
                        path.write_bytes(raw + b"interrupted")
                    return original(*args)
                owner = self.owner()
                with patch.object(fresh, "register_session", side_effect=changed):
                    with self.assertRaises((FileNotFoundError, lineage.SessionLineageError)):
                        initialize(owner, root, empty=True)
                self.assertIs(owner.state, RecoveryState.HALTED)
                if change == "missing":
                    self.assertFalse(path.exists())
                else:
                    self.assertEqual(path.read_bytes(), raw + b"interrupted")
                self.denied(root)
                self.assertTrue(Path(old.journal_path).exists())

    def test_real_process_death_before_during_after_registration_never_opens_successor(self):
        for boundary in ("before", "during", "after"):
            with self.subTest(boundary=boundary):
                root = self.root / boundary
                old = self.clean(root)
                before = evidence(Path(old.journal_path).parent)
                prefix = (root / lineage.LINEAGE_FILE).read_bytes()
                script = '''
import os, sys
from pathlib import Path
from recovery.recovery_files import fresh_session as fresh, session_lineage as lineage
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.test_supervised_session import initialize
boundary = sys.argv[2]
original = fresh.register_session
path_open = Path.open
class CrashFile:
    def __init__(self, output): self.output = output
    def __enter__(self): return self
    def __exit__(self, *args): self.output.close()
    def __getattr__(self, name): return getattr(self.output, name)
    def write(self, data):
        self.output.write(data[:len(data)//2])
        self.output.flush()
        os.fsync(self.output.fileno())
        os._exit(73)
def opened(path, *args, **kwargs):
    output = path_open(path, *args, **kwargs)
    return CrashFile(output) if path.name == lineage.LINEAGE_FILE and args == ('r+b',) else output
def crash(*args):
    if boundary == 'before': os._exit(73)
    if boundary == 'during': Path.open = opened
    original(*args)
    os._exit(73)
fresh.register_session = crash
owner = RecoveryCoordinator()
initialize(owner, sys.argv[1], empty=True)
raise AssertionError('registration crash was not reached')
'''
                process = subprocess.run([sys.executable, "-B", "-c", script, str(root), boundary], cwd=ROOT,
                                         capture_output=True, text=True, timeout=30)
                self.assertEqual(process.returncode, 73, process.stderr)
                self.assertEqual(evidence(Path(old.journal_path).parent), before)
                self.assertTrue((root / lineage.LINEAGE_FILE).read_bytes().startswith(prefix))
                directories = tuple(root.glob("session-*"))
                self.assertEqual(len(directories), 2)
                new = next(path for path in directories if path != Path(old.journal_path).parent)
                self.assertEqual([r.event_type for r in records(new / "journal.sqlite3")], ["SESSION_GENESIS"])
                self.assertFalse((new / "clean_halt.json").exists())
                self.denied(root)
                lease = SessionLease(root)
                try:
                    lease.require_owned()  # actual process death released the OS lease
                finally:
                    lease.close()
