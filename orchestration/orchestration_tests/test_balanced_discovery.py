"""No Discovery permission can bypass the existing decision or launch boundaries."""
from dataclasses import asdict
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from orchestration.evaluation import FixtureResearchSource, LiveResearchSource, synthetic_profile
from orchestration.orchestration_tests import test_e2e as e2e
from pair_selection.selector_files.discovery_policy import BALANCED
from pair_selection.selector_files.listing_risk import evaluate_listing, session_veto
from pair_selection.selector_files.pair_selector import select_pairs


class WindowIsolationTests(unittest.TestCase):
    def test_activity_only_uses_final_window_and_metadata_is_not_reacquired(self):
        spec = e2e.spec(e2e.ETH_USDT, spread=3, depth=5000)
        results = select_pairs([synthetic_profile(spec)], e2e.SELECTOR)
        async def run(args, config, evidence, cli, *, on_market_state, on_observation_window):
            on_observation_window([e2e.ETH_USDT.symbol])
            for state in e2e.states(e2e.ETH_USDT.symbol, trade_age=6000):
                on_market_state(state)
            on_observation_window([e2e.ETH_USDT.symbol])
            for state in spec["activity_states"]:
                on_market_state(state)
            return dict(metadata=dict(status="COMPLETE"), live_observation_symbols=[e2e.ETH_USDT.symbol],
                observation_diagnostics={e2e.ETH_USDT.symbol: dict(sample_attempts=40)},
                selector_results=[asdict(r) for r in results],
                discovery=dict(raw_market_metadata={e2e.ETH_USDT.symbol: e2e.ETH_MARKET},
                               universe_audit=[dict(symbol=e2e.ETH_USDT.symbol, listing_risk=evaluate_listing(e2e.ETH_MARKET))]))
        source = LiveResearchSource(args=SimpleNamespace(discovery_policy=BALANCED), selector_config=e2e.SELECTOR,
                                    config_evidence={}, limits=e2e.LIMITS, ttl_ms=1000)
        with patch("research.run_pair_selection.run_selection", run), \
                patch("market_data.market_files.validated_mexc.ValidatedMexc", side_effect=AssertionError("extra acquisition")):
            result = source.observe(5000, 1000)
        self.assertEqual(result["activity"][e2e.ETH_USDT.symbol]["samples"], 40)
        self.assertEqual(result["activity"][e2e.ETH_USDT.symbol]["quotable_fraction"], 1)
        self.assertEqual(result["listing_risk"][e2e.ETH_USDT.symbol]["status"], "UNKNOWN")

    def test_listing_veto_cannot_weaken_native_failure(self):
        for native_status in ("PASS", "UNKNOWN", "FAIL"):
            native = dict(status=native_status, reasons=["NATIVE_REASON"], evidence={"native": 1})
            result = session_veto(native, evaluate_listing({}))
            self.assertEqual(result["status"], "FAIL" if native_status == "FAIL" else "UNKNOWN")
            self.assertIn("NATIVE_REASON", result["reasons"])
            self.assertIs(result["evidence"]["native"], native)


class PipelineTests(e2e.CampaignCase):
    def test_unknown_listing_stops_qualified_fixture_and_full_research_report_is_durable(self):
        original = FixtureResearchSource.observe
        def observe(source, now_ms, ttl_ms):
            result = original(source, now_ms, ttl_ms)
            result["listing_risk"] = {e2e.ETH_USDT.symbol: evaluate_listing(e2e.ETH_MARKET)}
            result["legacy_report"] = dict(metadata=dict(status="COMPLETE"), marker="FULL_RESEARCH_REPORT",
                                           discovery=dict(universe_audit=["durable"], replacements=[]))
            return result
        with patch.object(FixtureResearchSource, "observe", observe):
            result = self.campaign([dict(symbols=[e2e.spec(e2e.ETH_USDT, spread=3, depth=5000)])],
                                   [e2e.entry(e2e.ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual(result["iterations"][0]["outcome"], "NO_SESSION")
        self.assertIn("operational:DISCOVERY_LISTING_RISK_NOT_CLEARED", result["iterations"][0]["candidates"][e2e.ETH_USDT.symbol])
        reports = list((self.root/"control"/"artifacts").glob("*-research_report-*.json"))
        self.assertEqual(len(reports), 1)
        value = json.loads(reports[0].read_text())
        self.assertIn("FULL_RESEARCH_REPORT", json.dumps(value))
        selections = list((self.root/"control"/"artifacts").glob("*-selection-*.json"))
        self.assertIn("research_report_ref", json.dumps(json.loads(selections[0].read_text())))
        self.assertEqual(list((self.root/"evidence").glob("*")), [])
