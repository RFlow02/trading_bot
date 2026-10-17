"""B1 — multi-epoch Clock types and identities (STARK_MULTI_EPOCH_CLOCK_V1).

Q0-only: the epoch view equals the native ClockQualification/CycleClock exactly.
Q1: local time stays on the session anchor A0; only exchange bounds come from Q1.
Identities: canonical, domain-separated, sensitive to every descriptor field.
Type gates: neither Clock type is accepted where the other is required.
"""
from dataclasses import replace
import random
import unittest

from integration.integration_files.causal_clock import ClockQualification, CycleClock
from integration.integration_files.epoch_clock import (
    EpochCycleClock, EpochQualification, ExchangeEpoch, SessionLocalClock, canonical, chain_start, chain_step,
    domain_hash, epoch_id, qualification_from_payload, qualification_payload, session_clock_root)
from integration.integration_files.paper_feedback_cycle import run_paper_feedback_cycle
from integration.integration_tests.test_causal_clock import BASE, MS, observation, qualification
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from replay.replay_files.raw_market_models import ClockSample

DIGEST = "ab" * 32
POLICY = dict(quantization_ms=1, server_event_skew_ms=5, drift_ppm=100)


def q0(**changes):
    return qualification(**(dict(local_drift_ppm=50, wall_monotonic_tolerance_ns=2000) | changes))


def view(q, *, index=0, horizon=10**12, previous=None, session="s1", local=None):
    local = local or SessionLocalClock(q.anchor if index == 0 else observation(30), q.wall_monotonic_tolerance_ns,
                                       q.local_drift_ppm, horizon)
    epoch = ExchangeEpoch(index, q, DIGEST, previous)
    root = session_clock_root(session, local, POLICY, ExchangeEpoch(0, q0(), DIGEST, None))
    return EpochQualification(local, epoch, epoch_id(session, root, epoch))


def scripted(*marks):
    return iter([observation(m) for m in marks]).__next__


