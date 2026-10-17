"""Targeted source integration and Research-only, single-window orchestration."""
from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common.instrument import Instrument
from orchestration.contracts import ContractError, ref
from orchestration.controller import CONFIG_SCHEMA, Orchestrator
from orchestration.evaluation import LiveResearchSource
from orchestration.orchestration_tests import test_e2e as e2e
from pair_selection.selector_files.listing_risk import evaluate_listing
from pair_selection.selector_files.pair_selector import select_pairs
from research.research_tests.test_pair_selection_runner import profile

SYMBOLS = ["IOTX/USDT", "ZK/USDT"]


def config(domain):
    return dict(schema=CONFIG_SCHEMA, campaign_id="targeted-offline", mode="RESEARCH", domain_root=str(domain),
        registry=ref(e2e.REPO / "config/instrument_qualifications_v1.json"), reference_plan=ref(e2e.REFERENCE),
        economic=dict(evaluator="FROZEN_BASELINE_NO_EDGE_CLAIM", policy="CONTROLLED_RESEARCH_ONLY"),
        activity=dict(min_samples=20, min_quotable_fraction=.8),
        limits=dict(max_iterations=1, max_launches=1, max_consecutive_no_session=1, cooldown_ms=0,
                    selection_ttl_ms=900000, max_authorization_wait_ms=5, authorization_poll_ms=1,
                    child_timeout_s=600, min_free_disk_bytes=1), session={}, qualification_trial=None)


def source():
    return LiveResearchSource(args=SimpleNamespace(target_symbols=SYMBOLS), selector_config=e2e.SELECTOR,
        config_evidence={}, limits=e2e.LIMITS, ttl_ms=900000)


class GuardTests(unittest.TestCase):
    def test_targeted_research_refuses_session_modes_and_repeated_observation(self):
        for mode, iterations in (("SHADOW", 1), ("PAPER", 1), ("RESEARCH", 2)):
            cfg = config("unused-domain")
            cfg.update(mode=mode, session={} if mode == "RESEARCH" else dict(hours=1))
            cfg["limits"]["max_iterations"] = iterations
            with self.subTest(mode=mode, iterations=iterations), self.assertRaisesRegex(ContractError, "TARGETED_RESEARCH"):
                Orchestrator(cfg, research=source())


class TargetedCampaignTests(e2e.CampaignCase):
    def test_full_targeted_report_persisted_and_no_session_launch_or_metadata_reacquisition(self):
        markets = {}
        for symbol in SYMBOLS:
            instrument = Instrument(symbol, symbol.replace("/", ""), symbol.split("/")[0], "USDT")
            markets[symbol] = e2e.instrument_market(instrument, e2e.ETH_MARKET)
        results = select_pairs([profile(s) for s in SYMBOLS], e2e.SELECTOR)
        report = dict(metadata=dict(status="COMPLETE"), live_observation_symbols=SYMBOLS,
            profiles=[asdict(profile(s)) for s in SYMBOLS],
            observation_diagnostics={s: dict(sample_attempts=40, recorded_samples=40) for s in SYMBOLS},
            selector_results=[asdict(r) for r in results], targeted_research=dict(policy="TARGETED_RESEARCH",
                requested_symbols=SYMBOLS, raw_market_metadata=markets,
                admission=[dict(symbol=s, status="PASS", listing_risk=evaluate_listing(markets[s])) for s in SYMBOLS],
                sample_evidence={s: dict(post_fill_move_samples={"BID": {1.0: [1, 2, 3]}},
                                        post_fill_status="AVAILABLE") for s in SYMBOLS}))
        async def run(args, config, evidence, cli_args, *, on_market_state):
            for s in SYMBOLS:
                for state in e2e.states(s, trade_age=300):
                    on_market_state(state)
            return report
        with patch("research.run_pair_selection.run_selection", run), \
                patch("market_data.market_files.validated_mexc.ValidatedMexc", side_effect=AssertionError("extra metadata request")), \
                patch.object(Orchestrator, "_session", side_effect=AssertionError("session launch forbidden")):
            summary = Orchestrator(config(self.root), research=source(), clock_ms=e2e.Clock(), sleep=lambda _: None).run()
        self.assertEqual(len(summary["iterations"]), 1)
        self.assertEqual(summary["iterations"][0]["outcome"], "NO_SESSION")
        self.assertEqual(summary["stop"], "MAX_CONSECUTIVE_NO_SESSION")
        reports = list((self.root / "control/artifacts").glob("*-research_report-*.json"))
        self.assertEqual(len(reports), 1)
        saved = json.loads(reports[0].read_bytes())["payload"]
        self.assertEqual(saved["targeted_research"]["requested_symbols"], SYMBOLS)
        self.assertEqual(saved["targeted_research"]["sample_evidence"][SYMBOLS[0]]["post_fill_move_samples"]["BID"]["1.0"], [1, 2, 3])
        selection = json.loads(next((self.root / "control/artifacts").glob("*-selection-*.json")).read_bytes())["payload"]
        self.assertIn("research_report_ref", selection)
        self.assertEqual(selection["selection"]["selection_origin"], "TARGETED_RESEARCH")
        self.assertEqual(selection["selection"]["requested_symbols"], SYMBOLS)
        self.assertEqual(list((self.root / "evidence").glob("*")), [])
