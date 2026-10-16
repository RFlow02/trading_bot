"""B4 — carry across multi-epoch barriers: pending effects, G3, deferred public events (artificial Clock domains).

The native D1.4B-1 G3 reproducer (PLACE, ACK, two ordinary CANCELs scheduled by
Paper) runs in an owned multi-epoch session that renews Q0 -> Q1 -> Q2 -> Q3
between cycles, with the CANCELs still pending at the first barrier. Candidates
reproduce Q0's geometry exactly, so the execution trajectory must equal the same
session without barriers (protocol §2.4, identical geometry), field by field.
"""
from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_tests.test_risk_paper_closed_loop import runtime as legacy_runtime
from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
from paper_execution.paper_files.paper_models import AggressiveTradeEvent
from recovery.recovery_files import fresh_session
from recovery.recovery_files.epoch_journal import TRANSITION
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, restore_owners
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import (
    barrier_samples, campaign, candidate, closure, cycle_samples, observation, profile)
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import timed_event, timed_market
from risk.risk_files.risk_models import ControlInputs, RiskAction, UnavailablePolicy

SYMBOL = "ETH/USDT"
SHIFTS = (0., 0., .02, .02, 0., 0., 0., 0., 0.)
# (after cycle, Q expiry ms): Q1/Q2 renew before the 300 ms stop reserve of the active epoch closes openings.
RENEWALS = ((2, 1700), (4, 2100), (6, 50_000))
Q0_EXPIRES = 900
SEGMENT = 4  # each successor must cover its whole next segment (forecast), never relying on a later renewal
EPOCH_KEYS = {"version", "epoch_index", "epoch_id", "clock_chain", "barrier"}


class Clock:
    """Each phase installs exactly the synthetic observations it will consume (as in the G3 reproducer)."""

    def __init__(self):
        self.items = [observation(90)]

    def set(self, *items):
        self.items = list(items)

    def __call__(self):
        return self.items.pop(0)


def decision(index):
    return 100 + 200 * index


def barrier_at(index):
    return decision(index) + 60


class _Carry(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-mec-carry-")
        self.addCleanup(temporary.cleanup)
        self.domain = Path(temporary.name)

    def boot(self, name, *, q0_expires_ms=Q0_EXPIRES, cancel_ms=1000, pending_new_ms=1000, latency=None, segment=SEGMENT, policy=None, cancel_enabled=True):
        feed = FeedFixture()
        self.addCleanup(feed.close)
        owner, clock = RecoveryCoordinator(), Clock()
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        values = legacy_runtime("4", "600", "100")
        accounting = replace(values["accounting_state"], symbol=SYMBOL)
        config = values["risk_session"].risk_config
        # Declared synthetic deadlines, identical in every arm compared below (the forecast needs pending_new too).
        config = replace(config, cancel_pending_timeout=replace(config.cancel_pending_timeout, limit=cancel_ms, enabled=cancel_enabled),
                         pending_new_timeout=replace(config.pending_new_timeout, limit=pending_new_ms))
        for rule in ("stream_failure", "reconciliation_mismatch", "exchange_clock_anomaly"):  # health_fixture.runtime
            config = replace(config, **{rule: replace(getattr(config, rule), unavailable_policy=UnavailablePolicy.VETO_NEW_ORDERS)})
        session = start_risk_session(accounting, replace(values["market_state"], symbol=SYMBOL), config,
                                     values["risk_session"].latch)
        with patch.object(fresh_session, "uuid4", return_value=UUID(int=11)):
            initialize(owner, self.domain / name, timed_profile=profile(clock_sampler=clock, q0_expires_ms=q0_expires_ms,
                                                                  policy_changes=dict(segment_cycles=segment, **(policy or {}))),
                       market_data_source=feed.driver, health_policy=POLICY, accounting_state=accounting,
                       risk_session=session, checkpoint_version=4, incremental_recovery=True,
                       **({} if latency is None else dict(latency_config=replace(values["latency_config"], **latency))))
        self.feed, self.owner, self.clock = feed, owner, clock
        self.markets = {}
        return private_session(owner)

    def market(self, index, shift):
        source = self.feed.driver
        at = decision(index)
        source.clock_sampler = lambda: observation(at - 10)
        old = source.health_book().top
        bid, ask = round(99.95 + shift, 2), round(100.05 + shift, 2)
        nonce = source.orderbooks[SYMBOL]["nonce"]
        send_depth(source, self.feed.client, nonce + 1, nonce + 3,
            bids=(((str(old[0]), "0"),) if old[0] != bid else ()) + ((str(bid), "10"),),
            asks=(((str(old[1]), "0"),) if old[1] != ask else ()) + ((str(ask), "10"),))
        drain(source)
        self.markets[index] = replace(timed_market(at), best_bid=bid, best_ask=ask, bid_quantity=10.)
        return self.markets[index]

    def step(self, index, events=()):
        market = self.market(index, SHIFTS[index])
        self.clock.set(*cycle_samples(decision(index)))
        return self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False), market_events=events)

    def renew(self, index, expires_ms, *, pending=(), value=None):
        at = barrier_at(index)
        value = value or campaign(at - 27, at - 5, width=20)  # Q0 geometry: identical exchange intervals
        self.clock.set(*barrier_samples(at))
        return self.owner.renew_clock_epoch(market_state=self.markets[index], risk_control=ControlInputs(False),
            candidate=candidate(value, expires_ms), campaign=value, closure=closure(at - 4, at - 3),
            pending_public_events=pending)

    def payloads(self, session, kind=None):
        return [(row, json.loads(row.payload_json)) for row in records(session.path)
                if kind is None or row.event_type == kind]