class EpochClockEquivalenceTests(unittest.TestCase):
    def test_q0_view_equals_the_native_qualification_on_random_observations(self):
        rng = random.Random(11)
        for case in range(300):
            q = q0(drift_ppm=rng.choice((0, 62, 100, 500)), server_event_skew_ms=rng.randrange(0, 20),
                   quantization_ms=rng.randrange(0, 3), wall_monotonic_tolerance_ns=rng.choice((0, 1, 2000)),
                   local_drift_ppm=rng.choice((0, 1, 50, 999_999)))
            v = view(q)
            self.assertEqual((v.sample, v.anchor, v.expires_monotonic_ns, v.quantization_ms, v.server_event_skew_ms,
                              v.drift_ppm, v.wall_monotonic_tolerance_ns, v.local_drift_ppm, v.qualification_ref),
                             (q.sample, q.anchor, q.expires_monotonic_ns, q.quantization_ms, q.server_event_skew_ms,
                              q.drift_ppm, q.wall_monotonic_tolerance_ns, q.local_drift_ppm, q.qualification_ref))
            for _ in range(5):
                at = rng.randrange(0, 320 * MS)
                outcomes = []
                for target in (q, v):
                    try:
                        outcomes.append(("ok", target.exchange_interval(at)))
                    except ValueError as error:
                        outcomes.append(("error", str(error)))
                self.assertEqual(outcomes[0], outcomes[1], (case, at))
                obs = ReceiveClock(rng.randrange(0, 2 * 10**15), at, at + rng.randrange(0, 5000))
                ends = sorted((max(0, at - rng.randrange(0, 10**8)), max(0, at - rng.randrange(0, 10**8))))
                previous = ReceiveClock(max(0, obs.wall_ns - rng.randrange(-10**6, 10**8)), *ends)
                self.assertEqual(q.local_anomalies(previous, obs), v.local_anomalies(previous, obs))
                try:
                    expected = ("ok", q.local_ms(obs))
                except ValueError as error:
                    expected = ("error", str(error))
                try:
                    actual = ("ok", v.local_ms(obs))
                except ValueError as error:
                    actual = ("error", str(error))
                self.assertEqual(expected, actual)

    def test_q0_epoch_cycle_clock_equals_the_native_cycle_clock(self):
        common = dict(decision=observation(100), previous_frontier_ms=980, target_frontier_ms=1010, publication_delay_ms=50,
                      completeness_ref="TEST", routing_budget_ms=20, feedback_deadline_monotonic_ns=200 * MS, base_latency=BASE)
        q = q0()
        native = CycleClock(qualification=q, clock_sampler=scripted(110, 120, 130, 190), **common)
        epoch = EpochCycleClock(qualification=view(q), clock_sampler=scripted(110, 120, 130, 190), **common)
        self.assertEqual((native.decision_local_ms, native.compensation_ms, native.effective_latency),
                         (epoch.decision_local_ms, epoch.compensation_ms, epoch.effective_latency))
        start = epoch.start_evidence()
        self.assertEqual({k: v for k, v in start.items() if k not in ("epoch_index", "epoch_id")}, native.start_evidence())
        self.assertEqual((start["epoch_index"], start["epoch_id"]), (0, view(q).epoch_id))
        for clock in (native, epoch):
            self.assertEqual(clock.require_paper_event(1005, observation(80), observation(95)), "ADMIT")
            clock.pre_route()
            clock.pre_advance(980, 1010)
            self.assertEqual(clock.observe_feedback(), 1000100)
            self.assertEqual(clock.check_completion(), observation(190))
        feedback = epoch.feedback_evidence()
        self.assertEqual({k: v for k, v in feedback.items() if k not in ("epoch_index", "epoch_id")},
                         native.feedback_evidence())
        # Same fail-closed verdicts: a late route observation invalidates both identically.
        for kind in (CycleClock, EpochCycleClock):
            clock = kind(qualification=q if kind is CycleClock else view(q), clock_sampler=scripted(110, 121), **common)
            clock.pre_route()
            with self.assertRaisesRegex(ValueError, "cycle timing budget exceeded"):
                clock.pre_advance(980, 1010)

    def test_q1_keeps_local_time_on_a0_and_takes_exchange_bounds_from_q1(self):
        a0 = q0()
        # Q1 sampled later, own selection anchor, its own expiry; same assumptions.
        q1 = q0(sample=ClockSample(1000120, 150 * MS, 1140, 1000140, 160 * MS), anchor=observation(170),
                expires_monotonic_ns=600 * MS)
        local = SessionLocalClock(a0.anchor, a0.wall_monotonic_tolerance_ns, a0.local_drift_ppm, 10**12)
        root = session_clock_root("s1", local, POLICY, ExchangeEpoch(0, a0, DIGEST, None))
        id0 = epoch_id("s1", root, ExchangeEpoch(0, a0, DIGEST, None))
        e1 = ExchangeEpoch(1, q1, DIGEST, id0)
        v1 = EpochQualification(local, e1, epoch_id("s1", root, e1))
        probe = observation(400)
        self.assertEqual(v1.local_ms(probe), a0.local_ms(probe))  # A0, never Q1's own anchor
        self.assertEqual(v1.anchor, a0.anchor)
        self.assertEqual(v1.exchange_interval(400 * MS), q1.exchange_interval(400 * MS))
        self.assertNotEqual(v1.exchange_interval(400 * MS), a0.exchange_interval(250 * MS))
        self.assertEqual(v1.expires_monotonic_ns, 600 * MS)
        with self.assertRaises(ValueError):  # Q1 cannot evaluate a point before its own sample response
            v1.exchange_interval(155 * MS)
        with self.assertRaises(ValueError):  # Q0 past its expiry
            a0.exchange_interval(400 * MS)

    def test_finite_local_horizon_bounds_local_time_and_exchange(self):
        v = view(q0(), horizon=150 * MS)
        self.assertEqual(v.expires_monotonic_ns, 150 * MS)
        self.assertEqual(v.local_ms(observation(140)), q0().local_ms(observation(140)))
        with self.assertRaisesRegex(ValueError, "horizon"):
            v.local_ms(observation(151))
        with self.assertRaisesRegex(ValueError, "expired"):
            v.exchange_interval(151 * MS)


