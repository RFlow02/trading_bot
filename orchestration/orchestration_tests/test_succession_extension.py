"""Orchestrator on the opt-in native succession contract (offline): inventory carry, flat USDT rebind,
mark-to-market loss budget, per-instrument activity policy, the proposed multi-symbol consent verifier."""
from decimal import Decimal
import copy
import json
import unittest
from unittest.mock import patch

from common.instrument import ETH_USDT
from orchestration.contracts import ContractError, canonical_sha256
from orchestration.controller import validate_config
from orchestration.orchestration_tests import test_e2e as e2e
from orchestration.orchestration_tests.test_orchestrated_plan import plan as orchestrated_plan
from orchestration.succession import NativeStrictSuccession, equity_check
from recovery.recovery_files.orchestrated_consent import (SCHEMA, STATEMENT, instrument_sha256,
                                                          verify_orchestrated_consent)
from recovery.recovery_files.supervised_trial import TrialContractError

EXTENSION = dict(inventory_carry=True, flat_usdt_rebind=True)


class ExtendedCampaigns(e2e.CampaignCase):
    def run_with(self, windows, entries, *, extension=EXTENSION, loss=None, scenario="flat"):
        original = e2e.Orchestrator.__init__

        def init(this, config, **kwargs):
            extra = {} if extension is None else dict(succession_extension=extension)
            if loss is not None:
                extra["campaign_loss"] = loss
            original(this, dict(config, **extra), **kwargs)
        with patch.object(e2e.Orchestrator, "__init__", init):
            return self.campaign(windows, entries, scenario=scenario)

    def windows(self, *symbols, active=True):
        specs = dict(ETH=(e2e.ETH_USDT, 3.0, 5000.0), AAA=(e2e.AAA, 12.0, 900.0))
        return [dict(symbols=[e2e.spec(specs[s][0], spread=specs[s][1], depth=specs[s][2], active=active)]) for s in symbols]

    def test_inventory_is_carried_never_liquidated_and_rotation_waits_for_flat(self):
        entries = [e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE"), e2e.entry(e2e.AAA, "PAPER_FIXTURE")]
        first = self.run_with(self.windows("ETH")[:1], entries, scenario="fills")
        self.assertEqual(first["iterations"][0]["report"]["technical_verdict"], "VERIFIED_CLEAN_WITH_INVENTORY")
        self.assertEqual(first["iterations"][0]["succession"]["status"], "READY_WITH_INVENTORY")
        held = self.portfolio()["head_accounting"]
        self.assertGreater(Decimal(held["base_quantity"]), 0)
        second = self.run_with(self.windows("AAA", "ETH"), entries)
        rotate, carry = second["iterations"]
        self.assertIn("operational:INVENTORY_OPEN_NO_ROTATION", rotate["candidates"]["AAA/USDT"])
        self.assertEqual((carry["selected"], carry["succession"]["transform"]), ("ETH/USDT", "INVENTORY_CARRY"))
        self.assertEqual(carry["report"]["technical_verdict"], "VERIFIED_CLEAN_WITH_INVENTORY")
        portfolio = self.portfolio()
        self.assertEqual(portfolio["sessions"][1]["initial_accounting"], held)  # exact carry, no reset
        self.assertTrue(all(s["reconciliation"]["status"] == "RECONCILED" for s in portfolio["sessions"]))
        # The released (strict) backend never runs over a certified inventory: the domain holds.
        strict = self.run_with(self.windows("ETH"), entries, extension=None)
        self.assertEqual(strict["stop"], "DOMAIN_HELD_BLOCKED_INVENTORY")

    def test_flat_rotation_carries_cash_pnl_and_fees_exactly(self):
        entries = [e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE"), e2e.entry(e2e.AAA, "PAPER_FIXTURE")]
        summary = self.run_with(self.windows("ETH", "AAA"), entries)
        eth, aaa = summary["iterations"]
        self.assertEqual((aaa["selected"], aaa["succession"]["transform"]), ("AAA/USDT", "FLAT_USDT_REBIND"))
        self.assertEqual(aaa["report"]["technical_verdict"], "VERIFIED_CLEAN")
        sessions = self.portfolio()["sessions"]
        self.assertEqual(sessions[1]["initial_accounting"], dict(sessions[0]["final_accounting"], symbol="AAA/USDT"))
        self.assertEqual(self.portfolio()["status"], "READY")

    def test_loss_budget_uses_a_fresh_prudent_mark_and_stops_the_campaign(self):
        entries = [e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE"), e2e.entry(e2e.AAA, "PAPER_FIXTURE")]
        self.run_with(self.windows("ETH")[:1], entries, scenario="fills")
        tight = self.run_with(self.windows("ETH"), entries, loss=dict(max_loss_quote="0.5", max_mark_age_ms=5000))
        self.assertEqual(tight["stop"], "CAMPAIGN_LOSS_BUDGET_EXHAUSTED")
        evidence = tight["iterations"][0]["candidates"]["ETH/USDT"]
        self.assertIn("operational:CAMPAIGN_LOSS_BUDGET_EXHAUSTED", evidence)
        blind = self.run_with(self.windows("AAA"), entries, loss=dict(max_loss_quote="1000", max_mark_age_ms=5000))
        self.assertIn("operational:CAMPAIGN_EQUITY_MARK_UNAVAILABLE", blind["iterations"][0]["candidates"]["AAA/USDT"])

    def test_an_instrument_without_its_own_activity_policy_is_not_eligible(self):
        entry = e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE")
        entry.pop("activity_policy")
        summary = self.run_with(self.windows("ETH"), [entry], extension=None)
        self.assertIn("activity:ACTIVITY_POLICY_NOT_DECLARED_FOR_INSTRUMENT",
                      summary["iterations"][0]["candidates"]["ETH/USDT"])


class EquityTests(unittest.TestCase):
    VIEW = dict(sessions=[dict(initial_accounting=dict(quote_quantity="1000"))], symbol="ETH/USDT",
                head_accounting=dict(base_quantity="2", quote_quantity="800"))

    def test_mark_to_market(self):
        budget = dict(max_loss_quote="5", max_mark_age_ms=1000)
        fresh = {"ETH/USDT": dict(bid=99.0, ask=101.0, observed_at_ms=10_000)}
        self.assertIsNone(equity_check(self.VIEW, {"ETH/USDT": dict(bid=99.0, ask=101, observed_at_ms=10_000)}, 10_500,
                                       dict(budget, max_loss_quote="3")))  # 800 + 2*99 = 998: loss 2 < 3
        self.assertEqual(equity_check(self.VIEW, fresh, 10_500, dict(budget, max_loss_quote="2"))["reasons"],
                         ["CAMPAIGN_LOSS_BUDGET_EXHAUSTED"])
        for name, marks, now in (("stale", fresh, 11_001), ("future", fresh, 9_999), ("missing", {}, 10_000),
                                 ("zero", {"ETH/USDT": dict(bid=0.0, ask=1.0, observed_at_ms=10_000)}, 10_000)):
            with self.subTest(name):
                refusal = equity_check(self.VIEW, marks, now, budget)
                self.assertIsNotNone(refusal, "an unusable mark must refuse new launches")
                self.assertEqual(refusal["reasons"], ["CAMPAIGN_EQUITY_MARK_UNAVAILABLE"])
        flat = dict(self.VIEW, head_accounting=dict(base_quantity="0", quote_quantity="999"))
        self.assertIsNone(equity_check(flat, {}, 0, budget))  # no inventory: no mark needed

    def test_extension_and_budget_config(self):
        from orchestration.orchestration_tests.test_gates import REPO  # noqa: F401
        base = dict(schema="STARK_ORCHESTRATOR_CONFIG_V1", campaign_id="c", mode="PAPER", domain_root="x",
                    registry=dict(path="r", sha256="0" * 64), reference_plan=dict(path="p", sha256="0" * 64),
                    economic=dict(evaluator="FROZEN_BASELINE_NO_EDGE_CLAIM", policy="CONTROLLED_RESEARCH_ONLY"),
                    activity=dict(min_samples=20, min_quotable_fraction=0.8),
                    limits=dict(max_iterations=1, max_launches=1, max_consecutive_no_session=1, cooldown_ms=0,
                                selection_ttl_ms=1, max_authorization_wait_ms=1, authorization_poll_ms=1,
                                child_timeout_s=1, min_free_disk_bytes=1),
                    session=dict(hours=1), qualification_trial=None)
        with self.assertRaisesRegex(ContractError, "OFFLINE_ONLY"):
            validate_config(dict(base, succession_extension=EXTENSION))
        for bad in (dict(max_loss_quote="0", max_mark_age_ms=1), dict(max_loss_quote="5"), dict(max_loss_quote="5", max_mark_age_ms=0)):
            with self.subTest(bad), self.assertRaises(ContractError):
                validate_config(dict(base, campaign_loss=bad))


class OrchestratedConsentTests(unittest.TestCase):
    """The proposed contract (not enabled in any runner): one plan, one instrument, one domain, one runtime."""

    def consent(self, value, **changes):
        instrument = e2e.AAA
        good = dict(schema=SCHEMA, statement=STATEMENT, execution="PAPER_SIMULATED_ONLY", symbol=instrument.symbol,
                    instrument_sha256=instrument_sha256(instrument), domain_id="dom", plan_sha256=canonical_sha256(value),
                    runtime_manifest_sha256="r" * 64, not_after_wall_ms=2000, operator="op")
        return dict(good, **changes)

    def test_binding(self):
        value = orchestrated_plan(e2e.AAA)
        verified = verify_orchestrated_consent(self.consent(value), plan=value, domain_id="dom",
                                               runtime_manifest_sha256="r" * 64, now_wall_ms=1000)
        self.assertEqual((verified["symbol"], verified["domain_id"]), ("AAA/USDT", "dom"))
        other = orchestrated_plan(ETH_USDT)
        cases = dict(plan=(self.consent(value), other), symbol=(self.consent(value, symbol="ETH/USDT"), value),
                     instrument=(self.consent(value, instrument_sha256="0" * 64), value),
                     statement=(self.consent(value, statement="I authorize everything"), value),
                     expired=(self.consent(value, not_after_wall_ms=999), value),
                     extra=(dict(self.consent(value), symbols=["*"]), value),
                     domain=(self.consent(value, domain_id="other"), value),
                     runtime=(self.consent(value, runtime_manifest_sha256="x" * 64), value),
                     operator=(self.consent(value, operator=" "), value))
        for name, (consent, bound) in cases.items():
            with self.subTest(name), self.assertRaises(TrialContractError):
                verify_orchestrated_consent(consent, plan=bound, domain_id="dom", runtime_manifest_sha256="r" * 64,
                                            now_wall_ms=1000)
        legacy = json.loads(json.dumps(dict(statement="x", execution="PAPER_SIMULATED_ONLY")))
        with self.assertRaises(TrialContractError):
            verify_orchestrated_consent(legacy, plan=value, domain_id="dom", runtime_manifest_sha256="r" * 64, now_wall_ms=0)


if __name__ == "__main__":
    unittest.main()
