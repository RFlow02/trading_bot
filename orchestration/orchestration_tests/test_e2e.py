"""End-to-end offline workflows: Pair Selector -> ranking -> decision -> plan -> Paper Fixture (child process,
native owners, persistent domain) -> HALT -> verification -> reconciliation -> new decision; and every refusal.

All offline: synthetic research windows through the real select_pairs, synthetic public feed in the
fixture, no network. Each scenario runs a real finite campaign on a fresh domain outside the repository.
"""
import json
from pathlib import Path
import tempfile
import unittest

from common.instrument import ETH_USDT, Instrument
from market_data.market_files.market_state import MarketState
from orchestration.activity import ActivityLimits
from orchestration.contracts import ref, strict_loads
from orchestration.controller import CONFIG_SCHEMA, Orchestrator
from orchestration.domain import Domain, create_domain
from orchestration.evaluation import FixtureResearchSource, selector_config
from orchestration.instrument_registry import CAPABILITIES
from orchestration.planner import instrument_market
from orchestration.portfolio import inspect
from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from research.run_mexc_supervised_paper import risk_config

REPO = Path(__file__).resolve().parents[2]
REFERENCE = REPO / "docs" / "LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json"
ETH_MARKET = dict(json.loads(_venue_market()), id="ETHUSDT", base="ETH", quote="USDT", type="spot")
AAA = Instrument("AAA/USDT", "AAAUSDT", "AAA", "USDT")
BBB = Instrument("BBB/USDT", "BBBUSDT", "BBB", "USDT")
LIMITS = ActivityLimits.from_plan(strict_loads(REFERENCE.read_bytes()))
SELECTOR = selector_config(json.loads((REPO / "research" / "pair_selector_EXPLORATORY_UNVALIDATED_v1.json").read_text()))


def post_fill(median, negative):
    return {side: {1.0: dict(count=8, median_markout_bps=median, negative_ratio=negative)} for side in ("BID", "ASK")}


def states(symbol, *, trade_age, book_age=100, n=40):
    return [MarketState(symbol, 10_000 + t * 1000, *(10_000 + t * 1000 - book_age,) * 4,
                        10_000 + t * 1000 - trade_age, 10_000 + t * 1000 - trade_age,
                        99.0, 101.0, 1.0, 1.0, 10.0, 10.0, 0.0, 0.0) for t in range(n)]


def spec(instrument, *, spread, depth, active=True, median=1.0):
    return dict(symbol=instrument.symbol, samples=30, spread_bps=spread, depth=depth, post_fill_move=post_fill(median, 0.4),
                activity_states=states(instrument.symbol, trade_age=300 if active else 6000))


def entry(instrument, *qualified):
    caps = {name: dict(state="NOT_QUALIFIED", reason="not proven in this test") for name in CAPABILITIES}
    for name in qualified:
        caps[name] = dict(state="QUALIFIED", scope="OFFLINE_FIXTURE", evidence=["test fixture"], source_manifest_sha256=None)
    return dict(instrument=instrument.payload(), status="TEST", capabilities=caps, plan_profile="TEST",
                valid_until_utc=None, revoked=None,
                activity_policy=dict(min_samples=20, min_quotable_fraction=0.8, basis="test fixture"))


class Clock:
    def __init__(self):
        self.now = 1_800_000_000_000

    def __call__(self):
        self.now += 1
        return self.now


