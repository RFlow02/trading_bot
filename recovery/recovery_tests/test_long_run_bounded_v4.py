"""Long-run D-LR-2/3/4: checkpoint v4 (physical retirement, indexed journal, streaming replay).

Equivalence is checked against the qualified v3 baseline with TWIN sessions: the same
inputs, the same session identity (uuid patched), separate roots. Every cycle must give
the same Health verdict, Risk decision, commands, responses and Accounting; at the end
every journal record must be byte-identical except the declared version fields
(GENESIS checkpoint_version and its fingerprint; checkpoint version, fingerprint and
covered-prefix digest). Late events on retired orders (the rare cold path) are injected
identically into both. Stdlib random with fixed seeds only.
"""
from contextlib import closing
from dataclasses import replace
import gc
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from integration.integration_tests.test_risk_paper_closed_loop import fill_events
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from paper_execution.paper_files.paper_exchange import AdvanceResult
from recovery.recovery_files import fresh_session
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import DurableJournal, JournalIntegrityError
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.prepared_batch_journal import _risk
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, RecoveryStateError, _state, restore_owners
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests import test_fwd_incremental as incremental
from recovery.recovery_tests import test_pending_cancel_continuity as pending
from recovery.recovery_tests import test_supervised_session as sessions
from recovery.recovery_tests import test_timed_session as timed
from recovery.recovery_tests.test_supervised_session import cycle, initialize, market_at, private_session, records

_ORIGINAL_INIT = RecoveryCoordinator.initialize_fresh_session
CONFIG = sessions.runtime()["risk_session"].risk_config


def _v4_init(owner, **kw):
    kw.setdefault("incremental_recovery", True)
    kw.setdefault("checkpoint_version", 4)
    return _ORIGINAL_INIT(owner, **kw)


# -- 1. The existing acceptance suites, every session opted into v4 -------------------------------
class _V4Sessions:
    def setUp(self):
        patcher = patch.object(RecoveryCoordinator, "initialize_fresh_session", _v4_init)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()


class V4SupervisedSessionTests(_V4Sessions, sessions.SupervisedSessionTests):
    pass


class V4TimedSessionTests(_V4Sessions, timed.TimedSessionTests):
    pass


class V4PendingCancelContinuityTests(_V4Sessions, pending.PendingCancelContinuityTests):
    """Same scenarios. The oracles that read the complete Paper history (full legacy
    reconciliation, the whole response ledger) read their v4 counterparts: the bounded
    reconciliation's own evidence (equal to v3 and legacy by TwinDifferentialTests) and
    the journal, which holds every response Paper produced."""

    def report(self, session):
        session._reconciliation_health()
        return session.journal._verified_prefix.state.recon.last_report

    def responses(self, session, kind):
        found = []
        for record in records(session.path):
            if record.event_type == "PAPER_FEEDBACK_OBSERVED":
                found += [codec.response(value) for value in json.loads(record.payload_json)["execution_responses"]]
        return [response for response in found if response.response_type is kind]

    def fingerprint(self, session):
        return (records(session.path), session.paper.current_time_ms, session.paper.orders_snapshot(),
                session.paper.retained_execution_responses(), session.paper.event_queue.pending_events())


