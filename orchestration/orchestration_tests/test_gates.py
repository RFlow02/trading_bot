"""Contracts, registry, activity and the pure decision: deterministic, deny-by-default, no UNKNOWN passes."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from orchestration.activity import ActivityLimits, ActivityPolicy, ActivityRecorder, activity_gate
from orchestration.contracts import ContractError, strict_loads
from orchestration.decision import decide
from orchestration.economic import FrozenBaselineEvaluator
from orchestration.instrument_registry import CAPABILITIES, InstrumentRegistry, RegistryError
from market_data.market_files.market_state import MarketState

REPO = Path(__file__).resolve().parents[2]
PLAN = json.loads((REPO / "docs" / "LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json").read_text(encoding="utf-8"))
NOW = "2026-10-17T12:00:00Z"


def entry(symbol, base, **states):
    caps = {name: dict(state="NOT_QUALIFIED", reason="not proven") for name in CAPABILITIES}
    for name, manifest in states.items():
        caps[name] = dict(state="QUALIFIED", scope="OFFLINE_FIXTURE", evidence=["test"], source_manifest_sha256=manifest)
    return dict(instrument=dict(symbol=symbol, market_id=base + "USDT", base=base, quote="USDT"),
                status="TEST", capabilities=caps, plan_profile="TEST", valid_until_utc=None, revoked=None)


def registry(*entries, sources=("common/instrument.py",)):
    return InstrumentRegistry(dict(schema="STARK_INSTRUMENT_REGISTRY_V1", registry_id="test",
                                   code_sources=list(sources), entries=list(entries)), repo_root=REPO)


def state(symbol, now, trade_age, book_age):
    return MarketState(symbol, now, now - book_age, now - book_age, now - book_age, now - book_age,
                       now - trade_age, now - trade_age, 99.0, 101.0, 1.0, 1.0, 10.0, 10.0, 0.0, 0.0)


class ContractTests(unittest.TestCase):
    def test_strict_json(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b"{"):
            with self.subTest(raw), self.assertRaises(ContractError):
                strict_loads(raw)


class RegistryTests(unittest.TestCase):
    def test_deny_by_default_and_capability_scope(self):
        reg = registry(entry("ETH/USDT", "ETH", PAPER_FIXTURE=None))
        self.assertEqual(reg.resolve("ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)["status"], "QUALIFIED")
        self.assertEqual(reg.resolve("ETH/USDT", "SHADOW", now_utc=NOW)["reasons"], ["CAUSAL_SHADOW_NOT_QUALIFIED"])
        self.assertEqual(reg.resolve("ETH/USDT", "PAPER", now_utc=NOW)["status"], "REFUSED")
        self.assertEqual(reg.resolve("XYZ/USDT", "RESEARCH", now_utc=NOW)["reasons"], ["INSTRUMENT_NOT_IN_REGISTRY"])

    def test_code_compatibility_expiry_and_revocation(self):
        stale = registry(entry("ETH/USDT", "ETH", PAPER_FIXTURE="0" * 64))
        self.assertEqual(stale.resolve("ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)["reasons"], ["CODE_COMPATIBILITY_DIFFERS"])
        current = registry(entry("ETH/USDT", "ETH", PAPER_FIXTURE=None))
        manifest = current.manifest_sha256()
        self.assertEqual(registry(entry("ETH/USDT", "ETH", PAPER_FIXTURE=manifest)).resolve(
            "ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)["status"], "QUALIFIED")
        expired = entry("ETH/USDT", "ETH", PAPER_FIXTURE=None)
        expired["valid_until_utc"] = "2026-10-17T11:59:59Z"
        self.assertIn("ENTRY_EXPIRED", registry(expired).resolve("ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)["reasons"])
        revoked = entry("ETH/USDT", "ETH", PAPER_FIXTURE=None)
        revoked["revoked"] = "operator review"
        self.assertIn("ENTRY_REVOKED", registry(revoked).resolve("ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)["reasons"])

    def test_one_shot_qualification_trial_needs_prerequisites(self):
        trial = dict(trial_id="t1", instrument="ETH/USDT", capability="CAUSAL_SHADOW", max_launches=1, operator="op",
                     reason="first public shadow")
        ready = registry(entry("ETH/USDT", "ETH", PAPER_FIXTURE=None))
        self.assertEqual(ready.resolve("ETH/USDT", "SHADOW", now_utc=NOW, trial=trial)["status"], "QUALIFICATION_TRIAL")
        self.assertIn("QUALIFICATION_TRIAL_CONSUMED", ready.resolve("ETH/USDT", "SHADOW", now_utc=NOW, trial=trial,
                                                                    trials_used=1)["reasons"])
        bare = registry(entry("ETH/USDT", "ETH"))
        self.assertTrue(any(r.startswith("QUALIFICATION_TRIAL_PREREQUISITE_MISSING")
                            for r in bare.resolve("ETH/USDT", "SHADOW", now_utc=NOW, trial=trial)["reasons"]))
        other = dict(trial, capability="PUBLIC_PAPER")
        self.assertIn("QUALIFICATION_TRIAL_NOT_FOR_THIS", ready.resolve("ETH/USDT", "SHADOW", now_utc=NOW, trial=other)["reasons"])

    def test_malformed_registries_refuse(self):
        good = entry("ETH/USDT", "ETH")
        cases = dict(duplicate=[good, good], missing_capability=[dict(good, capabilities={})],
                     bad_identity=[dict(good, instrument=dict(good["instrument"], market_id="ETHUSDC"))])
        for name, entries in cases.items():
            with self.subTest(name), self.assertRaises((RegistryError, ContractError)):
                registry(*entries)


class ActivityTests(unittest.TestCase):
    def test_limits_come_from_the_frozen_plan(self):
        limits = ActivityLimits.from_plan(PLAN)
        self.assertEqual((limits.max_trade_age_ms, limits.max_book_age_ms), (2000, 1000))

    def test_quiet_markets_are_ineligible_with_reasons(self):
        limits, policy = ActivityLimits.from_plan(PLAN), ActivityPolicy(min_samples=10, min_quotable_fraction=0.8)
        recorder = ActivityRecorder(limits)
        for t in range(20):
            recorder.observe(state("ETH/USDT", 10_000 + t * 1000, 300, 100))
            recorder.observe(state("SLOW/USDT", 10_000 + t * 1000, 5000 if t % 2 else 300, 100))
            recorder.observe(state("STILL/USDT", 10_000 + t * 1000, 300, 1500))
        recorder.skipped("ETH/USDT", 2)
        ok = activity_gate(recorder.summary("ETH/USDT"), policy, limits)
        self.assertEqual(ok["status"], "PASS")
        self.assertAlmostEqual(ok["evidence"]["quotable_fraction"], 20 / 22)
        slow = activity_gate(recorder.summary("SLOW/USDT"), policy, limits)
        self.assertEqual(slow["reasons"], ["MARKET_INACTIVE_FOR_FROZEN_FRESHNESS_LIMITS", "LAST_TRADE_TOO_OLD_TOO_OFTEN"])
        still = activity_gate(recorder.summary("STILL/USDT"), policy, limits)
        self.assertEqual(still["reasons"], ["MARKET_INACTIVE_FOR_FROZEN_FRESHNESS_LIMITS", "BOOK_UPDATES_TOO_RARE"])
        self.assertEqual(activity_gate(recorder.summary("NONE/USDT"), policy, limits)["status"], "UNKNOWN")
        other = ActivityLimits(max_trade_age_ms=60_000, max_book_age_ms=60_000)
        self.assertEqual(activity_gate(recorder.summary("SLOW/USDT"), policy, other)["reasons"],
                         ["ACTIVITY_MEASURED_AGAINST_OTHER_LIMITS"])
        with self.assertRaises(ContractError):
            ActivityPolicy(min_samples=10, min_quotable_fraction=0.0)


def result(symbol, rank, score=0.5, eligible=True):
    return dict(symbol=symbol, window_start=0.0, window_end=10.0, eligible=eligible, rankable=rank is not None,
                missing_ranking_features=[] if rank is not None else ["spread_p25_bps"],
                gate_results={"coverage_ratio": dict(status="PASS" if eligible else "FAIL")},
                ranking_features={}, category_scores={}, score=score if rank is not None else None, rank=rank)


def selection(*rows, quality="COMPLETE", observed=1000, expires=5000):
    return dict(quality_status=quality, observed_at_ms=observed, expires_at_ms=expires, cohort_sha256="c" * 64,
                results=list(rows))


PASS = dict(status="PASS", reasons=[], evidence=None)


class DecisionTests(unittest.TestCase):
    def gates(self, symbols, **overrides):
        out = {}
        for name in ("registry", "activity", "economic", "operational"):
            out[name] = {s: dict(status="QUALIFIED", reasons=[]) if name == "registry" else PASS for s in symbols}
            out[name].update(overrides.get(name, {}))
        return out

    def run_decide(self, sel, **overrides):
        symbols = [r["symbol"] for r in sel["results"]]
        g = self.gates(symbols, **overrides)
        return decide(mode="PAPER_FIXTURE", selection=sel, activity=g["activity"], registry_resolutions=g["registry"],
                      economic=g["economic"], operational=g["operational"], now_ms=2000, policy_sha256="p" * 64)

    def test_rank_one_refused_selects_rank_two_with_reasons(self):
        sel = selection(result("AAA/USDT", 1, .9), result("ETH/USDT", 2, .5))
        d = self.run_decide(sel, registry={"AAA/USDT": dict(status="REFUSED", reasons=["INSTRUMENT_NOT_IN_REGISTRY"])})
        self.assertEqual((d["outcome"], d["selected_instrument"]), ("CANDIDATE_SELECTED", "ETH/USDT"))
        self.assertEqual(d["ordered_candidates"][0]["reasons"], ["technical:INSTRUMENT_NOT_IN_REGISTRY"])
        self.assertEqual([c["rank"] for c in d["ordered_candidates"]], [1, 2])  # ranks never recomputed

    def test_no_session_unknown_and_determinism(self):
        sel = selection(result("AAA/USDT", 1), result("ETH/USDT", 2), result("ZZZ/USDT", None, eligible=False))
        d = self.run_decide(sel, activity={"ETH/USDT": dict(status="UNKNOWN", reasons=["ACTIVITY_SAMPLES_INSUFFICIENT"], evidence=None)},
                            operational={"AAA/USDT": dict(status="FAIL", reasons=["DOMAIN_BLOCKED_RESIDUAL_INVENTORY"], evidence=None)})
        self.assertEqual((d["outcome"], d["selected_instrument"]), ("NO_SESSION", None))
        self.assertIn("ZZZ/USDT:ranking:SELECTOR_HARD_GATE:coverage_ratio", d["reason_codes"])
        reverse = selection(*reversed(sel["results"]))
        again = self.run_decide(reverse, activity={"ETH/USDT": dict(status="UNKNOWN", reasons=["ACTIVITY_SAMPLES_INSUFFICIENT"], evidence=None)},
                                operational={"AAA/USDT": dict(status="FAIL", reasons=["DOMAIN_BLOCKED_RESIDUAL_INVENTORY"], evidence=None)})
        self.assertEqual(again["decision_id"], d["decision_id"])
        no_gate = decide(mode="PAPER_FIXTURE", selection=selection(result("ETH/USDT", 1)), activity={},
                         registry_resolutions={"ETH/USDT": dict(status="QUALIFIED", reasons=[])}, economic={},
                         operational={}, now_ms=2000, policy_sha256="p" * 64)
        self.assertEqual(no_gate["outcome"], "NO_SESSION")  # a gate not evaluated is UNKNOWN, never PASS

    def test_stale_partial_and_duplicate_selections(self):
        self.assertEqual(self.run_decide(selection(result("ETH/USDT", 1), expires=2000))["outcome"], "NO_SESSION")
        self.assertEqual(self.run_decide(selection(result("ETH/USDT", 1), observed=2001))["outcome"], "NO_SESSION")
        self.assertEqual(self.run_decide(selection(result("ETH/USDT", 1), quality="PARTIAL"))["outcome"], "NO_SESSION")
        with self.assertRaises(ContractError):
            self.run_decide(selection(result("ETH/USDT", 1), result("ETH/USDT", 2)))

    def test_ties_follow_the_selector_order(self):
        d = self.run_decide(selection(result("BBB/USDT", 1), result("AAA/USDT", 1)))
        self.assertEqual(d["selected_instrument"], "AAA/USDT")

    def test_economic_baseline_never_claims_an_edge(self):
        research = FrozenBaselineEvaluator("CONTROLLED_RESEARCH_ONLY").evaluate(symbol="ETH/USDT", selection=None, activity=None)
        self.assertEqual((research["status"], research["economic_status"]), ("PASS", "ECONOMIC_UNVALIDATED"))
        strict = FrozenBaselineEvaluator("REQUIRE_VALIDATED_EDGE").evaluate(symbol="ETH/USDT", selection=None, activity=None)
        self.assertEqual(strict["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()


class ProductionRegistryTests(unittest.TestCase):
    def test_only_eth_and_no_public_capability_is_qualified(self):
        reg = InstrumentRegistry.load(REPO / "config" / "instrument_qualifications_v1.json")
        self.assertEqual(sorted(reg.entries), ["ETH/USDT"])
        for mode in ("SHADOW", "PAPER", "RESEARCH"):
            with self.subTest(mode):
                self.assertEqual(reg.resolve("ETH/USDT", mode, now_utc=NOW)["status"], "REFUSED")
        fixture = reg.resolve("ETH/USDT", "PAPER_FIXTURE", now_utc=NOW)
        # Bound to the qualified sources: any later change to them refuses until requalified (both are safe).
        self.assertIn((fixture["status"], tuple(fixture["reasons"])),
                      {("QUALIFIED", ()), ("REFUSED", ("CODE_COMPATIBILITY_DIFFERS",))})
        self.assertEqual(reg.resolve("BTC/USDT", "PAPER_FIXTURE", now_utc=NOW)["reasons"], ["INSTRUMENT_NOT_IN_REGISTRY"])
