"""D1.3.3C: Clock-owned cycles over real owned Paper, real SQLite and v2 journal evidence."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from copy import deepcopy
from dataclasses import replace

from integration.integration_files.causal_clock import TimedMarketEvent, TimedProfile
from integration.integration_tests.test_causal_clock import MS, observation, qualification
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from recovery.recovery_tests.health_fixture import fill_events, runtime, initialize, FeedFixture, POLICY
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files import state_bridge
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.fresh_session import FreshSessionError, TimedCycleResult, TimedCycleSkipped
from recovery.recovery_files.history_inspection import TailStatus, inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryStateError, restore_owners
from recovery.recovery_tests.test_supervised_session import (
    NAMES, TYPES, cycle as legacy_cycle, private_session, records,
)
from risk.risk_files.risk_models import ControlInputs

LOCAL_AT_100 = 1_000_070  # observation(100): 1_000_000 + 100 - 30


class Samples:
    def __init__(self, *observations):
        self.items = list(observations)

    def __call__(self):
        return self.items.pop(0)


def cycle_samples(decision, offsets=(10, 15, 20, 30)):
    return tuple(observation(decision + offset) for offset in (-1, 0) + tuple(offsets))


def profile(*samples, **changes):
    """Samples after the single initialization observation (90 ms)."""
    return TimedProfile(**(profile_values(observation(90), *samples) | changes))


def profile_values(*samples):
    return dict(qualification=qualification(expires_monotonic_ns=100_000 * MS), publication_delay_ms=50,
        routing_budget_ms=20, feedback_budget_ms=100, max_step_ms=200, expiry_margin_ms=10,
        completeness_ref="TEST_ONLY_NO_FEED_CERTIFICATION", clock_sampler=Samples(*samples))


def timed_market(decision=100, ticker=1000):
    local = 1_000_000 + decision - 30
    value = runtime()["market_state"]
    return replace(value, local_timestamp_ms=local, ticker_timestamp_ms=ticker, ticker_received_ms=local,
                   depth_timestamp_ms=ticker, depth_received_ms=local, trade_timestamp_ms=ticker,
                   trade_received_ms=local, volatility_updated_ms=local)


def timed_event(event, received=80, available=90):
    return TimedMarketEvent(event, observation(received), observation(available))


class TimedSessionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-d133c-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "domain"
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)
        self.owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(self.owner) is not None and private_session(self.owner)._close())

    def boot(self, *samples, **changes):
        return initialize(self.owner, self.root, timed_profile=profile(*samples, **changes.pop("profile", {})),
                          market_data_source=self.feed.driver, health_policy=POLICY,
                          **changes)

    def run_cycle(self, decision=100, **changes):
        values = dict(market_state=timed_market(decision), risk_control=ControlInputs(False))
        values.update(changes)
        return self.owner.run_timed_cycle(**values)

    def start_and_feedback(self, snapshot):
        rows = records(snapshot.journal_path)
        return ([json.loads(r.payload_json) for r in rows if r.event_type == TYPES[1]],
                [json.loads(r.payload_json) for r in rows if r.event_type == TYPES[3]])

    def skip_fingerprint(self, snapshot):
        session = private_session(self.owner)
        return (records(snapshot.journal_path), session.snapshot(), session.paper.current_time_ms,
                session.completed_cycles, session.lease.root)

    def assert_skip_preserved(self, snapshot, before):
        """A skip is not an event: journal, Paper, owners, ownership and operative state are untouched and the
        diagnostic stage describes an idle session, never a PREFLIGHT cycle that did not fail."""
        session = private_session(self.owner)
        self.assertEqual(self.skip_fingerprint(snapshot), before)
        self.assertEqual(session.stage, "IDLE")
        self.assertIsNone(session.quarantine_reason)
        session.require_operational()
        self.assertFalse((Path(snapshot.journal_path).parent / "quarantine.json").exists())

    def assert_quarantined(self, snapshot=None, reason="CYCLE_FAILED"):
        snapshot = snapshot or self.owner.session_snapshot
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        marker = Path(snapshot.journal_path).parent / "quarantine.json"
        self.assertEqual(json.loads(marker.read_text())["reason"], reason)
        return snapshot

    def test_initialization_bounds_baseline_snapshot_and_frontier_with_one_clock_observation(self):
        values = {name: runtime()[name] for name in NAMES}
        for name, changes, message in (
                ("snapshot after the observation", dict(market_state=replace(values["market_state"],
                    local_timestamp_ms=1_000_061)), "after the local decision observation"),
                ("ticker beyond the Clock", dict(market_state=replace(values["market_state"],
                    ticker_timestamp_ms=1_098)), "after the Clock upper bound"),
                ("frontier beyond the cutoff", dict(initial_exchange_ms=1_050), "completeness cutoff")):
            with self.subTest(name):
                owner = RecoveryCoordinator()
                root = Path(tempfile.mkdtemp(prefix="stark-d133c-")) / "domain"
                arguments = dict(values, session_root=root, initial_exchange_ms=1000, timed_profile=profile())
                arguments.update(changes)
                with self.assertRaisesRegex(FreshSessionError, message):
                    owner.initialize_fresh_session(**arguments)
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertFalse(root.exists())

    def test_initialization_refuses_a_wall_monotonic_incoherent_clock_observation_before_any_session_exists(self):
        # Monotonic time is consistent with the anchor (so local_ms/exchange_interval would accept it),
        # but the wall clock moved 1 ms more than the monotonic one: only clock_anomalies can see it.
        values = {name: runtime()[name] for name in NAMES}
        skewed = ReceiveClock((1_000_000 + 90 - 30 + 1) * MS, 90 * MS, 90 * MS)
        root = Path(tempfile.mkdtemp(prefix="stark-d133c-")) / "domain"
        owner = RecoveryCoordinator()
        with self.assertRaisesRegex(FreshSessionError, "initial Clock regression or wall/monotonic disagreement"):
            owner.initialize_fresh_session(session_root=root, initial_exchange_ms=1000,
                timed_profile=TimedProfile(**(profile_values(skewed))), **values)
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertFalse(root.exists())

    def test_cycle_journals_declared_cutoff_and_observed_feedback_not_a_deadline(self):
        snapshot = self.boot(*cycle_samples(100))
        result = self.run_cycle()
        self.assertIsInstance(result, TimedCycleResult)
        self.assertEqual(result.deferred_events, ())
        self.assertEqual(private_session(self.owner).paper.current_time_ms, 1013)
        starts, feedbacks = self.start_and_feedback(snapshot)
        start, feedback = starts[0], feedbacks[0]
        self.assertEqual((start["version"], feedback["version"]), (2, 2))
        self.assertNotIn("feedback_processed_at_ms", start)
        self.assertEqual((start["decision_processed_at_ms"], start["previous_frontier_ms"],
                          start["target_exchange_ms"], start["compensation_ms"]), (LOCAL_AT_100, 1000, 1013, 117))
        self.assertEqual(start["decision_clock"], dict(wall_ns=observation(100).wall_ns,
            monotonic_before_ns=100 * MS, monotonic_after_ns=100 * MS))
        self.assertEqual(start["feedback_deadline_monotonic_ns"], 200 * MS)
        self.assertEqual(feedback["feedback_processed_at_ms"], 1_000_090)  # observation(120), not the deadline
        self.assertEqual(set(feedback["clock"]), {"route_ready", "route_end", "feedback"})
        self.assertEqual(feedback["clock"]["feedback"]["monotonic_before_ns"], 120 * MS)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES))
        inspection = inspect_recovery_history(snapshot.journal_path, private_session(self.owner).risk.risk_config,
                                              verified_genesis=private_session(self.owner).genesis)
        self.assertIs(inspection.tail_status, TailStatus.COMPLETE_HISTORY)
        self.assertEqual(inspection.candidate.read_snapshot()["owners"]["last_local_ms"], 1_000_090)

    def test_effective_latency_is_compensated_once_on_real_paper_orders(self):
        self.boot(*cycle_samples(100))
        self.run_cycle()
        paper = private_session(self.owner).paper
        orders = paper.orders_snapshot()
        self.assertTrue(orders)
        self.assertTrue(all(order.submitted_at_ms == 1000 for order in orders))
        first = paper.event_queue.peek_next()
        self.assertEqual((first.event_type.value, first.scheduled_at_ms), ("PLACE_ARRIVAL", 1000 + 40 + 117))
        self.assertGreater(first.scheduled_at_ms, 1013)  # nothing can arrive before the target frontier

    def test_two_cycles_restore_with_observed_feedback_and_remap_fills(self):
        snapshot = self.boot(*cycle_samples(100), *cycle_samples(300))
        self.run_cycle()
        event = timed_event(fill_events("BID", 0.4, at=1200)[1], received=250, available=260)
        book = timed_event(fill_events("BID", 0.4, at=1200)[0], received=250, available=260)
        result = self.run_cycle(300, market_events=(book, event))
        self.assertEqual(result.deferred_events, ())
        session = private_session(self.owner)
        self.assertEqual(session.paper.current_time_ms, 1213)
        _, feedbacks = self.start_and_feedback(snapshot)
        self.assertEqual([item["feedback_processed_at_ms"] for item in feedbacks], [1_000_090, 1_000_290])
        self.assertTrue(any(response.response_type.value == "FILL_RECEIVED"
                            for response in session.paper.execution_responses_snapshot()))
        restored = restore_owners(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(restored.local_time_guard.last_local_ms, 1_000_290)
        times = {entry.recorded_at_ms for entry in restored.audit_trail.entries()
                 if entry.execution_response is not None}
        self.assertEqual(times, {1_000_290})  # remapped to the observed time, never a declared one
        self.assertEqual(restored.accounting_state, session.accounting)

    def test_events_are_classified_before_start_and_deferred_events_are_returned_unscheduled(self):
        snapshot = self.boot(*cycle_samples(100))
        trade = fill_events("BID", 0.4, at=1005)[1]
        future = fill_events("BID", 0.4, at=1100)[1]
        admitted, deferred = timed_event(trade), timed_event(future)
        result = self.run_cycle(market_events=(admitted, deferred))
        self.assertEqual(result.deferred_events, (deferred,))
        _, feedbacks = self.start_and_feedback(snapshot)
        times = [item["scheduled_at_ms"] for item in feedbacks[0]["processed_event_metadata"]
                 if item["event_type"] == "MARKET_TRADE"]
        self.assertEqual(times, [1005])
        # The deferred 1100 trade was never scheduled: the next queued event is the compensated arrival.
        self.assertEqual(private_session(self.owner).paper.event_queue.peek_next().scheduled_at_ms, 1157)

    def test_unavailable_event_inside_closing_frontier_fails_closed_before_start(self):
        snapshot = self.boot(*cycle_samples(100))
        late_available = timed_event(fill_events("BID", 0.4, at=1005)[1], available=101)
        with self.assertRaisesRegex(FreshSessionError, "closing frontier"):
            self.run_cycle(market_events=(late_available,))
        self.assert_quarantined(snapshot)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])

    def test_late_event_is_terminal_before_start(self):
        snapshot = self.boot(*cycle_samples(100))
        with self.assertRaisesRegex(ValueError, "LATE"):
            self.run_cycle(market_events=(timed_event(fill_events("BID", 0.4, at=1000)[1]),))
        self.assert_quarantined(snapshot)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])

    def test_no_advance_when_the_cutoff_equals_the_closed_frontier_changes_nothing_and_allows_clean_halt(self):
        # At 90 ms: floor(L)=1053, P=50 -> cutoff 1003. A frontier exactly on it cannot advance (boundary inclusive).
        values = {name: runtime()[name] for name in NAMES}
        snapshot = self.owner.initialize_fresh_session(session_root=self.root, initial_exchange_ms=1003,
            timed_profile=profile(observation(89), observation(90)),
            market_data_source=self.feed.driver, health_policy=POLICY, **values)
        events = (timed_event(fill_events("BID", 0.4, at=1005)[1]),)
        before = self.skip_fingerprint(snapshot)
        skipped = self.run_cycle(90, market_events=events)
        self.assertEqual(skipped, TimedCycleSkipped("NO_ADVANCE", events))
        self.assertIs(self.owner.state, RecoveryState.RUNNING)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])
        self.assertEqual(private_session(self.owner).paper.current_time_ms, 1003)
        self.assert_skip_preserved(snapshot, before)
        self.owner.halt()
        self.assertTrue((Path(snapshot.journal_path).parent / "clean_halt.json").is_file())

    def test_expiring_qualification_skips_and_clean_halt_is_possible(self):
        snapshot = self.boot(observation(99), observation(100), profile={"qualification": qualification(expires_monotonic_ns=205 * MS)})
        before = self.skip_fingerprint(snapshot)
        skipped = self.run_cycle()
        self.assertEqual((type(skipped), skipped.reason), (TimedCycleSkipped, "QUALIFICATION_EXPIRING"))
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], [TYPES[0]])
        self.assert_skip_preserved(snapshot, before)
        self.owner.halt()
        self.assertTrue((Path(snapshot.journal_path).parent / "clean_halt.json").is_file())

    def test_routing_budget_breach_stops_before_routing_and_quarantines(self):
        snapshot = self.boot(observation(99), observation(100), observation(125))  # pre_route after the 20 ms budget
        with self.assertRaisesRegex(ValueError, "budget exceeded"):
            self.run_cycle()
        self.assert_quarantined(snapshot)
        self.assertTrue(private_session(self.owner).paper.failed)
        self.assertEqual(private_session(self.owner).paper.orders_snapshot(), ())
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES[:3]))

    def test_completion_after_the_feedback_deadline_quarantines_after_durable_checkpoint(self):
        snapshot = self.boot(*cycle_samples(100, (10, 15, 20, 101)))
        with self.assertRaisesRegex(ValueError, "budget exceeded"):
            self.run_cycle()
        self.assert_quarantined(snapshot)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES))

    def test_live_domain_preflight_rejects_future_snapshot_and_ticker_beyond_the_clock(self):
        for name, market in (("local", timed_market(101)), ("ticker", timed_market(100, ticker=1098))):
            with self.subTest(name):
                owner = RecoveryCoordinator()
                self.addCleanup(lambda owner=owner: private_session(owner) is not None and private_session(owner)._close())
                initialize(owner, Path(tempfile.mkdtemp(prefix="stark-d133c-")) / "domain",
                           timed_profile=profile(*cycle_samples(100)), market_data_source=self.feed.driver, health_policy=POLICY)
                with self.assertRaises(FreshSessionError):
                    owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False))
                self.assertIs(owner.state, RecoveryState.HALTED)
                self.assertEqual([r.event_type for r in records(owner.session_snapshot.journal_path)], [TYPES[0]])

    def test_offline_and_timed_cycles_cannot_cross_and_offline_contract_is_unchanged(self):
        self.boot(*cycle_samples(100))
        with self.assertRaisesRegex(FreshSessionError, "Clock-owned session"):
            legacy_cycle(self.owner)
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        other = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(other) is not None and private_session(other)._close())
        initialize(other, Path(tempfile.mkdtemp(prefix="stark-d133c-")) / "domain")
        with self.assertRaisesRegex(FreshSessionError, "TimedProfile"):
            other.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(False))
        self.assertIs(other.state, RecoveryState.HALTED)

    def test_failure_after_start_leaves_a_v2_tail_whose_feedback_time_is_unknown_not_zero(self):
        snapshot = self.boot(*cycle_samples(100))
        with patch.object(fresh, "make_journal_before_route", side_effect=RuntimeError("INJECTED")):
            with self.assertRaisesRegex(RuntimeError, "INJECTED"):
                self.run_cycle()
        self.assert_quarantined(snapshot)
        session = private_session(self.owner)
        inspection = inspect_recovery_history(snapshot.journal_path, session.risk.risk_config,
                                              verified_genesis=session.genesis)
        self.assertIs(inspection.tail_status, TailStatus.NO_COMPLETE_CHECKPOINT)
        evidence = inspection.unresolved_evidence[0]
        self.assertEqual(evidence.decision_processed_at_ms, LOCAL_AT_100)
        self.assertIsNone(evidence.feedback_processed_at_ms)
        self.assertIsNot(evidence.feedback_processed_at_ms, 0)

    def test_journal_versions_never_mix_and_v1_cycles_still_declare_their_feedback_time(self):
        legacy = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(legacy) is not None and private_session(legacy)._close())
        snapshot = initialize(legacy, self.root)
        legacy_cycle(legacy)
        session = private_session(legacy)
        starts = [json.loads(r.payload_json) for r in records(snapshot.journal_path) if r.event_type == TYPES[1]]
        self.assertEqual((starts[0]["version"], starts[0]["feedback_processed_at_ms"]), (1, 1070))
        with DurableJournal(snapshot.journal_path) as journal:
            kwargs = dict(verified_genesis=session.genesis, start_record_id="x:start", cycle_id="x",
                          intent_record_id="x:i", feedback_record_id="x:f", decision_processed_at_ms=2000)
            evidence = dict(decision_clock=dict(wall_ns=1, monotonic_before_ns=1, monotonic_after_ns=1),
                previous_frontier_ms=1, target_exchange_ms=2, routing_budget_ms=1, feedback_deadline_monotonic_ns=9 * MS,
                compensation_ms=0, publication_delay_ms=0, qualification_ref="R", completeness_ref="C")
            with self.assertRaisesRegex(RecoveryStateError, "mixed"):
                state_bridge.begin_recovery_cycle(journal, session.risk.risk_config, clock_evidence=evidence, **kwargs)
            with self.assertRaisesRegex(RecoveryStateError, "exactly one"):
                state_bridge.begin_recovery_cycle(journal, session.risk.risk_config, **kwargs)
            with self.assertRaisesRegex(RecoveryStateError, "exactly one"):
                state_bridge.begin_recovery_cycle(journal, session.risk.risk_config, feedback_processed_at_ms=2001,
                                                  clock_evidence=evidence, **kwargs)

    def test_regressed_local_decision_is_refused_before_start(self):
        snapshot = self.boot(*cycle_samples(100), observation(109), observation(110))  # earlier than the previous feedback (120)
        self.run_cycle()
        with self.assertRaisesRegex(RecoveryStateError, "cycle time regression"):
            self.run_cycle(110)
        self.assert_quarantined(snapshot)
        self.assertEqual([r.event_type for r in records(snapshot.journal_path)], list(TYPES))

    def test_hard_stop_on_a_timed_cycle_halts_and_quarantines(self):
        snapshot = self.boot(*cycle_samples(100))
        result = self.run_cycle(risk_control=ControlInputs(True))
        self.assertIsInstance(result, TimedCycleResult)
        self.assert_quarantined(snapshot, "HARD_STOP")

    def test_clean_halt_after_a_v2_cycle_lets_a_successor_verify_it(self):
        snapshot = self.boot(*cycle_samples(100), empty=True)
        self.assertIsInstance(self.run_cycle(), TimedCycleResult)
        self.owner.halt()
        self.assertTrue((Path(snapshot.journal_path).parent / "clean_halt.json").is_file())
        successor = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(successor) is not None and private_session(successor)._close())
        again = initialize(successor, self.root, empty=True, timed_profile=profile(*cycle_samples(300)), market_data_source=self.feed.driver, health_policy=POLICY)
        self.assertIsNot(again.session_id, snapshot.session_id)
        self.assertIs(successor.state, RecoveryState.RUNNING)

    def test_reader_rejects_tampered_v2_cycle_evidence(self):
        snapshot = self.boot(*cycle_samples(100))
        self.run_cycle()
        starts, feedbacks = self.start_and_feedback(snapshot)
        start, feedback = starts[0], feedbacks[0]
        state_bridge._validate_start_v2(start)
        state_bridge._validate_feedback_v2(start, feedback)

        def broken(payload, *path, value):
            clone = deepcopy(payload)
            target = clone
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            return clone

        for name, mutated in (
                ("frontier does not advance", broken(start, "previous_frontier_ms", value=start["target_exchange_ms"])),
                ("deadline before routing", broken(start, "feedback_deadline_monotonic_ns", value=100 * MS)),
                ("negative compensation", broken(start, "compensation_ms", value=-1)),
                ("reversed decision bracket", broken(start, "decision_clock", "monotonic_after_ns", value=99 * MS))):
            with self.subTest(name), self.assertRaises(RecoveryStateError):
                state_bridge._validate_start_v2(mutated)
        for name, mutated in (
                ("feedback precedes decision", broken(feedback, "feedback_processed_at_ms", value=LOCAL_AT_100 - 1)),
                ("route_end before route_ready", broken(feedback, "clock", "route_end", "monotonic_before_ns", value=100 * MS)),
                ("feedback before route_end", broken(feedback, "clock", "feedback", "monotonic_before_ns", value=110 * MS)),
                ("route_end after routing deadline", broken(feedback, "clock", "route_end", "monotonic_after_ns", value=121 * MS)),
                ("feedback after its deadline", broken(feedback, "clock", "feedback", "monotonic_after_ns", value=201 * MS)),
                ("missing clock", {key: value for key, value in feedback.items() if key != "clock"})):
            with self.subTest(name), self.assertRaises(RecoveryStateError):
                state_bridge._validate_feedback_v2(start, mutated)

    def test_history_reader_refuses_mixed_cycle_versions_even_if_hand_appended(self):
        legacy = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(legacy) is not None and private_session(legacy)._close())
        snapshot = initialize(legacy, self.root)
        legacy_cycle(legacy)
        session = private_session(legacy)
        start = dict(version=2, session_id=session.session_id, cycle_id="x", intent_record_id="x:i",
            feedback_record_id="x:f", decision_processed_at_ms=2000,
            decision_clock=dict(wall_ns=1, monotonic_before_ns=1, monotonic_after_ns=1), previous_frontier_ms=1,
            target_exchange_ms=2, routing_budget_ms=1, feedback_deadline_monotonic_ns=9 * MS, compensation_ms=0,
            publication_delay_ms=0, qualification_ref="R", completeness_ref="C")
        with DurableJournal(snapshot.journal_path) as journal:
            journal.append(session_id=session.session_id, record_id="x:start", event_type=TYPES[1],
                           correlation_id="x", payload=start)
        with self.assertRaisesRegex(RecoveryStateError, "mixed"):
            inspect_recovery_history(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_history_reader_refuses_a_start_before_the_observed_feedback_of_the_previous_cycle(self):
        snapshot = self.boot(*cycle_samples(100))
        self.run_cycle()
        session = private_session(self.owner)
        starts, feedbacks = self.start_and_feedback(snapshot)
        start = dict(starts[0], cycle_id="y", intent_record_id="y:i", feedback_record_id="y:f",
                     decision_processed_at_ms=feedbacks[0]["feedback_processed_at_ms"] - 1)
        with DurableJournal(snapshot.journal_path) as journal:
            journal.append(session_id=session.session_id, record_id="y:start", event_type=TYPES[1],
                           correlation_id="y", payload=start)
        with self.assertRaisesRegex(RecoveryStateError, "local clock regressed"):
            inspect_recovery_history(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)


if __name__ == "__main__":
    unittest.main()