class EpochIdentityTests(unittest.TestCase):
    def test_descriptors_round_trip_and_reject_noncanonical_values(self):
        q = q0()
        self.assertEqual(qualification_from_payload(qualification_payload(q)), q)
        epoch = ExchangeEpoch(0, q, DIGEST, None)
        self.assertEqual(ExchangeEpoch.from_descriptor(epoch.descriptor()), epoch)
        local = SessionLocalClock(q.anchor, 2000, 50, 10**12)
        self.assertEqual(SessionLocalClock.from_descriptor(local.descriptor()), local)
        for broken in (dict(qualification_payload(q), drift_ppm=True), dict(qualification_payload(q), extra=1),
                       dict(qualification_payload(q), local_drift_ppm=None)):
            with self.subTest(broken=sorted(broken)), self.assertRaises((ValueError, TypeError)):
                ExchangeEpoch.from_descriptor(dict(epoch.descriptor(), qualification=broken))
        with self.assertRaises(ValueError):
            ExchangeEpoch(1, q, DIGEST, None)  # only epoch 0 lacks a predecessor
        with self.assertRaises(ValueError):
            ExchangeEpoch(0, q, DIGEST, DIGEST)
        with self.assertRaises(ValueError):
            ExchangeEpoch(0, q, "not-a-digest", None)

    def test_root_epoch_and_chain_are_deterministic_and_bind_every_field(self):
        q = q0()
        local = SessionLocalClock(q.anchor, 2000, 50, 10**12)
        e0 = ExchangeEpoch(0, q, DIGEST, None)
        root = session_clock_root("s1", local, POLICY, e0)
        self.assertEqual(root, session_clock_root("s1", local, dict(POLICY), e0))
        variants = {session_clock_root("s2", local, POLICY, e0),
                    session_clock_root("s1", replace(local, horizon_monotonic_ns=10**12 + 1), POLICY, e0),
                    session_clock_root("s1", local, dict(POLICY, drift_ppm=101), e0),
                    session_clock_root("s1", local, POLICY, ExchangeEpoch(0, q0(expires_monotonic_ns=299 * MS), DIGEST, None)),
                    session_clock_root("s1", local, POLICY, ExchangeEpoch(0, q, "cd" * 32, None))}
        self.assertEqual(len(variants | {root}), 6)
        id0 = epoch_id("s1", root, e0)
        e1 = ExchangeEpoch(1, q0(sample=ClockSample(1000120, 150 * MS, 1140, 1000140, 160 * MS), anchor=observation(170),
                                 expires_monotonic_ns=600 * MS), DIGEST, id0)
        id1 = epoch_id("s1", root, e1)
        self.assertEqual(len({id0, id1, epoch_id("s2", root, e1), epoch_id("s1", "cd" * 32, e1),
                              epoch_id("s1", root, ExchangeEpoch(1, e1.qualification, DIGEST, "cd" * 32)),
                              epoch_id("s1", root, ExchangeEpoch(2, e1.qualification, DIGEST, id0))}), 6)
        c0 = chain_start(root, id0)
        c1 = chain_step(c0, dict(index=1, epoch_id=id1))
        self.assertEqual(c1, chain_step(c0, {"epoch_id": id1, "index": 1}))  # canonical key order
        self.assertNotEqual(c1, chain_step(c0, dict(index=1, epoch_id=id0)))
        self.assertNotEqual(domain_hash("A", "xy"), domain_hash("A", "x", "y"))  # length-prefixed parts
        self.assertNotEqual(domain_hash("A", 1), domain_hash("B", 1))
        with self.assertRaises(ValueError):
            canonical(float("nan"))

    def test_view_requires_consistent_local_assumptions_and_epoch0_anchor(self):
        q = q0()
        local = SessionLocalClock(q.anchor, 2000, 50, 10**12)
        with self.assertRaises(ValueError):
            EpochQualification(replace(local, local_drift_ppm=51), ExchangeEpoch(0, q, DIGEST, None), DIGEST)
        with self.assertRaises(ValueError):
            EpochQualification(replace(local, anchor=observation(31)), ExchangeEpoch(0, q, DIGEST, None), DIGEST)
        with self.assertRaises(ValueError):
            ExchangeEpoch(0, q0(local_drift_ppm=None), DIGEST, None)


class EpochTypeGateTests(unittest.TestCase):
    common = dict(decision=observation(100), previous_frontier_ms=980, target_frontier_ms=1010, publication_delay_ms=50,
                  completeness_ref="TEST", routing_budget_ms=20, feedback_deadline_monotonic_ns=200 * MS, base_latency=BASE)

    def test_each_clock_admits_exactly_its_own_qualification_type(self):
        with self.assertRaisesRegex(ValueError, "qualified Clock"):
            CycleClock(qualification=view(q0()), **self.common)
        with self.assertRaisesRegex(ValueError, "qualified Clock"):
            EpochCycleClock(qualification=q0(), **self.common)
        clock = EpochCycleClock(qualification=view(q0()), **self.common)
        self.assertNotIsInstance(clock, CycleClock)
        self.assertNotIsInstance(CycleClock(qualification=q0(), **self.common), EpochCycleClock)

    def test_public_feedback_boundary_still_requires_the_legacy_cycle_clock(self):
        clock = EpochCycleClock(qualification=view(q0()), **self.common)
        with self.assertRaisesRegex(ValueError, "requires CycleClock"):
            run_paper_feedback_cycle(paper_exchange=None, target_exchange_ms=1010, local_processed_at_ms=None,
                local_time_guard=None, order_store=None, processed_fill_ids=frozenset(), audit_trail=None,
                accounting_state=None, fee_schedule=None, feedback_clock=clock)
        self.assertIsInstance(ClockQualification, type)


if __name__ == "__main__":
    unittest.main()