class CampaignCase(unittest.TestCase):
    """Helpers only (no tests): a fresh domain and one finite campaign per call."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="stark-orch-e2e-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = create_domain(self.base / "domain", "e2e-domain")
        self.n = 0

    def campaign(self, windows, entries, *, mode="PAPER_FIXTURE", scenario="flat", iterations=None, sleep=None,
                 limits=None, trial=None):
        self.n += 1
        registry = self.base / f"registry-{self.n}.json"
        registry.write_text(json.dumps(dict(schema="STARK_INSTRUMENT_REGISTRY_V1", registry_id="e2e",
                                            code_sources=["common/instrument.py"], entries=entries)))
        session = (dict(cycles=30, scenario=scenario, segment_frames=40) if mode == "PAPER_FIXTURE"
                   else {} if mode == "RESEARCH" else dict(hours=1))
        config = dict(schema=CONFIG_SCHEMA, campaign_id=f"campaign-{self.n}", mode=mode, domain_root=str(self.root),
                      registry=ref(registry), reference_plan=ref(REFERENCE),
                      economic=dict(evaluator="FROZEN_BASELINE_NO_EDGE_CLAIM", policy="CONTROLLED_RESEARCH_ONLY"),
                      activity=dict(min_samples=20, min_quotable_fraction=0.8),
                      limits=dict(max_iterations=iterations or len(windows), max_launches=5, max_consecutive_no_session=5,
                                  cooldown_ms=0, selection_ttl_ms=600_000, max_authorization_wait_ms=5,
                                  authorization_poll_ms=1, child_timeout_s=600, min_free_disk_bytes=1),
                      session=session, qualification_trial=trial)
        config["limits"].update(limits or {})
        metadata = {i.symbol: instrument_market(i, ETH_MARKET) for i in (ETH_USDT, AAA, BBB)}
        research = FixtureResearchSource(windows, selector_config=SELECTOR, metadata=metadata, limits=LIMITS)
        return Orchestrator(config, research=research, clock_ms=Clock(), sleep=sleep or (lambda s: None)).run()

    def portfolio(self):
        return inspect(self.root / "recovery", risk_config(strict_loads(REFERENCE.read_bytes())["risk_config"]))

    def events(self):
        return [json.loads(line) for line in (self.root / "control" / "events.ndjson").read_text().splitlines()]



class E2E(CampaignCase):
    def test_full_cycle_twice_then_no_session(self):
        """rank 1 unqualified -> rank 2 ETH session -> CLEAN -> new decision -> ETH again (strict succession) ->
        quiet markets -> NO_SESSION; the accounting chain and lineage are native and reconciled."""
        windows = [dict(symbols=[spec(AAA, spread=12.0, depth=900.0, median=2.0), spec(ETH_USDT, spread=3.0, depth=5000.0)]),
                   dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0), spec(BBB, spread=9.0, depth=900.0, active=False)]),
                   dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0, active=False),
                                 spec(BBB, spread=9.0, depth=900.0, active=False)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE"), entry(BBB, "PAPER_FIXTURE")])
        first, second, third = summary["iterations"]
        self.assertEqual((first["selected"], first["outcome"]), ("ETH/USDT", "LAUNCHED"))
        self.assertIn("technical:INSTRUMENT_NOT_IN_REGISTRY", first["candidates"]["AAA/USDT"])
        self.assertEqual(first["report"]["technical_verdict"], "VERIFIED_CLEAN")
        self.assertEqual((second["selected"], second["report"]["technical_verdict"]), ("ETH/USDT", "VERIFIED_CLEAN"))
        self.assertIn("activity:MARKET_INACTIVE_FOR_FROZEN_FRESHNESS_LIMITS", second["candidates"]["BBB/USDT"])
        self.assertEqual((third["outcome"], third["selected"]), ("NO_SESSION", None))
        self.assertEqual(summary["stop"], "MAX_ITERATIONS")
        portfolio = self.portfolio()
        self.assertEqual(portfolio["status"], "READY")
        self.assertEqual(len(portfolio["sessions"]), 2)
        self.assertEqual(portfolio["sessions"][1]["initial_accounting"], portfolio["sessions"][0]["final_accounting"])
        self.assertTrue(all(s["reconciliation"]["status"] == "RECONCILED" for s in portfolio["sessions"]))
        kinds = [e["to_state"] for e in self.events()]
        self.assertEqual(kinds.count("LAUNCHED"), 2)
        self.assertEqual(kinds[-1], "STOPPED")

    def test_residual_inventory_blocks_the_domain_for_good(self):
        windows = [dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])] * 2
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE")], scenario="fills")
        only = summary["iterations"][0]
        self.assertEqual(only["report"]["technical_verdict"], "VERIFIED_NOT_CLEAN")
        self.assertEqual(only["report"]["halt"], "QUARANTINED")  # HALT_NOT_CLEAN writes the native quarantine marker
        self.assertNotEqual(only["report"]["residual_inventory"]["base_quantity"], "0")
        self.assertEqual(summary["stop"], "BLOCKED_INVENTORY")
        self.assertEqual(len(summary["iterations"]), 1)
        # A new campaign cannot restart around it: boot holds, nothing is launched.
        again = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual((again["stop"], again["iterations"]), ("DOMAIN_HELD_BLOCKED_INVENTORY", []))
        self.assertEqual(again["boot_portfolio"]["status"], "BLOCKED_RESIDUAL_INVENTORY")
        self.assertEqual([e["to_state"] for e in self.events()].count("LAUNCHED"), 1)
        self.assertEqual(self.portfolio()["sessions"][0]["reconciliation"]["status"], "RECONCILED")

    def test_another_instrument_end_to_end_then_cross_symbol_refused(self):
        windows = [dict(symbols=[spec(AAA, spread=12.0, depth=900.0)]),
                   dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE"), entry(AAA, "PAPER_FIXTURE")])
        first, second = summary["iterations"]
        self.assertEqual((first["selected"], first["report"]["technical_verdict"]), ("AAA/USDT", "VERIFIED_CLEAN"))
        self.assertEqual(first["report"]["evidence"]["status"], "QUALIFIED_EVIDENCE")
        self.assertEqual(second["outcome"], "NO_SESSION")
        self.assertTrue(any(r.startswith("operational:CROSS_SYMBOL_SUCCESSION_REQUIRES_RECOVERY_EXTENSION")
                            for r in second["candidates"]["ETH/USDT"]))
        self.assertEqual(self.portfolio()["symbol"], "AAA/USDT")

    def test_no_session_without_any_child(self):
        windows = [dict(symbols=[spec(AAA, spread=12.0, depth=900.0), spec(BBB, spread=9.0, depth=900.0, active=False)]),
                   dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)], quality="PARTIAL")]
        summary = self.campaign(windows, [entry(BBB, "PAPER_FIXTURE"), entry(ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual([i["outcome"] for i in summary["iterations"]], ["NO_SESSION", "NO_SESSION"])
        self.assertIn("data_quality:SELECTION_NOT_COMPLETE:PARTIAL", summary["iterations"][1]["candidates"]["ETH/USDT"])
        self.assertFalse(list((self.root / "control" / "start-intents").iterdir()))
        self.assertEqual(self.portfolio()["status"], "EMPTY")

    def test_research_mode_ranks_but_never_launches(self):
        windows = [dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "RESEARCH_OBSERVATION", "PAPER_FIXTURE")], mode="RESEARCH")
        self.assertEqual(summary["iterations"][0]["outcome"], "NO_SESSION")
        self.assertFalse(list((self.root / "control" / "start-intents").iterdir()))

    def test_paper_waits_for_consent_and_never_creates_one(self):
        windows = [dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE", "CAUSAL_SHADOW", "PUBLIC_PAPER")], mode="PAPER")
        self.assertEqual(summary["iterations"][0]["reason"], "AUTHORIZATION_NOT_PROVIDED")
        self.assertFalse(list((self.root / "control" / "start-intents").iterdir()))
        self.assertFalse(list((self.root / "control" / "consent-inbox").iterdir()))
        aaa = self.campaign([dict(symbols=[spec(AAA, spread=12.0, depth=900.0)])],
                            [entry(AAA, "PAPER_FIXTURE", "CAUSAL_SHADOW", "PUBLIC_PAPER")], mode="PAPER")
        self.assertIn("operational:CONSENT_CONTRACT_NAMES_ETH_USDT_ONLY", aaa["iterations"][0]["candidates"]["AAA/USDT"])

    def test_a_plan_altered_while_waiting_is_never_launched_and_the_domain_then_holds(self):
        def tamper(_):
            plans = list((self.root / "evidence").glob("*.plan.json"))
            if plans and not list((self.root / "control" / "consent-inbox").iterdir()):
                plan = plans[0]
                value = json.loads(plan.read_text())
                sha = __import__("orchestration.contracts", fromlist=["canonical_sha256"]).canonical_sha256(value)
                (self.root / "control" / "consent-inbox" / f"{sha}.json").write_text("{}")
                value["max_frames"] = 1
                plan.write_text(json.dumps(value))
        windows = [dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE", "CAUSAL_SHADOW", "PUBLIC_PAPER")],
                                mode="PAPER", sleep=tamper, limits=dict(max_authorization_wait_ms=1000))
        self.assertEqual(summary["iterations"][0]["reason"], ["PLAN_CHANGED_AFTER_PUBLICATION"])
        self.assertFalse(list((self.root / "control" / "start-intents").iterdir()))
        again = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual(again["stop"], "DOMAIN_HELD_QUARANTINED")
        self.assertIn("ARTIFACT_ALTERED", [r for e in self.events() for r in e["reason_codes"]])

    def test_an_interrupted_launch_quarantines_and_is_never_resumed(self):
        domain = Domain.open(self.root)
        for state in ("BOOT_SAFE", "IDLE", "EVALUATING", "PLANNING", "PREFLIGHT"):
            domain.transition("T", state, campaign_id="crashed")
        domain.write_intent("k" * 64, dict(argv=["never"], launch_key="k" * 64))
        domain.transition("LAUNCH_INTENT_WRITTEN", "LAUNCHED", campaign_id="crashed", launch_key="k" * 64)
        domain.close()  # process died: intent without result
        windows = [dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])]
        summary = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual((summary["stop"], summary["iterations"]), ("DOMAIN_HELD_QUARANTINED", []))
        again = self.campaign(windows, [entry(ETH_USDT, "PAPER_FIXTURE")])
        self.assertEqual(again["stop"], "DOMAIN_HELD_QUARANTINED")
        self.assertEqual(self.portfolio()["status"], "EMPTY")

    def test_a_second_orchestrator_cannot_hold_the_domain(self):
        holder = Domain.open(self.root)
        try:
            with self.assertRaisesRegex(Exception, "held by another"):
                self.campaign([dict(symbols=[spec(ETH_USDT, spread=3.0, depth=5000.0)])], [entry(ETH_USDT, "PAPER_FIXTURE")])
        finally:
            holder.close()


if __name__ == "__main__":
    unittest.main()
