"""FWD_L_SAFETY_V2: the frozen FWD_L_SAFETY_V1 plus long-run storage (checkpoint v4 + diagnostics V3).

V2 differs from V1 only by its name and the two storage keys; Risk, economics, timing,
Health, G3 and every other owner input are V1's, checked by the same validator code.
V1 stays frozen: byte-identical plans and the same refusals (including checkpoint 4).
"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import fresh_session
from recovery.recovery_files.supervised_trial import TrialContractError
from research import run_mexc_supervised_paper as runner
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import PROFILE, PROFILE_V2, canonical_diff, validate_profile
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import archived_shape, run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_timed import SESSION, compare_twins, outcome, post_checks, storage_variant, verify_v4


def plans(duration=20):
    market = json.loads(_venue_market())
    return (build_plan(archived_shape(), market, duration_s=duration),
            build_plan(archived_shape(), market, duration_s=duration, profile=PROFILE_V2))


class FwdSafetyV2Tests(unittest.TestCase):
    def setUp(self):
        (self.v1, self.d1), (self.v2, self.d2) = plans()

    def test_v2_differs_from_v1_only_by_name_and_the_two_storage_keys(self):
        self.assertEqual({item["path"] for item in canonical_diff(self.v1, self.v2)},
                         {"owner_inputs.safety_profile", "owner_inputs.checkpoint_version", "owner_inputs.execution_diagnostics"})
        self.assertEqual((self.v2["owner_inputs"]["checkpoint_version"], self.v2["owner_inputs"]["execution_diagnostics"]),
                         (4, "V3"))
        self.assertEqual(validate_profile(self.v2), validate_profile(self.v1))  # the same five Risk leaves
        self.assertEqual({k: v for k, v in self.d2.items() if k != "profile"}, {k: v for k, v in self.d1.items() if k != "profile"})
        self.assertEqual((self.d1["profile"], self.d2["profile"]), (PROFILE, PROFILE_V2))
        self.assertEqual(runner.validate_paper_plan(self.v2), runner.validate_paper_plan(self.v1))

    def test_v2_refuses_any_other_storage_or_economic_change(self):
        for key, value in (("checkpoint_version", 3), ("checkpoint_version", "4"), ("checkpoint_version", True),
                           ("execution_diagnostics", "V2"), ("execution_diagnostics", "v3"), ("execution_diagnostics", None),
                           ("incremental_recovery", False), ("quote_quantity", "999"), ("safety_profile", "FWD_L_SAFETY_V3")):
            other = deepcopy(self.v2)
            other["owner_inputs"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises((ValueError, TrialContractError)):
                runner.validate_paper_plan(other)
        other = deepcopy(self.v2)
        del other["owner_inputs"]["execution_diagnostics"]
        with self.assertRaises((ValueError, TrialContractError)):
            runner.validate_paper_plan(other)
        for name, rule in self.v2["risk_config"].items():
            if isinstance(rule, dict) and "enabled" in rule:
                other = deepcopy(self.v2)
                other["risk_config"][name]["enabled"] = not rule["enabled"]
                with self.subTest(rule=name), self.assertRaises(ValueError):
                    runner.validate_paper_plan(other)

    def test_v1_stays_frozen(self):
        for duration in (20, 1800):
            (v1, _), _ = plans(duration)
            self.assertEqual(v1["owner_inputs"]["checkpoint_version"], 3)
            self.assertNotIn("execution_diagnostics", v1["owner_inputs"])
        other = deepcopy(self.v1)
        other["owner_inputs"].update(checkpoint_version=4, execution_diagnostics="V3")
        with self.assertRaisesRegex(ValueError, "frozen FWD owner configuration differs: checkpoint_version"):
            validate_profile(other)
        with self.assertRaises(ValueError):
            build_plan(archived_shape(), json.loads(_venue_market()), profile="FWD_L_SAFETY_V3")

    def run_plan(self, tmp, scenario, name, *, profile, variant=None, duration=20):
        out = Path(tmp) / name
        with offline_only(), patch.object(fresh_session, "uuid4", return_value=SESSION):
            result = run(out, json.loads(_venue_market()), duration=duration, scenario=scenario, profile=profile,
                         variant=variant, verifier=verify_v4 if profile == PROFILE_V2 else None)
        return out, result, post_checks(out, json.loads((out / "plan.json").read_bytes()), result)

    def test_timed_v2_equals_the_v1_twin_with_sealed_halt_and_fail_closed_faults(self):
        for scenario, duration in (("churn", 20), ("fills", 20), ("route_fault", 1800)):
            with self.subTest(scenario), tempfile.TemporaryDirectory() as tmp:
                left = self.run_plan(tmp, scenario, "v1", profile=PROFILE, variant=storage_variant(3, "V3", {}),
                                     duration=duration)
                right = self.run_plan(tmp, scenario, "v2", profile=PROFILE_V2, duration=duration)
                self.assertEqual(outcome(left[1]), outcome(right[1]))
                comparison = compare_twins(left[0], right[0])
                self.assertEqual(comparison["verdict"], "EQUIVALENT", comparison["undeclared"])
                result, post = right[1], right[2]
                self.assertEqual(result["checkpoint_versions"], [4])
                header = json.loads((right[0] / "trial_evidence.ndjson").read_text(encoding="utf-8").splitlines()[0])
                self.assertEqual((header["payload"]["safety_profile"], header["payload"]["execution_diagnostics"]),
                                 (PROFILE_V2, "STARK_EXECUTION_DIAGNOSTICS_V3"))
                if scenario == "route_fault":
                    self.assertEqual(result["summary"]["stop_reason"], "CYCLE_FAILED")
                    self.assertTrue(post["successor"].startswith("REFUSED"))
                elif result["summary"]["halt"] == "CLEAN":
                    self.assertEqual((post["certificate_version"], post["successor"]), (3, "ACCEPTED"))
                    self.assertEqual(post["offline_verification"]["status"], "VERIFIED")
                else:
                    self.assertTrue(post["successor"].startswith("REFUSED"))


if __name__ == "__main__":
    unittest.main()
