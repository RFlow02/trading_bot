"""Opt-in succession contract (offline): CLEAN_WITH_INVENTORY (certificate v5), inventory carry and flat USDT rebind.

Real native owners through the offline fixture (synthetic feed). Without a contract every path is the
released one: the fills session ends HALT_NOT_CLEAN and a successor is refused.
"""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common.instrument import ETH_USDT, Instrument
from orchestration.fixture_child import run
from orchestration.planner import fixture_plan, instrument_market
from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.fresh_session import (FreshSessionError, _FreshPaperSession, halt_certificate,
                                                   inspect_successor, verify_halted_session_offline)
from risk.risk_files.risk_models import LatchPhase
from recovery.recovery_files.succession_contract import (INVENTORY_HALT_FILE, SuccessionContractError, link_refusal,
                                                         validate_contract)
from research.run_mexc_supervised_paper import FeeSchedule, risk_config

REPO = Path(__file__).resolve().parents[2]
CONFIG = risk_config(json.loads((REPO / "docs" / "LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json").read_text())["risk_config"])
FEES = FeeSchedule(maker_rate=__import__("decimal").Decimal("0"), taker_rate=__import__("decimal").Decimal("0.002"))
ETH_MARKET = dict(json.loads(_venue_market()), id="ETHUSDT", base="ETH", quote="USDT", type="spot")
AAA = Instrument("AAA/USDT", "AAAUSDT", "AAA", "USDT")
CARRY = dict(version=1, inventory_carry=True, flat_usdt_rebind=False)
REBIND = dict(version=1, inventory_carry=False, flat_usdt_rebind=True)
FLAT = dict(symbol="ETH/USDT", base_quantity="0", quote_quantity="1000", average_cost=None, realized_pnl="0",
            fees_paid_quote="0")


class ContractUnitTests(unittest.TestCase):
    def test_contract_shape(self):
        validate_contract(CARRY)
        for bad in (dict(CARRY, version=2), dict(CARRY, inventory_carry=1), dict(CARRY, extra=True),
                    dict(version=1, inventory_carry=False, flat_usdt_rebind=False)):
            with self.subTest(bad), self.assertRaises(SuccessionContractError):
                validate_contract(bad)

    def test_links(self):
        held = dict(FLAT, base_quantity="2", average_cost="100", quote_quantity="800")
        self.assertIsNone(link_refusal(FLAT, "CLEAN", FLAT, None))
        self.assertIsNone(link_refusal(held, "CLEAN_WITH_INVENTORY", held, CARRY))
        self.assertIsNotNone(link_refusal(held, "CLEAN_WITH_INVENTORY", held, None))
        self.assertIsNotNone(link_refusal(held, "CLEAN_WITH_INVENTORY", dict(held, quote_quantity="1000"), CARRY))
        self.assertIsNone(link_refusal(FLAT, "CLEAN", dict(FLAT, symbol="AAA/USDT"), REBIND))
        self.assertIsNotNone(link_refusal(FLAT, "CLEAN", dict(FLAT, symbol="AAA/USDT"), CARRY))
        self.assertIsNotNone(link_refusal(held, "CLEAN_WITH_INVENTORY", dict(held, symbol="AAA/USDT"), dict(REBIND, inventory_carry=True)))
        self.assertIsNotNone(link_refusal(FLAT, "CLEAN", dict(FLAT, symbol="AAA/USDT", realized_pnl="1"), REBIND))

    def test_a_failed_paper_never_halts_with_inventory(self):
        def session(**changes):
            paper = SimpleNamespace(failed=False, execution_evidence_complete=True)
            values = dict(succession_contract=CARRY, multi_epoch=True, checkpoint_version=4, completed_cycles=3,
                          accounting=SimpleNamespace(base_quantity=__import__("decimal").Decimal("1")),
                          risk=SimpleNamespace(latch=SimpleNamespace(phase=LatchPhase.NORMAL)), paper=paper)
            values.update(changes)
            return SimpleNamespace(**values)
        admissible = _FreshPaperSession._inventory_halt_admissible
        self.assertTrue(admissible(session()))
        for name, changes in dict(paper_failed=dict(paper=SimpleNamespace(failed=True, execution_evidence_complete=True)),
                                  evidence=dict(paper=SimpleNamespace(failed=False, execution_evidence_complete=False)),
                                  no_contract=dict(succession_contract=None),
                                  rebind_only=dict(succession_contract=REBIND), no_cycles=dict(completed_cycles=0),
                                  single_epoch=dict(multi_epoch=False),
                                  latch=dict(risk=SimpleNamespace(latch=SimpleNamespace(phase=LatchPhase.HARD_STOP_DRAINED)))).items():
            with self.subTest(name):
                self.assertFalse(admissible(session(**changes)))


class NativeSuccessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="stark-succession-")
        self.addCleanup(tmp.cleanup)
        self.base, self.n = Path(tmp.name), 0

    def session(self, root, accounting, *, scenario="flat", contract=None, instrument=ETH_USDT, cycles=40):
        self.n += 1
        plan = fixture_plan(instrument=instrument, market=instrument_market(instrument, ETH_MARKET),
                            initial_accounting=accounting, recovery_root=root, decision_id=f"d{self.n}",
                            session=dict(cycles=cycles, scenario=scenario, segment_frames=None), succession_contract=contract)
        return run(plan, self.base / f"out{self.n}")

    @staticmethod
    def last(root):
        return max((p for p in Path(root).iterdir() if p.name.startswith("session-")), key=lambda p: p.stat().st_mtime_ns)

    def test_without_a_contract_inventory_still_quarantines(self):
        result = self.session(self.base / "legacy", FLAT, scenario="fills")
        self.assertTrue(result["summary"]["halt"].startswith("HALT_NOT_CLEAN"))
        directory = self.last(self.base / "legacy")
        self.assertTrue((directory / "quarantine.json").is_file())
        self.assertFalse((directory / INVENTORY_HALT_FILE).exists())

    def test_inventory_halt_carry_and_refusals(self):
        root = self.base / "carry"
        first = self.session(root, FLAT, scenario="fills", contract=CARRY)
        self.assertEqual(first["summary"]["halt"], "CLEAN_WITH_INVENTORY")
        self.assertEqual(first["evidence"]["status"], "QUALIFIED_EVIDENCE")
        directory = self.last(root)
        self.assertFalse((directory / "clean_halt.json").exists() or (directory / "quarantine.json").exists())
        certificate = halt_certificate(directory)
        self.assertEqual((certificate["version"], certificate["outcome"]), (5, "CLEAN_WITH_INVENTORY"))
        replay = verify_halted_session_offline(directory, CONFIG)
        held = certificate["inventory_witness"]["accounting"]
        self.assertEqual(codec.accounting_payload(replay.accounting_state), held)
        self.assertGreater(float(held["base_quantity"]), 0)
        self.assertEqual((certificate["inventory_witness"]["latch"], certificate["inventory_witness"]["paper_failed"]),
                         ("NORMAL", False))
        # A released (contract-free) successor refuses the inventory predecessor; so does any other balance.
        with self.assertRaisesRegex(FreshSessionError, "inventory-carry successor"):
            inspect_successor(root, CONFIG, codec.accounting(held), FEES)
        for name, change in dict(quote=dict(quote_quantity="1000"), base=dict(base_quantity="0", average_cost=None),
                                 cost=dict(average_cost="1"), realized=dict(realized_pnl="1"),
                                 fees=dict(fees_paid_quote="1"), symbol=dict(symbol="AAA/USDT")).items():
            with self.subTest(name), self.assertRaises(FreshSessionError):
                inspect_successor(root, CONFIG, codec.accounting(dict(held, **change)), FEES, dict(CARRY, flat_usdt_rebind=True))
        # The exact carry is admitted natively, arms with its GENESIS inventory, runs and certifies again.
        inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)
        second = self.session(root, held, scenario="flat", contract=CARRY)
        self.assertEqual((second["summary"]["halt"], second["evidence"]["status"]), ("CLEAN_WITH_INVENTORY", "QUALIFIED_EVIDENCE"))
        self.assertGreater(second["summary"]["completed_cycles"], 0)
        again = halt_certificate(self.last(root))["inventory_witness"]["accounting"]
        inspect_successor(root, CONFIG, codec.accounting(again), FEES, CARRY)  # the whole chain re-verifies

    def test_altered_or_missing_inventory_certificates_are_refused(self):
        root = self.base / "tamper"
        self.session(root, FLAT, scenario="fills", contract=CARRY)
        path = self.last(root) / INVENTORY_HALT_FILE
        original = path.read_bytes()
        held = json.loads(original)["inventory_witness"]["accounting"]
        forged = json.loads(original)
        forged["inventory_witness"]["accounting"] = dict(held, quote_quantity="5000")
        path.write_text(json.dumps(forged))
        with self.assertRaises(FreshSessionError):
            inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)
        with self.assertRaises(FreshSessionError):
            verify_halted_session_offline(path.parent, CONFIG)
        path.unlink()
        with self.assertRaisesRegex(FreshSessionError, "quarantined or unresolved"):
            inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)
        path.write_bytes(original)
        (path.parent / "clean_halt.json").write_bytes(original)
        with self.assertRaisesRegex(FreshSessionError, "quarantined or unresolved"):
            inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)

    def test_flat_usdt_rebind(self):
        root = self.base / "rebind"
        first = self.session(root, FLAT, scenario="flat", contract=REBIND)
        self.assertEqual(first["summary"]["halt"], "CLEAN")  # a flat contract session is plain CLEAN (certificate v4)
        final = halt_certificate(self.last(root))["final_witness"]["working_set"]["accounting"]
        rebound = dict(final, symbol="AAA/USDT")
        with self.assertRaises(FreshSessionError):
            inspect_successor(root, CONFIG, codec.accounting(rebound), FEES)  # released rule: refused
        with self.assertRaises(FreshSessionError):
            inspect_successor(root, CONFIG, codec.accounting(dict(rebound, quote_quantity="999")), FEES, REBIND)
        inspect_successor(root, CONFIG, codec.accounting(rebound), FEES, REBIND)
        second = self.session(root, rebound, scenario="flat", contract=REBIND, instrument=AAA)
        self.assertEqual((second["summary"]["halt"], second["evidence"]["status"]), ("CLEAN", "QUALIFIED_EVIDENCE"))
        back = halt_certificate(self.last(root))["final_witness"]["working_set"]["accounting"]
        inspect_successor(root, CONFIG, codec.accounting(dict(back, symbol="ETH/USDT")), FEES, REBIND)

    def test_crash_cuts_and_inventory_from_nowhere_are_refused(self):
        root = self.base / "crash"
        self.session(root, FLAT, scenario="fills", contract=CARRY)
        directory = self.last(root)
        path = directory / INVENTORY_HALT_FILE
        original = path.read_bytes()
        held = json.loads(original)["inventory_witness"]["accounting"]
        cases = dict(truncated=lambda: path.write_bytes(original[: len(original) // 2]),
                     quarantined_too=lambda: (directory / "quarantine.json").write_text("{}"),
                     orphan_successor=lambda: (root / "session-orphan").mkdir())
        for name, cut in cases.items():
            with self.subTest(name):
                cut()
                with self.assertRaises((FreshSessionError, ValueError)):
                    inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)
                path.write_bytes(original)
                for extra in (directory / "quarantine.json", root / "session-orphan"):
                    if extra.is_file():
                        extra.unlink()
                    elif extra.is_dir():
                        extra.rmdir()
        inspect_successor(root, CONFIG, codec.accounting(held), FEES, CARRY)  # restored: admitted again
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(FreshSessionError, "first session starts flat"):
            inspect_successor(empty, CONFIG, codec.accounting(held), FEES, CARRY)
        with self.assertRaisesRegex(FreshSessionError, "effect-free genesis owners"):
            self.session(self.base / "nowhere", held, scenario="flat")  # no contract: refused at the native preflight


if __name__ == "__main__":
    unittest.main()
