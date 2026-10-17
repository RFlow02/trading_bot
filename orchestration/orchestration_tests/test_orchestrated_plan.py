"""The runner's orchestrated plan schema: separate, strict, legacy unchanged; consent stays ETH-only."""
import asyncio
import copy
import json
from pathlib import Path
import tempfile
import unittest

from common.instrument import ETH_USDT, Instrument
from orchestration.planner import instrument_market, orchestrated_plan
from orchestration.orchestration_tests.test_instrument_path import market
from research import run_mexc_supervised_paper as runner

REPO = Path(__file__).resolve().parents[2]
AAA = Instrument("AAA/USDT", "AAAUSDT", "AAA", "USDT")
FLAT = dict(symbol="ETH/USDT", base_quantity="0", quote_quantity="1000", average_cost=None, realized_pnl="0",
            fees_paid_quote="0")


def plan(instrument=ETH_USDT, accounting=FLAT, root=None):
    root = root or Path(tempfile.gettempdir()) / "stark-orchestrated-plan-test" / "recovery"
    return orchestrated_plan(instrument=instrument, market=instrument_market(instrument, market()), hours=1,
                             initial_accounting=dict(accounting, symbol=instrument.symbol), recovery_root=root,
                             decision_id="decision-test", stop_file=root.parent / "control" / "STOP")


class OrchestratedPlanTests(unittest.TestCase):
    def test_legacy_plans_are_unchanged(self):
        legacy = json.loads((REPO / "docs" / "LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json").read_text(encoding="utf-8"))
        runner.validate_paper_plan(legacy)
        for change in (dict(symbol="AAA/USDT"), dict(orchestration={})):
            with self.subTest(change), self.assertRaises(runner.TrialContractError):
                runner.validate_paper_plan(dict(legacy, **change))

    def test_a_complete_orchestrated_plan_validates_and_carries_the_accounting(self):
        value = plan()
        runner.validate_paper_plan(value)
        self.assertEqual((value["schema"], value["symbol"]), (runner.ORCHESTRATED_PLAN_SCHEMA, "ETH/USDT"))
        carried = plan(accounting=dict(FLAT, quote_quantity="998.75", realized_pnl="-1.25", fees_paid_quote="0.10"))
        self.assertEqual(carried["owner_inputs"]["quote_quantity"], "998.75")
        self.assertEqual(runner.plan_instrument(plan(AAA)), AAA)

    def test_refusals(self):
        def changed(edit):
            value = copy.deepcopy(plan())
            edit(value)
            return value
        cases = dict(
            symbol=changed(lambda v: v.update(symbol="AAA/USDT")),
            accounting_symbol=changed(lambda v: v["orchestration"]["initial_accounting"].update(symbol="AAA/USDT")),
            owner_inputs=changed(lambda v: v["owner_inputs"].update(quote_quantity="999")),
            average_cost=changed(lambda v: v["orchestration"]["initial_accounting"].update(average_cost="1")),
            negative=changed(lambda v: v["orchestration"]["initial_accounting"].update(quote_quantity="-1")),
            relative_root=changed(lambda v: v["orchestration"].update(recovery_root="recovery")),
            extra_key=changed(lambda v: v["orchestration"].update(permit=True)),
            frozen=changed(lambda v: v["owner_inputs"].update(safety_profile="FWD_L_SAFETY_V2")),
            single_epoch=changed(lambda v: v.pop("multi_epoch")),
            instrument=changed(lambda v: v["orchestration"].update(instrument=dict(AAA.payload(), market_id="AAAUSDC"))),
        )
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(runner.TrialContractError):
                runner.validate_paper_plan(value)

    def test_no_consent_can_authorize_another_instrument_and_nothing_is_touched(self):
        with tempfile.TemporaryDirectory(prefix="stark-consent-") as name:
            base = Path(name)
            value = plan(AAA, root=base / "recovery")
            registry = base / "registry"
            with self.assertRaisesRegex(runner.TrialContractError, "CONSENT_CONTRACT_NAMES_ETH_USDT_ONLY"):
                asyncio.run(runner.run_supervised_paper(base / "out", value, consent=dict(operator="x"),
                                                        consent_registry=registry))
            self.assertFalse((base / "out").exists())
            self.assertFalse(registry.exists())


if __name__ == "__main__":
    unittest.main()
