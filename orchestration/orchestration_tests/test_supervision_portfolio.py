"""Supervisor (at-most-once, bounded child) and portfolio continuity (native refusal of any reset)."""
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

from orchestration.domain import Domain, DomainError, create_domain
from orchestration.orchestration_tests import test_e2e as e2e
from orchestration.portfolio import inspect, reconcile, succession_gate
from orchestration.supervisor import launch_once
from recovery.recovery_files import state_codec
from recovery.recovery_files.fresh_session import FreshSessionError, inspect_successor
from research.run_mexc_supervised_paper import FeeSchedule, risk_config

FLAT = dict(symbol="ETH/USDT", base_quantity="0", quote_quantity="1000", average_cost=None, realized_pnl="0",
            fees_paid_quote="0")
CONFIG = risk_config(json.loads(e2e.REFERENCE.read_text(encoding="utf-8"))["risk_config"])
FEES = FeeSchedule(maker_rate=Decimal("0"), taker_rate=Decimal("0.002"))


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="stark-supervisor-")
        self.addCleanup(tmp.cleanup)
        self.domain = Domain.open(create_domain(Path(tmp.name) / "d", "sup"))
        self.addCleanup(self.domain.close)
        for state in ("BOOT_SAFE", "IDLE", "EVALUATING", "PLANNING", "PREFLIGHT"):
            self.domain.transition("T", state, campaign_id="c")

    def test_one_child_per_key_and_an_unresponsive_child_is_killed(self):
        argv = [sys.executable, "-E", "-s", "-B", "-c", "import time; time.sleep(30)"]
        result = launch_once(self.domain, launch_key="a" * 64, campaign_id="c", intent=dict(x=1), argv=argv,
                             timeout_s=1, native_session_before=[])
        self.assertEqual(result["status"], "RUNNER_UNRESPONSIVE")
        self.assertEqual(self.domain.state, "LAUNCHED")
        self.assertTrue(self.domain.result_path("a" * 64).is_file())
        self.domain.transition("T", "QUARANTINED", campaign_id="c")
        with self.assertRaisesRegex(DomainError, "illegal|LAUNCH_KEY_ALREADY_USED"):
            launch_once(self.domain, launch_key="a" * 64, campaign_id="c", intent=dict(x=1),
                        argv=[sys.executable, "-c", "pass"], timeout_s=5, native_session_before=[])

    def test_a_child_that_fails_before_genesis_is_reported_as_such(self):
        argv = [sys.executable, "-E", "-s", "-B", "-c", "import sys; print('{\"status\": \"CHILD_FAILED\"}'); sys.exit(2)"]
        result = launch_once(self.domain, launch_key="b" * 64, campaign_id="c", intent=dict(x=1), argv=argv,
                             timeout_s=30, native_session_before=[])
        self.assertEqual((result["status"], result["exit_code"], result["last_line"]), ("CHILD_EXITED", 2, dict(status="CHILD_FAILED")))