class V4IncrementalSessionTests(_V4Sessions, incremental.IncrementalSessionTests):
    def test_incremental_inspection_is_identical_to_independent_full_replay(self):
        self.skipTest("v2 acceleration API (inspect_verified_prefix); v4 is covered by TwinDifferentialTests")

    def test_mutating_acceleration_owners_is_detected(self):
        self.boot()
        cycle(self.owner)
        private_session(self.owner).journal._verified_prefix.state.generator.next_sequence += 1
        with self.assertRaises(RecoveryStateError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()

    def test_acceleration_witness_must_match_durable_checkpoint(self):
        self.boot()
        cycle(self.owner)
        private_session(self.owner).journal._verified_prefix.state.witness_sha256 = "0" * 64
        with self.assertRaises(RecoveryStateError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()


# -- helpers -----------------------------------------------------------------------------------------
def fills(index, side="BID", quantity=0.4):
    """Book/trade events inside cycle `index`'s Paper window (1000 + 70 * index, +70]."""
    return fill_events(side=side, quantity=quantity, at=1000 + 70 * index + 50)


def _signal(session):
    signal = session._reconciliation_health()
    return signal.state.value, signal.cause


class _Twins(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-lr-v4-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.owners = {}

    def start(self, version, name="run"):
        owner = RecoveryCoordinator()
        self.addCleanup(sessions.SupervisedSessionTests.cleanup_owner, owner)
        with patch.object(fresh_session, "uuid4", return_value=UUID(int=7)):
            initialize(owner, self.base / f"{name}-v{version}", incremental_recovery=True, checkpoint_version=version)
        self.owners[version] = owner
        return owner

    @staticmethod
    def step(owner, index, events=(), inject=None):
        """One cycle; inject(responses, session) may append responses to Paper's batch (cold path)."""
        session = private_session(owner)
        if inject is not None:
            original = session.paper.advance_to

            def advance(target_ms, **kwargs):
                result = original(target_ms, **kwargs)
                extra = tuple(inject(session, result))
                return replace(result, execution_responses=result.execution_responses + extra)
            session.paper.advance_to = advance
        now = 1000 + 70 * index
        shift = .20 if index % 4 >= 2 else 0.  # the audit workload's churn: quotes move, orders retire
        market = replace(market_at(now), best_bid=market_at(now).best_bid + shift, best_ask=market_at(now).best_ask + shift)
        try:
            result = cycle(owner, now, now + 70, events=events, market_state=market)
        finally:
            if inject is not None:
                del session.paper.advance_to
        return dict(decision=_risk(result.decision_result.risk_result.risk_decision),
                    commands=[codec.prepared_payload(p) for p in result.decision_result.oms_result.prepared_commands],
                    responses=[_response(r) for r in result.feedback_result.remapped_responses],
                    accounting=codec.accounting_payload(result.feedback_result.accounting_state),
                    health=_signal(session))

    def run_twins(self, rounds, events_for=lambda index: (), inject_for=lambda index: None):
        traces = {}
        for version in (3, 4):
            owner = self.start(version)
            trace = []
            for index in range(rounds):
                try:
                    trace.append(self.step(owner, index, events_for(index), inject_for(index)))
                except Exception as error:
                    trace.append(("STOP", type(error).__name__, str(error)))
                    break
            traces[version] = trace
        return traces

    def assert_journals_equivalent(self):
        paths = {version: private_session(owner).path for version, owner in self.owners.items()}
        left, right = records(paths[3]), records(paths[4])
        self.assertEqual(len(left), len(right))
        declared = {"configuration_fingerprint", "covered_prefix_sha256"}
        for a, b in zip(left, right):
            self.assertEqual((a.sequence, a.record_id, a.event_type, a.correlation_id), (b.sequence, b.record_id, b.event_type, b.correlation_id))
            pa, pb = json.loads(a.payload_json), json.loads(b.payload_json)
            if a.event_type == "SESSION_GENESIS":
                self.assertEqual((pa["configuration"].pop("checkpoint_version"), pb["configuration"].pop("checkpoint_version")), (3, 4))
                pa.pop("configuration_fingerprint"), pb.pop("configuration_fingerprint")
                self.assertEqual(pa, pb)
            elif a.event_type == "RECOVERY_STATE_CHECKPOINT":
                self.assertEqual((pa.pop("version"), pb.pop("version")), (3, 4))
                self.assertEqual({k: v for k, v in pa.items() if k not in declared},
                                 {k: v for k, v in pb.items() if k not in declared})  # identical v3 state bytes
            else:
                self.assertEqual(a.payload_json, b.payload_json)


# -- 2. Differential: v4 == v3 on every cycle, journals equal modulo declared fields ---------------
class TwinDifferentialTests(_Twins):
    def test_random_trajectories_are_equivalent_to_v3_on_every_cycle(self):
        for seed in range(8):
            with self.subTest(seed=seed):
                self.setUp()
                rng = random.Random(seed)
                plan = {index: fills(index, side=rng.choice(("BID", "ASK")), quantity=rng.choice((0.1, 0.2, 0.4)))
                        for index in range(48) if rng.random() < 0.4}
                traces = self.run_twins(48, lambda index: plan.get(index, ()))
                self.assertEqual(traces[3], traces[4])
                self.assertGreater(len(traces[4]), 5)
                self.assert_journals_equivalent()
                session = private_session(self.owners[4])
                owners = session.journal._verified_prefix.state
                if session.completed_cycles > 8:
                    self.assertGreater(owners.evictions, 0)
                self.assertLessEqual(len(session.store.orders_by_client_id),
                                     len(owners.working) + sum(map(len, session.store._rejected_ids.values())) + 3)
                # Both journals replay to the same owners: v3 full, v4 streaming and v3 streaming.
                v3_session = private_session(self.owners[3])
                full = restore_owners(v3_session.path, CONFIG, verified_genesis=v3_session.genesis)
                streamed_v3 = replay_journal(v3_session.path, CONFIG, verified_genesis=v3_session.genesis, allow_incomplete=True)
                streamed_v4 = replay_journal(session.path, CONFIG, verified_genesis=session.genesis, allow_incomplete=True)
                self.assertEqual(streamed_v3.accounting_state, full.accounting_state)
                self.assertEqual(streamed_v3.processed_fill_ids, full.processed_fill_ids)
                self.assertEqual(streamed_v4.accounting_state, full.accounting_state)
                self.assertEqual(streamed_v4.witness_sha256, streamed_v3.witness_sha256)
                self.assertEqual({k: v for k, v in streamed_v4.order_store.orders_by_client_id.items()},
                                 {k: full.order_store.orders_by_client_id[k] for k in streamed_v4.order_store.orders_by_client_id})


# -- 3. Cold path: late events on retired orders, identical to v3 ------------------------------------
class RehydrationTests(_Twins):
    rounds = 14

    def retired(self, session, status, *, filled=None):
        """A retired order with this status (filled: True = with fills, False = without)."""
        owners = session.journal._verified_prefix.state
        candidates = []
        for record in records(session.path):
            if record.event_type == "RECOVERY_STATE_CHECKPOINT":
                for item in json.loads(record.payload_json)["state"]["closed"]["records"]:
                    has_fill = codec.order(item["order"]).filled_quantity > 0
                    if item["kind"] == "RETIRE" and item["order"]["status"] == status and filled in (None, has_fill):
                        candidates.append(item["client_order_id"])
        candidates = [c for c in candidates if c not in owners.working]
        self.assertTrue(candidates, status)
        return candidates[0]

    def fill_of(self, session, client_id):
        for record in records(session.path):
            if record.event_type == "PAPER_FEEDBACK_OBSERVED":
                for response in json.loads(record.payload_json)["execution_responses"]:
                    if response["response_type"] == "FILL_RECEIVED" and response["client_order_id"] == client_id:
                        return codec.response(response)
        raise AssertionError("no fill")

    def scenario(self, make, at=12, events=lambda index: fills(index) if index in (0, 3, 6) else ()):
        def inject_for(index):
            return (lambda session, result: make(session)) if index == at else None
        traces = self.run_twins(self.rounds, events, inject_for)
        return traces

    def order_of(self, session, client_id):
        live = session.store.get_by_client_id(client_id)
        if live is not None:
            return live
        for record in reversed(records(session.path)):
            if record.event_type == "RECOVERY_STATE_CHECKPOINT":
                for item in json.loads(record.payload_json)["state"]["closed"]["records"]:
                    if item["client_order_id"] == client_id:
                        return codec.order(item["order"])
        raise AssertionError("unknown order")

    def test_duplicate_fill_of_a_retired_order_is_a_no_op_as_in_v3(self):
        def make(session):
            client = self.retired(session, "CANCELLED", filled=True)
            return (replace(self.fill_of(session, client), processed_at_ms=session.paper.current_time_ms),)
        traces = self.scenario(make)
        self.assertEqual(traces[3], traces[4])  # OMS dedup no-op, Accounting, checkpoint: identical
        self.assertTrue(any(r["response_type"] == "FILL_RECEIVED" for r in traces[4][12]["responses"]))
        self.assert_journals_equivalent()

    def test_late_fill_reopens_a_retired_cancelled_order_exactly_as_in_v3(self):
        def make(session):
            client = self.retired(session, "CANCELLED")
            order = self.order_of(session, client)
            return (ExecutionResponse(ExecutionResponseType.FILL_RECEIVED, client, order.exchange_order_id,
                                      session.paper.current_time_ms, session.paper.current_time_ms - 1,
                                      fill_id="late-fill-1", fill_quantity=0.1, fill_price=order.price),)
        traces = self.scenario(make)
        self.assertEqual(traces[3], traces[4])
        self.assert_journals_equivalent()
        reopen = [item for record in records(private_session(self.owners[4]).path)
                  if record.event_type == "RECOVERY_STATE_CHECKPOINT"
                  for item in json.loads(record.payload_json)["state"]["closed"]["records"] if item["kind"] == "REOPEN"]
        self.assertTrue(reopen)
        self.assertEqual(traces[3][12]["accounting"], traces[4][12]["accounting"])

    def test_late_ack_of_a_retired_order_is_an_identical_no_op_with_a_stricter_health_verdict(self):
        """Declared v4 divergence (EQUIVALENCE_RESULTS.md): OMS, Accounting and journal stay identical,
        but the evicted Paper order and its per-order ledger are gone, so the next reconciliation is BAD
        (fail-closed) where v3 tolerated the idempotent duplicate. PaperExchange cannot produce this event."""
        def make(session):
            client = self.retired(session, "CANCELLED")
            order = self.order_of(session, client)
            return (ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, client, order.exchange_order_id,
                                      session.paper.current_time_ms),)
        traces = self.scenario(make)
        self.assert_journals_equivalent()
        for left, right in zip(traces[3], traces[4]):
            self.assertEqual({k: v for k, v in left.items() if k != "health"}, {k: v for k, v in right.items() if k != "health"})
        self.assertEqual(traces[3][12]["health"], ("OK", "CURRENT_RECONCILIATION_MATCH"))
        self.assertEqual(traces[4][12]["health"], ("BAD", "RECONCILIATION_MISMATCH"))
        self.assertEqual(traces[3][:12], traces[4][:12])

    def test_unknown_client_id_fails_closed_as_in_v3(self):
        def make(session):
            return (ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, "never-placed", "x-unknown",
                                      session.paper.current_time_ms),)
        traces = self.scenario(make)
        self.assertEqual(traces[3][-1], traces[4][-1])
        self.assertEqual(traces[4][-1][0], "STOP")
        self.assertIn("no matching prepared command", traces[4][-1][2])

    def test_fill_id_reused_by_another_retired_order_fails_closed(self):
        def make(session):
            filled = self.retired(session, "CANCELLED", filled=True)
            cancelled = [c for c in (self.retired(session, "CANCELLED", filled=False),) if c != filled][0]
            order = self.order_of(session, cancelled)
            fill = self.fill_of(session, filled)
            return (ExecutionResponse(ExecutionResponseType.FILL_RECEIVED, cancelled, order.exchange_order_id,
                                      session.paper.current_time_ms, fill.exchange_timestamp_ms, fill_id=fill.fill_id,
                                      fill_quantity=0.1, fill_price=order.price),)
        traces = self.scenario(make)
        for version in (3, 4):
            self.assertEqual(traces[version][-1][:2], ("STOP", "RecoveryStateError"), traces[version][-1])
            self.assertIn("incompatible global fill identity", traces[version][-1][2])
            self.assertEqual(self.owners[version].session_snapshot.quarantine_reason, "CYCLE_FAILED")


# -- 4. Residency: retired objects really leave RAM ---------------------------------------------------
class ResidencyTests(_Twins):
    def test_retired_orders_are_unreferenced_after_eviction(self):
        owner = self.start(4)
        captured = []
        for index in range(30):
            session = private_session(owner)
            if index == 6:  # every resident order now: all of them retire within the next cycles
                captured = list(session.store.orders_by_client_id.values()) + list(session.paper._orders_by_client_id.values())
            self.step(owner, index, fills(index) if index in (0, 3, 9) else ())
        session = private_session(owner)
        captured = [value for value in captured if value.client_order_id not in session.store.orders_by_client_id]
        self.assertTrue(captured)
        gc.collect()
        session = private_session(owner)
        containers = {id(c) for c in (session.store.orders_by_client_id, session.paper._orders_by_client_id,
                                      session.audit._entries, session.journal._verified_prefix.state.store.orders_by_client_id)}
        for value in captured:
            holders = [r for r in gc.get_referrers(value) if r is not captured and type(r).__name__ != "frame"]
            self.assertFalse([h for h in holders if id(h) in containers], value.client_order_id)
            # The OMS order is no longer reachable through any audit entry either.
            self.assertFalse([h for h in holders if type(h).__name__ in ("AuditEntry", "PreparedCommand")], holders)

    def test_negative_control_a_kept_reference_is_detected(self):
        owner = self.start(4)
        for index in range(12):
            self.step(owner, index)
        session = private_session(owner)
        owners = session.journal._verified_prefix.state
        keeper = [order for order in session.store.orders_by_client_id.values()]  # deliberately retained
        for index in range(12, 24):
            self.step(owner, index)
        gc.collect()
        stale = [order for order in keeper if order.client_order_id not in session.store.orders_by_client_id]
        self.assertTrue(stale)
        self.assertIn(keeper, gc.get_referrers(stale[0]))  # the detector sees an object still held

    def test_resident_sizes_do_not_grow_with_history(self):
        owner = self.start(4)
        sizes = []
        for index in range(160):
            self.step(owner, index, fills(index, side="BID" if index % 2 else "ASK", quantity=0.1)
                      if index % 5 == 0 else ())
            if index in (40, 159):
                session = private_session(owner)
                owners = session.journal._verified_prefix.state
                sizes.append((len(session.store.orders_by_client_id) - sum(map(len, session.store._rejected_ids.values())),
                              len(session.audit._entries) + len(session.audit._lr_pinned), len(session.paper._orders_by_client_id),
                              len(session.paper._execution_responses), len(owners.store.orders_by_client_id),
                              len(owners.registry), len(owners.settled), sum(map(len, owners.recon.paper_by_id.values()))))
        early, late = sizes
        self.assertGreater(private_session(owner).ids.next_sequence, 60)
        for a, b in zip(early, late):
            self.assertLessEqual(b, a + 12, sizes)


if __name__ == "__main__":
    unittest.main()
