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

    @staticmethod
    def paper_ledger(session):
        """Paper's complete response ledger: the cut prefix from the journal (Paper's own
        responses, journaled in generation order) plus the tail Paper still retains."""
        journaled = []
        for record in records(session.path):
            if record.event_type == "PAPER_FEEDBACK_OBSERVED":
                journaled += [codec.response(value) for value in json.loads(record.payload_json)["execution_responses"]]
        return journaled[:session.paper._lr_response_base] + list(session.paper.retained_execution_responses())

    def responses(self, session, kind):
        return [response for response in self.paper_ledger(session) if response.response_type is kind]

    def assert_coherent(self, session):
        """The parent's checks over the complete history the v4 owners no longer keep in RAM."""
        fills = self.responses(session, pending.Response.FILL_RECEIVED)
        self.assertEqual(len({r.fill_id for r in fills}), len(fills))
        # The dedup set holds the fills of resident orders; the journal holds every fill.
        self.assertEqual(session.fills, frozenset(r.fill_id for r in fills
                                                  if session.store.get_by_client_id(r.client_order_id) is not None))
        sides, journal = {}, pending.Counter()
        for row in records(session.path):
            payload = json.loads(row.payload_json)
            if row.event_type == "OMS_PREPARED_BATCH":
                sides.update({c["order"]["client_order_id"]: c["order"]["side"] for c in payload["commands"]})
            if row.event_type == "PAPER_FEEDBACK_OBSERVED":
                for value in payload["execution_responses"]:
                    journal[(value["response_type"], value["client_order_id"], value.get("fill_id"))] += 1
        self.assertTrue(all(count == 1 for count in journal.values()), journal)
        self.assertEqual(sum(journal.values()), len(self.paper_ledger(session)))
        for paper in session.paper.orders_snapshot():
            oms = session.store.get_by_client_id(paper.client_order_id)
            self.assertEqual(pending.Decimal(str(oms.filled_quantity)), pending.Decimal(str(paper.filled_quantity)))
        delta = sum((pending.Decimal(str(r.fill_quantity)) * (1 if sides[r.client_order_id] == "BID" else -1) for r in fills),
                    pending.Decimal(0))
        self.assertEqual(session.accounting.base_quantity, pending.Decimal("4") + delta)
        self.assertIs(self.report(session).global_status, pending.Status.MATCH)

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

    def start(self, version, name="run", **changes):
        owner = RecoveryCoordinator()
        self.addCleanup(sessions.SupervisedSessionTests.cleanup_owner, owner)
        with patch.object(fresh_session, "uuid4", return_value=UUID(int=7)):
            initialize(owner, self.base / f"{name}-v{version}", incremental_recovery=True, checkpoint_version=version,
                       **changes)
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


# -- 5. Halt, succession and streaming integrity ------------------------------------------------------
class HaltAndSuccessionTests(_Twins):
    def churn_then_flatten(self, owner, cycles=30):
        for index in range(cycles):
            self.step(owner, index)
        index = cycles
        for _ in range(6):  # a stale ticker: native VETO, frozen OMS CANCELs, no new orders
            session = private_session(owner)
            now = 1000 + 70 * index
            cycle(owner, now, now + 70, market_state=replace(market_at(now), ticker_received_ms=0))
            index += 1
            if not session.store.active_orders(session.accounting.symbol) and session.paper.event_queue.peek_next() is None:
                break
        return private_session(owner)

    def test_bounded_v4_session_halts_clean_and_a_successor_verifies_it_by_streaming(self):
        owner = self.start(4)
        session = self.churn_then_flatten(owner)
        self.assertTrue(session._bounded() and session.journal._verified_prefix.state.evictions)
        sizes = []
        original = DurableJournal._read_checked

        def counted(connection):
            rows = original(connection)
            sizes.append(len(rows))
            return rows
        with patch.object(DurableJournal, "_read_checked", staticmethod(counted)):
            owner.halt()
            self.assertTrue((Path(session.path).parent / "clean_halt.json").is_file())
            self.assertFalse((Path(session.path).parent / "quarantine.json").exists())
            successor = RecoveryCoordinator()
            self.addCleanup(sessions.SupervisedSessionTests.cleanup_owner, successor)
            initialize(successor, Path(session.path).parent.parent, incremental_recovery=True, checkpoint_version=4)
        self.assertLessEqual(max(sizes, default=0), 1)  # no complete history was materialized
        self.assertIsNone(successor.session_snapshot.quarantine_reason)

    def test_tampered_predecessor_index_refuses_the_successor(self):
        owner = self.start(4)
        session = self.churn_then_flatten(owner)
        owner.halt()
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_index SET value='0' WHERE rowid=(SELECT MIN(rowid) FROM journal_index "
                               "WHERE kind='RETIRE')")
            connection.commit()
        with self.assertRaises(Exception):
            initialize(RecoveryCoordinator(), Path(session.path).parent.parent, incremental_recovery=True, checkpoint_version=4)

    def test_external_index_write_during_a_live_session_is_fail_stop(self):
        owner = self.start(4)
        for index in range(10):
            self.step(owner, index)
        session = private_session(owner)
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("INSERT INTO journal_index VALUES ('FILL','forged',2,'x','y')")
            connection.commit()
        with self.assertRaises(JournalIntegrityError):
            self.step(owner, 10)
        self.assertEqual(owner.session_snapshot.quarantine_reason, "CYCLE_FAILED")


