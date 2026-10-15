"""Long forecasts are exactly the same native geometry as the short contract."""
from dataclasses import replace
import unittest
from types import SimpleNamespace

from integration.integration_files.timing_envelope import timing_envelope, session_timing_envelope
from integration.integration_tests.test_causal_clock import BASE, MS, observation
from integration.integration_tests.test_trial_timing import qualification
from recovery.recovery_files.supervised_trial import SupervisedTrial,TrialTiming
from recovery.recovery_tests.test_supervised_trial import timing


class FwdForecastTests(unittest.TestCase):
    def arguments(self, cycles):
        return dict(start=observation(400), publication_delay_ms=1000, routing_budget_ms=20,
            feedback_budget_ms=100, max_step_ms=1250, cadence_ms=1000, cycles=cycles,
            latency=BASE, margin_ms=1100)

    def test_every_short_forecast_is_byte_identical(self):
        for count in (1, 2, 10, 24, 99, 100):
            q = replace(qualification(), expires_monotonic_ns=4_000_000*MS)
            self.assertEqual(timing_envelope(q, **self.arguments(count)), session_timing_envelope(q, **self.arguments(count)))

    def test_101_and_1800_and_late_deadlines(self):
        q = replace(qualification(), expires_monotonic_ns=4_000_000*MS, drift_ppm=1000)
        for count in (101, 1800):
            result = session_timing_envelope(q, **self.arguments(count))
            self.assertEqual(len(result['rows']), count)
            for index, row in enumerate(result['rows']):
                for name, latency in (('ack', 'effective_place_ack_ms'), ('cancel', 'effective_cancel_ms')):
                    effect = row['previous_frontier_ms'] + row[latency]
                    expected = next((r['cycle'] for r in result['rows'][index+1:] if r['target_frontier_ms'] >= effect), None)
                    self.assertEqual(None if row[name] is None else row[name]['observed_cycle'], expected)
        long = session_timing_envelope(q, **self.arguments(1800))
        short = session_timing_envelope(q, **self.arguments(100))
        self.assertGreater(long['pending_new_deadline_candidate_ms'], short['pending_new_deadline_candidate_ms'])

    def test_invalid_clock_and_resource_bound_remain_fail_closed(self):
        with self.assertRaises(ValueError):
            session_timing_envelope(qualification(), **self.arguments(1800))
        for count in (0, True, 100001):
            with self.assertRaises(ValueError):
                session_timing_envelope(qualification(), **self.arguments(count))

    def test_native_preflight_101_1800_and_end_of_session_violation(self):
        q=replace(qualification(),expires_monotonic_ns=4_000_000*MS,drift_ppm=1000)
        decision=observation(400)
        frontier=q.exchange_interval(decision.monotonic_before_ns)[0]-1000
        for count in (101,1800):
            declared=replace(timing(),cadence_ms=1000,max_step_ms=1250,opening_cycles=count,max_trial_cycles=count+20,
                             pending_new_timeout_ms=3100,cancel_pending_timeout_ms=3100)
            trial=SimpleNamespace(q=q,timing=declared,latency=BASE,
                owner=SimpleNamespace(session_snapshot=SimpleNamespace(paper_time_ms=frontier)))
            result=SupervisedTrial.timing_forecast(trial,decision)
            self.assertIn('sufficient',result)
            self.assertIn('last_opening_round_trip_cycle',result)
            if count==1800:
                self.assertFalse(result['sufficient'])
                self.assertGreater(result['cancel_pending_candidate_ms'],declared.cancel_pending_timeout_ms)
