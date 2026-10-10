"""Adversarial Clock contract tests; no live feed or frozen implementation patch."""
from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
import math
import unittest

from integration.integration_files.causal_clock import ClockQualification, CycleClock
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig
from replay.replay_files.raw_market_models import ClockSample


MS = 1_000_000
BASE = PaperLatencyConfig(40, 70, 30, 60)


def observation(ms, *, width_ns=0):
    return ReceiveClock((1_000_000 + ms - 30) * MS, ms * MS, ms * MS + width_ns)


def qualification(**changes):
    values = dict(sample=ClockSample(999980, 10*MS, 1000, 1000000, 30*MS),
        anchor=observation(30), expires_monotonic_ns=300*MS, quantization_ms=1,
        server_event_skew_ms=5, drift_ppm=100, wall_monotonic_tolerance_ns=0,
        qualification_ref="TEST_ONLY_EXPLICIT_CONDITIONAL_PROFILE")
    return ClockQualification(**(values | changes))


def timing(*observations, **changes):
    values = dict(qualification=qualification(), decision=observation(100),
        previous_frontier_ms=980, target_frontier_ms=1010, publication_delay_ms=50,
        completeness_ref="TEST_ONLY_NO_FEED_CERTIFICATION", routing_budget_ms=20,
        feedback_deadline_monotonic_ns=200*MS, base_latency=BASE,
        clock_sampler=iter(observations).__next__)
    return CycleClock(**(values | changes))