class StreamingIntegrityTests(_Twins):
    def closed_v4(self):
        owner = self.start(4)
        for index in range(20):
            self.step(owner, index, fills(index) if index in (2, 7) else ())
        session = private_session(owner)
        session._close()
        return session

    def test_index_and_record_tampering_is_detected_by_the_streaming_replay(self):
        cases = dict(
            missing="DELETE FROM journal_index WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='RETIRE')",
            extra="INSERT INTO journal_index VALUES ('FILL','forged',5,'x','y')",
            changed="UPDATE journal_index SET value='other' WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='PLACE')",
            moved="UPDATE journal_index SET sequence=sequence+4 WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='CYCLE')",
            trade="DELETE FROM journal_index WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='TRADE')",
            record="UPDATE journal_records SET payload_json=replace(payload_json,'ORDER_ACCEPTED','ORDER_REJECTED') "
                   "WHERE sequence=(SELECT MIN(sequence) FROM journal_records WHERE event_type='PAPER_FEEDBACK_OBSERVED' "
                   "AND payload_json LIKE '%ORDER_ACCEPTED%')")
        for name, sql in cases.items():
            with self.subTest(name):
                self.setUp()
                session = self.closed_v4()
                replay_journal(session.path, CONFIG, verified_genesis=session.genesis, allow_incomplete=True)  # intact
                with closing(sqlite3.connect(session.path)) as connection:
                    self.assertEqual(connection.execute(sql).rowcount, 1)
                    connection.commit()
                with self.assertRaises((RecoveryStateError, JournalIntegrityError)):
                    replay_journal(session.path, CONFIG, verified_genesis=session.genesis, allow_incomplete=True)

    def test_streaming_replay_of_a_v3_journal_equals_the_full_restore(self):
        owner = self.start(3)
        for index in range(12):
            self.step(owner, index, fills(index) if index == 3 else ())
        session = private_session(owner)
        full = restore_owners(session.path, CONFIG, verified_genesis=session.genesis)
        streamed = replay_journal(session.path, CONFIG, verified_genesis=session.genesis)
        self.assertFalse(streamed.indexed)
        self.assertEqual(_state(streamed.order_store, streamed.audit_trail, streamed.accounting_state, streamed.processed_fill_ids,
                                streamed.risk_session, streamed.id_generator, streamed.local_time_guard),
                         _state(full.order_store, full.audit_trail, full.accounting_state, full.processed_fill_ids,
                                full.risk_session, full.id_generator, full.local_time_guard))


class V4CrashTests(_Twins):
    """Real process death right after each COMMIT kind of a later v4 cycle (record and index rows share it)."""

    def test_process_death_after_each_commit_leaves_a_consistent_indexed_tail(self):
        for kind in ("RECOVERY_CYCLE_STARTED", "OMS_PREPARED_BATCH", "PAPER_FEEDBACK_OBSERVED", "RECOVERY_STATE_CHECKPOINT"):
            with self.subTest(kind=kind):
                domain = self.base / kind
                script = f"""
import os, sys
from pathlib import Path
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.test_supervised_session import initialize
from recovery.recovery_tests.test_long_run_bounded_v4 import _Twins, fills
original, seen = DurableJournal.append, []
def crash(self, **kwargs):
    row = original(self, **kwargs)
    if kwargs['event_type'] == {kind!r} and len(seen) == 9:
        os._exit(73)
    if kwargs['event_type'] == {kind!r}:
        seen.append(row)
    return row
DurableJournal.append = crash
owner = RecoveryCoordinator()
initialize(owner, Path(sys.argv[1]), incremental_recovery=True, checkpoint_version=4)
for index in range(12):
    _Twins.step(owner, index, fills(index) if index in (1, 4) else ())
raise AssertionError('crash boundary not reached')
"""
                process = subprocess.run([sys.executable, "-B", "-c", script, str(domain)],
                                         cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=120)
                self.assertEqual(process.returncode, 73, process.stderr)
                path = next(domain.glob("session-*/journal.sqlite3"))
                genesis = records(path)[0]
                replay = replay_journal(path, CONFIG, verified_genesis=genesis, allow_incomplete=True)  # index verified per record
                self.assertEqual(bool(replay.tail_records), kind != "RECOVERY_STATE_CHECKPOINT")
                self.assertGreater(replay.evictions, 0)
                if replay.tail_records:
                    with self.assertRaises(RecoveryIncompleteError):
                        replay_journal(path, CONFIG, verified_genesis=genesis)
                with self.assertRaises(fresh_session.FreshSessionError):
                    initialize(RecoveryCoordinator(), domain, incremental_recovery=True, checkpoint_version=4)