class ContinuityTests(e2e.CampaignCase):
    """After one CLEAN session the native Recovery check refuses every successor balance but the exact one."""

    def test_any_reset_or_change_of_balances_is_refused_natively(self):
        windows = [dict(symbols=[e2e.spec(e2e.ETH_USDT, spread=3.0, depth=5000.0)])]
        self.campaign(windows, [e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE")])
        portfolio = inspect(self.root / "recovery", CONFIG)
        portfolio["recovery_root"] = str(self.root / "recovery")
        head = portfolio["head_accounting"]
        inspect_successor(self.root / "recovery", CONFIG, state_codec.accounting(head), FEES)  # the exact one passes
        for name, change in dict(quote=dict(quote_quantity="1001"), realized=dict(realized_pnl="1"),
                                 fees=dict(fees_paid_quote="0.01"), base=dict(base_quantity="1", average_cost="100"),
                                 symbol=dict(symbol="AAA/USDT")).items():
            with self.subTest(name), self.assertRaises(FreshSessionError):
                inspect_successor(self.root / "recovery", CONFIG, state_codec.accounting(dict(head, **change)), FEES)
        other_fees = FeeSchedule(maker_rate=Decimal("0.001"), taker_rate=Decimal("0.002"))
        with self.assertRaisesRegex(FreshSessionError, "fee"):
            inspect_successor(self.root / "recovery", CONFIG, state_codec.accounting(head), other_fees)
        gate, accounting = succession_gate(portfolio, "ETH/USDT", initial_quote="1000", risk_config=CONFIG,
                                           fee_schedule=FEES, mode="PAPER_FIXTURE")
        self.assertEqual((gate["status"], accounting), ("PASS", head))
        gate, accounting = succession_gate(portfolio, "AAA/USDT", initial_quote="1000", risk_config=CONFIG,
                                           fee_schedule=FEES, mode="PAPER_FIXTURE")
        self.assertEqual((gate["status"], accounting), ("FAIL", None))


class SuccessionUnitTests(unittest.TestCase):
    def test_the_head_balances_are_carried_exactly_never_reset(self):
        head = dict(FLAT, quote_quantity="998.75", realized_pnl="-1.25", fees_paid_quote="0.10")
        portfolio = dict(status="READY", symbol="ETH/USDT", head_accounting=head, problems=[], residual_inventory=None,
                         recovery_root="unused")
        from unittest.mock import patch
        with patch("orchestration.portfolio.inspect_successor") as native:
            gate, accounting = succession_gate(portfolio, "ETH/USDT", initial_quote="1000", risk_config=CONFIG,
                                               fee_schedule=FEES, mode="PAPER_FIXTURE")
        self.assertEqual((gate["status"], accounting), ("PASS", head))
        self.assertEqual(native.call_args.args[2], state_codec.accounting(head))
        for status in ("BLOCKED_RESIDUAL_INVENTORY", "BLOCKED_UNRESOLVED", "BLOCKED_INCONSISTENT"):
            with self.subTest(status):
                gate, accounting = succession_gate(dict(portfolio, status=status), "ETH/USDT", initial_quote="1000",
                    risk_config=CONFIG, fee_schedule=FEES, mode="PAPER_FIXTURE")
                self.assertEqual((gate["status"], accounting), ("FAIL", None))

    def test_prepared_extensions_refuse_until_approved(self):
        from orchestration import succession_extensions as ext
        with self.assertRaises(ext.SuccessionExtensionNotApproved):
            ext.flat_usdt_witness(FLAT, "AAA/USDT")
        with self.assertRaises(ext.SuccessionExtensionNotApproved):
            ext.inventory_carry_requirements(dict(FLAT, base_quantity="1", average_cost="100"))
        self.assertEqual({e["status"] for e in ext.proposal_payload()}, {"PROPOSED_NOT_APPROVED"})


class ReconcileTests(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(reconcile(FLAT, FLAT)["status"], "RECONCILED")
        inventory = dict(FLAT, base_quantity="2.8", quote_quantity="720.32", average_cost="99.88571428571428571428571428")
        self.assertEqual(reconcile(FLAT, inventory)["status"], "RECONCILED")
        roundtrip = dict(FLAT, quote_quantity="1001.5", realized_pnl="1.5", fees_paid_quote="0.2")
        self.assertEqual(reconcile(FLAT, roundtrip)["status"], "RECONCILED")
        for name, final in dict(lost_cash=dict(FLAT, quote_quantity="999"),
                                fees_down=(dict(FLAT, fees_paid_quote="1"), FLAT),
                                symbol=dict(FLAT, symbol="AAA/USDT"),
                                avg=dict(FLAT, base_quantity="1", average_cost=None)).items():
            with self.subTest(name):
                initial, final = final if isinstance(final, tuple) else (FLAT, final)
                self.assertEqual(reconcile(initial, final)["status"], "MISMATCH")


if __name__ == "__main__":
    unittest.main()
