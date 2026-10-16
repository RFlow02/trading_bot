"""Long-run timed requalification: the native G3 timed fixture with checkpoint v4 + V3.

Twins (one session identity) run through the same fixture: v4 must give the same native
outcome and the same evidence rows as v3 (modulo the declared fields), keep the G3
pending-CANCEL continuity, seal a clean halt for a successor that verifies bytes, and
fail closed on injected deadline faults. The frozen FWD_L_SAFETY_V1 validator still
pins checkpoint 3: the v4 plan is a declared storage variant, never a silent bypass.
"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import fresh_session
from recovery.recovery_files.supervised_trial import TrialContractError
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import archived_shape, run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_timed import (SESSION, VARIANTS, compare_twins, outcome, post_checks,
                                                             storage_variant, verify_v4)


class LongRunTimedTests(unittest.TestCase):
    def run_variant(self, tmp, scenario, variant, duration=20):
        version, diagnostics = VARIANTS[variant]
        out = Path(tmp) / f"{scenario}_{variant}"
        with offline_only(), patch.object(fresh_session, "uuid4", return_value=SESSION):
            result = run(out, json.loads(_venue_market()), duration=duration, scenario=scenario,
                         variant=storage_variant(version, diagnostics, {}), verifier=verify_v4 if version == 4 else None)
        return out, result, post_checks(out, json.loads((out / "plan.json").read_bytes()), result)

    def twins(self, tmp, scenario, duration=20):
        left, right = self.run_variant(tmp, scenario, "v3_V3", duration), self.run_variant(tmp, scenario, "v4_V3", duration)
        self.assertEqual(outcome(left[1]), outcome(right[1]))
        comparison = compare_twins(left[0], right[0])
        self.assertEqual(comparison["verdict"], "EQUIVALENT", comparison["undeclared"])
        return right

    def test_v4_churn_and_fills_equal_v3_with_pending_cancel_continuity_and_sealed_restart(self):
        for scenario in ("churn", "fills"):
            with self.subTest(scenario), tempfile.TemporaryDirectory() as tmp:
                _, result, post = self.twins(tmp, scenario)
                self.assertEqual(result["summary"]["stop_reason"], "DRAINED")
                self.assertFalse({k: v for k, v in result["violations"].items() if v})
                self.assertTrue(result["restricted_cycles"])
                self.assertEqual(result["restricted_place_intents"], 0)
                self.assertTrue(result["cancel_age_ms"])
                self.assertEqual(result["checkpoint_versions"], [4])
                self.assertEqual(result["journal_report"]["L1"]["status"], "QUALIFIED_EVIDENCE")
                self.assertEqual(result["journal_report"]["L2"]["status"], "EXACT")
                self.assertEqual(result["journal_report"]["live_vs_replay"], [])
                self.assertEqual(post["L2_streaming"]["status"], "EXACT")
                if result["summary"]["halt"] == "CLEAN":
                    self.assertEqual((post["certificate_version"], post["successor"]), (3, "ACCEPTED"))
                    self.assertEqual(post["offline_verification"]["status"], "VERIFIED")
                else:  # fills keeps inventory: never certified, successor refused
                    self.assertIsNone(post["certificate_version"])
                    self.assertTrue(post["successor"].startswith("REFUSED"))

    def test_injected_deadline_faults_fail_closed_exactly_as_v3(self):
        for scenario, key in (("route_fault", "synthetic_D_to_route_ms"), ("feedback_fault", "synthetic_D_to_feedback_ms"),
                              ("completion_fault", "synthetic_D_to_completion_ms")):
            with self.subTest(scenario), tempfile.TemporaryDirectory() as tmp:
                _, result, post = self.twins(tmp, scenario, duration=1800)
                self.assertEqual(result["summary"]["stop_reason"], "CYCLE_FAILED")
                self.assertEqual(result["violations"][key], [5])
                self.assertTrue(post["quarantine"])
                self.assertTrue(post["successor"].startswith("REFUSED"))

    def test_progressive_verification_in_the_timed_fixture_certifies_the_same_halt(self):
        from recovery.recovery_files.streaming_replay import StreamingVerifier
        certificates, replayed = {}, {}
        original = StreamingVerifier.advance
        for progressive in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                counted = []

                def advance(verifier, max_records=None):
                    processed = original(verifier, max_records)
                    counted.append(processed)
                    return processed
                out = Path(tmp) / "churn"
                with offline_only(), patch.object(fresh_session, "uuid4", return_value=SESSION):
                    with patch.object(StreamingVerifier, "advance", advance):
                        result = run(out, json.loads(_venue_market()), duration=20, scenario="churn",
                                     variant=storage_variant(4, "V3", {}), verifier=verify_v4, progressive=progressive)
                self.assertEqual((result["summary"]["stop_reason"], result["summary"]["halt"]), ("DRAINED", "CLEAN"))
                self.assertFalse({k: v for k, v in result["violations"].items() if v})
                self.assertEqual(all("verification_ms" in row for row in result["rows"][:-1]), progressive)
                directory = next((out / "recovery").glob("session-*"))
                certificates[progressive] = json.loads((directory / "clean_halt.json").read_text(encoding="utf-8"))
                replayed[progressive] = counted[0] if not progressive else counted[-2]  # the halt's own advance
        self.assertEqual(certificates[False], certificates[True])
        self.assertGreater(replayed[False], 80)  # full halt: the whole journal (23 cycles)
        self.assertLessEqual(replayed[True], 4)  # progressive halt: at most the last cycle's records

    def test_storage_variant_is_declared_and_the_frozen_profile_still_pins_v3(self):
        plan, _ = build_plan(archived_shape(), json.loads(_venue_market()), duration_s=20)
        record = {}
        changed = storage_variant(4, "V3", record)(plan)
        self.assertEqual({item["path"] for item in record["diff"]},
                         {"owner_inputs.checkpoint_version", "owner_inputs.execution_diagnostics"})
        self.assertEqual(record["frozen_profile_validator"],
                         "REFUSED: frozen FWD owner configuration differs: checkpoint_version")
        self.assertEqual({k: v for k, v in changed.items() if k != "owner_inputs"},
                         {k: v for k, v in plan.items() if k != "owner_inputs"})
        with self.assertRaises(TrialContractError):  # v4 without V3 stays refused by the runner checks
            storage_variant(4, "V2", {})(plan)


if __name__ == "__main__":
    unittest.main()
