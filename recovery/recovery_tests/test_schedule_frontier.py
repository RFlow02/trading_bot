"""D1.4B-7 Gate B: calendars against the native timed session (deterministic replay, real WAL).

A stall longer than one cadence leaves a permanent frontier lag when max_step equals
the cadence; with an absolute calendar and max_step 250 the lag returns to zero.
Invariants hold for every calendar; deadline violations stay fail-closed.
"""
import tempfile
import unittest
from pathlib import Path

from recovery.recovery_benchmarks.benchmark_schedule import scheduled_run


class ScheduleFrontierTests(unittest.TestCase):
    def run_case(self, calendar, step, scenario, **options):
        temporary = tempfile.TemporaryDirectory(prefix="stark-d14b7-schedule-")
        self.addCleanup(temporary.cleanup)
        return scheduled_run(Path(temporary.name) / "trial", calendar=calendar, cadence=200, max_step=step,
                             scenario_name=scenario, **options)

    def assert_invariants(self, run):
        self.assertTrue(all(value in (True, None) for value in run["invariants"].values()), run["invariants"])

    def test_absolute_calendar_with_catch_up_recovers_a_long_stall(self):
        chosen = self.run_case("ABSOLUTE", 250, "stall_over_cadence")
        self.assert_invariants(chosen)
        self.assertEqual((chosen["stop"], chosen["final_lag_ms"]), ("DRAINED", 0))
        self.assertGreaterEqual(chosen["max_lag_ms"], 350)
        self.assertTrue(chosen["halt"].startswith("HALT_NOT_CLEAN"))  # the fixture fill leaves 0.3 ETH
        self.assertEqual(chosen["cycles"][-1]["base_quantity"], "0.3")
        baseline = self.run_case("ABSOLUTE", 200, "stall_over_cadence")
        self.assert_invariants(baseline)
        self.assertEqual(baseline["stop"], "CYCLE_FAILED")
        self.assertGreaterEqual(baseline["final_lag_ms"], 400)
        self.assertIn("CANCEL_PENDING_TIMEOUT", baseline["cycles"][-1]["error"])

    def test_relative_calendar_accumulates_lag_that_absolute_bounds(self):
        relative = self.run_case("RELATIVE", 200, "small_persistent_jitter", fill=False)
        absolute = self.run_case("ABSOLUTE", 200, "small_persistent_jitter", fill=False)
        for run in (relative, absolute):
            self.assert_invariants(run)
            self.assertEqual((run["stop"], run["halt"]), ("DRAINED", "CLEAN"))
        self.assertGreater(relative["final_lag_ms"], 3 * absolute["final_lag_ms"])

    def test_commit_beyond_budget_fails_closed_for_the_chosen_calendar(self):
        run = self.run_case("ABSOLUTE", 250, "extreme_commit")
        self.assertEqual((run["stop"], run["halt"]), ("CYCLE_FAILED", "QUARANTINED"))
        self.assertIn("cycle timing budget exceeded", run["cycles"][-1]["error"])


if __name__ == "__main__":
    unittest.main()
