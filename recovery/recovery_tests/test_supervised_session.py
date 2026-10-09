"""A.3: real owned Paper, real SQLite, process leases and durable fault boundaries."""

from contextlib import closing
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
import inspect
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_files import paper_decision_cycle as decision, paper_feedback_cycle as feedback
from integration.integration_tests.test_risk_paper_closed_loop import runtime, fill_events
from oms.oms_files.execution_response import ExecutionResponseType
from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import DurableJournal, JournalStorageError
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGate, RecoveryGateError, RecoveryState
from recovery.recovery_files.session_ownership import SessionLease, SessionOwnershipError
from recovery.recovery_tests.test_recovery_coordinator import arguments, owner_snapshot
from risk.risk_files.risk_models import ControlInputs, HealthState, LatchPhase, Reading, RiskAction, UnavailablePolicy

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("market_state", "accounting_state", "risk_session", "risk_control", "fee_schedule", "quote_config",
         "instrument_constraints", "execution_constraints", "inventory_config", "latency_config")
TYPES = ("SESSION_GENESIS", "RECOVERY_CYCLE_STARTED", "OMS_PREPARED_BATCH", "PAPER_FEEDBACK_OBSERVED",
         "RECOVERY_STATE_CHECKPOINT")


def market_at(now):
    value = runtime()["market_state"]
    return replace(value, **{name:now for name in (
        "local_timestamp_ms", "ticker_timestamp_ms", "ticker_received_ms", "depth_timestamp_ms", "depth_received_ms",
        "trade_timestamp_ms", "trade_received_ms", "volatility_updated_ms")})


def initialize(owner, root, *, empty=False, **changes):
    values = {name:runtime()[name] for name in NAMES}
    if empty:
        values["quote_config"] = replace(values["quote_config"], bid_target_notional=0., ask_target_notional=0.)
    values.update(changes)
    return owner.initialize_fresh_session(session_root=root, initial_exchange_ms=1000, **values)


def cycle(owner, now=1000, target=1070, *, kill=False, events=(), **changes):
    values = dict(market_state=market_at(now), risk_control=ControlInputs(kill), decision_processed_at_ms=now,
                  feedback_processed_at_ms=target, target_exchange_ms=target, market_events=events)
    values.update(changes)
    return owner.run_cycle(**values)