# -- 6. Units: bounded audit, Paper eviction, journal schema 3 ------------------------------------------
class BoundedUnitsTests(_Twins):
    def test_bounded_audit_answers_index_queries_like_the_full_replay(self):
        from oms.oms_files.action_planner import CommandType
        owner = self.start(4)
        for index in range(18):
            self.step(owner, index, fills(index) if index in (3, 9) else ())
        session = private_session(owner)
        audit = session.audit
        self.assertGreater(audit._lr_base, 0)
        with self.assertRaises(ValueError):
            audit.entries()
        with self.assertRaises(ValueError):
            audit.entries_from(audit._lr_base - 1)
        full = restore_owners(session.path, CONFIG, verified_genesis=session.genesis).audit_trail
        self.assertEqual(audit.entry_count(), full.entry_count())
        working = session.journal._verified_prefix.state.working
        self.assertTrue(working)
        for client_id in working:
            for kind in (CommandType.PLACE, CommandType.CANCEL):
                self.assertEqual(audit._latest_prepared.get((client_id, kind)), full._latest_prepared.get((client_id, kind)))
        symbol = session.accounting.symbol
        self.assertEqual(audit.latest_cancel_entries(symbol, tuple(working)), full.latest_cancel_entries(symbol, tuple(working)))

    def test_paper_eviction_keeps_matching_order_and_refuses_live_orders(self):
        from paper_execution.paper_files.clock import SimulatedClock
        from paper_execution.paper_files.event_queue import EventQueue
        from paper_execution.paper_files.paper_exchange import PaperExchange
        exchange = PaperExchange(SimulatedClock(start_time_ms=1000), EventQueue(), amount_steps={"ETH/USDT": 0.1})
        for index, price in enumerate((99.0, 99.1, 99.2)):
            exchange.submit_place(f"c-{index}", "ETH/USDT", "BID", price, 1.0, 10, 20)
        exchange.advance_to(1100)
        with self.assertRaises(ValueError):
            exchange.evict_settled(["c-1"], responses_before=0, makers_before=0)  # resting
        exchange.submit_cancel("c-0", 10, 20)
        with self.assertRaises(ValueError):
            exchange.evict_settled(["c-0"], responses_before=0, makers_before=0)  # cancel events pending
        exchange.advance_to(1200)
        count = exchange.execution_response_count()
        exchange.evict_settled(["c-0"], responses_before=count, makers_before=exchange.maker_arrival_count())
        self.assertIsNone(exchange.get_order("c-0"))
        self.assertEqual(exchange.execution_response_count(), count)
        with self.assertRaises(ValueError):
            exchange.execution_responses_snapshot()
        exchange.submit_place("c-3", "ETH/USDT", "BID", 98.9, 1.0, 10, 20)
        exchange.advance_to(1300)
        self.assertEqual([o.client_order_id for o in exchange._market_orders()], ["c-1", "c-2", "c-3"])
        self.assertEqual(len(exchange._order_rank), len(set(exchange._order_rank.values())))

    def test_indexed_journal_schema_is_explicit_and_legacy_files_are_unchanged(self):
        from recovery.recovery_files.durable_journal import JournalCompatibilityError
        legacy, indexed = self.base / "legacy.sqlite3", self.base / "indexed.sqlite3"
        with DurableJournal(legacy) as journal:
            self.assertFalse(journal.indexed)
        with DurableJournal(indexed, indexed=True) as journal:
            self.assertTrue(journal.indexed)
            journal.append(session_id="s", record_id="r1", event_type="RECOVERY_CYCLE_STARTED", correlation_id="c1",
                           payload=dict(cycle_id="c1"))
            self.assertEqual(journal.index_lookup("CYCLE", "c1")[0], 1)
        with self.assertRaises(JournalCompatibilityError):
            DurableJournal(legacy, indexed=True)  # no implicit index migration
        with closing(sqlite3.connect(legacy)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (1,))
        with closing(sqlite3.connect(indexed)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (3,))
            connection.execute("PRAGMA user_version = 2")  # pre-D-LR-6 index without TRADE rows
            connection.commit()
        with self.assertRaises(JournalCompatibilityError):
            DurableJournal(indexed)
        with closing(sqlite3.connect(indexed)) as connection:
            connection.execute("PRAGMA user_version = 3")
            connection.execute("CREATE TABLE extra (x)")
            connection.commit()
        with self.assertRaises(JournalCompatibilityError):
            DurableJournal(indexed)



# -- 7. Supervised trial on v4 sessions: diagnostics V3 only --------------------------------------------
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA_V3  # noqa: E402
from recovery.recovery_files.supervised_trial import TrialContractError  # noqa: E402
from recovery.recovery_tests import test_execution_diagnostics_v3 as diagnostics_v3  # noqa: E402


class V4TrialDiagnosticsTests(_V4Sessions, diagnostics_v3.V3ExecutionObservabilityTests):
    """Every native observability scenario on a v4 session, with diagnostics V3 (no full digest)."""
    diagnostics = dict(diagnostics=DIAGNOSTICS_SCHEMA_V3)

    def test_v3_rows_equal_v2_rows_except_the_declared_state_commitment(self):
        self.skipTest("V2 diagnostics are refused on v4 sessions (test_v2_or_full_digest_is_refused_on_v4)")

    def test_unknown_queue_trades_are_recorded_and_never_filled(self):
        # The parent's last oracle counts every opportunity Paper ever recorded; v4 keeps
        # only the unrecorded tail, so the same total is its absolute count.
        from paper_execution.paper_files.paper_exchange import PaperExchange
        original = PaperExchange.unmodeled_fill_opportunities

        def counted(paper):  # the native replay's unbounded Paper still answers natively
            return original(paper) if not paper._lr_unmodeled_base else (None,) * paper.unmodeled_count()
        with patch.object(PaperExchange, "unmodeled_fill_opportunities", counted):
            super().test_unknown_queue_trades_are_recorded_and_never_filled()

    def normalized_outcome(self):
        # v3/v4 checkpoint chains hash content naming the random session ID: masked like the other digests.
        import re
        outcome = super().normalized_outcome()
        def mask(text):
            return re.sub(r'"(audit|closed|chain)":"[0-9a-f]{64}"', lambda m: f'"{m[1]}":"DIGEST"', text)
        outcome["journal"] = [(rid, kind, mask(text)) for rid, kind, text in outcome["journal"]]
        outcome["state"] = mask(outcome["state"])
        return outcome

    def test_diagnostics_leave_the_owned_trajectory_identical(self):
        # The parent's scenario and comparison; its last oracle looks for the opportunity in the final
        # snapshot, which in v4 holds only the unrecorded tail: the absolute count is compared instead.
        trades = lambda c, f: ((diagnostics_v3.observability.sell(f"u{c}", f + 50),) if c in (9, 10) else
                               (diagnostics_v3.observability.sell("x", f + 50, price="99.90", quantity="0.2"),) if c == 12 else ())
        outcomes, counts = [], []
        for disabled in (False, True):
            self.setUp()
            before = (lambda c: setattr(self.trial, "_execution_diagnostics", lambda *_: None)) if disabled else None
            self.scenario(level=self.stale_level, trades=trades, before_cycle=before)
            outcomes.append(self.normalized_outcome())
            counts.append(private_session(self.owner).paper.unmodeled_count())
        for key in outcomes[0]:
            self.assertEqual(outcomes[0][key], outcomes[1][key], key)
        self.assertEqual(counts[0], counts[1])
        self.assertGreater(counts[0], 0)
        self.assertTrue(outcomes[0]["markers"]["quarantine.json"])

    def test_v2_or_full_digest_is_refused_on_v4(self):
        for options in (dict(), dict(diagnostics=DIAGNOSTICS_SCHEMA_V3, full_order_digest=True)):
            with self.subTest(options=options):
                self.setUp()
                self.diagnostics = options
                with self.assertRaisesRegex(TrialContractError, "checkpoint v4 requires"):
                    self.boot()



