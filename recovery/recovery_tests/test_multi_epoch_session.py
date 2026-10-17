"""B3 — STARK_MULTI_EPOCH_CLOCK_V1 sessions: one barrier, one local time, fail-closed (artificial Clock domains).

A real owned session (Paper, SQLite WAL, journal replay) runs under Q0, renews to Q1
through one CLOCK_EPOCH_TRANSITION between completed cycles, and keeps running after
Q0 has expired. Every refusal is checked to happen before any COMMIT, or to be terminal
after it; the journal replay re-derives every identity and interval independently.
"""
from contextlib import closing, nullcontext as _no_error
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from integration.integration_files.causal_clock import TimedProfile
from recovery.recovery_files import fresh_session
from recovery.recovery_files.durable_journal import _canonical_payload, read_only_journal_uri
from recovery.recovery_files.epoch_journal import TRANSITION, manifest_digest
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.journal_seal import SEAL_SCHEMA_V2, journal_seal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, RecoveryStateError, restore_owners
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_files.trial_contract import OpeningWindow
from recovery.recovery_tests.epoch_fixture import (
    MS, barrier_samples, campaign, candidate, closure, cycle_samples, observation, owner_values, profile, q0)
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import Samples, timed_market
from risk.risk_files.risk_models import ControlInputs

STANDARD = (observation(90), *cycle_samples(100), *cycle_samples(300), *barrier_samples(360), *cycle_samples(500),
            *cycle_samples(700), *cycle_samples(900))
START_EPOCH_KEYS = {"version", "epoch_index", "epoch_id", "clock_chain", "barrier"}