def records(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        return DurableJournal._read_checked(connection)


def private_session(owner):
    # Fault-injection/observation only: private owners are never production APIs.
    return owner._RecoveryCoordinator__session


class SupervisedSessionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a3-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "domain"
        self.owner = RecoveryCoordinator()
        self.addCleanup(self.cleanup_owner, self.owner)

    @staticmethod
    def cleanup_owner(owner):
        owned = private_session(owner)
        if owned is not None:
            owned._close()

    def boot(self, **changes):
        return initialize(self.owner, self.root, **changes)

    def assert_quarantined(self, reason="CYCLE_FAILED"):
        snapshot = self.owner.session_snapshot
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertFalse(self.owner.is_open)
        self.assertTrue(snapshot.paper_failed)
        self.assertEqual(snapshot.quarantine_reason, reason)
        marker = Path(snapshot.journal_path).parent / "quarantine.json"
        self.assertEqual(json.loads(marker.read_text())["reason"], reason)
        with self.assertRaises(RecoveryGateError):
            cycle(self.owner)
        with self.assertRaises(RecoveryGateError):
            self.owner.transition_to(RecoveryState.RUNNING)
        return snapshot

    def test_fresh_owned_graph_genesis_and_immutable_boundary(self):
        self.assertIs(self.owner.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(self.owner.is_open)
        snapshot = self.boot()
        self.assertIs(self.owner.state, RecoveryState.RUNNING)
        self.assertTrue(self.owner.is_open)
        self.assertEqual(snapshot.completed_cycles, 0)
        self.assertEqual(snapshot.paper_orders, ())
        self.assertEqual(snapshot.execution_responses, ())
        self.assertTrue(snapshot.execution_evidence_complete)
        state = json.loads(snapshot.state_json)
        self.assertEqual((state["orders"], state["audit"], state["processed_fill_ids"]), ([], [], []))
        self.assertEqual(state["id_generator"], dict(prefix=snapshot.session_id, next_sequence=1))
        self.assertIsNone(state["last_local_ms"])
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])
        self.assertEqual(json.loads(records(snapshot.journal_path)[0].payload_json)["initial_state"], state)
        with self.assertRaises(FrozenInstanceError):
            snapshot.session_id = "fake"
        for name in ("paper_exchange", "order_store", "audit_trail", "journal", "gate", "id_generator", "reset"):
            self.assertFalse(hasattr(self.owner, name), name)

    def test_default_deny_and_no_boolean_dto_or_callback_authority(self):
        with patch.object(fresh, "run_paper_closed_loop_step") as execution:
            with self.assertRaises(RecoveryGateError):
                cycle(self.owner)
            with self.assertRaises(RecoveryGateError):
                self.owner.transition_to(RecoveryState.RUNNING)
            execution.assert_not_called()
        for flag in ("force", "authorized", "owner", "candidate", "report", "before_route", "before_apply_feedback"):
            with self.subTest(flag=flag):
                with self.assertRaises(TypeError):
                    initialize(self.owner, self.root, **{flag:True})
                self.assertIs(self.owner.state, RecoveryState.BOOT_SAFE)
        gate = RecoveryGate()
        gate._bind_fresh_owner(object())
        with self.assertRaises(RecoveryGateError):
            gate._fresh_transition(object(), RecoveryState.INITIALIZING)
        self.assertIs(gate.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(self.root.exists())

    def test_closed_phase_history_cannot_initialize_fresh_or_adopt_candidates(self):
        for target in (RecoveryState.RESTORING, RecoveryState.RECONCILING, RecoveryState.READY_BLOCKED):
            self.owner.transition_to(target)
        with self.assertRaises(RecoveryGateError):
            self.boot()
        self.assertIs(self.owner.state, RecoveryState.READY_BLOCKED)
        self.assertFalse(self.root.exists())

    def test_external_owner_signature_stays_refusal_even_while_running(self):
        self.boot()
        external = runtime()
        before = owner_snapshot(external)
        with patch.object(fresh, "run_paper_closed_loop_step") as execution:
            with self.assertRaises(FreshSessionError):
                self.owner.run_paper_step(**arguments(external))
            execution.assert_not_called()
        self.assertEqual(owner_snapshot(external), before)
        self.assertEqual(self.owner.session_snapshot.completed_cycles, 0)
        for name in ("run_cycle", "initialize_fresh_session", "run_paper_step"):
            parameters = inspect.signature(getattr(RecoveryCoordinator, name)).parameters
            self.assertNotIn("before_route", parameters)
            self.assertNotIn("before_apply_feedback", parameters)

    def test_second_actual_supervisor_refused_without_creating_second_session(self):
        first = self.boot()
        second = RecoveryCoordinator()
        with self.assertRaises(SessionOwnershipError):
            initialize(second, self.root)
        self.assertIs(second.state, RecoveryState.HALTED)
        self.assertIs(self.owner.state, RecoveryState.RUNNING)
        self.assertEqual(len(tuple(self.root.glob("session-*"))), 1)
        self.assertEqual(records(first.journal_path), (private_session(self.owner).genesis,))

    def test_initial_risk_baseline_latch_and_missing_critical_health_refused(self):
        initial = runtime()["risk_session"]
        configurations = (
            dict(risk_session=replace(initial, baseline_equity_quote=Reading.available(Decimal("999")))),
            dict(risk_session=replace(initial, baseline_realized_pnl=Decimal("1"))),
            dict(risk_session=replace(initial, latch=replace(initial.latch, phase=LatchPhase.HARD_STOP_CANCELLING,
                triggered_at_ms=900, trigger_codes=("MANUAL_KILL_SWITCH",), last_evaluated_at_ms=900))),
            dict(risk_session=replace(initial, latch=replace(initial.latch, last_evaluated_at_ms=900))),
            dict(risk_session=None), dict(risk_control=None), dict(risk_control=ControlInputs(True)),
            dict(risk_session=replace(initial, risk_config=replace(initial.risk_config,
                stream_failure=replace(initial.risk_config.stream_failure, unavailable_policy=UnavailablePolicy.VETO_NEW_ORDERS)))),
        )
        for index, changes in enumerate(configurations):
            with self.subTest(index=index):
                owner = RecoveryCoordinator()
                with self.assertRaises((FreshSessionError, ValueError)):
                    initialize(owner, self.root / str(index), **changes)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertFalse((self.root / str(index)).exists())

    def test_health_not_wired_is_retained_not_fabricated_green(self):
        self.boot()
        result = cycle(self.owner)
        health = result.decision_result.risk_result.risk_inputs.health
        for name in ("stream_health", "reconciliation", "exchange_clock_skew"):
            with self.subTest(source=name):
                self.assertIs(getattr(health, name).state, HealthState.UNAVAILABLE)
                self.assertEqual(getattr(health, name).cause, "NOT_WIRED")
        self.assertIs(result.decision_result.risk_result.risk_decision.action, RiskAction.ALLOW)

    def test_paper_wrong_identity_nonempty_failed_or_incomplete_refused(self):
        original = fresh.create_paper_exchange
        for kind in ("identity", "orders", "ledger", "failed", "incomplete", "clock", "queue"):
            with self.subTest(kind=kind):
                owner = RecoveryCoordinator()
                def factory(*args):
                    paper = original(*args)
                    if kind == "identity":
                        return original(*args[:3], "wrong")
                    if kind in ("orders", "ledger", "queue"):
                        paper.submit_place("orphan", "BTC/USDT", "BID", 99.95, 1., 0, 0)
                    if kind == "ledger":
                        paper.advance_to(1000)
                    if kind == "failed":
                        paper.invalidate_run()
                    if kind == "incomplete":
                        paper._begin_execution_response()
                    if kind == "clock":
                        paper.advance_to(1001)
                    return paper
                with patch.object(fresh, "create_paper_exchange", side_effect=factory):
                    with self.assertRaises(FreshSessionError):
                        initialize(owner, self.root / kind)
                self.assertIs(owner.state, RecoveryState.HALTED)
                directories = tuple((self.root / kind).glob("session-*"))
                self.assertEqual(len(directories), 1)
                self.assertTrue((directories[0] / "quarantine.json").exists())
                self.assertFalse((directories[0] / "clean_halt.json").exists())

    def test_unusable_domain_or_journal_never_opens_gate(self):
        self.root.write_text("unusable") if self.root.parent.exists() else self.fail("missing fixture parent")
        with self.assertRaises(OSError):
            self.boot()
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        other = RecoveryCoordinator()
        failure = JournalStorageError("disk unavailable")
        with patch.object(fresh, "DurableJournal", side_effect=failure):
            with self.assertRaises(JournalStorageError) as caught:
                initialize(other, self.root.parent / "other")
        self.assertIs(caught.exception, failure)
        self.assertIs(other.state, RecoveryState.HALTED)

    def test_initial_genesis_commit_ambiguity_is_quarantined_without_retry(self):
        failure = SystemExit("genesis committed; caller did not observe success")
        original = DurableJournal.append
        calls = []
        def ambiguous(journal, **kwargs):
            calls.append(kwargs["event_type"])
            original(journal, **kwargs)
            raise failure
        with patch.object(DurableJournal, "append", ambiguous):
            with self.assertRaises(SystemExit) as caught:
                self.boot()
        self.assertIs(caught.exception, failure)
        self.assertEqual(calls, [TYPES[0]])
        path = next(self.root.glob("session-*/journal.sqlite3"))
        self.assertEqual([r.event_type for r in records(path)], [TYPES[0]])
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        with self.assertRaises(FreshSessionError):
            initialize(RecoveryCoordinator(), self.root)

    def test_start_intent_feedback_and_checkpoint_actual_independent_commits(self):
        snapshot = self.boot()
        owned = private_session(self.owner)
        trace = []
        original_prepare = decision.run_oms_cycle
        original_route = decision.route_prepared_command
        original_apply = feedback.apply_execution_response_with_audit
        original_checkpoint = fresh.record_state_checkpoint
        def preparing(*args, **kwargs):
            self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES[:2]))
            self.assertEqual(owned.ids.next_sequence, 1)
            trace.append("START visible before OMS")
            return original_prepare(*args, **kwargs)
        # Risk-enabled Integration invokes OMS through risk_gate, not its legacy branch.
        from integration.integration_files import risk_gate
        def routing(*args, **kwargs):
            self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES[:3]))
            trace.append("intent visible before routing")
            return original_route(*args, **kwargs)
        def applying(*args, **kwargs):
            self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES[:4]))
            trace.append("feedback visible before OMS")
            return original_apply(*args, **kwargs)
        def checkpoint(*args, **kwargs):
            result = kwargs["completed_step"]
            self.assertIs(owned.accounting, result.feedback_result.accounting_state)
            self.assertIs(owned.fills, result.feedback_result.processed_fill_ids)
            self.assertIs(owned.risk, result.next_risk_session)
            trace.append("carry before checkpoint")
            return original_checkpoint(*args, **kwargs)
        with patch.object(risk_gate, "run_oms_cycle", side_effect=preparing), \
             patch.object(decision, "route_prepared_command", side_effect=routing), \
             patch.object(feedback, "apply_execution_response_with_audit", side_effect=applying), \
             patch.object(fresh, "record_state_checkpoint", side_effect=checkpoint), \
             patch.object(fresh, "make_journal_before_route", wraps=fresh.make_journal_before_route) as intent_factory, \
             patch.object(fresh, "make_journal_before_apply_feedback", wraps=fresh.make_journal_before_apply_feedback) as feedback_factory:
            result = cycle(self.owner, events=fill_events())
        self.assertEqual(intent_factory.call_count, 1)
        self.assertEqual(feedback_factory.call_count, 1)
        self.assertEqual(trace, ["START visible before OMS", "intent visible before routing",
                                 "feedback visible before OMS", "feedback visible before OMS", "carry before checkpoint"])
        rows = records(snapshot.journal_path)
        self.assertEqual([r.event_type for r in rows], list(TYPES))
        self.assertEqual(result.feedback_result.accounting_state.base_quantity, Decimal("0.4"))
        inspection = inspect_recovery_history(snapshot.journal_path, owned.risk.risk_config, verified_genesis=owned.genesis)
        self.assertFalse(inspection.tail_records)
        self.assertEqual(inspection.candidate.read_snapshot()["owners"], json.loads(self.owner.session_snapshot.state_json))

    def test_partial_fill_carry_no_duplicate_accounting_then_latched_cancel_halts(self):
        self.boot()
        first = cycle(self.owner, events=fill_events())
        second = cycle(self.owner, 1070, 1130)
        self.assertTrue(any(r.response_type is ExecutionResponseType.CANCEL_CONFIRMED
                            for r in second.feedback_result.remapped_responses))
        self.assertEqual(second.feedback_result.accounting_state, first.feedback_result.accounting_state)
        self.assertEqual(second.feedback_result.processed_fill_ids, first.feedback_result.processed_fill_ids)
        self.assertEqual(len(second.feedback_result.processed_fill_ids), 1)
        inputs = second.decision_result.risk_result.risk_inputs
        self.assertIs(inputs.latch, first.next_risk_session.latch)
        self.assertEqual(inputs.position.base_quantity.value, Decimal("0.4"))
        killed = cycle(self.owner, 1130, 1200, kill=True)
        self.assertEqual(killed.decision_result.routed_orders, ())
        self.assertIs(killed.next_risk_session.latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertIs(killed.next_risk_session.baseline_equity_quote, first.next_risk_session.baseline_equity_quote)
        self.assertEqual(self.assert_quarantined("HARD_STOP").completed_cycles, 3)
        with self.assertRaises(FreshSessionError):
            initialize(RecoveryCoordinator(), self.root)

    def test_empty_cycles_commit_feedback_and_clean_halt_allows_distinct_new_session(self):
        first = self.boot(empty=True)
        for now, target in ((1000, 1040), (1040, 1070)):
            result = cycle(self.owner, now, target)
            self.assertEqual(result.feedback_result.advance_result.execution_responses, ())
        self.assertEqual([r.event_type for r in records(first.journal_path)], [TYPES[0], *TYPES[1:], *TYPES[1:]])
        self.owner.halt()
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertIsNone(self.owner.session_snapshot.quarantine_reason)
        self.assertFalse(self.owner.session_snapshot.paper_failed)
        self.assertTrue((Path(first.journal_path).parent / "clean_halt.json").is_file())
        second = RecoveryCoordinator()
        self.addCleanup(self.cleanup_owner, second)
        new = initialize(second, self.root)
        self.assertNotEqual(new.session_id, first.session_id)
        cycle(second)
        self.assertTrue(second.session_snapshot.paper_orders[0].client_order_id.startswith(new.session_id + "-"))
        self.assertEqual(records(first.journal_path)[-1].record_id, first.session_id + ":cycle:1:checkpoint")

    def test_no_client_id_reuse_across_successive_clean_sessions(self):
        self.boot()
        first_result = cycle(self.owner)
        # An observed, numerically stale ticker invokes the existing Risk VETO
        # and normal frozen OMS CANCEL, without clearing or triggering a latch.
        stale = replace(market_at(1070), ticker_received_ms=0)
        stopped = cycle(self.owner, 1070, 1130, market_state=stale)
        self.assertIs(stopped.decision_result.risk_result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.owner.halt()
        second = RecoveryCoordinator()
        self.addCleanup(self.cleanup_owner, second)
        initialize(second, self.root)
        second_result = cycle(second)
        old = first_result.decision_result.routed_orders[0].client_order_id
        new = second_result.decision_result.routed_orders[0].client_order_id
        self.assertNotEqual(old, new)
        self.assertTrue(old.endswith("00000001") and new.endswith("00000001"))

    def test_halted_instance_cannot_reinitialize_or_be_reconstructed(self):
        self.boot(empty=True)
        self.owner.halt()
        for operation in (self.boot, self.owner.halt, self.owner.__init__, lambda: cycle(self.owner),
                          lambda: self.owner.transition_to(RecoveryState.RUNNING)):
            with self.subTest(operation=operation):
                with self.assertRaises(RecoveryGateError):
                    operation()
                self.assertIs(self.owner.state, RecoveryState.HALTED)

    def test_uuid_collision_refuses_without_touching_previous_session_evidence(self):
        first = self.boot(empty=True)
        self.owner.halt()
        directory = Path(first.journal_path).parent
        before = {path.name:path.read_bytes() for path in directory.iterdir() if path.is_file()}
        class Collision:
            hex = first.session_id
        with patch.object(fresh, "uuid4", return_value=Collision()):
            with self.assertRaises(FileExistsError):
                initialize(RecoveryCoordinator(), self.root)
        self.assertEqual({path.name:path.read_bytes() for path in directory.iterdir() if path.is_file()}, before)

    def test_hard_stop_active_order_uses_existing_cancel_then_terminal_quarantine(self):
        self.boot()
        cycle(self.owner)
        killed = cycle(self.owner, 1070, 1130, kill=True)
        self.assertEqual([r.response_type for r in killed.feedback_result.remapped_responses],
                         [ExecutionResponseType.CANCEL_CONFIRMED])
        self.assertTrue(all(p.command.command_type.value == "CANCEL"
                            for p in killed.decision_result.oms_result.prepared_commands))
        self.assertIs(killed.next_risk_session.latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assert_quarantined("HARD_STOP")

    def test_duplicate_delivered_fill_reuses_real_oms_dedup_without_second_accounting(self):
        self.boot()
        paper = private_session(self.owner).paper
        original = paper.advance_to
        def duplicate(target):
            advanced = original(target)
            fill = next(r for r in advanced.execution_responses if r.response_type is ExecutionResponseType.FILL_RECEIVED)
            return replace(advanced, execution_responses=advanced.execution_responses + (fill,))
        with patch.object(paper, "advance_to", side_effect=duplicate):
            result = cycle(self.owner, events=fill_events())
        self.assertEqual(result.feedback_result.accounting_state.base_quantity, Decimal("0.4"))
        self.assertEqual(result.feedback_result.accounting_state.quote_quantity, Decimal("959.976016"))
        self.assertEqual(len(result.feedback_result.processed_fill_ids), 1)
        self.assertEqual(len(result.feedback_result.apply_results), 3)
        self.assertEqual(self.owner.session_snapshot.completed_cycles, 1)

    def test_actual_lease_loss_after_start_commit_denies_before_scheduling_and_oms(self):
        initial = self.boot()
        owned = private_session(self.owner)
        original = fresh.begin_recovery_cycle
        def released(*args, **kwargs):
            record = original(*args, **kwargs)
            owned.lease.close()
            return record
        with patch.object(fresh, "begin_recovery_cycle", side_effect=released):
            with self.assertRaises(SessionOwnershipError):
                cycle(self.owner, events=fill_events())
        snapshot = self.assert_quarantined()
        self.assertEqual(snapshot.state_json, initial.state_json)
        self.assertEqual(snapshot.paper_orders, ())
        self.assertIsNone(owned.paper.event_queue.peek_next())
        self.assertEqual([r.event_type for r in records(initial.journal_path)], list(TYPES[:2]))

    def test_clean_halt_denies_active_exposure_and_new_session(self):
        snapshot = self.boot()
        cycle(self.owner)
        with self.assertRaises(FreshSessionError):
            self.owner.halt()
        self.assert_quarantined("HALT_NOT_CLEAN")
        self.assertTrue(records(snapshot.journal_path))
        with self.assertRaises(FreshSessionError):
            initialize(RecoveryCoordinator(), self.root)

    def test_clean_succession_preserves_balances_configuration_and_immutable_history(self):
        initial = self.boot(empty=True)
        self.owner.halt()
        for change in (dict(accounting_state=replace(runtime()["accounting_state"], quote_quantity=Decimal("999"))),
                       dict(fee_schedule=replace(runtime()["fee_schedule"], maker_rate=Decimal(".002"))),
                       dict(risk_session=replace(runtime()["risk_session"], risk_config=replace(
                            runtime()["risk_session"].risk_config, hard_stop_unresolved_after_ms=999)))):
            with self.subTest(change=change):
                with self.assertRaises((FreshSessionError, ValueError)):
                    initialize(RecoveryCoordinator(), self.root, empty=True, **change)
                self.assertEqual(len(tuple(self.root.glob("session-*"))), 1)
        with DurableJournal(initial.journal_path) as journal:
            journal.append(session_id=initial.session_id, record_id="foreign-tail", event_type="UNKNOWN",
                           correlation_id="foreign", payload={})
        with self.assertRaises(FreshSessionError):
            initialize(RecoveryCoordinator(), self.root)

    def test_real_sqlite_writer_lock_start_failure_consumes_no_ids_or_cycle_effects(self):
        snapshot = self.boot()
        owned = private_session(self.owner)
        before = snapshot.state_json
        with closing(sqlite3.connect(snapshot.journal_path, isolation_level=None)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            try:
                with self.assertRaises(JournalStorageError):
                    cycle(self.owner, events=fill_events())
            finally:
                writer.execute("ROLLBACK")
        after = self.assert_quarantined()
        self.assertEqual(after.state_json, before)
        self.assertEqual(after.paper_time_ms, 1000)
        self.assertEqual(after.paper_orders, ())
        self.assertIsNone(owned.paper.event_queue.peek_next())
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])

    def test_fault_before_and_after_each_real_commit_boundary_no_retry_original_error(self):
        for kind in TYPES[1:]:
            for after_commit in (False, True):
                with self.subTest(kind=kind, after_commit=after_commit):
                    owner = RecoveryCoordinator()
                    initial = initialize(owner, self.root / (kind + str(after_commit)))
                    owned = private_session(owner)
                    original = owned.journal.append
                    calls = []
                    failure = SystemExit("injected " + kind)
                    def failing(**kwargs):
                        calls.append(kwargs["event_type"])
                        if kwargs["event_type"] == kind:
                            if after_commit:
                                original(**kwargs)
                            raise failure
                        return original(**kwargs)
                    with patch.object(owned.journal, "append", side_effect=failing), \
                         patch.object(feedback, "apply_execution_response_with_audit", wraps=feedback.apply_execution_response_with_audit) as apply:
                        with self.assertRaises(SystemExit) as caught:
                            cycle(owner, events=fill_events())
                    self.assertIs(caught.exception, failure)
                    self.assertEqual(calls.count(kind), 1)
                    snapshot = owner.session_snapshot
                    self.assertIs(owner.state, RecoveryState.HALTED)
                    self.assertEqual(snapshot.quarantine_reason, "CYCLE_FAILED")
                    count = TYPES.index(kind) + int(after_commit)
                    self.assertEqual([r.event_type for r in records(initial.journal_path)], list(TYPES[:count]))
                    if kind == TYPES[1]:
                        self.assertEqual(snapshot.state_json, initial.state_json)
                    if kind in TYPES[1:3]:
                        self.assertEqual(snapshot.paper_orders, ())
                    if kind in TYPES[1:4]:
                        apply.assert_not_called()
                        self.assertEqual(json.loads(snapshot.state_json)["accounting"]["base_quantity"], "0")
                    else:
                        self.assertEqual(json.loads(snapshot.state_json)["accounting"]["base_quantity"], "0.4")
                        self.assertEqual(snapshot.completed_cycles, 0)
                    with self.assertRaises(FreshSessionError):
                        initialize(RecoveryCoordinator(), self.root / (kind + str(after_commit)))

    def test_feedback_confirmed_then_partial_oms_application_never_accepted_as_coherent(self):
        initial = self.boot()
        failure = KeyboardInterrupt("after fill application/accounting, before ACK")
        original = feedback.apply_execution_response_with_audit
        calls = []
        def partial(*args, **kwargs):
            calls.append(kwargs["response"].response_type)
            if len(calls) == 2:
                raise failure
            return original(*args, **kwargs)
        with patch.object(feedback, "apply_execution_response_with_audit", side_effect=partial):
            with self.assertRaises(KeyboardInterrupt) as caught:
                cycle(self.owner, events=fill_events())
        self.assertIs(caught.exception, failure)
        snapshot = self.assert_quarantined()
        self.assertEqual([r.event_type for r in records(initial.journal_path)], list(TYPES[:4]))
        state = json.loads(snapshot.state_json)
        self.assertEqual(state["orders"][0]["status"], "PARTIAL")
        self.assertEqual(state["accounting"]["base_quantity"], "0")
        self.assertEqual(state["processed_fill_ids"], [])
        self.assertEqual(len(snapshot.execution_responses), 2)
        self.assertEqual(snapshot.completed_cycles, 0)

    def test_f02_real_paper_fill_mutation_before_response_registration_quarantines(self):
        initial = self.boot()
        paper = private_session(self.owner).paper
        original = paper._record_execution_response
        failure = RuntimeError("F02 fill mutated, response not registered")
        def recording(response):
            if response.response_type is ExecutionResponseType.FILL_RECEIVED:
                raise failure
            return original(response)
        with patch.object(paper, "_record_execution_response", side_effect=recording):
            with self.assertRaises(RuntimeError) as caught:
                cycle(self.owner, events=fill_events())
        self.assertIs(caught.exception, failure)
        snapshot = self.assert_quarantined()
        self.assertFalse(snapshot.execution_evidence_complete)
        self.assertEqual(snapshot.paper_orders[0].filled_quantity, .4)
        self.assertEqual(snapshot.execution_responses, ())
        self.assertEqual(json.loads(snapshot.state_json)["accounting"]["base_quantity"], "0")
        self.assertEqual([r.event_type for r in records(initial.journal_path)], list(TYPES[:3]))

    def test_failed_paper_or_released_real_lease_denies_before_start(self):
        for kind in ("paper", "lease"):
            with self.subTest(kind=kind):
                owner = RecoveryCoordinator()
                initial = initialize(owner, self.root / kind)
                owned = private_session(owner)
                if kind == "paper":
                    owned.paper.invalidate_run()
                else:
                    owned.lease.close()
                with self.assertRaises((FreshSessionError, SessionOwnershipError)):
                    cycle(owner)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertEqual(owner.session_snapshot.state_json, initial.state_json)
                self.assertEqual([r.event_type for r in records(initial.journal_path)], [TYPES[0]])

    def test_stale_clock_or_unavailable_critical_market_denies_without_start(self):
        for index, changes in enumerate((dict(decision_processed_at_ms=999), dict(feedback_processed_at_ms=1071),
                dict(market_state=replace(market_at(1000), local_timestamp_ms=900)),
                dict(market_state=replace(market_at(1000), ticker_received_ms=None)),
                dict(market_state=replace(market_at(1000), best_ask=90.)), dict(risk_control=None),
                dict(market_events=[]))):
            with self.subTest(index=index):
                owner = RecoveryCoordinator()
                initial = initialize(owner, self.root / str(index))
                with self.assertRaises((FreshSessionError, ValueError)):
                    cycle(owner, **changes)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertEqual(owner.session_snapshot.state_json, initial.state_json)
                self.assertEqual([r.event_type for r in records(initial.journal_path)], [TYPES[0]])


class SessionProcessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a3-process-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "domain"

    def run_child(self, script, domain=None):
        process = subprocess.run([sys.executable, "-B", "-c", script, str(domain or self.root)], cwd=ROOT,
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        return process.stdout

    def test_lifetime_os_lease_actual_second_process_then_release(self):
        owner = RecoveryCoordinator()
        initialize(owner, self.root, empty=True)
        self.addCleanup(private_session(owner)._close)
        script = """
import sys
from recovery.recovery_files.session_ownership import SessionLease, SessionOwnershipError
try:
    lease = SessionLease(sys.argv[1])
except SessionOwnershipError:
    print('REFUSED')
else:
    lease.require_owned()
    lease.close()
    print('ACQUIRED')
"""
        self.assertEqual(self.run_child(script).strip(), "REFUSED")
        self.assertEqual(self.run_child("""
import sys
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.session_ownership import SessionOwnershipError
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_tests.test_supervised_session import initialize
owner = RecoveryCoordinator()
try:
    initialize(owner, sys.argv[1])
except SessionOwnershipError:
    assert owner.state is RecoveryState.HALTED
    print('SUPERVISOR REFUSED')
else:
    raise AssertionError('second process supervised Paper unexpectedly authorized')
""").strip(), "SUPERVISOR REFUSED")
        owner.halt()
        self.assertEqual(self.run_child(script).strip(), "ACQUIRED")
        self.run_child("""
import sys
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.test_supervised_session import initialize
owner = RecoveryCoordinator()
initialize(owner, sys.argv[1], empty=True)
owner.halt()
""")
        self.assertEqual(len(tuple(self.root.glob("session-*/clean_halt.json"))), 2)

    def test_real_process_death_each_commit_preserves_tail_denies_same_or_fresh_resume(self):
        for kind in TYPES:
            with self.subTest(kind=kind):
                domain = self.root / kind
                script = f"""
import os, sys
from pathlib import Path
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.test_supervised_session import initialize, cycle
original = DurableJournal.append
def crash(self, **kwargs):
    row = original(self, **kwargs)
    if kwargs['event_type'] == {kind!r}:
        os._exit(73)
    return row
DurableJournal.append = crash
owner = RecoveryCoordinator()
initialize(owner, Path(sys.argv[1]) / {kind!r}, empty=True)
cycle(owner)
raise AssertionError('crash boundary not reached')
"""
                process = subprocess.run([sys.executable, "-B", "-c", script, str(self.root)], cwd=ROOT,
                                         capture_output=True, text=True, timeout=30)
                self.assertEqual(process.returncode, 73, process.stderr)
                path = next(domain.glob("session-*/journal.sqlite3"))
                self.assertEqual([r.event_type for r in records(path)], list(TYPES[:TYPES.index(kind)+1]))
                with self.assertRaises(FreshSessionError):
                    initialize(RecoveryCoordinator(), domain)
                self.assertEqual(len(tuple(domain.glob("session-*"))), 1)
                self.assertFalse(tuple(domain.glob("session-*/clean_halt.json")))
                self.assertEqual(self.run_child("""
import sys
from recovery.recovery_files.session_ownership import SessionLease
lease = SessionLease(sys.argv[1])
lease.close()
print('ACQUIRED')
""", domain).strip(), "ACQUIRED")
