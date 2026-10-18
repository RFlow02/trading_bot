"""Pre-registered decision rule and metric extraction, offline (synthetic fixture, never market data)."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from research import market_data_calibration_analysis as analysis
from research import temporal_sampling_diagnostic as readout
from research.temporal_observability_fixture import run_fixture

PLAN = dict(markout_tolerance_ms=250, blocks=dict(b1=[["A1", "A"], ["C1", "C"]], b2=[["C2", "C"], ["A2", "A"]]),
            resource_budget_per_window=dict(peak_working_set_bytes=1 << 30, evidence_bytes=64 << 20,
                                            process_cpu_fraction_of_wall=.5))


def metrics(lag, gap, info, distinct=1.0, peak=100 << 20, cpu=1.0, wall=180.0):
    return dict(pooled_markout={"1.0": dict(lag_p95_ms=lag)}, record_wall_gap_p95_s=gap,
                new_watch_return_records_per_second=info, distinct_snapshots_per_second=distinct,
                runner_peak_working_set=peak, runner_cpu_seconds=cpu, runner_wall_seconds=wall, evidence_bytes=1)


def windows(a, c, labels=(("A1", "C1"), ("A2", "C2"))):
    out = []
    for (la, lc), ma, mc in zip(labels, a, c):
        out += [dict(label=la, config="A", qualified=True, metrics=ma), dict(label=lc, config="C", qualified=True, metrics=mc)]
    return out


class DecisionTests(unittest.TestCase):
    def test_c_recommended_only_when_every_criterion_agrees_in_every_block(self):
        a, c = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0)
        self.assertEqual(analysis.decide(windows([a, a], [c, c]), PLAN)["verdict"], "C_RECOMMENDED_UNDER_PROTOCOL")

    def test_inconsistent_sign_is_not_demonstrated(self):
        a, good, bad = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0), metrics(260, .3, 3.0)
        decision = analysis.decide(windows([a, a], [good, bad]), PLAN)
        self.assertEqual(decision["verdict"], "NOT_DEMONSTRATED")
        self.assertFalse(decision["blocks"]["b2"]["criteria"]["c1_markout_lag_p95_lower"])

    def test_cost_or_reliability_failures_block_a_recommendation(self):
        a, c = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0, cpu=100.0)
        self.assertEqual(analysis.decide(windows([a, a], [c, c]), PLAN)["verdict"], "NOT_DEMONSTRATED")
        a, c = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0)
        rows = windows([a, a], [c, c]) + [dict(label="C9", config="C", qualified=False)]
        plan = copy.deepcopy(PLAN)
        plan["blocks"]["b1"].append(["C9", "C"])
        self.assertFalse(analysis.decide(rows, plan)["blocks"]["b1"]["criteria"]["c4_reliability_not_worse"])

    def test_missing_measure_or_too_few_blocks_is_insufficient(self):
        a, c = metrics(220, 1.0, 1.5), metrics(None, .3, 3.0)
        self.assertEqual(analysis.decide(windows([a, a], [c, c]), PLAN)["verdict"], "INSUFFICIENT_EVIDENCE")
        a, c = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0)
        rows = windows([a], [c])  # only block b1 comparable
        decision = analysis.decide(rows, PLAN)
        self.assertEqual(decision["verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(decision["blocks"]["b2"]["status"], "NOT_COMPARABLE")

    def test_unqualified_windows_never_enter_the_comparison(self):
        a, c = metrics(220, 1.0, 1.5), metrics(150, .3, 3.0)
        rows = windows([a, a], [c, c])
        rows[1] = dict(rows[1], qualified=False)  # C1 not qualified: block b1 has no C
        self.assertEqual(analysis.decide(rows, PLAN)["blocks"]["b1"]["status"], "NOT_COMPARABLE")


class MetricsTests(unittest.IsolatedAsyncioTestCase):
    async def test_metrics_come_from_the_verified_readout_and_acquisition(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "01_A1"
            sidecar = directory / "session.json.attempts"
            report = await run_fixture(sidecar)
            raw = json.dumps(report, allow_nan=False).encode()
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "session.json").write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            self.assertEqual(readout.main(["--input", str(directory / "session.json"), "--telemetry-dir", str(sidecar),
                                           "--output", str(directory / "readout"), "--expected-input-sha256", digest]), 0)
            row = dict(label="A1", acquisition_sha256=digest, evidence_bytes=1,
                       runner=dict(wall_seconds=30.0, cpu_seconds=1.0, peak_working_set=1))
            plan = dict(markout_tolerance_ms=250)
            first_symbol = json.loads((directory / "readout" / "temporal.json").read_bytes())["pairs"][0]
            m = analysis.window_metrics(directory, row, plan)
            self.assertEqual(m["accepted"], first_symbol["observation"]["outcomes"].get("ACCEPTED", 0))
            self.assertEqual(m["attempts"], first_symbol["observation"]["attempt_rows"])
            self.assertEqual(m["final_drift_ms"], first_symbol["observation"]["final_cumulative_wake_delay_ms"])
            self.assertIn("1.0", m["pooled_markout"])
            with self.assertRaises(ValueError):
                analysis.window_metrics(directory, dict(row, acquisition_sha256="0" * 64), plan)


if __name__ == "__main__":
    unittest.main()
