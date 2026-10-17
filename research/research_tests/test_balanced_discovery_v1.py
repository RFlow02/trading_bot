"""Adversarial allocation and real runner/selector wiring, with acquisition replaced offline."""
import copy
from dataclasses import asdict
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from pair_selection.selector_files.discovery_policy import (
    BALANCED, LEGACY, PARETO, DiscoveryConfig, allocate, prepare,
)
from pair_selection.selector_files.listing_risk import evaluate_listing
from research import run_pair_selection as runner
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, EXAMPLE, profile


def grid():
    return [dict(symbol=f"S{s}{v}/USDT", spread_bps=1+s*10, quote_volume=1000*10**v)
            for s in range(3) for v in range(3)]


class AllocationTests(unittest.TestCase):
    def test_joint_and_marginal_diversity_without_utility_weights(self):
        result = allocate(grid(), 3)
        self.assertEqual(len(result["coverage"]["spread_bins"]), 3)
        self.assertEqual(len(result["coverage"]["volume_bins"]), 3)
        self.assertEqual(result["coverage"]["selected_cells"], 3)
        legacy = allocate(grid(), 3, algorithm=LEGACY)
        self.assertEqual(len(legacy["coverage"]["spread_bins"]), 1)

    def test_permutations_fuzz_and_budget_prefixes(self):
        for seed in range(40):
            rng = random.Random(seed)
            rows = [dict(symbol=f"M{i:03}", spread_bps=rng.randrange(8), quote_volume=10**rng.randrange(1, 10))
                    for i in range(60)]
            original = copy.deepcopy(rows)
            a = allocate(rows, 11)
            rng.shuffle(rows)
            self.assertEqual(a, allocate(rows, 11))
            self.assertEqual(a["selected_symbols"][:4], allocate(original, 4)["selected_symbols"])
            self.assertEqual(len(a["selected_symbols"]), len(set(a["selected_symbols"])))
            self.assertEqual(sorted(rows, key=lambda r: r["symbol"]), original)

    def test_magnitudes_and_monotone_units_do_not_create_dominance(self):
        rows = grid()
        a = allocate(rows, 5)["selected_symbols"]
        transformed = [dict(r, quote_volume=r["quote_volume"]*1e150, spread_bps=r["spread_bps"]*1e80) for r in rows]
        self.assertEqual(a, allocate(transformed, 5)["selected_symbols"])
        rows.append(dict(symbol="OUTLIER", spread_bps=1e300, quote_volume=1e300))
        result = allocate(rows, 5)
        self.assertGreater(len(result["coverage"]["spread_bins"]), 1)
        self.assertGreater(len(result["coverage"]["volume_bins"]), 1)

    def test_missing_nonfinite_bool_and_enormous_integer_rejected(self):
        invalid = [None, True, "10", float("nan"), float("inf"), -1, 10**1000]
        for value in invalid:
            result = allocate([dict(symbol="X", spread_bps=value, quote_volume=10),
                               dict(symbol="Y", spread_bps=1, quote_volume=value)], 5)
            self.assertEqual(result["selected_symbols"], [])
            json.dumps(result, allow_nan=False)

    def test_empty_zero_budget_ties_and_singleton(self):
        self.assertEqual(allocate([], 5)["selected_symbols"], [])
        self.assertEqual(allocate(grid(), 0)["selected_symbols"], [])
        rows = [dict(symbol=s, spread_bps=1, quote_volume=10) for s in ("Z", "A", "B")]
        result = allocate(rows, 20)
        self.assertEqual(result["selected_symbols"], ["A", "B", "Z"])
        self.assertEqual(result["coverage"]["occupied_cells"], 1)
        for row in result["candidates"]:
            self.assertEqual(row["spread_quantile"], .5)
        self.assertEqual(allocate(rows[:1], 1)["selected_symbols"], ["Z"])

    def test_duplicate_ambiguity_and_market_id_aliases(self):
        one = dict(symbol="X", spread_bps=1, quote_volume=10, market_id="EXPLICIT")
        self.assertEqual(allocate([one, one], 2)["selected_symbols"], ["X"])
        self.assertEqual(allocate([one, dict(one, spread_bps=2)], 2)["selected_symbols"], [])
        self.assertEqual(allocate([one, dict(one, spread_bps=None)], 2)["selected_symbols"], [])
        self.assertEqual(allocate([one, dict(one, symbol="Y")], 2)["selected_symbols"], [])
        for a,b in ((one,dict(one, spread_bps=1.0, quote_volume=10.0)),
                    (dict(one,spread_bps=0.0),dict(one,spread_bps=-0.0))):
            forward,reverse=allocate([a,b],2),allocate([b,a],2)
            self.assertEqual(forward["selected_symbols"], [])
            self.assertEqual(forward["allocation_sha256"],reverse["allocation_sha256"])

    def test_pareto_layers_against_small_independent_dominance_oracle(self):
        rows = grid()+[dict(symbol="TIE", spread_bps=1, quote_volume=1000)]
        result = allocate(rows, len(rows), algorithm=PARETO)
        expected, remaining, layer = {}, rows[:], 1
        while remaining:
            front = [r for r in remaining if not any(
                x["spread_bps"] >= r["spread_bps"] and x["quote_volume"] >= r["quote_volume"]
                and (x["spread_bps"] > r["spread_bps"] or x["quote_volume"] > r["quote_volume"])
                for x in remaining)]
            for r in front:
                expected[r["symbol"]] = layer
                remaining.remove(r)
            layer += 1
        self.assertEqual({r["symbol"]: r["pareto_layer"] for r in result["candidates"]}, expected)

    def test_invalid_configuration_fails_closed(self):
        for kwargs in (dict(spread_bins=True), dict(volume_bins=0), dict(max_windows=11),
                       dict(min_recorded_fraction=float("nan")), dict(min_recorded_fraction=0)):
            with self.assertRaises(ValueError):
                DiscoveryConfig(**kwargs)
        for value in (-1, True, 1.2):
            with self.assertRaises(ValueError):
                allocate(grid(), value)