class CausalClockTests(unittest.TestCase):
    def test_outward_bounds_use_request_bracket_and_explicit_assumptions(self):
        q = qualification()
        for at in (30*MS, 100*MS+1, 120*MS, 300*MS):
            with self.subTest(at=at):
                lower = 994 + Fraction(999900*(at-30*MS), MS*MS)
                upper = 1006 + Fraction(1000100*(at-10*MS), MS*MS)
                self.assertEqual(q.exchange_interval(at), (math.floor(lower), math.ceil(upper)))
        with self.assertRaises(FrozenInstanceError):
            q.server_event_skew_ms = 0

    def test_unavailable_expired_or_malformed_qualification_has_no_fallback(self):
        for changes in (dict(sample=None), dict(server_event_skew_ms=None),
                        dict(drift_ppm=True), dict(drift_ppm=MS),
                        dict(qualification_ref=""), dict(expires_monotonic_ns=20*MS),
                        dict(sample=ClockSample(1000001,10*MS,1000,1000000,30*MS))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                qualification(**changes)
        for at in (30*MS-1, 300*MS+1):
            with self.subTest(at=at), self.assertRaises(ValueError):
                qualification().exchange_interval(at)
        with self.assertRaises(ValueError):
            timing(qualification=None)

    def test_happy_path_distinct_domains_and_feedback_deadline_separate_from_routing(self):
        clock = timing(observation(110), observation(120), observation(130), observation(190))
        self.assertEqual(clock.decision_local_ms, 1000070)
        self.assertEqual(clock.compensation_ms, 137)
        self.assertEqual(clock.effective_latency, PaperLatencyConfig(177,207,167,197))
        self.assertEqual(clock.effective_latency, clock.effective_latency)
        clock.bind_cycle(1000070,980,1010,clock.effective_latency)
        self.assertEqual(clock.require_paper_event(1005, observation(80), observation(95)), "ADMIT")
        guard = LocalTimeGuard()
        guard.accept(clock.decision_local_ms)
        clock.pre_route(); clock.pre_advance(980,1010)
        self.assertEqual(clock.route_end, observation(120))
        observed = clock.observe_feedback()
        self.assertEqual(observed,1000100)
        self.assertNotEqual(observed,1010)
        self.assertNotEqual(observed,1000170)  # deadline is not the observation
        guard.accept(observed)
        self.assertEqual(clock.check_completion(),observation(190))
        self.assertEqual(clock.feedback_observation,observation(130))

    def test_receive_and_effective_availability_are_distinct_and_no_lookahead(self):
        for receive, available in ((observation(80),observation(101)),
                                    (observation(99),observation(100,width_ns=1)),
                                    (observation(95),observation(90)),
                                    (replace(observation(80),wall_ns=observation(80).wall_ns+100*MS),
                                     replace(observation(90),wall_ns=observation(90).wall_ns+100*MS))):
            with self.subTest(receive=receive,available=available):
                clock=timing()
                original=(clock.compensation_ms,clock.effective_latency)
                with self.assertRaises(ValueError):
                    clock.require_available(receive,available)
                self.assertEqual((clock.compensation_ms,clock.effective_latency),original)
                with self.assertRaisesRegex(ValueError,"already invalidated"):
                    clock.pre_route()

    def test_late_events_and_closed_frontier_are_fail_closed(self):
        for timestamp in (979,980):
            with self.subTest(timestamp=timestamp):
                clock=timing()
                with self.assertRaisesRegex(ValueError,"LATE"):
                    clock.require_paper_event(timestamp,observation(80),observation(90))
                with self.assertRaisesRegex(ValueError,"already invalidated"):
                    clock.pre_route()
        with self.assertRaisesRegex(ValueError,"invalid exchange event timestamp"):
            timing().require_paper_event(True,observation(80),observation(90))
        for target in (979,980,1015):
            with self.subTest(target=target),self.assertRaises(ValueError):
                timing(target_frontier_ms=target)
        clock=timing(observation(110),observation(115))
        clock.pre_route()
        with self.assertRaisesRegex(ValueError,"frontier differs"):
            clock.pre_advance(1010,1010)  # already processed target cannot reopen

    def test_future_event_defers_during_normal_cycle_and_admits_only_at_later_frontier(self):
        clock=timing(observation(110),observation(120),observation(130),observation(190))
        for timestamp in (981,1010):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(clock.require_paper_event(timestamp,observation(80),observation(90)),
                                 "ADMIT")
        original=(clock.compensation_ms,clock.effective_latency)
        for receive,available in ((observation(80),observation(90)),
                                   (observation(105),observation(106))):
            with self.subTest(available=available):
                self.assertEqual(clock.require_paper_event(1011,receive,available),"DEFER")
        self.assertEqual((clock.compensation_ms,clock.effective_latency),original)
        clock.pre_route();clock.pre_advance(980,1010)
        self.assertEqual(clock.observe_feedback(),1000100)
        self.assertEqual(clock.check_completion(),observation(190))
        later=timing(decision=observation(200),previous_frontier_ms=1010,target_frontier_ms=1020,
                     feedback_deadline_monotonic_ns=300*MS)
        self.assertEqual(later.require_paper_event(1011,observation(105),observation(106)),"ADMIT")
        self.assertEqual(clock.require_paper_event(1011,observation(105),observation(106)),"DEFER")

    def test_unavailable_event_defers_without_backdating_and_becomes_late_after_closure(self):
        for available in (observation(101),observation(100,width_ns=1)):
            with self.subTest(available=available):
                clock=timing(observation(110))
                self.assertEqual(clock.require_paper_event(1005,observation(95),available),"DEFER")
                clock.pre_route()
                self.assertEqual(clock.require_paper_event(1005,observation(95),available),"DEFER")
                later=timing(decision=observation(110))  # same frontier still open
                self.assertEqual(later.require_paper_event(1005,observation(95),available),"ADMIT")
                closed=timing(decision=observation(110),previous_frontier_ms=1010,target_frontier_ms=1020)
                with self.assertRaisesRegex(ValueError,"LATE"):
                    closed.require_paper_event(1005,observation(95),available)
                with self.assertRaisesRegex(ValueError,"already invalidated"):
                    closed.pre_route()
        closed=timing(previous_frontier_ms=1005)
        with self.assertRaisesRegex(ValueError,"LATE"):
            closed.require_paper_event(1005,observation(105),observation(106))
        for receive,available in ((observation(106),observation(105)),
            (observation(105),replace(observation(106),wall_ns=observation(106).wall_ns+MS)),
            (replace(observation(105),wall_ns=observation(105).wall_ns+MS),
             replace(observation(106),wall_ns=observation(106).wall_ns+MS))):
            with self.subTest(receive=receive,available=available):
                clock=timing()
                with self.assertRaisesRegex(ValueError,"regression|disagrees"):
                    clock.require_paper_event(1011,receive,available)
                with self.assertRaisesRegex(ValueError,"already invalidated"):
                    clock.pre_route()

    def test_observed_wall_differs_from_anchor_projection_with_nonzero_tolerance(self):
        shifted=lambda ms: replace(observation(ms),wall_ns=observation(ms).wall_ns+2*MS)
        clock=timing(*(shifted(ms) for ms in (110,120,130,190)),decision=shifted(100),
                     qualification=qualification(wall_monotonic_tolerance_ns=2*MS))
        self.assertEqual(clock.decision_local_ms,1000070)
        self.assertEqual(shifted(100).wall_ms,1000072)
        guard=LocalTimeGuard();guard.accept(clock.decision_local_ms)
        clock.pre_route();clock.pre_advance(980,1010)
        projected=clock.observe_feedback()
        self.assertEqual(projected,1000100)
        self.assertEqual(clock.feedback_observation.wall_ms,1000102)
        guard.accept(projected)
        self.assertEqual(clock.check_completion(),shifted(190))

    def test_routing_and_feedback_deadlines_allow_equality_but_reject_reversed_order(self):
        for feedback_at in (120,200):
            with self.subTest(feedback_at=feedback_at):
                clock=timing(observation(120),observation(120),observation(feedback_at),
                             observation(feedback_at),feedback_deadline_monotonic_ns=feedback_at*MS)
                clock.pre_route();clock.pre_advance(980,1010)
                self.assertEqual(clock.observe_feedback(),observation(feedback_at).wall_ms)
                self.assertEqual(clock.check_completion(),observation(feedback_at))
        with self.assertRaisesRegex(ValueError,"invalid routing or feedback deadline"):
            timing(feedback_deadline_monotonic_ns=120*MS-1)

    def test_pre_advance_without_pre_route_is_terminal_before_sampling(self):
        samples=iter((observation(110),))
        clock=timing(clock_sampler=samples.__next__)
        with self.assertRaisesRegex(ValueError,"routing evidence"):
            clock.pre_advance(980,1010)
        self.assertEqual(next(samples),observation(110))
        self.assertIsNone(clock.route_end)
        with self.assertRaisesRegex(ValueError,"already invalidated"):
            clock.pre_route()

    def test_completion_before_feedback_observation_is_terminal_before_sampling(self):
        samples=iter((observation(110),observation(120),observation(130)))
        clock=timing(clock_sampler=samples.__next__)
        clock.pre_route();clock.pre_advance(980,1010)
        with self.assertRaisesRegex(ValueError,"feedback has not been observed"):
            clock.check_completion()
        self.assertEqual(next(samples),observation(130))
        self.assertIsNone(clock.feedback_observation)
        with self.assertRaisesRegex(ValueError,"already invalidated"):
            clock.observe_feedback()

    def test_wall_and_monotonic_regressions_and_disagreement_are_rejected(self):
        changes=(observation(99),replace(observation(110),wall_ns=observation(100).wall_ns-1),
                 replace(observation(110),wall_ns=observation(110).wall_ns+MS))
        for bad in changes:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,"regression|disagreement"):
                timing(bad).pre_route()

    def test_budget_uses_monotonic_bracket_end_and_sampler_error_propagates(self):
        for at in (observation(120,width_ns=1),observation(121)):
            with self.subTest(at=at):
                clock=timing(observation(110),at)
                clock.pre_route()
                with self.assertRaisesRegex(ValueError,"budget exceeded"):
                    clock.pre_advance(980,1010)
                self.assertIsNone(clock.feedback_observation)
        sentinel=RuntimeError("CLOCK_SAMPLER_FAILED")
        def broken(): raise sentinel
        clock=timing(clock_sampler=broken)
        with self.assertRaises(RuntimeError) as caught: clock.pre_route()
        self.assertIs(caught.exception,sentinel)
        with self.assertRaisesRegex(ValueError,"already invalidated"): clock.pre_route()

    def test_execution_binding_rejects_other_cycle_and_double_compensation(self):
        for args in ((1000071,980,1010,PaperLatencyConfig(177,207,167,197)),
                     (1000070,981,1010,PaperLatencyConfig(177,207,167,197)),
                     (1000070,980,1010,BASE),
                     (1000070,980,1010,PaperLatencyConfig(314,344,304,334))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                timing().bind_cycle(*args)

    def test_feedback_observation_and_completion_deadlines_preserve_evidence(self):
        clock=timing(observation(110),observation(115),observation(130),observation(201))
        clock.pre_route();clock.pre_advance(980,1010)
        observed=clock.observe_feedback()
        with self.assertRaisesRegex(ValueError,"budget exceeded"): clock.check_completion()
        self.assertEqual(observed,1000100)
        self.assertEqual(clock.feedback_observation,observation(130))
        late=timing(observation(110),observation(115),observation(201))
        late.pre_route();late.pre_advance(980,1010)
        with self.assertRaisesRegex(ValueError,"budget exceeded"): late.observe_feedback()
        self.assertIsNone(late.feedback_observation)


if __name__ == "__main__":
    unittest.main()
