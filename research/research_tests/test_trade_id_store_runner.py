"""A4 step 3: the optional `trade_id_store` plan key and its wiring in the supervised Paper runner (Q5-c).

Offline: the runtime attestation is synthetic and the driver is replaced by a probe that records its
arguments and stops the run, so no network is reached. Plans without the key build the driver exactly as
before and leave no new file or summary field; frozen safety profiles never admit the key.
"""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from market_data.market_files.trade_id_store import TradeIdStore
from research import run_mexc_supervised_paper as runner

TrialContractError = runner.TrialContractError

REPO = Path(__file__).resolve().parents[2]
LIMITS = dict(max_rows=1_000_000, max_bytes=256 << 20, cache_kib=4096)


def candidate_plan(**changes):
    plan = json.loads((REPO / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
    return plan | changes


class TradeIdStorePlanTests(unittest.TestCase):
    def test_the_key_is_optional_and_validated(self):
        runner.validate_paper_plan(candidate_plan())
        runner.validate_paper_plan(candidate_plan(trade_id_store=LIMITS))
        for bad in (dict(LIMITS, max_rows=0), dict(LIMITS, max_rows=50_000_001), dict(LIMITS, max_bytes=1024),
                    dict(LIMITS, max_bytes=(8 << 30) + 1), dict(LIMITS, cache_kib=True), dict(LIMITS, extra=1),
                    {k: v for k, v in LIMITS.items() if k != "cache_kib"}, [LIMITS]):
            with self.subTest(bad=bad), self.assertRaises(TrialContractError):
                runner.validate_paper_plan(candidate_plan(trade_id_store=bad))
        with self.assertRaises(TrialContractError):  # any other unknown key is still refused
            runner.validate_paper_plan(candidate_plan(trade_id_storage=LIMITS))

    def test_frozen_safety_profiles_never_admit_the_key(self):
        plan = candidate_plan(trade_id_store=LIMITS)
        plan["owner_inputs"] = dict(plan["owner_inputs"], safety_profile="FWD_L_SAFETY_V1")
        with self.assertRaisesRegex(TrialContractError, "frozen safety profile does not admit trade_id_store"):
            runner.validate_paper_plan(plan)


class TradeIdStoreWiringTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a4-runner-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def run_offline(self, name, plan):
        calls = []

        def probe(*args, **kwargs):
            calls.append((args, kwargs))
            raise RuntimeError("offline test stop")
        with mock.patch.object(runner, "attest_runtime", return_value=dict(manifest_sha256="0" * 64, runtime="SYNTHETIC")), \
                mock.patch.object(runner, "MexcCausalDriver", probe):
            result = asyncio.run(runner.run_supervised_paper(self.root / name, plan, consent_registry=self.root / "none"))
        self.assertEqual((result["execution"], result["stop_reason"]), ("DISABLED", "FAULT"))
        self.assertEqual(len(calls), 1)
        return result, calls[0][1], self.root / name

    def test_without_the_key_the_driver_and_the_summary_are_unchanged(self):
        plan = candidate_plan()
        result, kwargs, directory = self.run_offline("ram", plan)
        self.assertEqual(set(kwargs), {"supervisor", "frame_buffer", "max_trade_ids"})
        self.assertEqual(kwargs["max_trade_ids"], plan["trade_retention_limit"])
        self.assertFalse((directory / "trade_ids.sqlite").exists())
        self.assertNotIn("trade_id_store", result)
        self.assertNotIn("trade_id_store", json.loads((directory / "summary.json").read_text()))

    def test_with_the_key_a_fresh_bound_store_replaces_the_ledger_caps(self):
        result, kwargs, directory = self.run_offline("disk", candidate_plan(trade_id_store=LIMITS))
        store = kwargs["trade_id_store"]
        self.assertIs(type(store), TradeIdStore)
        self.assertEqual((kwargs["max_trade_ids"], kwargs["max_trade_id_bytes"]), (LIMITS["max_rows"], LIMITS["max_bytes"]))
        self.assertEqual(store.binding, dict(source_id=kwargs["frame_buffer"].source_id, provenance="CCXT_SHARED_CLIENT",
                                             transport_generation=1))
        self.assertEqual(store.path, directory / "trade_ids.sqlite")
        self.assertTrue(store.closed)  # the runner closes a store the driver never owned
        self.assertTrue((directory / "trade_ids.sqlite").exists())
        summary = json.loads((directory / "summary.json").read_text())
        self.assertEqual(summary["trade_id_store"], result["trade_id_store"])
        self.assertEqual((summary["trade_id_store"]["file"], summary["trade_id_store"]["ids_stored"]), ("trade_ids.sqlite", 0))
        self.assertNotIn("trade_id_store_close_error", summary)


if __name__ == "__main__":
    unittest.main()