class ListingTests(unittest.TestCase):
    def good(self, **changes):
        return dict(active=True, info=dict(st=False, status="1", isSpotTradingAllowed=True, tradeSideType=1, **changes))

    def test_missing_is_unknown_and_false_is_not_a_safety_claim(self):
        for market in ({}, self.good()):
            result = evaluate_listing(market)
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertIn("ANNOUNCED_DELISTING_COVERAGE_UNKNOWN", result["reasons"])

    def test_st_boolean_or_documented_string_veto(self):
        for st in (True, "true"):
            market = self.good()
            market["info"]["st"] = st
            self.assertEqual(evaluate_listing(market)["status"], "FAIL")

    def test_restrictions_and_contradictions_veto_not_clear(self):
        for key, value in (("status", "2"), ("status", "3"), ("isSpotTradingAllowed", False), ("tradeSideType", 2)):
            market = self.good()
            market["info"][key] = value
            self.assertFalse(evaluate_listing(market)["observation_allowed"])
        market = self.good()
        market["active"] = False
        self.assertIn("LISTING_METADATA_CONTRADICTORY", evaluate_listing(market)["reasons"])

    def test_malformed_fields_do_not_coerce_truthiness(self):
        for value in (1, "yes", [], None, {}, "FALSE"):
            market = self.good()
            market["info"]["st"] = value
            self.assertEqual(evaluate_listing(market)["st_status"], "UNKNOWN")


class BalancedRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args(["--selector-config", str(EXAMPLE),
            "--discovery-policy", BALANCED, "--live-candidate-count", "2", "--duration-seconds", "4"])
        self.config, self.evidence = runner.load_selector_config(EXAMPLE)
        self.exchange = OfflineValidatedMexc()
        for market, base in zip(self.exchange.fixture_markets.values(), ("A", "B", "C", "D")):
            market["base"] = base

    async def run_case(self, observe):
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe)) as mock:
            result = await runner.run_selection(self.args, self.config, self.evidence, [], exchange=self.exchange)
        return result, mock

    @staticmethod
    def ready(symbols, diagnostics):
        for symbol in symbols:
            diagnostics[symbol] = dict(warmup_status="READY", sample_attempts=8, recorded_samples=8)
        return [profile(s) for s in symbols]

    async def test_opt_in_integrates_real_selector_and_preserves_native_parameters(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            self.assertEqual((kwargs["max_ticker_age_ms"], kwargs["max_depth_age_ms"], kwargs["max_flow_age_ms"]),
                             (2000, 2000, 2000))
            return self.ready(symbols, diagnostics)
        result, mock = await self.run_case(observe)
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["pipeline_counts"]["profiles_produced"], 2)
        self.assertTrue(result["discovery"]["final_cohort_frozen"])
        self.assertEqual(len(result["discovery"]["universe_audit"]), 4)
        self.assertEqual(self.exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])

    async def test_warmup_replacement_is_bounded_and_last_cohort_only(self):
        windows = []
        async def observe(exchange, symbols, diagnostics, **kwargs):
            windows.append(symbols[:])
            result = self.ready(symbols, diagnostics)
            if len(windows) == 1:
                diagnostics[symbols[0]] = dict(warmup_status="FAILED", sample_attempts=0, recorded_samples=0,
                    warmup_failure_reason="not ready and fresh within warm-up attempts")
                return result[1:]
            return result
        result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 2)
        evidence = result["discovery"]
        self.assertEqual(evidence["candidate_observations"], 4)
        self.assertEqual(set(result["live_observation_symbols"]), set(windows[-1]))
        self.assertEqual({r["symbol"] for r in result["profiles"]}, set(windows[-1]))
        self.assertNotIn(windows[0][0], windows[1])
        self.assertEqual(evidence["replacements"][0]["added"], [s for s in windows[1] if s not in windows[0]])

    async def test_all_warmups_fail_two_windows_no_infinite_acquisition(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            for s in symbols:
                diagnostics[s] = dict(warmup_status="FAILED", warmup_failure_reason="not ready and fresh within warm-up attempts")
            raise TimeoutError("No pair completed the warm-up in time.")
        result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 2)
        self.assertEqual(result["selector_results"], [])
        self.assertEqual(result["metadata"]["status"], "PARTIAL")

    async def test_technical_error_is_not_reclassified_as_quiet_market(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            diagnostics[symbols[0]] = dict(runtime_stream_failure_reason="broken sequence")
            raise RuntimeError("broken sequence")
        result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["metadata"]["status"], "OBSERVATION_FAILED")
        self.assertEqual(result["discovery"]["replacements"], [])
        self.assertEqual(result["discovery"]["observation_windows"][0]["status"], "TECHNICAL_FAILURE")

    async def test_listing_st_veto_and_incomplete_metadata_are_audited(self):
        self.args.prescreen_only = True
        self.exchange.fixture_markets["A/USDT"]["info"]["st"] = True
        self.exchange.fixture_markets["B/USDT"] = None
        self.exchange.fixture_markets["C/USDT"]["base"] = "WRONG"
        del self.exchange.fixture_markets["D/USDT"]["base"]
        self.exchange.spotPublicGetDefaultSymbols = AsyncMock(return_value={"data": ["AUSDT", "BUSDT", "CUSDT", "DUSDT"]})
        result, mock = await self.run_case(AsyncMock(side_effect=AssertionError("no observer")))
        self.assertEqual(result["metadata"]["status"], "PRESCREEN_COMPLETE", result["metadata"]["errors"])
        mock.assert_not_awaited()
        audit = {r["symbol"]: r for r in result["discovery"]["universe_audit"]}
        self.assertEqual(audit["A/USDT"]["reason"], "LISTING_RISK_VETO")
        self.assertEqual(audit["B/USDT"]["reason"], "INVALID_MARKET_RECORD")
        self.assertEqual(audit["C/USDT"]["reason"], "UNSUPPORTED_OR_INCONSISTENT_INSTRUMENT")
        self.assertEqual(audit["D/USDT"]["reason"], "UNSUPPORTED_OR_INCONSISTENT_INSTRUMENT")
        self.assertEqual(result["pipeline_counts"]["total_markets"], 4)

    async def test_empty_universe_and_missing_volume_never_become_valid(self):
        self.exchange.fixture_tickers = {}
        result, mock = await self.run_case(AsyncMock(side_effect=AssertionError("no candidates")))
        self.assertEqual(result["metadata"]["status"], "NO_CANDIDATES")
        mock.assert_not_awaited()

    async def test_history_checked_once_per_new_candidate_not_survivor(self):
        self.args.min_market_history_days = 10
        async def history(exchange, symbol, config):
            return dict(history_gate_status="PASS_HISTORY_PROVEN", failure_reason=None)
        async def observe(exchange, symbols, diagnostics, **kwargs):
            return self.ready(symbols, diagnostics)
        with patch.object(runner, "fetch_market_history_evidence", AsyncMock(side_effect=history)) as fetch:
            result, mock = await self.run_case(observe)
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])
        self.assertEqual(fetch.await_count, 2)
        self.assertEqual(result["pipeline_counts"]["history_pass_count"], 2)

    async def test_missing_observation_diagnostics_cannot_pass_as_valid_data(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            return [profile(s) for s in symbols]
        result, mock = await self.run_case(observe)
        self.assertEqual(result["metadata"]["status"], "OBSERVATION_FAILED")
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["selector_results"], [])

    async def test_budget_caps_observation_even_when_all_candidates_fail(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            for s in symbols:
                diagnostics[s] = dict(warmup_status="FAILED", warmup_failure_reason="not ready and fresh within warm-up attempts")
            raise TimeoutError("warmup")
        with patch.object(runner, "load_discovery_config", return_value=DiscoveryConfig(max_windows=3, max_candidate_observations=3)):
            result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 2)
        self.assertEqual(result["discovery"]["candidate_observations"], 3)

    async def test_nonrankable_profile_is_not_replaced_based_on_its_score(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            return self.ready(symbols, diagnostics)
        result, mock = await self.run_case(observe)
        # Changing the selector's decision must not cause an extra observation window.
        with patch.object(runner, "select_pairs", return_value=[]):
            result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["discovery"]["replacements"], [])

    async def test_failed_history_alternatives_do_not_silently_shrink_existing_cohort(self):
        self.args.min_market_history_days = 10
        checked, windows = [], []
        async def history(exchange, symbol, config):
            checked.append(symbol)
            return dict(history_gate_status="PASS_HISTORY_PROVEN" if len(checked) <= 2 else "AGE_UNAVAILABLE",
                        failure_reason=None if len(checked) <= 2 else "unavailable")
        async def observe(exchange, symbols, diagnostics, **kwargs):
            windows.append(symbols[:])
            result = self.ready(symbols, diagnostics)
            diagnostics[symbols[0]] = dict(warmup_status="FAILED", warmup_failure_reason="not ready and fresh within warm-up attempts")
            return result[1:]
        with patch.object(runner, "fetch_market_history_evidence", AsyncMock(side_effect=history)):
            result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["live_observation_symbols"], windows[0])
        self.assertEqual(result["metadata"]["status"], "PARTIAL")
        self.assertEqual(result["discovery"]["replacements"][-1]["outcome"], "NO_USABLE_ALTERNATIVE")


if __name__ == "__main__":
    unittest.main()