def deferred_trade(ts=1450, received=480, available=485, trade_id="deferred-1"):
    # A BUY far below the ask never fills: it only exercises ownership and causality.
    return timed_event(AggressiveTradeEvent(SYMBOL, "BUY", 99., .1, ts, trade_id), received, available)


class G3AcrossBarrierTests(_Carry):
    def run_arm(self, name, *, renewals=RENEWALS, deferred=True, **boot):
        """One session over SHIFTS; renewals=() is the Q0-only arm (long Q0, same observations otherwise)."""
        session = self.boot(name, q0_expires_ms=Q0_EXPIRES if renewals else 50_000, **boot)
        late = deferred_trade(ts=1460, received=480, available=barrier_at(2) + 10, trade_id="late-availability")
        held, steps, barriers = (), [], []
        for index in range(len(SHIFTS)):
            offered = held + ((late,) if index == 3 and deferred else ())
            result = self.step(index, offered if index != 2 or not deferred else (deferred_trade(),))
            steps.append(result.step)
            held = result.deferred_events
            if index == 2 and deferred:
                self.assertEqual(len(held), 1)  # the 1450 trade is beyond F_target: DEFER keeps ownership
            for after, expires in renewals:
                if index == after:
                    barriers.append(self.renew(index, expires, pending=held))
        return session, steps, barriers

    def differential(self, name, renewals, **arm):
        """Protocol 2.4, identical geometry: renewals never change the execution trajectory."""
        baseline, base_steps, _ = self.run_arm(name + "-q0only", renewals=(), **arm)
        session, steps, barriers = self.run_arm(name, renewals=renewals, **arm)
        self.assertEqual(session.accounting, baseline.accounting)
        self.assertEqual(session.fills, baseline.fills)
        # v4 Paper ledgers are bounded: the journaled feedback below carries their history.
        self.assertEqual(session.paper.event_queue.pending_events(), baseline.paper.event_queue.pending_events())
        self.assertEqual(session.store.active_orders(SYMBOL), baseline.store.active_orders(SYMBOL))
        self.assertEqual(session.paper.current_time_ms, baseline.paper.current_time_ms)
        self.assertEqual(session.risk.latch, baseline.risk.latch)
        renewed = [(row, payload) for row, payload in self.payloads(session) if row.event_type != TRANSITION]
        reference = self.payloads(baseline)
        self.assertEqual(len(renewed), len(reference))
        self.assertEqual(len(self.payloads(session)) - len(reference), len(renewals))
        for (a, pa), (b, pb) in zip(reference, renewed):
            self.assertEqual((a.record_id, a.event_type), (b.record_id, b.event_type))
            declared = {"RECOVERY_CYCLE_STARTED": EPOCH_KEYS, "PAPER_FEEDBACK_OBSERVED": {"epoch_index", "epoch_id"},
                        "RECOVERY_STATE_CHECKPOINT": {"configuration_fingerprint", "covered_prefix_sha256", "covered_sequence"},
                        }.get(a.event_type, set())
            if a.event_type == "RECOVERY_STATE_CHECKPOINT":  # positional only: shifted by the barriers before it
                self.assertEqual(pb["covered_sequence"] - pa["covered_sequence"], b.sequence - a.sequence)
            if a.event_type == "SESSION_GENESIS":
                self.assertEqual(pa["initial_state"], pb["initial_state"])
                continue
            self.assertEqual({k: v for k, v in pa.items() if k not in declared | {"version"}},
                             {k: v for k, v in pb.items() if k not in declared | {"version"}}, a.event_type)
        for base, step in zip(base_steps, steps):
            self.assertEqual(base.decision_result.risk_result.risk_decision, step.decision_result.risk_result.risk_decision)
        self.assertEqual([b["epoch_index"] for b in barriers], list(range(1, len(renewals) + 1)))
        return session, steps, barriers

    def test_cancels_pending_at_the_barrier_cross_under_g3_and_the_trajectory_equals_q0_only(self):
        session, steps, barriers = self.differential("g3", RENEWALS)
        # The first barrier is admitted only by the exact G3 condition, with both CANCELs and Paper events carried.
        first = self.payloads(session, TRANSITION)[0][1]
        self.assertEqual(first["boundary"]["health"]["reconciliation"], ["UNAVAILABLE", "RECONCILIATION_CANCEL_PENDING"])
        self.assertEqual(first["boundary"]["risk"]["action"], "VETO_NEW_ORDERS")
        self.assertEqual(len(first["carry"]["orders"]), 2)
        self.assertTrue(all(order["cancel_pending"] for order in first["carry"]["orders"]))
        self.assertEqual(Counter(event["event_type"] for event in first["carry"]["paper_events"]),
                         Counter(CANCEL_ARRIVAL=2, CANCEL_EFFECTIVE=2))
        self.assertEqual([event["receipt_epoch"][0] for event in first["carry"]["public_events"]], [0])
        # Cycle 3 (first under Q1) is the restricted G3 cycle: zero PLACE, both confirmations observed once.
        restricted = steps[3]
        self.assertIs(restricted.decision_result.risk_result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertFalse([p for p in restricted.decision_result.oms_result.prepared_commands
                          if p.command.command_type.value == "PLACE"])
        self.assertEqual(sum(r.response_type.value == "CANCEL_CONFIRMED" for r in restricted.feedback_result.remapped_responses), 2)
        # The orders placed by cycle 4 rest across the barriers after cycles 4 and 6 (an effect crossing two transitions).
        carried = [{o["client_order_id"] for o in payload["carry"]["orders"]} for _, payload in self.payloads(session, TRANSITION)]
        self.assertTrue(carried[1] and carried[1] == carried[2])

    def test_cancel_pending_across_two_barriers_is_confirmed_once_under_q2(self):
        """CANCEL effective latency 500 ms: pending through the restricted cycles and both barriers after 2 and 3."""
        # The forecast needs 6 cycles to observe a full PLACE/ACK/CANCEL round trip with this latency, and its
        # 1100 ms CANCEL candidate exceeds a 1000 ms deadline (refused): both arms declare 1200 ms.
        session, steps, barriers = self.differential("long-cancel", ((2, 2100), (3, 2300), (6, 50_000)), deferred=False,
                                                     latency=dict(cancel_effective_ms=500), segment=6, cancel_ms=1200)
        transitions = [payload for _, payload in self.payloads(session, TRANSITION)]
        for payload in transitions[:2]:
            self.assertEqual(payload["boundary"]["health"]["reconciliation"], ["UNAVAILABLE", "RECONCILIATION_CANCEL_PENDING"])
            self.assertEqual(len(payload["carry"]["orders"]), 2)
            self.assertTrue(all(order["cancel_pending"] for order in payload["carry"]["orders"]))
        self.assertEqual(transitions[0]["carry"]["orders"], transitions[1]["carry"]["orders"])  # never reset or re-aged
        confirmed = [sum(r.response_type.value == "CANCEL_CONFIRMED" for r in step.feedback_result.remapped_responses)
                     for step in steps]
        # Pending through cycles 3-5 (restricted, VETO) and both barriers; observed once, by cycle 6 under Q2.
        self.assertEqual(confirmed, [0, 0, 0, 0, 0, 0, 2, 0, 0])
        self.assertEqual(transitions[2]["boundary"]["health"]["reconciliation"], ["OK", "CURRENT_RECONCILIATION_MATCH"])
        for index in (3, 4, 5, 6):
            self.assertFalse([p for p in steps[index].decision_result.oms_result.prepared_commands
                              if p.command.command_type.value == "PLACE"])

    def test_pending_place_crosses_with_the_native_match_and_is_acknowledged_once_under_q1(self):
        session, steps, barriers = self.differential("place", ((0, 1700), (6, 50_000)), deferred=False)
        first = self.payloads(session, TRANSITION)[0][1]
        self.assertEqual(first["boundary"]["health"]["reconciliation"], ["OK", "CURRENT_RECONCILIATION_MATCH"])
        self.assertEqual({order["status"] for order in first["carry"]["orders"]}, {"PENDING_NEW"})
        self.assertEqual(Counter(event["event_type"] for event in first["carry"]["paper_events"]),
                         Counter(PLACE_ARRIVAL=2, ORDER_ACK=2))
        acks = [sum(r.response_type.value == "ORDER_ACCEPTED" for r in step.feedback_result.remapped_responses)
                for step in steps]
        self.assertEqual(acks[:2], [0, 2])
        # created_at stays the cycle-0 decision time on A0 (1_000_000 + 100 - 30): the barrier never re-ages it.
        self.assertEqual({o["created_at_ms"] for o in first["carry"]["orders"]}, {1_000_070})

    def test_every_checkpoint_of_the_renewed_session_matches_the_full_owner_oracle(self):
        session, _, _ = self.run_arm("oracle")
        session._close()
        rows = records(session.path)
        source = Path(session.path).read_bytes()
        checkpoints = [row.sequence for row in rows if row.event_type == "RECOVERY_STATE_CHECKPOINT"]
        for cut in checkpoints + [row.sequence for row in rows if row.event_type == TRANSITION]:
            with self.subTest(cut=cut):
                path = self.domain / f"cut-{cut}.sqlite3"
                path.write_bytes(source)
                with closing(sqlite3.connect(path)) as connection:
                    connection.execute("DELETE FROM journal_records WHERE sequence > ?", (cut,))
                    connection.execute("DELETE FROM journal_index WHERE sequence > ?", (cut,))
                    connection.commit()
                streamed = replay_journal(path, session.risk.risk_config, verified_genesis=session.genesis)
                full = restore_owners(path, session.risk.risk_config, verified_genesis=session.genesis)
                self.assertEqual((streamed.checkpoint_record.record_id, streamed.checkpoint_record.sequence),
                                 (full.checkpoint_id, full.covered_sequence + 1))
                self.assertEqual(streamed.order_store.active_orders(SYMBOL), full.order_store.active_orders(SYMBOL))
                self.assertEqual(streamed.accounting_state, full.accounting_state)
                self.assertEqual(streamed.processed_fill_ids, full.processed_fill_ids)
                self.assertEqual(streamed.risk_session, full.risk_session)
                self.assertEqual(streamed.local_time_guard.last_local_ms, full.local_time_guard.last_local_ms)


class DeferredBindingTests(_Carry):
    def three_cycles(self, name):
        session = self.boot(name)
        self.step(0)
        self.step(1)
        held = self.step(2, (deferred_trade(),)).deferred_events
        return session, held

    def test_receipt_inside_the_barrier_window_is_ambiguous_and_terminal(self):
        session, held = self.three_cycles("ambiguous")
        self.renew(2, 1700, pending=held)
        inside = deferred_trade(ts=1470, received=barrier_at(2) + 4, available=barrier_at(2) + 20, trade_id="inside")
        with self.assertRaisesRegex(FreshSessionError, "barrier window: epoch attribution is ambiguous"):
            self.step(3, held + (inside,))
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertEqual(self.payloads(session)[-1][0].event_type, TRANSITION)  # nothing started

    def test_deferred_events_must_be_certified_at_the_barrier_with_their_receipt_epoch(self):
        session, held = self.three_cycles("manifest")
        outcome = self.renew(2, 1700, pending=held)
        self.assertEqual(outcome["carried_public_events"], 1)
        certified = self.payloads(session, TRANSITION)[0][1]["carry"]["public_events"][0]
        self.assertEqual((certified["exchange_timestamp_ms"], certified["receipt_epoch"][0], certified["availability_epoch"][0]),
                         (1450, 0, 0))
        self.assertEqual(certified["receipt_upper_ms"], session._cursor().catalog[certified["receipt_epoch"][1]]
                         .exchange_interval(observation(480).monotonic_after_ns)[1])

    def test_receipt_upper_uses_the_receipt_epoch_even_when_the_successor_would_accept(self):
        """Q1 is offset +3 ms (still overlapping): an event above Q0's upper at receipt is refused under Q1."""
        for exchange_ms, accepted in ((None, True), (1, False)):
            with self.subTest(over_upper=not accepted):
                self.setUp()
                session, held = self.three_cycles(f"upper-{accepted}")
                at = barrier_at(2)
                value = campaign(at - 27, at - 5, width=20, server=None)
                sample = value["rows"][0]["sample"]
                value["rows"][0]["sample"] = dict(sample, server_timestamp_ms=sample["server_timestamp_ms"] + 3)
                self.renew(2, 1700, pending=held, value=value)
                received = at - 2  # after Q1's sample response, before the barrier window
                q0 = session._cursor().catalog[session._cursor().timeline[0][1]]
                q1 = session._cursor().view
                upper0 = q0.exchange_interval(observation(received).monotonic_after_ns)[1]
                upper1 = q1.exchange_interval(observation(received).monotonic_after_ns)[1]
                self.assertEqual(upper1, upper0 + 3)
                event = deferred_trade(ts=upper0 + (exchange_ms or 0), received=received, available=at + 20,
                                       trade_id=f"edge-{accepted}")
                # Only the edge event is offered: its receipt is evaluable under both epochs, so the
                # outcome depends on WHICH epoch bounds it (the held 480 ms receipt predates Q1's sample).
                if accepted:
                    self.assertEqual(self.step(3, (event,)).deferred_events, ())
                else:
                    with self.assertRaisesRegex(FreshSessionError, "EVENT_TIMESTAMP_AFTER_RECEIPT_EPOCH_UPPER"):
                        self.step(3, (event,))


class RestrictedCycleAfterBarrierTests(_Carry):
    def test_first_q1_cycle_structurally_refuses_place_even_if_risk_would_allow(self):
        """Defense in depth under G3 after a barrier: a loop Risk simulated permissive (healthy inputs)
        would emit PLACE; the restricted cycle refuses before PREPARED and quarantines."""
        from integration.integration_files import risk_gate
        from risk.risk_files.risk_models import HealthInputs, HealthSignal, HealthState
        session = self.boot("restricted")
        for index in range(3):
            held = self.step(index, (deferred_trade(),) if index == 2 else ()).deferred_events
        self.renew(2, 1700, pending=held)
        evaluate = risk_gate.evaluate_risk
        healthy = HealthInputs(*(HealthSignal(HealthState.OK, "TEST_ONLY") for _ in range(3)))
        rows = records(session.path)
        with patch.object(risk_gate, "evaluate_risk", lambda inputs, config: evaluate(replace(inputs, health=healthy), config)):
            with self.assertRaisesRegex(FreshSessionError, "pending-cancel continuity cannot route new orders"):
                self.step(3, held)
        self.assertEqual(records(session.path)[:-1], rows)
        self.assertEqual(records(session.path)[-1].event_type, "RECOVERY_CYCLE_STARTED")
        self.assertIs(self.owner.state, RecoveryState.HALTED)


class ManifestCapacityTests(_Carry):
    def test_manifest_order_and_event_capacity_refuse_before_commit(self):
        for name, policy, message in (("orders", dict(max_manifest_orders=1), "exceeds its declared capacity"),
                                      ("events", dict(max_manifest_events=4), "exceeds its declared capacity")):
            with self.subTest(name):
                session = self.boot(name, policy=policy)
                self.step(0)
                self.step(1)
                held = self.step(2, (deferred_trade(),)).deferred_events
                self.assertEqual((len(session._carry_orders()), len(session._carry_paper_events()), len(held)), (2, 4, 1))
                before = [row.event_type for row, _ in self.payloads(session)]
                with self.assertRaisesRegex(FreshSessionError, "^barrier refused before COMMIT: .*" + message):
                    self.renew(2, 1700, pending=held)
                self.assertEqual([row.event_type for row, _ in self.payloads(session)], before)
                self.assertEqual(self.owner.session_snapshot.quarantine_reason, "EPOCH_TRANSITION_FAILED")


if __name__ == "__main__":
    unittest.main()
