"""Read-only evidence on real Paper and SQLite, including undelivered F02 fills."""

from contextlib import ExitStack, closing
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import runtime, session_config, fill_events, schedule
from oms.oms_files.execution_response import ExecutionResponseType as ResponseType
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, PaperEventType, PaperOrderStatus
from recovery.recovery_files import state_bridge as bridge
from recovery.recovery_files.durable_journal import DurableJournal, _canonical_payload
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.history_inspection import inspect_recovery_history, TailStatus
from recovery.recovery_files.paper_reconciliation import ComparisonStatus as Status, reconcile_paper_state
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_tests import test_history_inspection as history_fixture, test_state_bridge as fixture
from recovery.recovery_tests.test_recovery_coordinator import owner_snapshot, arguments


def codes(checks, status=None):
    return {value.code for value in checks if status is None or value.status is status}


class PaperReconciliationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a1-")
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "journal.sqlite3"
        self.journal = DurableJournal(self.path)
        self.addCleanup(self.journal.close)
        self.values = runtime()
        self.reference = None

    def genesis(self, **changes):
        self.values = runtime(**changes)
        self.reference = fixture.genesis(self.journal, self.values)

    def cycle(self, index, target, **changes):
        self.values, result = history_fixture.cycle(self.journal, self.reference, self.values,
                                                   index, target, **changes)
        return result

    def inspect(self):
        return inspect_recovery_history(self.path, session_config(), verified_genesis=self.reference)

    def reconcile(self, inspection=None, paper=None):
        return reconcile_paper_state(inspection or self.inspect(), paper or self.values["paper_exchange"])

    def interrupted_prepared(self, index=0, target=1070, **changes):
        original = self.journal.append
        failure = SystemExit("after real prepared COMMIT, before routing")
        def interrupt(**kwargs):
            record = original(**kwargs)
            if kwargs["event_type"] == "OMS_PREPARED_BATCH":
                raise failure
            return record
        with patch.object(self.journal, "append", side_effect=interrupt):
            with self.assertRaises(SystemExit) as caught:
                self.cycle(index, target, commit=False, **changes)
        self.assertIs(caught.exception, failure)

    def test_complete_history_local_match_does_not_certify_global_completeness(self):
        self.genesis()
        self.cycle(0, 1070)
        report = self.reconcile()
        self.assertEqual(report.orders[0].status, Status.MATCH)
        self.assertEqual(report.global_status, Status.UNRESOLVED)
        self.assertEqual(report.session_id, self.reference.session_id)
        self.assertEqual((report.checkpoint_id, report.covered_sequence), ("checkpoint-0", 4))
        self.assertEqual(report.tail_status, TailStatus.COMPLETE_HISTORY)
        self.assertEqual(report.orders[0].paper_order, self.values["paper_exchange"].get_order("r36-00000001"))
        # A.2 supplies inventory/ledger/cutoff; legacy journal/Paper labels still lack a binding.
        self.assertIn("SESSION_BINDING_NOT_ATTESTED", codes(report.checks, Status.UNRESOLVED))
        self.assertTrue({"PAPER_ORDER_INVENTORY_COMPLETE", "PAPER_RESPONSE_RECORDING_COMPLETE"}
                        <= codes(report.checks, Status.MATCH))

    def test_prepared_place_not_observable_is_unresolved_not_proven_unrouted(self):
        self.genesis()
        self.interrupted_prepared()
        before = owner_snapshot(self.values)
        report = self.reconcile()
        order = report.orders[0]
        self.assertIsNone(report.checkpoint_id)
        self.assertEqual(order.prepared_commands[0].command.command_type.value, "PLACE")
        self.assertIsNone(order.paper_order)
        self.assertEqual(order.status, Status.UNRESOLVED)
        self.assertIn("ORDER_NOT_OBSERVABLE", codes(order.checks, Status.UNRESOLVED))
        self.assertEqual(owner_snapshot(self.values), before)

    def test_routed_pending_arrival_and_arrived_before_ack_are_asynchronous_matches(self):
        self.genesis()
        for index, target in enumerate((1020, 1040)):
            with self.subTest(target=target):
                self.cycle(index, target)
                order = self.reconcile().orders[0]
                self.assertEqual(order.historical_order.status, OrderStatus.PENDING_NEW)
                self.assertEqual(order.status, Status.MATCH)
                self.assertIn("PENDING_NEW_ASYNC", codes(order.checks, Status.MATCH))
                self.assertIsNone(order.paper_order.acknowledged_at_ms)

    def test_ack_produced_without_durable_feedback_is_unresolved(self):
        self.genesis()
        self.cycle(0, 1040)
        advance = self.values["paper_exchange"].advance_to(1070)  # setup: discard actual ACK
        self.assertEqual(advance.execution_responses[0].response_type, ResponseType.ORDER_ACCEPTED)
        report = self.reconcile()
        order = report.orders[0]
        self.assertEqual(order.historical_order.status, OrderStatus.PENDING_NEW)
        self.assertEqual(order.paper_order.acknowledged_at_ms, 1070)
        self.assertEqual(order.status, Status.UNRESOLVED)
        self.assertEqual(order.tail_responses, ())
        self.assertFalse(codes(order.checks, Status.MISMATCH))

    def test_partial_and_full_fills_match_exact_cumulative_quantities(self):
        self.genesis()
        self.cycle(0, 1070, events=fill_events(quantity=0.4))
        partial = self.reconcile().orders[0]
        self.assertEqual(partial.historical_order.status, OrderStatus.PARTIAL)
        self.assertEqual(partial.status, Status.MATCH)
        self.assertEqual(Decimal(partial.durable_fill_quantity), Decimal("0.4"))
        self.cycle(1, 1140, events=fill_events(quantity=0.6, at=1120))
        full = self.reconcile().orders[0]
        self.assertEqual(full.historical_order.status, OrderStatus.FILLED)
        self.assertEqual(full.paper_order.status, PaperOrderStatus.FILLED)
        self.assertEqual(full.status, Status.MATCH)
        self.assertEqual(Decimal(full.durable_fill_quantity), Decimal("1"))
        self.assertEqual(len(full.confirmed_fill_responses), 2)

    def test_unregistered_paper_fill_is_reported_without_fabricating_payload(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.values["paper_exchange"].advance_to(1050)  # setup: undurable real fill
        report = self.reconcile()
        order = report.orders[0]
        self.assertEqual(order.historical_order.filled_quantity, 0)
        self.assertEqual(order.paper_order.filled_quantity, 0.4)
        self.assertEqual(order.confirmed_fill_responses, ())
        self.assertEqual(order.tail_responses, ())
        self.assertEqual(Decimal(order.unexplained_paper_fill_quantity), Decimal(".4"))
        self.assertTrue({"POST_CHECKPOINT_EXECUTION", "PAPER_FILL_NOT_OBSERVED_DURABLY"} <= codes(order.checks, Status.UNRESOLVED))
        self.assertEqual(report.paper_responses[0].response.fill_quantity, .4)
        self.assertEqual(self.values["accounting_state"].base_quantity, Decimal("0"))

    def test_compatible_fill_duplicate_is_counted_once_with_all_observations_retained(self):
        self.genesis()
        result = self.cycle(0, 1070, events=fill_events())
        old = next(r for r in result.feedback_result.advance_result.execution_responses if r.fill_id)
        original = self.values["paper_exchange"].advance_to
        # Paper has no replay API: inject a delivery duplicate after a real empty advance.
        def duplicate(target):
            batch = original(target)
            return replace(batch, execution_responses=(old, replace(old, processed_at_ms=target)))
        with patch.object(self.values["paper_exchange"], "advance_to", side_effect=duplicate):
            self.cycle(1, 1140, commit=False)
        report = self.reconcile()
        order = report.orders[0]
        self.assertEqual(len(order.confirmed_fill_responses), 1)
        self.assertEqual(len(order.tail_responses), 2)
        self.assertEqual(Decimal(order.durable_fill_quantity), Decimal(".4"))
        self.assertFalse(codes(order.checks, Status.MISMATCH))
        self.assertEqual(self.values["accounting_state"].base_quantity, Decimal(".4"))

    def test_incompatible_durable_fill_identity_is_rejected_by_existing_registry(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.cycle(1, 1070, commit=False)
        valid = self.inspect()
        evidence = valid.unresolved_evidence[0]
        fill = next(r for r in evidence.observed_responses if r.fill_id)
        for changes in (dict(fill_quantity=0.5), dict(fill_price=98.0),
                        dict(client_order_id="other-order"), dict(exchange_order_id="other-exchange"),
                        dict(exchange_timestamp_ms=1051), dict(reason="different")):
            with self.subTest(changes=changes):
                bad = replace(evidence, observed_responses=evidence.observed_responses + (replace(fill, **changes),))
                with self.assertRaisesRegex(bridge.RecoveryStateError, "incompatible global fill"):
                    self.reconcile(replace(valid, unresolved_evidence=(bad,)))
        # Actual SQLite conflicting row is rejected by the verified inspection boundary too.
        with closing(sqlite3.connect(self.path)) as connection, connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM journal_records WHERE record_id='feedback-1'").fetchone()[0])
            duplicate = _response(replace(fill, fill_quantity=0.5))
            payload["execution_responses"].append(duplicate)
            connection.execute("UPDATE journal_records SET payload_json=? WHERE record_id='feedback-1'", (_canonical_payload(payload),))
        with self.assertRaisesRegex(bridge.RecoveryStateError, "incompatible global fill"):
            self.inspect()

    def test_cancel_pending_is_not_confirmation_and_cancel_confirmed_matches(self):
        self.genesis()
        self.cycle(0, 1070)
        self.cycle(1, 1100, kill=True)
        pending = self.reconcile().orders[0]
        self.assertTrue(pending.historical_order.cancel_pending)
        self.assertEqual(pending.paper_order.status, PaperOrderStatus.CANCEL_PENDING)
        self.assertIsNone(pending.paper_order.cancel_effective_at_ms)
        self.assertEqual(pending.status, Status.UNRESOLVED)
        self.assertFalse(codes(pending.checks, Status.MISMATCH))
        self.cycle(2, 1140, kill=True)
        confirmed = self.reconcile().orders[0]
        self.assertEqual(confirmed.historical_order.status, OrderStatus.CANCELLED)
        self.assertEqual(confirmed.paper_order.status, PaperOrderStatus.REMOVED)
        self.assertEqual(confirmed.status, Status.MATCH)
        self.assertIn("CANCEL_CONFIRMED_OBSERVABLE", codes(confirmed.checks, Status.MATCH))

    def test_prepared_cancel_does_not_claim_routing_or_completion(self):
        self.genesis()
        self.cycle(0, 1070)
        self.interrupted_prepared(1, 1140, kill=True)
        report = self.reconcile()
        order = report.orders[0]
        self.assertEqual(report.tail_status, TailStatus.INTENT_PREPARED)
        self.assertEqual(order.prepared_commands[0].command.command_type.value, "CANCEL")
        self.assertEqual(order.paper_order.status, PaperOrderStatus.RESTING)
        self.assertIsNone(order.paper_order.cancel_submitted_at_ms)
        self.assertIn("TAIL_CANCEL_NOT_CONFIRMATION", codes(order.checks, Status.UNRESOLVED))

    def test_fill_wins_cancel_race_without_false_contradiction(self):
        self.genesis()
        self.cycle(0, 1070)
        result = self.cycle(1, 1140, kill=True, events=fill_events(quantity=1.0, at=1130))
        response_types = [r.response_type for r in result.feedback_result.advance_result.execution_responses]
        self.assertEqual(response_types, [ResponseType.FILL_RECEIVED, ResponseType.CANCEL_REJECTED])
        order = self.reconcile().orders[0]
        self.assertEqual(order.historical_order.status, OrderStatus.FILLED)
        self.assertEqual(order.status, Status.MATCH)
        self.assertIn("FILLED_CANCEL_RACE", codes(order.checks, Status.MATCH))

    def alternate_paper(self, order, *, target=1070, **changes):
        symbol = changes.get("symbol", order.symbol)
        paper = PaperExchange(SimulatedClock(1000), EventQueue(), amount_steps={symbol: 0.1})
        terms = dict(client_order_id=order.client_order_id, symbol=order.symbol, side=order.side,
                     price=order.price, quantity=order.original_quantity, arrival_latency_ms=40, ack_latency_ms=70)
        terms.update(changes)
        paper.submit_place(**terms)
        paper.advance_to(target)
        return paper

    def test_real_paper_with_incompatible_terms_produces_explicit_mismatches(self):
        self.genesis()
        self.cycle(0, 1070)
        historical = self.reconcile().orders[0].historical_order
        for name, value in (("price", historical.price + .01), ("quantity", .9),
                            ("side", "ASK"), ("symbol", "ETH/USDT")):
            with self.subTest(field=name):
                report = self.reconcile(paper=self.alternate_paper(historical, **{name: value}))
                self.assertEqual(report.global_status, Status.MISMATCH)
                self.assertIn(name.upper(), codes(report.orders[0].checks, Status.MISMATCH))

    def test_missing_previously_accepted_paper_order_is_a_contradiction(self):
        self.genesis()
        self.cycle(0, 1070)
        report = self.reconcile(paper=runtime()["paper_exchange"])
        self.assertEqual(report.global_status, Status.MISMATCH)
        self.assertIn("KNOWN_ORDER_MISSING", codes(report.orders[0].checks, Status.MISMATCH))

    def test_exchange_identity_and_confirmed_cancel_contradictions_are_detected(self):
        self.genesis()
        self.cycle(0, 1070)
        original_order = self.reconcile().orders[0].historical_order
        paper = runtime()["paper_exchange"]
        paper.submit_place("different-first-order", "BTC/USDT", "BID", 90.0, 1.0, 40, 70)
        paper.submit_place(original_order.client_order_id, original_order.symbol, original_order.side,
                           original_order.price, original_order.original_quantity, 40, 70)
        paper.advance_to(1070)
        report = self.reconcile(paper=paper)
        known = next(o for o in report.orders if o.client_order_id == original_order.client_order_id)
        self.assertIn("EXCHANGE_ORDER_ID", codes(known.checks, Status.MISMATCH))
        self.cycle(1, 1140, kill=True)
        cancelled = self.reconcile(paper=self.alternate_paper(original_order, target=1140))
        self.assertEqual(cancelled.orders[0].historical_order.status, OrderStatus.CANCELLED)
        self.assertTrue({"TERMINAL_LIFECYCLE", "CANCEL_CONFIRMED_OBSERVABLE"} <= codes(cancelled.orders[0].checks, Status.MISMATCH))

    def test_identity_price_check_has_no_arbitrary_epsilon(self):
        self.genesis()
        self.cycle(0, 1070)
        order = self.reconcile().orders[0].historical_order
        import math
        report = self.reconcile(paper=self.alternate_paper(order, price=math.nextafter(order.price, math.inf)))
        self.assertIn("PRICE", codes(report.orders[0].checks, Status.MISMATCH))

    def test_f02_real_event_changes_paper_without_returned_feedback_and_remains_failed(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        paper = self.values["paper_exchange"]
        original = paper._process_event  # fault injection only: call the real implementation first
        failure = KeyboardInterrupt("F02 after real trade effect before AdvanceResult")
        def interrupt(event):
            response = original(event)
            if event.event_type is PaperEventType.MARKET_TRADE:
                raise failure
            return response
        with patch.object(paper, "_process_event", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.cycle(1, 1070, commit=False)
        self.assertIs(caught.exception, failure)
        self.assertTrue(paper.failed)
        self.assertEqual(paper.get_order("r36-00000001").filled_quantity, .4)
        self.assertNotIn("feedback-1", [r.record_id for r in self.journal.read_records()])
        inspection = self.inspect()
        self.assertEqual(inspection.tail_status, TailStatus.INTENT_PREPARED)
        self.assertEqual(inspection.unresolved_evidence[0].observed_responses, ())
        before = owner_snapshot(self.values)
        with patch.object(paper, "advance_to", side_effect=AssertionError("advance forbidden")), \
             patch.object(paper, "invalidate_run", side_effect=AssertionError("failed mutation forbidden")):
            report = self.reconcile(inspection)
        self.assertEqual(owner_snapshot(self.values), before)
        self.assertTrue(report.paper_failed)
        self.assertIn("PAPER_INVALIDATED", codes(report.checks, Status.UNRESOLVED))
        self.assertEqual(Decimal(report.orders[0].unexplained_paper_fill_quantity), Decimal(".4"))
        self.assertEqual(report.orders[0].confirmed_fill_responses, ())
        self.assertEqual(report.orders[0].tail_responses, ())
        self.assertEqual(self.values["accounting_state"].base_quantity, Decimal("0"))

    def test_invalidated_paper_can_be_observed_without_resuming_it(self):
        self.genesis()
        self.cycle(0, 1070)
        paper = self.values["paper_exchange"]
        paper.invalidate_run()  # setup only
        before = owner_snapshot(self.values)
        report = self.reconcile()
        self.assertTrue(report.paper_failed)
        self.assertEqual(report.global_status, Status.UNRESOLVED)
        self.assertEqual(owner_snapshot(self.values), before)

    def test_regressed_exchange_clock_and_cumulative_quantity_are_explicit(self):
        self.genesis()
        self.cycle(0, 1070, events=fill_events())
        historical = self.reconcile().orders[0].historical_order
        report = self.reconcile(paper=self.alternate_paper(historical, target=1040))
        self.assertEqual(report.known_exchange_lower_bound_ms, 1070)
        self.assertEqual(report.global_status, Status.MISMATCH)
        self.assertIn("EXCHANGE_CLOCK_LOWER_BOUND", codes(report.checks, Status.MISMATCH))
        self.assertTrue({"PAPER_CUMULATIVE_REGRESSED", "DURABLE_FILLS_EXCEED_PAPER"} <= codes(report.orders[0].checks, Status.MISMATCH))

    def test_empty_feedback_tail_clock_then_further_advance_is_significant(self):
        self.genesis()
        self.cycle(0, 1070)
        result = self.cycle(1, 1140, commit=False)
        self.assertEqual(result.feedback_result.advance_result.execution_responses, ())
        inspection = self.inspect()
        self.assertEqual(inspection.unresolved_evidence[0].final_time_ms, 1140)
        self.values["paper_exchange"].advance_to(1150)  # setup only; no fill needed
        report = self.reconcile(inspection)
        self.assertEqual(report.known_exchange_lower_bound_ms, 1140)
        self.assertIn("EXCHANGE_ADVANCED_AFTER_FEEDBACK", codes(report.checks, Status.UNRESOLVED))

    def test_incompatible_raw_fill_clock_is_detected_without_mixing_local_time(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.cycle(1, 1070, commit=False)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM journal_records WHERE record_id='feedback-1'").fetchone()[0])
            next(r for r in payload["execution_responses"] if r["fill_id"])["processed_at_ms"] = 1049
            connection.execute("UPDATE journal_records SET payload_json=? WHERE record_id='feedback-1'", (_canonical_payload(payload),))
        report = self.reconcile()
        self.assertEqual(report.global_status, Status.MISMATCH)
        self.assertIn("FILL_TIMESTAMP_AFTER_PROCESSING", codes(report.orders[0].checks, Status.MISMATCH))

    def test_local_clock_is_not_used_as_exchange_lower_bound(self):
        self.genesis()
        self.cycle(0, 1070)
        report = self.reconcile()
        self.assertEqual(report.historical_local_time_ms, 5001)
        self.assertEqual(report.paper_time_ms, 1070)
        self.assertEqual(report.known_exchange_lower_bound_ms, 1070)
        self.assertNotIn("EXCHANGE_CLOCK_LOWER_BOUND", codes(report.checks, Status.MISMATCH))
        self.assertIn("CONFIRMED_FEEDBACK_CUTOFF", codes(report.checks, Status.MATCH))

    def test_all_tail_stages_and_both_checkpoint_versions_preserve_history(self):
        for version in (1, 2):
            for stage in ("start", "prepared", "feedback"):
                with self.subTest(version=version, stage=stage):
                    path = self.path.parent / f"{version}-{stage}.sqlite3"
                    with DurableJournal(path) as journal:
                        values = runtime()
                        reference = fixture.genesis(journal, values)
                        values, _ = history_fixture.cycle(journal, reference, values, 0, 1040, version=version, events=fill_events())
                        if stage == "start":
                            fixture.begin(journal, reference, 1)
                        elif stage == "feedback":
                            values, _ = history_fixture.cycle(journal, reference, values, 1, 1070, commit=False)
                        else:
                            original = journal.append
                            def interrupt(**kwargs):
                                record = original(**kwargs)
                                if kwargs["event_type"] == "OMS_PREPARED_BATCH":
                                    raise SystemExit("prepared")
                                return record
                            with patch.object(journal, "append", side_effect=interrupt), self.assertRaises(SystemExit):
                                history_fixture.cycle(journal, reference, values, 1, 1070, commit=False)
                        rows = journal.read_records()
                    inspection = inspect_recovery_history(path, session_config(), verified_genesis=reference)
                    snapshot = inspection.candidate.snapshot_json
                    report = reconcile_paper_state(inspection, values["paper_exchange"])
                    self.assertEqual(report.tail_status, {"start": TailStatus.CYCLE_STARTED,
                        "prepared": TailStatus.INTENT_PREPARED, "feedback": TailStatus.FEEDBACK_OBSERVED}[stage])
                    self.assertEqual(report.tail_records, rows[5:])
                    self.assertEqual(inspection.candidate.snapshot_json, snapshot)
                    self.assertEqual(report.global_status, Status.UNRESOLVED)

    def test_report_is_deeply_immutable_and_has_no_operational_authority(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.cycle(1, 1070, commit=False)
        inspection = self.inspect()
        before = (inspection.candidate.snapshot_json, inspection.candidate.snapshot_sha256)
        report = self.reconcile(inspection)
        def immutable(value):
            self.assertNotIsInstance(value, (dict, list, set, PaperExchange, EventQueue))
            if is_dataclass(value):
                self.assertTrue(type(value).__dataclass_params__.frozen)
                for item in fields(value):
                    immutable(getattr(value, item.name))
            elif isinstance(value, tuple):
                for item in value:
                    immutable(item)
        immutable(report)
        with self.assertRaises(FrozenInstanceError):
            report.paper_failed = False
        with self.assertRaises(FrozenInstanceError):
            report.orders[0].paper_order.filled_quantity = 99
        self.assertFalse({"authorized", "can_resume", "safe_to_run", "recovery_success"} & {f.name for f in fields(report)})
        independent = inspection.candidate.read_snapshot()
        independent["owners"]["orders"].clear()
        self.assertEqual((inspection.candidate.snapshot_json, inspection.candidate.snapshot_sha256), before)

    def test_no_routing_advance_journal_scan_or_owner_mutation(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.cycle(1, 1070, commit=False)
        inspection = self.inspect()
        before = owner_snapshot(self.values)
        journal_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        paper = self.values["paper_exchange"]
        with ExitStack() as stack:
            for target, names in ((paper, ("submit_place", "submit_cancel", "advance_to", "invalidate_run")),
                                  (paper.event_queue, ("schedule", "pop_next")),
                                  (DurableJournal, ("append", "_read_checked")),
                                  (bridge, ("apply_execution_response", "apply_execution_result", "restore_owners"))):
                for name in names:
                    stack.enter_context(patch.object(target, name, side_effect=AssertionError(f"forbidden {name}")))
            observed = stack.enter_context(patch.object(paper, "orders_snapshot", wraps=paper.orders_snapshot))
            queried = stack.enter_context(patch.object(paper, "get_order", wraps=paper.get_order))
            report = self.reconcile(inspection)
        observed.assert_called_once()
        queried.assert_not_called()
        self.assertEqual(owner_snapshot(self.values), before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), journal_hash)

    def test_report_cannot_open_gate_or_bypass_closed_coordinator(self):
        self.genesis()
        self.cycle(0, 1070)
        report = self.reconcile()
        owner = RecoveryCoordinator()
        before = owner_snapshot(self.values)
        for target in (report, True, RecoveryState.RUNNING):
            with self.subTest(target=type(target).__name__), self.assertRaises(RecoveryGateError):
                owner.transition_to(target)
        with self.assertRaises(RecoveryGateError):
            owner.run_paper_step(**arguments(self.values))
        self.assertEqual(owner.state, RecoveryState.BOOT_SAFE)
        self.assertFalse(owner.is_open)
        self.assertEqual(owner_snapshot(self.values), before)

    def test_public_contract_cannot_certify_orphan_absence_or_bind_paper_session(self):
        self.genesis()
        self.cycle(0, 1070)
        paper = self.values["paper_exchange"]
        paper.submit_place("orphan", "BTC/USDT", "BID", 90.0, 1.0, 40, 70)  # setup only
        report = self.reconcile()
        self.assertEqual([o.client_order_id for o in report.orders], ["orphan", "r36-00000001"])
        self.assertEqual(report.orders[1].status, Status.MATCH)
        self.assertEqual(report.orphan_order_ids, ("orphan",))
        self.assertEqual(report.global_status, Status.UNRESOLVED)
        self.assertIn("PAPER_ORPHAN", codes(report.checks, Status.UNRESOLVED))
        metadata = json.loads(report.next_event_metadata_json)
        self.assertEqual(metadata["client_order_id"], "orphan")
        self.assertIsNotNone(paper.get_order("orphan"))

    def test_multiple_orders_and_fills_on_different_cycles(self):
        self.genesis(base="4", quote="600", cost="100")
        self.cycle(0, 1070)
        original_orders = self.values["order_store"].active_orders("BTC/USDT")
        self.assertEqual(len(original_orders), 2)
        for index, order in enumerate(original_orders, 1):
            at = 1100 + index * 70
            events = (BookLevelUpdate(order.symbol, order.side, order.price, 0.0, at - 40),
                AggressiveTradeEvent(order.symbol, "SELL" if order.side == "BID" else "BUY",
                                     99.0 if order.side == "BID" else 101.0, .2, at, f"multi-{index}"))
            self.cycle(index, at, events=events)
        report = self.reconcile()
        self.assertGreaterEqual(len(report.orders), 2)
        filled = [o for o in report.orders if o.confirmed_fill_responses]
        self.assertEqual(len(filled), 2)
        self.assertEqual({r.exchange_timestamp_ms for o in filled for r in o.confirmed_fill_responses}, {1170, 1240})
        self.assertTrue(all(Decimal(o.durable_fill_quantity) == Decimal(".2") for o in filled))
        self.assertFalse(any(codes(o.checks, Status.MISMATCH) for o in report.orders))

    def test_order_known_only_from_tail_event_metadata_is_observed_without_adoption(self):
        self.genesis()
        self.cycle(0, 1070)
        paper = self.values["paper_exchange"]
        paper.submit_place("tail-event-only", "BTC/USDT", "BID", 90.0, 1.0, 40, 70)
        self.cycle(1, 1110, commit=False)  # real arrival, ACK still queued
        report = self.reconcile()
        unknown = next(o for o in report.orders if o.client_order_id == "tail-event-only")
        self.assertIsNone(unknown.historical_order)
        self.assertEqual(unknown.prepared_commands, ())
        self.assertEqual(unknown.tail_responses, ())
        self.assertEqual(unknown.paper_order.status, PaperOrderStatus.RESTING)
        self.assertIn("ORDER_CONTEXT_MISSING", codes(unknown.checks, Status.UNRESOLVED))
        self.assertNotIn("tail-event-only", self.values["order_store"].orders_by_client_id)

    def test_durable_tail_feedback_retains_observing_cycle_and_old_order_identity(self):
        self.genesis()
        self.cycle(0, 1040, events=fill_events())
        self.cycle(1, 1070, commit=False)
        report = self.reconcile()
        order = report.orders[0]
        self.assertEqual(report.checkpoint_id, "checkpoint-0")
        self.assertEqual(order.historical_order.filled_quantity, 0)
        self.assertEqual(Decimal(order.durable_fill_quantity), Decimal(".4"))
        self.assertEqual(order.unexplained_paper_fill_quantity, "0")
        self.assertEqual([r.response_type for r in order.tail_responses], [ResponseType.FILL_RECEIVED, ResponseType.ORDER_ACCEPTED])
        self.assertEqual(json.loads(report.tail_records[-1].payload_json)["observing_cycle_id"], "decision-1")
        self.assertIn("ACK_EXCHANGE_TIME", codes(order.checks, Status.MATCH))
        self.assertEqual(report.global_status, Status.UNRESOLVED)

    def test_wrong_input_and_foreign_tail_session_are_rejected(self):
        self.genesis()
        self.cycle(0, 1040)
        fixture.begin(self.journal, self.reference, 1)
        inspection = self.inspect()
        for invalid in (None, True, {}, inspection.candidate):
            with self.subTest(invalid=type(invalid).__name__), self.assertRaises(bridge.RecoveryStateError):
                reconcile_paper_state(invalid, self.values["paper_exchange"])
        foreign = replace(inspection.tail_records[0], session_id="foreign")
        with self.assertRaisesRegex(bridge.RecoveryStateError, "foreign tail session"):
            self.reconcile(replace(inspection, tail_records=(foreign,)))