class RunnerPlanTests(unittest.TestCase):
    def test_plan_declares_v4_only_with_incremental_recovery_and_diagnostics_v3(self):
        from research.run_mexc_supervised_paper import validate_paper_plan
        plan = json.loads((Path(__file__).resolve().parents[2] / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
        for values, accepted in ((dict(), True), (dict(execution_diagnostics="V3"), True),
                                 (dict(incremental_recovery=True, checkpoint_version=4, execution_diagnostics="V3"), True),
                                 (dict(incremental_recovery=True, checkpoint_version=4), False),
                                 (dict(incremental_recovery=True, checkpoint_version=4, execution_diagnostics="V2"), False),
                                 (dict(checkpoint_version=4, execution_diagnostics="V3"), False),
                                 (dict(execution_diagnostics="V4"), False),
                                 (dict(incremental_recovery=True, checkpoint_version=4, execution_diagnostics="V3",
                                       progressive_verification=True), True),
                                 (dict(progressive_verification=True), False),
                                 (dict(incremental_recovery=True, checkpoint_version=3, progressive_verification=True), False),
                                 (dict(incremental_recovery=True, checkpoint_version=4, execution_diagnostics="V3",
                                       progressive_verification=1), False)):
            candidate = json.loads(json.dumps(plan))
            candidate["owner_inputs"].update(values)
            with self.subTest(values=values):
                if accepted:
                    validate_paper_plan(candidate)
                else:
                    with self.assertRaises(TrialContractError):
                        validate_paper_plan(candidate)



# -- 8. D-LR-5: the reject window (RiskDecision identical, RiskInputs windowed) ---------------------------
class RejectWindowTests(_Twins):
    def test_reject_burst_decisions_equal_v3_while_rejected_orders_leave_ram(self):
        from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL
        from paper_execution.paper_files.paper_models import PlaceArrivalPolicy, TopOfBookUpdate
        from recovery.recovery_files.bounded_state import reject_cutoff
        rng = random.Random(5)
        crossing = {index for index in range(400) if rng.random() < 0.45}
        traces, inputs, resident = {}, {}, []
        for version in (3, 4):
            owner = self.start(version, place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
            trace, seen = [], []
            for index in range(400):
                now = 1000 + 70 * index
                events = (TopOfBookUpdate(SYMBOL, 98.95, 99.0, now + 1),) if index in crossing else ()
                try:
                    step = self.step(owner, index, events)
                except Exception as error:
                    trace.append(("STOP", type(error).__name__, str(error)))
                    break
                trace.append(step)
                session = private_session(owner)
                seen.append(session)  # same object; the inputs come from the cycle results below
                if version == 4:
                    owners = session.journal._verified_prefix.state
                    resident.append(len(owners.rejected_resident))
            traces[version] = trace
        self.assertEqual(traces[3], traces[4])  # every RiskDecision, command, response, Accounting, Health
        rejected = sum(map(len, private_session(self.owners[3]).store._rejected_ids.values()))
        live_rejected = sum(map(len, private_session(self.owners[4]).store._rejected_ids.values()))
        self.assertGreaterEqual(rejected, 6)
        self.assertLess(live_rejected, rejected)  # older rejections really left RAM
        self.assertLessEqual(max(resident), 4)  # bounded by the cooldown/Risk span (5000 ms), not by history
        self.assert_journals_equivalent()
        config = private_session(self.owners[4]).risk.risk_config
        self.assertEqual(reject_cutoff(config, 10_000), 10_000 - max(5_000, config.reject_burst.reject_window_ms))

    def test_risk_inputs_keep_every_timestamp_of_the_window(self):
        """v4 reject timestamps are an order-preserving subsequence of v3's containing every in-window one."""
        from integration.integration_files import risk_gate
        from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL
        from paper_execution.paper_files.paper_models import PlaceArrivalPolicy, TopOfBookUpdate
        observed = {}
        original = risk_gate.evaluate_risk
        for version in (3, 4):
            calls = []

            def evaluate(inputs, config, _calls=calls):
                _calls.append((inputs.evaluated_at_ms, inputs.orders.recent_reject_timestamps_ms.value,
                               config.reject_burst.reject_window_ms))
                return original(inputs, config)
            owner = self.start(version, place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
            with patch.object(risk_gate, "evaluate_risk", evaluate):
                for index in range(300):
                    now = 1000 + 70 * index
                    events = (TopOfBookUpdate(SYMBOL, 98.95, 99.0, now + 1),) if index % 3 == 0 else ()
                    try:
                        self.step(owner, index, events)
                    except Exception:
                        break
            observed[version] = calls
        self.assertEqual(len(observed[3]), len(observed[4]))
        shorter = 0
        for (at, full, window), (at4, bounded, _) in zip(observed[3], observed[4]):
            self.assertEqual(at, at4)
            iterator = iter(full)
            self.assertTrue(all(any(value == other for other in iterator) for value in bounded))  # subsequence
            span = max(5_000, window)  # Risk window and OMS cooldown both stay exact
            self.assertEqual([t for t in full if t >= at - span], [t for t in bounded if t >= at - span])
            shorter += len(bounded) < len(full)
        self.assertGreater(shorter, 50)  # the deviation is real: older timestamps are gone


if __name__ == "__main__":
    unittest.main()


# -- 9. D-LR-6: trade ID deduplication, exact, with the history on disk ----------------------------------
def _trade(index, trade_id, offset=55):
    from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL
    from paper_execution.paper_files.paper_models import AggressiveTradeEvent
    return AggressiveTradeEvent(SYMBOL, "SELL", 99.0, 0.1, 1000 + 70 * index + offset, trade_id)


class TradeIdTests(_Twins):
    def test_duplicate_trade_ids_are_rejected_exactly_as_in_v3_while_paper_retains_none(self):
        from recovery.recovery_files.journal_index import trade_key
        # The same ID in a later cycle (another timestamp), or twice inside one cycle: both rejected.
        scenarios = dict(later_cycle=(24, (_trade(24, "trade-1330"),)),
                         same_cycle=(9, (_trade(9, "dup"), _trade(9, "dup", offset=60))))
        for name, (at, duplicate) in scenarios.items():
            with self.subTest(name):
                self.setUp()
                retained, traces = [], {}

                def events(index):
                    return duplicate if index == at else fills(index) if index % 2 == 0 else ()
                for version in (3, 4):
                    owner = self.start(version)
                    trace = []
                    for index in range(at + 3):
                        try:
                            trace.append(self.step(owner, index, events(index)))
                        except Exception as error:
                            trace.append(("STOP", type(error).__name__, str(error)))
                            break
                        if version == 4:
                            retained.append(len(private_session(owner).paper._seen_trade_ids))
                    traces[version] = trace
                self.assertEqual(traces[3], traces[4])
                self.assertEqual(traces[4][-1], ("STOP", "ValueError", "duplicate trade_id: each trade must be delivered exactly once"))
                self.assertEqual(len(traces[4]), at + 1)
                self.assertEqual(max(retained), 0)  # every processed ID was forgotten after its COMMIT
                v3_paper = private_session(self.owners[3]).paper
                self.assertGreaterEqual(len(v3_paper._seen_trade_ids), at // 2)  # the baseline keeps them all
                with closing(sqlite3.connect(private_session(self.owners[4]).path)) as connection:
                    keys = {row[0] for row in connection.execute("SELECT key FROM journal_index WHERE kind='TRADE'")}
                self.assertEqual(keys, {trade_key(*key) for key in v3_paper._seen_trade_ids} - (
                    {trade_key(duplicate[0].symbol, "dup")} if name == "same_cycle" else set()))

    def test_negative_controls(self):
        from paper_execution.paper_files.paper_exchange import PaperExchange
        # 1. Paper refuses to forget an ID that is not durable.
        owner = self.start(4)
        private_session(owner).paper._lr_durable_trade_seen = lambda symbol, trade_id: False
        with self.assertRaisesRegex(ValueError, "only once it is durable"):
            self.step(owner, 0, fills(0))
        # 2. Mutation: deduplicate against the retained IDs only; the later duplicate goes unnoticed.
        owner = self.start(4, name="control")
        self.step(owner, 0, fills(0))

        def ram_only(paper, trade):
            if trade.trade_id is not None and (trade.symbol, trade.trade_id) in paper._seen_trade_ids:
                raise ValueError("duplicate trade_id: each trade must be delivered exactly once")
        with patch.object(PaperExchange, "_check_new_trade_id", ram_only):
            self.step(owner, 1, (_trade(1, "trade-1050"),))
        owner = self.start(4, name="exact")
        self.step(owner, 0, fills(0))
        with self.assertRaisesRegex(ValueError, "duplicate trade_id"):
            self.step(owner, 1, (_trade(1, "trade-1050"),))

    def test_paper_bounded_trade_ids_contract(self):
        from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL
        from paper_execution.paper_files.clock import SimulatedClock
        from paper_execution.paper_files.event_queue import EventQueue
        from paper_execution.paper_files.paper_exchange import PaperExchange
        from paper_execution.paper_files.paper_models import PaperEventType
        durable = set()

        def make():
            return PaperExchange(SimulatedClock(1000), EventQueue(), amount_steps={SYMBOL: 0.01}, execution_session_id="s")
        exchange = make()
        with self.assertRaises(ValueError):
            exchange.bound_trade_ids(None)
        with self.assertRaises(ValueError):
            exchange.settle_trade_ids(())  # not bounded
        exchange.bound_trade_ids(lambda symbol, trade_id: (symbol, trade_id) in durable)
        with self.assertRaises(ValueError):
            exchange.bound_trade_ids(lambda symbol, trade_id: False)  # once
        trade = _trade(0, "t1", offset=10)
        exchange.event_queue.schedule(trade.exchange_timestamp_ms, PaperEventType.MARKET_TRADE, None, 1000, trade=trade)
        result = exchange.advance_to(1020)
        self.assertEqual(exchange._seen_trade_ids, {(SYMBOL, "t1")})
        with self.assertRaises(ValueError):
            exchange.settle_trade_ids(result.processed_events)  # not durable yet
        durable.add((SYMBOL, "t1"))
        exchange.settle_trade_ids(result.processed_events)
        self.assertEqual(exchange._seen_trade_ids, set())
        again = replace(trade, exchange_timestamp_ms=1030)
        exchange.event_queue.schedule(1030, PaperEventType.MARKET_TRADE, None, 1020, trade=again)
        with self.assertRaisesRegex(ValueError, "duplicate trade_id"):
            exchange.advance_to(1040)
        late = make()
        late.event_queue.schedule(trade.exchange_timestamp_ms, PaperEventType.MARKET_TRADE, None, 1000, trade=trade)
        late.advance_to(1020)
        with self.assertRaises(ValueError):
            late.bound_trade_ids(lambda symbol, trade_id: False)  # only before any trade

    def test_index_rows_cover_every_processed_trade_id(self):
        from recovery.recovery_files.journal_index import rows_for, trade_key
        metadata = [dict(event_type="MARKET_TRADE", market_symbol="ETH/USDT", trade_id="a"),
                    dict(event_type="MARKET_TRADE", market_symbol="ETH/USDT", trade_id=None),
                    dict(event_type="BOOK_UPDATE", market_symbol="ETH/USDT", trade_id=None),
                    dict(event_type="MARKET_TRADE", market_symbol="BTC/USDT", trade_id="a")]
        rows = rows_for("PAPER_FEEDBACK_OBSERVED", dict(session_id="s", execution_responses=[],
                                                         processed_event_metadata=metadata))
        self.assertEqual(rows, [("TRADE", trade_key("ETH/USDT", "a"), None, None),
                                ("TRADE", trade_key("BTC/USDT", "a"), None, None)])
        self.assertNotEqual(trade_key("a,b", "c"), trade_key("a", "b,c"))


# -- 10. D-LR-8: sealed clean halt, byte-verified succession ---------------------------------------------
from recovery.recovery_files.durable_journal import _canonical_payload, read_only_journal_uri  # noqa: E402
from recovery.recovery_files.journal_seal import SealDigest, journal_seal  # noqa: E402

FEEDBACK_FLIP = ("UPDATE journal_records SET payload_json=replace(payload_json,'ORDER_ACCEPTED','ORDER_REJECTED') "
                 "WHERE sequence=(SELECT MIN(sequence) FROM journal_records WHERE event_type='PAPER_FEEDBACK_OBSERVED' "
                 "AND payload_json LIKE '%ORDER_ACCEPTED%')")


class SealedRestartTests(_Twins):
    churn_then_flatten = HaltAndSuccessionTests.churn_then_flatten

    def halted(self):
        owner = self.start(4)
        session = self.churn_then_flatten(owner)
        self.assertTrue(session._bounded())
        owner.halt()
        directory = Path(session.path).parent
        return session, directory, json.loads((directory / "clean_halt.json").read_text(encoding="utf-8"))

    def successor(self, session):
        owner = RecoveryCoordinator()
        self.addCleanup(sessions.SupervisedSessionTests.cleanup_owner, owner)
        initialize(owner, Path(session.path).parent.parent, incremental_recovery=True, checkpoint_version=4)
        return owner

    @staticmethod
    def rewrite(directory, certificate):
        (directory / "clean_halt.json").write_text(_canonical_payload(certificate), encoding="utf-8", newline="\n")

    def counted_successor(self, session):
        calls, original = [], fresh_session.replay_journal

        def counted(*args, **kwargs):
            calls.append(args[0])
            return original(*args, **kwargs)
        with patch.object(fresh_session, "replay_journal", counted):
            owner = self.successor(session)
        return owner, calls

    def test_sealed_halt_lets_the_successor_skip_the_replay(self):
        session, directory, certificate = self.halted()
        self.assertEqual(certificate["version"], 3)
        self.assertEqual(set(certificate["seal"]), {"schema", "records", "index_rows", "journal_sha256"})
        with closing(sqlite3.connect(read_only_journal_uri(session.path), uri=True)) as connection:
            self.assertEqual(journal_seal(connection), certificate["seal"])  # light pass == bytes the halt replayed
            self.assertEqual(certificate["seal"]["records"],
                             connection.execute("SELECT COUNT(*) FROM journal_records").fetchone()[0])
        owner, calls = self.counted_successor(session)
        self.assertEqual(calls, [])  # no transition is re-executed at restart
        self.assertIsNone(owner.session_snapshot.quarantine_reason)
        offline = fresh_session.verify_halted_session_offline(directory, CONFIG)
        self.assertEqual((offline.seal, offline.witness), (certificate["seal"], certificate["final_witness"]))

    def test_tampering_after_the_halt_refuses_the_successor_online(self):
        journal = dict(
            record=FEEDBACK_FLIP,
            index_value="UPDATE journal_index SET value='0' WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='RETIRE')",
            index_extra="INSERT INTO journal_index VALUES ('TRADE','[\"x\",\"y\"]',3,NULL,NULL)",
            index_deleted="DELETE FROM journal_index WHERE rowid=(SELECT MIN(rowid) FROM journal_index WHERE kind='PLACE')")
        certificate_edits = dict(
            seal=lambda c: c["seal"].update(journal_sha256="0" * 64),
            seal_count=lambda c: c["seal"].update(records=c["seal"]["records"] - 1),
            witness=lambda c: c["final_witness"]["fills"].update(count=c["final_witness"]["fills"]["count"] + 1),
            unsealed_keys=lambda c: c.pop("final_witness"))
        for name, edit in list(journal.items()) + list(certificate_edits.items()):
            with self.subTest(name):
                self.setUp()
                session, directory, certificate = self.halted()
                if type(edit) is str:
                    with closing(sqlite3.connect(session.path)) as connection:
                        self.assertEqual(connection.execute(edit).rowcount, 1)
                        connection.commit()
                else:
                    edit(certificate)
                    self.rewrite(directory, certificate)
                with self.assertRaises(fresh_session.FreshSessionError):
                    self.successor(session)

    def test_a_version_2_certificate_on_a_v4_journal_is_still_replayed(self):
        session, directory, certificate = self.halted()
        for key in ("seal", "final_witness"):
            certificate.pop(key)
        self.rewrite(directory, dict(certificate, version=2))
        owner, calls = self.counted_successor(session)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(owner.session_snapshot.quarantine_reason)

    def test_declared_boundary_a_forged_seal_is_caught_offline_not_online(self):
        """D-LR-8 trusts the certificate as v2 does, but no longer re-executes at restart.

        A tampered journal WITH a certificate re-sealed over it passes the online check;
        the replayed (version 2) path refuses it online, and the offline verification
        refuses it too. This is the declared, measured shift of verification.
        """
        session, directory, certificate = self.halted()
        with closing(sqlite3.connect(session.path)) as connection:
            self.assertEqual(connection.execute(FEEDBACK_FLIP).rowcount, 1)
            connection.commit()
        with closing(sqlite3.connect(read_only_journal_uri(session.path), uri=True)) as connection:
            forged = dict(certificate, seal=journal_seal(connection))
        unsealed = {key: value for key, value in forged.items() if key not in ("seal", "final_witness")}
        self.rewrite(directory, dict(unsealed, version=2))
        with self.assertRaises(RecoveryStateError):
            self.successor(session)  # version 2: the replay refuses it online (unchanged error type)
        self.rewrite(directory, forged)
        with self.assertRaises(fresh_session.FreshSessionError):
            fresh_session.verify_halted_session_offline(directory, CONFIG)
        owner, calls = self.counted_successor(session)  # version 3: accepted online
        self.assertEqual(calls, [])
        self.assertIsNone(owner.session_snapshot.quarantine_reason)

    def test_seal_digest_binds_every_column_and_boundary(self):
        def seal(*rows, index=()):
            digest = SealDigest()
            for row in rows:
                digest.record(row)
            for sequence, entries in index:
                digest.index(sequence, entries)
            return digest.seal()["journal_sha256"]
        base = (2, "s", "r", "E", "c", '{"a":1}', 1)
        seen = {seal(base)}
        for position, value in enumerate((3, "t", "q", "F", None, '{"a":2}', 2)):
            changed = list(base)
            changed[position] = value
            seen.add(seal(tuple(changed)))
        seen.add(seal((2, "s", "r", "E", "", '{"a":1}', 1)))  # "" differs from None
        seen.add(seal((2, "sr", "", "E", "c", '{"a":1}', 1)))  # no boundary ambiguity
        seen.add(seal(base, index=((2, [("FILL", "f", "c", "v")]),)))
        seen.add(seal(base, index=((3, [("FILL", "f", "c", "v")]),)))
        self.assertEqual(len(seen), 12)
        with self.assertRaises(JournalIntegrityError):
            seal((2.0, "s", "r", "E", "c", "{}", 1))


# -- 11. D-LR-9: progressive independent verification, bounded halt ----------------------------------------
from recovery.recovery_files import checkpoint_v3 as v3  # noqa: E402
from recovery.recovery_files.recovery_gate import RecoveryState  # noqa: E402
from recovery.recovery_files.streaming_replay import StreamingVerifier  # noqa: E402


def _replay_view(replay):
    return (replay.checkpoint_record, replay.witness_sha256, replay.witness, replay.seal, replay.records, replay.cycles,
            replay.tail_records, replay.index_rows, replay.evictions, replay.max_resident_orders,
            codec.accounting_payload(replay.accounting_state), sorted(replay.processed_fill_ids),
            {k: v3._order(o) for k, o in replay.order_store.orders_by_client_id.items()},
            replay.audit_trail.entry_count(), replay.working)


class ProgressiveVerificationTests(_Twins):
    def churn_then_flatten(self, owner, *, verify=None, cycles=30):
        """HaltAndSuccessionTests.churn_then_flatten, optionally verifying after every cycle."""
        for index in range(cycles):
            self.step(owner, index)
            if verify is not None:
                verify(owner)
        index, session = cycles, private_session(owner)
        for _ in range(6):
            now = 1000 + 70 * index
            cycle(owner, now, now + 70, market_state=replace(market_at(now), ticker_received_ms=0))
            if verify is not None:
                verify(owner)
            index += 1
            if not session.store.active_orders(session.accounting.symbol) and session.paper.event_queue.peek_next() is None:
                break
        return session

    def test_resumed_in_random_steps_equals_the_one_shot_replay(self):
        for version in (3, 4):
            owner = self.start(version, name=f"j{version}")
            for index in range(24):
                self.step(owner, index, fills(index) if index % 5 == 1 else ())
            session = private_session(owner)
            session._close()
            reference = replay_journal(session.path, CONFIG, verified_genesis=session.genesis, allow_incomplete=True)
            for seed in range(4):
                with self.subTest(version=version, seed=seed):
                    rng = random.Random(seed)
                    verifier = StreamingVerifier(session.path, CONFIG, verified_genesis=session.genesis)
                    while verifier.advance(rng.randrange(1, 8)):
                        pass
                    self.assertEqual(_replay_view(verifier.finish(allow_incomplete=True)), _replay_view(reference))

    def test_progressive_halt_certifies_exactly_what_the_full_replay_certifies(self):
        certificates, replayed_at_halt = {}, {}
        original = StreamingVerifier.advance
        for mode, verify in (("full", None), ("progressive", lambda owner: owner.advance_verification()),
                             ("partial", lambda owner: owner.advance_verification(max_records=3))):
            self.setUp()
            owner = self.start(4, name=mode)
            session = self.churn_then_flatten(owner, verify=verify)
            counted = []

            def advance(verifier, max_records=None):
                processed = original(verifier, max_records)
                counted.append(processed)
                return processed
            with patch.object(StreamingVerifier, "advance", advance):
                owner.halt()
            self.assertIsNone(owner.session_snapshot.quarantine_reason)
            replayed_at_halt[mode] = sum(counted)
            certificates[mode] = json.loads((Path(session.path).parent / "clean_halt.json").read_text(encoding="utf-8"))
        self.assertEqual(certificates["full"], certificates["progressive"])  # same uuid: byte-identical certificate
        self.assertEqual(certificates["full"], certificates["partial"])
        self.assertGreater(replayed_at_halt["full"], 100)  # the full halt replays the whole history
        self.assertEqual(replayed_at_halt["progressive"], 0)  # nothing left to replay at halt
        self.assertLess(replayed_at_halt["partial"], replayed_at_halt["full"])

    def progressed(self):
        owner = self.start(4, name="tamper")
        session = self.churn_then_flatten(owner)
        owner.advance_verification()
        with closing(sqlite3.connect(session.path)) as connection:  # change a record the verifier already replayed
            self.assertEqual(connection.execute(FEEDBACK_FLIP).rowcount, 1)
            connection.commit()
        return owner, session

    def test_a_verified_record_changed_before_the_halt_refuses_the_certificate(self):
        owner, session = self.progressed()
        with self.assertRaisesRegex(fresh_session.FreshSessionError, "journal bytes changed after progressive verification"):
            owner.halt()
        self.assertEqual(owner.session_snapshot.quarantine_reason, "HALT_NOT_CLEAN")
        self.assertFalse((Path(session.path).parent / "clean_halt.json").exists())

    def test_the_final_byte_check_alone_refuses_and_its_removal_would_certify(self):
        from recovery.recovery_files.journal_prefix import BoundedJournalPrefix
        # The live verified prefix also notices external writes; disable it to isolate the halt's byte check.
        owner, session = self.progressed()
        with patch.object(BoundedJournalPrefix, "check", lambda prefix: None):
            with self.assertRaisesRegex(fresh_session.FreshSessionError, "journal bytes changed"):
                owner.halt()
        self.setUp()
        owner, session = self.progressed()
        verified, original = [], StreamingVerifier.finish

        def finish(verifier, **kwargs):
            result = original(verifier, **kwargs)
            verified.append(result.seal)
            return result
        # Mutation: trust the seal of what was verified instead of re-reading the file.
        with patch.object(BoundedJournalPrefix, "check", lambda prefix: None), \
                patch.object(StreamingVerifier, "finish", finish), \
                patch.object(fresh_session, "journal_seal", side_effect=lambda connection: verified[-1]):
            owner.halt()
        self.assertIsNone(owner.session_snapshot.quarantine_reason)
        self.assertTrue((Path(session.path).parent / "clean_halt.json").exists())  # a changed journal certified

    def test_an_unverified_tail_is_still_replayed_and_checked_at_the_halt(self):
        owner = self.start(4, name="tail")
        for index in range(30):
            self.step(owner, index)
        owner.advance_verification()
        session = private_session(owner)
        index = 30
        for _ in range(6):  # flatten without verifying: these records stay unverified until the halt
            now = 1000 + 70 * index
            cycle(owner, now, now + 70, market_state=replace(market_at(now), ticker_received_ms=0))
            index += 1
            if not session.store.active_orders(session.accounting.symbol) and session.paper.event_queue.peek_next() is None:
                break
        with closing(sqlite3.connect(session.path)) as connection:
            last = connection.execute("SELECT MAX(sequence) FROM journal_records WHERE event_type='PAPER_FEEDBACK_OBSERVED'"
                                      ).fetchone()[0]
            self.assertEqual(connection.execute(
                "UPDATE journal_records SET payload_json=replace(payload_json,'\"version\":', '\"version\": ') "
                "WHERE sequence=?", (last,)).rowcount, 1)
            connection.commit()
        with self.assertRaises(Exception):
            owner.halt()
        self.assertEqual(owner.session_snapshot.quarantine_reason, "HALT_NOT_CLEAN")

    def test_verification_is_between_cycles_only_and_fails_closed(self):
        owner = self.start(4, name="gate")
        for index in range(6):
            self.step(owner, index)
        session = private_session(owner)
        session.stage = "EXECUTION"
        with self.assertRaisesRegex(fresh_session.FreshSessionError, "between cycles"):
            session.advance_verification()
        session.stage = "IDLE"
        with self.assertRaisesRegex(fresh_session.FreshSessionError, "invalid verification step"):
            session.advance_verification(max_records=0)
        legacy = self.start(3, name="legacy")
        self.step(legacy, 0)
        with self.assertRaisesRegex(fresh_session.FreshSessionError, "v4 session"):
            legacy.advance_verification()
        self.assertIs(legacy.state, RecoveryState.HALTED)
        self.assertEqual(legacy.session_snapshot.quarantine_reason, "VERIFICATION_FAILED")
        # A record changed before the verifier reads it: detected, halted and quarantined, without retry.
        owner.advance_verification()
        self.step(owner, 6)
        with closing(sqlite3.connect(session.path)) as connection:
            last = connection.execute("SELECT MAX(sequence) FROM journal_records").fetchone()[0]
            connection.execute("UPDATE journal_records SET payload_json=replace(payload_json,'\"version\":', "
                               "'\"version\": ') WHERE sequence=?", (last,))
            connection.commit()
        with self.assertRaises((RecoveryStateError, JournalIntegrityError)):
            owner.advance_verification()
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertEqual(owner.session_snapshot.quarantine_reason, "VERIFICATION_FAILED")
