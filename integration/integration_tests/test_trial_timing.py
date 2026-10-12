"""D1.4B-5: statistical budget rule and opening plan from the native envelope."""
import math
import unittest

from integration.integration_files.causal_clock import ClockQualification
from integration.integration_files.timing_envelope import (
    commit_tail_budget, derive_budget, exceedance_upper_bound, opening_plan, timing_envelope,
)
from integration.integration_tests.test_causal_clock import BASE, MS, observation
from replay.replay_files.raw_market_models import ClockSample


def qualification():
    return ClockQualification(ClockSample(999980, 10 * MS, 2000, 1000280, 310 * MS), observation(330), 100000 * MS,
                              1, 50, 100, 0, 'SYNTHETIC_300MS_RTT_TEST_ONLY')


def envelope(cadence, feedback=100, cycles=24):
    return timing_envelope(qualification(), start=observation(400), publication_delay_ms=1000, routing_budget_ms=20,
        feedback_budget_ms=feedback, max_step_ms=200, cadence_ms=cadence, cycles=cycles, latency=BASE,
        margin_ms=cadence + feedback)


class TrialTimingTests(unittest.TestCase):
    def test_clopper_pearson_bound_matches_the_zero_failure_closed_form(self):
        for samples in (100, 1500, 7000):
            self.assertAlmostEqual(exceedance_upper_bound(0, samples, .95), 1 - .05 ** (1 / samples), places=9)
        self.assertEqual(exceedance_upper_bound(5, 5, .95), 1.0)
        self.assertGreater(exceedance_upper_bound(1, 1500, .95), exceedance_upper_bound(0, 1500, .95))
        with self.assertRaises(ValueError):
            exceedance_upper_bound(2, 1, .95)

    def test_budget_is_the_smallest_value_meeting_the_trial_stop_target(self):
        rows = [10.2] * 1490 + [55.0] * 9 + [140.3]
        result = derive_budget(rows, cycles_per_trial=25, max_trial_stop_probability=.05)
        self.assertEqual(result['budget_ms'], 141)  # any lower budget leaves exceedances the bound rejects
        self.assertEqual(result['exceedances'], 0)
        self.assertLessEqual(result['trial_stop_upper_bound'], .05)
        short = derive_budget([10.0] * 100, cycles_per_trial=25, max_trial_stop_probability=.05)
        self.assertIsNone(short['budget_ms'])
        per_cycle = 1 - .95 ** (1 / 25)
        self.assertEqual(short['required_zero_failure_samples'], math.ceil(math.log(.05) / math.log(1 - per_cycle)))

    def test_commit_tail_budget_scales_with_commits_and_rejects_heavy_tails(self):
        commits = [6.0] * 12396 + [190.0, 209.0, 218.0, 1574.0]
        result = commit_tail_budget(commits, commits_per_cycle=4, cycles_per_trial=30, cpu_ms=36.1,
                                    max_trial_stop_probability=.05)
        self.assertEqual(result['commits_per_trial'], 120)
        # 120 COMMITs need p_u <= 4.27e-4: only one exceedance (1574) out of 12400 is admissible.
        self.assertEqual((result['commit_threshold_ms'], result['exceedances']), (218, 1))
        self.assertLessEqual(result['trial_stop_upper_bound'], .05)
        self.assertEqual(result['budget_ms'], 37 + result['commit_threshold_ms'])
        fewer = commit_tail_budget(commits, commits_per_cycle=2, cycles_per_trial=30, cpu_ms=36.1,
                                   max_trial_stop_probability=.05)
        self.assertLessEqual(fewer['commit_threshold_ms'], result['commit_threshold_ms'])
        impossible = commit_tail_budget([6.0] * 50, commits_per_cycle=4, cycles_per_trial=30, cpu_ms=10,
                                        max_trial_stop_probability=.05)
        self.assertIsNone(impossible['budget_ms'])

    def test_opening_plan_reproduces_the_native_forecast_and_grows_with_feedback_budget(self):
        self.assertEqual(opening_plan(envelope(200))['max_opening_cycles'], 7)
        self.assertEqual(opening_plan(envelope(225))['max_opening_cycles'], 4)
        slow = envelope(225, feedback=200)
        self.assertGreater(slow['cancel_pending_deadline_candidate_ms'], envelope(225)['cancel_pending_deadline_candidate_ms'])
        plan = opening_plan(envelope(200))
        self.assertLessEqual(plan['forecast_cycles_total'], 24)


if __name__ == '__main__':
    unittest.main()


class OwnedFrontierForecastTests(unittest.TestCase):
    """D1.4B-8: the forecast must start from the OWNED Paper frontier, not from a fresh cutoff."""

    def owned(self, lag_ms, **changes):
        q = qualification()
        start = observation(2400)
        cutoff = q.exchange_interval(start.monotonic_before_ns)[0] - 1000
        values = dict(start=start, publication_delay_ms=1000, routing_budget_ms=65, feedback_budget_ms=120, max_step_ms=250,
                      cadence_ms=200, cycles=50, latency=BASE, margin_ms=320, initial_frontier_ms=cutoff - lag_ms)
        return timing_envelope(q, **(values | changes))

    def test_defaults_are_unchanged(self):
        q = qualification()
        base = dict(start=observation(400), publication_delay_ms=1000, routing_budget_ms=20, feedback_budget_ms=100,
                    max_step_ms=200, cadence_ms=200, cycles=24, latency=BASE, margin_ms=300)
        cutoff = q.exchange_interval(400 * MS)[0] - 1000
        self.assertEqual(timing_envelope(q, **base),
                         timing_envelope(q, **base, initial_frontier_ms=cutoff, first_decision_delay_ms=200))

    def test_frontier_lag_raises_compensation_and_visibility_ages(self):
        ages = {}
        for lag in (0, 200, 400, 600, 800, 1000, 1200):
            env = self.owned(lag)
            ages[lag] = env['rows'][0]['ack']['decision_age_ms']
            self.assertEqual(env['rows'][0]['previous_frontier_ms'] + lag,
                             qualification().exchange_interval(2400 * MS)[0] - 1000)
        self.assertEqual(ages[0], 1600)
        self.assertGreater(ages[1200], ages[0])
        self.assertEqual(sorted(ages.values()), list(ages.values()))  # monotone in the owned lag
        self.assertGreater(self.owned(1200)['pending_new_deadline_candidate_ms'], 1920)
        self.assertLessEqual(self.owned(200)['pending_new_deadline_candidate_ms'], 1920)

    def test_first_decision_delay_and_invalid_frontiers(self):
        self.assertEqual(self.owned(400, first_decision_delay_ms=0)['rows'][0]['decision_monotonic_ns'], 2400 * MS)
        self.assertEqual(self.owned(400)['rows'][0]['decision_monotonic_ns'], 2600 * MS)
        for bad in (dict(initial_frontier_ms=10 ** 12), dict(initial_frontier_ms=-1), dict(initial_frontier_ms=1.5),
                    dict(first_decision_delay_ms=-1)):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.owned(0, **bad)