class _MultiEpoch(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-mec-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.feeds = []

    def owner(self):
        owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        return owner

    def feed(self):
        feed = FeedFixture()
        self.addCleanup(feed.close)
        return feed

    def boot(self, *samples, name="run", q0_expires_ms=700, pending_ms=2000, legacy=False, policy_changes=None, **changes):
        owner = self.owner()
        if legacy:
            timed = TimedProfile(qualification=q0(q0_expires_ms), publication_delay_ms=50, routing_budget_ms=20,
                feedback_budget_ms=100, max_step_ms=200, expiry_margin_ms=10,
                completeness_ref="TEST_ONLY_NO_FEED_CERTIFICATION", clock_sampler=Samples(*samples))
        else:
            timed = profile(*samples, q0_expires_ms=q0_expires_ms, policy_changes=policy_changes)
        with patch.object(fresh_session, "uuid4", return_value=UUID(int=7)):
            initialize(owner, self.base / name, timed_profile=timed, market_data_source=self.feed().driver,
                       health_policy=POLICY, incremental_recovery=True, checkpoint_version=4,
                       **(owner_values(pending_ms) | changes))
        return owner

    @staticmethod
    def cycle(owner, at, **changes):
        return owner.run_timed_cycle(market_state=timed_market(at), risk_control=ControlInputs(False), **changes)

    @staticmethod
    def renew(owner, at=360, *, value=None, expires_ms=10_000, closure_value=None, **changes):
        value = value or campaign(at - 25, at - 10)
        arguments = dict(market_state=timed_market(at), risk_control=ControlInputs(False),
                         candidate=candidate(value, expires_ms), campaign=value,
                         closure=closure_value or closure(at - 8, at - 6))
        return owner.renew_clock_epoch(**(arguments | changes))

    @staticmethod
    def payloads(owner, kind=None):
        rows = records(private_session(owner).path)
        return [(row, json.loads(row.payload_json)) for row in rows if kind is None or row.event_type == kind]

    def standard(self, name="run"):
        owner = self.boot(*STANDARD, name=name)
        for at in (100, 300):
            self.cycle(owner, at)
        self.renew(owner)
        for at in (500, 700, 900):
            self.cycle(owner, at)
        return owner


class RenewalTests(_MultiEpoch):
    def test_one_barrier_installs_q1_and_the_session_runs_after_q0_expired(self):
        owner = self.standard()
        session = private_session(owner)
        kinds = [row.event_type for row, _ in self.payloads(owner)]
        self.assertEqual(kinds.count(TRANSITION), 1)
        self.assertEqual(kinds[kinds.index(TRANSITION) - 1], "RECOVERY_STATE_CHECKPOINT")  # between cycles only
        starts = [payload for _, payload in self.payloads(owner, "RECOVERY_CYCLE_STARTED")]
        self.assertEqual([(s["version"], s["epoch_index"]) for s in starts], [(3, 0), (3, 0), (3, 1), (3, 1), (3, 1)])
        self.assertEqual([s["barrier"] is not None for s in starts], [False, False, True, False, False])
        transition = self.payloads(owner, TRANSITION)[0][1]
        self.assertEqual(starts[2]["barrier"]["sequence"], self.payloads(owner, TRANSITION)[0][0].sequence)
        self.assertEqual(starts[2]["epoch_id"], transition["successor_epoch_id"])
        self.assertNotEqual(starts[2]["clock_chain"], starts[1]["clock_chain"])
        # Q0 expires at 700 ms (enough reserve for the barrier); cycle 900 runs after expiry on the same A0.
        decisions = [s["decision_clock"]["monotonic_before_ns"] for s in starts]
        self.assertGreater(decisions[-1], json.loads(session.genesis.payload_json)["configuration"]["q0"]
                           ["qualification"]["expires_monotonic_ns"])
        self.assertEqual([s["decision_processed_at_ms"] for s in starts],
                         [q0().local_ms(observation(d // MS)) for d in decisions])
        state = session._cursor().state()
        self.assertEqual((state["active_index"], state["transitions"], state["cycles"], state["pending_barrier"]),
                         (1, 1, 5, None))
        # Independent replay: same Clock chain and owners; full v3 restore of the same journal agrees.
        replay = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(replay.clock, state)
        self.assertEqual(replay.seal["schema"], SEAL_SCHEMA_V2)
        self.assertEqual(replay.witness_sha256, session.journal._verified_prefix.state.witness_sha256)
        restored = restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(restored.accounting_state, session.accounting)
        with closing(sqlite3.connect(read_only_journal_uri(session.path), uri=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (4,))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM journal_index WHERE sequence=?",
                             (self.payloads(owner, TRANSITION)[0][0].sequence,)).fetchone(), (0,))  # no index rows
        carried = transition["carry"]
        self.assertEqual(carried["digest"], manifest_digest(carried["orders"], carried["paper_events"],
                                                            carried["public_events"]))

    def test_q0_only_multi_epoch_session_equals_the_legacy_timed_session(self):
        samples = (observation(90), *cycle_samples(100), *cycle_samples(300), *cycle_samples(500))
        traces = {}
        for legacy in (True, False):
            owner = self.boot(*samples, name="legacy" if legacy else "epoch", q0_expires_ms=50_000, legacy=legacy)
            for at in (100, 300, 500):
                self.cycle(owner, at)
            session = private_session(owner)
            traces[legacy] = (self.payloads(owner), session.accounting, session.risk, session.fills)
        legacy, epoch = traces[True], traces[False]
        self.assertEqual(legacy[1:], epoch[1:])
        declared = {"configuration_fingerprint", "covered_prefix_sha256"}
        for (a, pa), (b, pb) in zip(legacy[0], epoch[0]):
            self.assertEqual((a.sequence, a.record_id, a.event_type), (b.sequence, b.record_id, b.event_type))
            if a.event_type == "SESSION_GENESIS":
                self.assertEqual((pa["version"], pb["version"]), (1, 2))
                self.assertEqual(pa["initial_state"], pb["initial_state"])
            elif a.event_type == "RECOVERY_CYCLE_STARTED":
                self.assertEqual((pa["version"], pb["version"]), (2, 3))
                self.assertEqual({k: v for k, v in pa.items() if k != "version"},
                                 {k: v for k, v in pb.items() if k not in START_EPOCH_KEYS})
            elif a.event_type == "PAPER_FEEDBACK_OBSERVED":
                self.assertEqual({k: v for k, v in pa.items() if k != "version"},
                                 {k: v for k, v in pb.items() if k not in {"version", "epoch_index", "epoch_id"}})
            elif a.event_type == "RECOVERY_STATE_CHECKPOINT":
                self.assertEqual({k: v for k, v in pa.items() if k not in declared},
                                 {k: v for k, v in pb.items() if k not in declared})
            else:
                self.assertEqual(a.payload_json, b.payload_json)


class BarrierRefusalTests(_MultiEpoch):
    def refused_before_commit(self, owner, message, **renew):
        before = [row.event_type for row, _ in self.payloads(owner)]
        with self.assertRaisesRegex(FreshSessionError, message):
            self.renew(owner, **renew)
        self.assertEqual([row.event_type for row, _ in self.payloads(owner)], before)  # nothing committed
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertEqual(owner.session_snapshot.quarantine_reason, "EPOCH_TRANSITION_FAILED")

    def two_cycles(self, **boot):
        owner = self.boot(*STANDARD, **boot)
        for at in (100, 300):
            self.cycle(owner, at)
        return owner

    def test_no_barrier_before_a_completed_cycle(self):
        owner = self.boot(*STANDARD)
        self.refused_before_commit(owner, "between completed cycles")

    def test_unacknowledged_place_past_its_native_timeout_refuses_the_barrier(self):
        owner = self.boot(observation(90), *cycle_samples(100), *barrier_samples(360), pending_ms=100)  # 100 ms Risk deadline
        self.cycle(owner, 100)
        self.refused_before_commit(owner, "does not admit a transition: PENDING_NEW_TIMEOUT$")

    def test_candidate_and_campaign_faults_refuse_before_commit(self):
        disjoint = campaign(335, 350, server=5000)  # far outside the active interval
        early = campaign(5, 350)  # sampled before the active Q0 sample
        bad_selection = dict(campaign(330, 350, rows=3), selected_index=2)  # row 0 is narrower
        cases = dict(
            disjoint=(dict(value=disjoint), "epoch intervals are disjoint"),
            sample_before_active=(dict(value=early), "successor sample is not strictly after the active sample"),
            not_the_native_selection=(dict(value=bad_selection), "not the deterministic selection of its campaign"),
            closure_outside=(dict(closure_value=closure(352, 354, server=99_999)), "independent closure outside"),
            expires_too_soon=(dict(expires_ms=380), "cannot hold the stop reserve"))
        for name, (renew, message) in cases.items():
            with self.subTest(name):
                owner = self.two_cycles(name=name)
                self.refused_before_commit(owner, "^barrier refused before COMMIT: .*" + message, **renew)

    def test_insufficient_segment_forecast_refuses_before_commit(self):
        owner = self.two_cycles(policy_changes=dict(segment_cycles=1))
        self.refused_before_commit(owner, "no sufficient forecast")

    def test_late_completion_after_commit_is_terminal_and_the_successor_stays_persisted(self):
        samples = (observation(90), *cycle_samples(100), *cycle_samples(300), *barrier_samples(360)[:4], observation(500))
        owner = self.boot(*samples)
        for at in (100, 300):
            self.cycle(owner, at)
        with self.assertRaisesRegex(FreshSessionError, "barrier completion is late"):
            self.renew(owner)
        self.assertEqual(owner.session_snapshot.quarantine_reason, "EPOCH_TRANSITION_FAILED")
        session = private_session(owner)
        self.assertEqual([row.event_type for row, _ in self.payloads(owner)][-1], TRANSITION)  # never deleted
        replay = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(replay.clock["active_index"], 1)  # persisted authority is Q1, never back to Q0
        self.assertIsNotNone(replay.clock["pending_barrier"])  # no completion proof: not certifiable
        self.assertFalse((Path(session.path).parent / "clean_halt.json").exists())


class ReplayTamperingTests(_MultiEpoch):
    def tampered(self, mutate, kind=TRANSITION, nth=0):
        owner = self.standard(name="tamper")
        session = private_session(owner)
        session._close()
        row = [row for row, _ in self.payloads(owner, kind)][nth]
        payload = json.loads(row.payload_json)
        mutate(payload)
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                               (_canonical_payload(payload), row.sequence))
            connection.commit()
        return session

    def test_every_transition_field_family_is_independently_reverified(self):
        cases = dict(
            successor_expiry=lambda p: p["successor"]["qualification"].update(expires_monotonic_ns=9_999 * MS),
            campaign_server=lambda p: p["campaign"]["rows"][0]["sample"].update(server_timestamp_ms=1),
            prefix_digest=lambda p: p["prefix"].update(covered_prefix_sha256="00" * 32),
            closure_server=lambda p: p["boundary"].update(closure=dict(p["boundary"]["closure"], server_time_ms=1)),
            overlap_interval=lambda p: p["boundary"]["overlap"].update(successor_interval_ms=[0, 1]),
            carry_digest=lambda p: p["carry"].update(digest="00" * 32),
            carry_orders=lambda p: p["carry"].update(orders=[], digest=manifest_digest([], p["carry"]["paper_events"],
                                                                                       p["carry"]["public_events"])),
            health=lambda p: p["boundary"]["health"].update(stream=["BAD", "FEED_OBSERVATION_STALE"]),
            parent=lambda p: p.update(previous_chain="00" * 32),
            index=lambda p: p.update(index=2))
        messages = dict(successor_expiry="successor epoch identity differs",
                        campaign_server="campaign differs from the successor binding",
                        prefix_digest="does not cover the verified execution prefix", closure_server="independent closure outside",
                        overlap_interval="disjoint or misreported", carry_digest="carry manifest digest differs",
                        carry_orders="carry manifest differs from the replayed working set",
                        health="Health/Risk does not admit", parent="parent differs from the active authority",
                        index="skips, repeats or exceeds")
        for name, mutate in cases.items():
            with self.subTest(name):
                self.setUp()
                session = self.tampered(mutate)
                with self.assertRaisesRegex(RecoveryStateError, messages[name]):
                    replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_start_must_prove_the_barrier_and_carry_the_active_epoch(self):
        cases = dict(
            missing_proof=(lambda p: p.update(barrier=None), 2, "must prove its barrier"),
            late_proof=(lambda p: p["barrier"]["complete"].update(monotonic_after_ns=10**12), 2, "late or misordered"),
            stale_epoch=(lambda p: p.update(epoch_index=0), 3, "differs from the active authority"),
            foreign_chain=(lambda p: p.update(clock_chain="00" * 32), 4, "differs from the active authority"),
            invented_proof=(lambda p: p.update(barrier=dict(sequence=1, transition_id="x", complete=p["decision_clock"])), 1,
                            "barrier proof without a barrier"))
        for name, (mutate, nth, message) in cases.items():
            with self.subTest(name):
                self.setUp()
                session = self.tampered(mutate, kind="RECOVERY_CYCLE_STARTED", nth=nth)
                with self.assertRaisesRegex(RecoveryStateError, message):
                    replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)


class CrashCutTests(_MultiEpoch):
    def test_every_crash_cut_replays_to_exactly_one_authority_and_is_never_clean(self):
        """Cut the committed journal after every record: the barrier is atomic, Q0 before it, Q1 from it on."""
        owner = self.standard(name="cut")
        session = private_session(owner)
        session._close()
        rows = [row for row, _ in self.payloads(owner)]
        barrier = next(row.sequence for row in rows if row.event_type == TRANSITION)
        source = Path(session.path).read_bytes()
        for cut in range(2, len(rows) + 1):
            with self.subTest(cut=cut):
                path = self.base / f"cut-{cut}.sqlite3"
                path.write_bytes(source)
                with closing(sqlite3.connect(path)) as connection:
                    connection.execute("DELETE FROM journal_records WHERE sequence > ?", (cut,))
                    connection.execute("DELETE FROM journal_index WHERE sequence > ?", (cut,))
                    connection.commit()
                try:
                    replay = replay_journal(path, session.risk.risk_config, verified_genesis=session.genesis,
                                            allow_incomplete=True)
                except RecoveryIncompleteError:
                    self.assertLess(cut, barrier)  # before the first checkpoint only
                    continue
                self.assertEqual(replay.clock["active_index"], int(cut >= barrier))
                self.assertEqual(replay.clock["pending_barrier"] is not None, cut >= barrier and not any(
                    row.event_type == "RECOVERY_CYCLE_STARTED" and barrier < row.sequence <= cut for row in rows))
                self.assertEqual([row.sequence for row in replay.control_tail], [barrier] if cut == barrier else [])
                if cut in (barrier, len(rows)):
                    self.assertEqual(replay.tail_records, ())
                with self.assertRaises(RecoveryIncompleteError) if replay.tail_records else _no_error():
                    replay_journal(path, session.risk.risk_config, verified_genesis=session.genesis)
        # No clean certificate exists after a crash: a successor in the same domain is refused.
        with self.assertRaisesRegex(FreshSessionError, "quarantined or unresolved"):
            fresh_session._verify_previous(Path(session.path).parent.parent, session.risk.risk_config, session.accounting,
                                           session.fixed["fee_schedule"])


class HaltAndSuccessionTests(_MultiEpoch):
    def flattened(self, *, renew_after_flat, name="halt"):
        """Two opening cycles, then zero quotes: the CANCELs confirm and the session is flat."""
        cycles = (100, 300, 500, 700)
        samples = [observation(90)]
        for at in cycles:
            samples += cycle_samples(at)
            if at == 300:
                samples += barrier_samples(360)
        if renew_after_flat:
            samples += barrier_samples(760)
        owner = self.boot(*samples, name=name, opening_window=OpeningWindow(2))
        for at in cycles:
            self.cycle(owner, at)
            if at == 300:
                self.renew(owner)
        if renew_after_flat:
            self.renew(owner, at=760, value=campaign(735, 750))
        return owner

    def test_clean_halt_writes_certificate_4_and_a_successor_verifies_bytes(self):
        for renew_after_flat in (False, True):
            with self.subTest(final_barrier=renew_after_flat):
                self.setUp()
                owner = self.flattened(renew_after_flat=renew_after_flat)
                session = private_session(owner)
                self.assertEqual(owner.drain_status()["complete"], True)
                owner.halt()
                directory = Path(session.path).parent
                certificate = json.loads((directory / "clean_halt.json").read_text(encoding="utf-8"))
                self.assertEqual((certificate["version"], certificate["seal"]["schema"]), (4, SEAL_SCHEMA_V2))
                last = json.loads(json.dumps(certificate["last_record"]))
                self.assertEqual(last["event_type"] == TRANSITION, renew_after_flat)
                self.assertEqual(certificate["barrier_complete"] is not None, renew_after_flat)
                self.assertEqual(certificate["clock"]["active_index"], 2 if renew_after_flat else 1)
                fresh_session.verify_halted_session_offline(directory, session.risk.risk_config)
                fresh_session._verify_previous(directory.parent, session.risk.risk_config, session.accounting,
                                               session.fixed["fee_schedule"])

    def test_a_final_barrier_without_its_proof_is_never_clean(self):
        owner = self.flattened(renew_after_flat=True, name="noproof")
        private_session(owner).barrier_proof = None  # mutation: lose the post-COMMIT completion proof
        with self.assertRaisesRegex(FreshSessionError, "completion proof"):
            owner.halt()
        self.assertEqual(owner.session_snapshot.quarantine_reason, "HALT_NOT_CLEAN")

    def test_certificate_and_container_versions_must_agree(self):
        owner = self.flattened(renew_after_flat=False, name="mix")
        session = private_session(owner)
        owner.halt()
        directory = Path(session.path).parent
        path = directory / "clean_halt.json"
        certificate = json.loads(path.read_text(encoding="utf-8"))
        for key in ("last_checkpoint", "clock", "barrier_complete"):
            certificate.pop(key)
        path.write_text(_canonical_payload(dict(certificate, version=3)), encoding="utf-8")
        with self.assertRaisesRegex(FreshSessionError, "container versions differ"):
            fresh_session._verify_previous(directory.parent, session.risk.risk_config, session.accounting,
                                           session.fixed["fee_schedule"])

    def test_offline_verification_binds_the_certified_clock_chain(self):
        for field, change in (("clock_chain", "00" * 32), ("active_index", 0), ("transitions", 0)):
            with self.subTest(field):
                self.setUp()
                owner = self.flattened(renew_after_flat=False, name="clock")
                session = private_session(owner)
                owner.halt()
                directory = Path(session.path).parent
                path = directory / "clean_halt.json"
                certificate = json.loads(path.read_text(encoding="utf-8"))
                fresh_session.verify_halted_session_offline(directory, session.risk.risk_config)  # genuine: verified
                self.assertNotEqual(certificate["clock"][field], change)
                certificate["clock"] = dict(certificate["clock"], **{field: change})
                path.write_text(_canonical_payload(certificate), encoding="utf-8")
                with self.assertRaisesRegex(FreshSessionError, "offline Clock chain differs from the sealed clean halt"):
                    fresh_session.verify_halted_session_offline(directory, session.risk.risk_config)


class CapacityTests(_MultiEpoch):
    """Q14: every finite limit stops the session BEFORE it is exceeded; nothing is dropped to continue."""

    def test_cycle_capacity_closes_openings_one_segment_early_and_refuses_the_excess_start(self):
        samples = [observation(90)]
        for at in (100, 300, 500, 700, 900):
            samples += cycle_samples(at)
        owner = self.boot(*samples, q0_expires_ms=50_000, policy_changes=dict(max_total_cycles=4, segment_cycles=2))
        closed = [self.cycle(owner, at).opening["window_closed"] for at in (100, 300, 500, 700)]
        # Cycle k may open only if max_total_cycles - k > segment_cycles: cycles 2 and 3 are its drain segment.
        self.assertEqual(closed, [False, False, True, True])
        before = [row.event_type for row, _ in self.payloads(owner)]
        # START validation is the native state-bridge contract: it raises RecoveryStateError before append.
        with self.assertRaisesRegex(RecoveryStateError, "multi-epoch cycle limit exceeded"):
            self.cycle(owner, 900)
        self.assertEqual([row.event_type for row, _ in self.payloads(owner)], before)  # no START was written
        self.assertIs(owner.state, RecoveryState.HALTED)

    def test_session_duration_keeps_the_stop_reserve(self):
        samples = [observation(90)]
        for at in (100, 300, 500):
            samples += cycle_samples(at)
        # A0 at 30 ms: 700 ms of duration; at D = 500 only 230 ms remain, less than the 300 ms reserve.
        owner = self.boot(*samples, q0_expires_ms=50_000, policy_changes=dict(max_session_duration_ms=700))
        self.assertEqual([self.cycle(owner, at).opening["window_closed"] for at in (100, 300, 500)], [False, False, True])

    def test_epoch_manifest_campaign_and_record_limits_refuse_before_commit(self):
        cases = dict(
            max_epochs=(dict(max_epochs=2), "skips, repeats or exceeds the epoch limit"),
            campaign_rows=(dict(max_campaign_rows=1), "invalid candidate campaign"),
            record_bytes=(dict(max_transition_bytes=1000), "transition record too large"))
        for name, (limits, message) in cases.items():
            with self.subTest(name):
                samples = (observation(90), *cycle_samples(100), *cycle_samples(300),
                           *barrier_samples(360), *cycle_samples(500), *barrier_samples(560))
                owner = self.boot(*samples, name=name, policy_changes=limits)
                for at in (100, 300):
                    self.cycle(owner, at)
                if name == "max_epochs":
                    self.renew(owner)  # Q1 is the last epoch the policy admits
                    self.cycle(owner, 500)
                    value = campaign(535, 550)
                    before = [row.event_type for row, _ in self.payloads(owner)]
                    with self.assertRaisesRegex(FreshSessionError, message):
                        self.renew(owner, at=560, value=value, market_state=timed_market(560, ticker=1200))
                    self.assertEqual([row.event_type for row, _ in self.payloads(owner)], before)
                    continue
                value = campaign(335, 350, rows=2) if name == "campaign_rows" else None
                before = [row.event_type for row, _ in self.payloads(owner)]
                with self.assertRaisesRegex(FreshSessionError, "^barrier refused before COMMIT: .*" + message):
                    self.renew(owner, value=value)
                self.assertEqual([row.event_type for row, _ in self.payloads(owner)], before)


class ContainerBindingTests(_MultiEpoch):
    def test_legacy_timed_journals_keep_container_3_and_genesis_v1(self):
        legacy = self.boot(observation(90), name="legacy", legacy=True, q0_expires_ms=50_000)
        session = private_session(legacy)
        with closing(sqlite3.connect(read_only_journal_uri(session.path), uri=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (3,))
        self.assertEqual(json.loads(session.genesis.payload_json)["version"], 1)
        self.assertFalse(session.multi_epoch)

    def test_the_multi_epoch_clock_requires_checkpoint_4_and_incremental_recovery(self):
        for index, changes in enumerate((dict(checkpoint_version=3), dict(incremental_recovery=False))):
            with self.subTest(**changes):
                owner = self.owner()
                values = dict(timed_profile=profile(observation(90), q0_expires_ms=600), market_data_source=self.feed().driver,
                              health_policy=POLICY, incremental_recovery=True, checkpoint_version=4) | changes
                with self.assertRaises(FreshSessionError):
                    initialize(owner, self.base / f"bad{index}",
                               **(values | owner_values()))
                self.assertIsNone(private_session(owner))


if __name__ == "__main__":
    unittest.main()
