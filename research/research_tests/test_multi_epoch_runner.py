"""The opt-in `multi_epoch` plan key of the supervised Paper runner (approved 2026-10-17).

Validation only (no network): a valid declaration is accepted; frozen safety profiles, missing
long-run owners, incomplete limits and inconsistent segment options are refused; plans without
the key validate exactly as before. LiveRenewer itself runs in the physical fixture (--live-renewer).
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from integration.integration_files.epoch_renewal import RenewalLimits
from recovery.recovery_files.epoch_journal import LIMITS
from recovery.recovery_files.supervised_trial import TrialTiming
from research import live_multi_epoch_plan
from research import run_mexc_supervised_paper as runner

TrialContractError = runner.TrialContractError
NS = 1_000_000  # ns per ms
REPO = Path(__file__).resolve().parents[2]


def plan(**multi_changes):
    value = json.loads((REPO / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
    value["owner_inputs"].update(checkpoint_version=4, incremental_recovery=True, execution_diagnostics="V3")
    timing = value["trial"]
    renewal = dict(samples=value["clock"]["samples"], request_timeout_ms=1000, campaign_budget_ms=30_000,
                   verification_budget_ms=30, barrier_budget_ms=65, boundary_closure_ms=1000, reaction_ms=1250,
                   drain_bound_ms=20_000, halt_bound_ms=400_000, shutdown_bound_ms=5000, final_closure_ms=15_000,
                   safety_margin_ms=10_000, epoch_lifetime_ms=800_000)
    limits = dict(max_epochs=512, max_total_cycles=timing["max_trial_cycles"], max_session_duration_ms=7 * 86_400_000,
                  max_manifest_orders=128, max_manifest_events=value["max_pending_events"], max_transition_bytes=8_000_000,
                  max_campaign_rows=50, stop_reserve_ms=450_000, commit_budget_ms=65, segment_cycles=349,
                  cadence_ms=timing["cadence_ms"], drain_cycles=20)
    value["multi_epoch"] = dict(clock_policy_limits=limits, renewal=renewal, exchange_width_limit_ms=1000) | multi_changes
    return value


SEGMENTS = dict(version=1, max_frames=50_000, max_bytes=64 << 20, max_seconds=1800)
DICTIONARY = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"


class MultiEpochPlanTests(unittest.TestCase):
    def test_a_complete_declaration_is_accepted(self):
        runner.validate_paper_plan(plan())
        runner.validate_paper_plan(plan(evidence_segments=SEGMENTS, segment_budget_bytes=16 << 30,
                                        provisional_verification=True, journal_dictionary=DICTIONARY))
        self.assertEqual(set(plan()["multi_epoch"]["clock_policy_limits"]), set(LIMITS))
        RenewalLimits(**plan()["multi_epoch"]["renewal"])

    def test_plans_without_the_key_are_unchanged(self):
        value = plan()
        del value["multi_epoch"]
        runner.validate_paper_plan(value)

    def test_a_frozen_safety_profile_never_admits_the_key(self):
        value = plan()
        value["owner_inputs"]["safety_profile"] = "FWD_L_SAFETY_V2"
        with self.assertRaisesRegex(TrialContractError, "frozen safety profile does not admit multi_epoch"):
            runner.validate_paper_plan(value)

    def test_refusals(self):
        def owners(**changes):
            value = plan()
            value["owner_inputs"].update(changes)
            return value

        def limits(**changes):
            value = plan()
            value["multi_epoch"]["clock_policy_limits"].update(changes)
            return value

        def renewal(**changes):
            value = plan()
            value["multi_epoch"]["renewal"].update(changes)
            return value
        cases = dict(
            checkpoint=owners(checkpoint_version=3),
            diagnostics=owners(execution_diagnostics="V2", checkpoint_version=2),
            cadence=limits(cadence_ms=999),
            capacity=limits(max_total_cycles=1),
            missing_limit=plan(clock_policy_limits={k: 1 for k in LIMITS if k != "drain_cycles"}),
            renewal_samples=renewal(samples=21 if plan()["clock"]["samples"] != 21 else 22),
            renewal_bound=renewal(campaign_budget_ms=120_000),
            width=plan(exchange_width_limit_ms=0),
            segments=plan(evidence_segments=dict(SEGMENTS, max_bytes=10)),
            budget_without_segments=plan(segment_budget_bytes=16 << 30),
            small_budget=plan(evidence_segments=SEGMENTS, segment_budget_bytes=1000),
            provisional_without_segments=plan(provisional_verification=True),
            unknown_dictionary=plan(journal_dictionary="0" * 64),
            dictionary_not_text=plan(journal_dictionary=7),
            unknown=plan(extra=1),
        )
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(TrialContractError):
                runner.validate_paper_plan(value)


class LivePlanTests(unittest.TestCase):
    """The shipped live multi-epoch plans: declared (not qualified), valid, and runnable on Q0 alone."""
    def shipped(self, hours):
        name = f"LIVE_PAPER_MULTI_EPOCH_PLAN_{hours}H"
        return (json.loads((REPO / "docs" / f"{name}.json").read_text(encoding="utf-8")),
                json.loads((REPO / "docs" / f"{name}_DECLARATION.json").read_text(encoding="utf-8")))

    def test_shipped_plans_validate_and_match_their_declarations(self):
        for hours in (1, 24):
            with self.subTest(hours=hours):
                value, declaration = self.shipped(hours)
                runner.validate_paper_plan(value)
                self.assertEqual(declaration["plan_sha256"], runner.canonical_sha256(value))
                self.assertEqual((declaration["profile"], declaration["status"], declaration["hours"]),
                                 (live_multi_epoch_plan.NAME, "DECLARED_NOT_QUALIFIED_LIVE_NOT_AN_AUTHORIZATION", hours))
                self.assertNotIn("safety_profile", value["owner_inputs"])
                self.assertEqual(value["trial"]["opening_cycles"], hours * 3600)
                self.assertEqual(value["multi_epoch"]["journal_dictionary"], live_multi_epoch_plan.DICTIONARY)
                self.assertTrue(value["multi_epoch"]["provisional_verification"])

    def test_q0_alone_reaches_readiness(self):
        """Q0 (bootstrap + one epoch lifetime, from before acquisition) still covers the readiness floor after
        the longest acquisition campaign, the bootstrap and the longest readiness wait."""
        for hours in (1, 24):
            with self.subTest(hours=hours):
                value, _ = self.shipped(hours)
                floor = runner.multi_epoch_q0_floor_ms(value["multi_epoch"], TrialTiming(**value["trial"]))
                worst = (value["multi_epoch"]["renewal"]["epoch_lifetime_ms"] - value["clock"]["campaign_seconds"] * 1000
                         - value["readiness"]["max_wait_ms"])
                self.assertGreater(worst, floor)
                # Above the DRAIN threshold of the renewal monitor, below the whole-trial requirement it replaces.
                limits = RenewalLimits(**value["multi_epoch"]["renewal"])
                self.assertGreater(floor, limits.procedure_ms + limits.reaction_ms + limits.stop_reserve_ms)
                self.assertLess(floor, TrialTiming(**value["trial"]).required_q0_ms(0))

    def test_execution_disabled_stops_on_the_q0_floor_inside_one_segment(self):
        """Disabled observes without cycles, hence without renewals or seals: it stops while Q0 still holds the
        floor, and the whole window (at most one epoch lifetime) fits one evidence segment."""
        q = SimpleNamespace(expires_monotonic_ns=10_000 * NS)
        self.assertFalse(runner.disabled_q0_window_complete(q, 9_000 * NS, 1000))
        self.assertTrue(runner.disabled_q0_window_complete(q, 9_000 * NS + 1, 1000))
        self.assertTrue(runner.disabled_q0_window_complete(q, 10_000 * NS, 1))
        for hours in (1, 24):
            with self.subTest(hours=hours):
                value, _ = self.shipped(hours)
                lifetime = value["multi_epoch"]["renewal"]["epoch_lifetime_ms"]
                self.assertLessEqual(lifetime + value["bootstrap_seconds"] * 1000,
                                     value["multi_epoch"]["evidence_segments"]["max_seconds"] * 1000)

    def test_declared_hours_are_bounded(self):
        for hours in (0, 25, "1", 1.0, True):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                live_multi_epoch_plan.build({}, hours)


if __name__ == "__main__":
    unittest.main()
