"""PROBED_DISCOVERY_V1: observability probe before the frozen cohort; real runner/selector, acquisition offline."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from pair_selection.selector_files.discovery_policy import BALANCED, LEGACY, PROBED, DiscoveryConfig
from research import run_pair_selection as runner
from research.research_files.probed_discovery import ProbeConfig
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, EXAMPLE, profile

QUIET = "not ready and fresh within warm-up attempts"


class ProbeConfigTests(unittest.TestCase):
    def test_invalid_configuration_fails_closed(self):
        for kwargs in (dict(probe_sample_attempts=0), dict(probe_batch_size=True), dict(probe_batch_size=11),
                       dict(max_probe_candidates=51), dict(min_probe_recorded_fraction=0),
                       dict(min_probe_recorded_fraction=1.5), dict(min_probe_recorded_fraction=float("nan")),
                       dict(members_per_cell=6), dict(trade_sample_limit=0), dict(min_post_fill_feasibility=0),
                       dict(min_post_fill_feasibility=True), dict(min_post_fill_feasibility=1.01)):
            with self.assertRaises(ValueError):
                ProbeConfig(**kwargs)

    def test_probe_config_is_exact_and_only_valid_with_probed_policy(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.json"
            full = dict(probe_sample_attempts=10, probe_batch_size=2, max_probe_candidates=4,
                        min_probe_recorded_fraction=0.9, members_per_cell=1, min_post_fill_feasibility=None,
                        trade_sample_limit=200)
            path.write_text(json.dumps(full), encoding="utf-8")
            args = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--discovery-policy", PROBED,
                                               "--probe-config", str(path), "--live-candidate-count", "2"])
            self.assertEqual(runner.load_probe_config(args), ProbeConfig(10, 2, 4, 0.9))
            runner.validate_arguments(args)
            for policy in (LEGACY, BALANCED):
                other = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--discovery-policy", policy,
                                                    "--probe-config", str(path)])
                with self.assertRaises(ValueError):
                    runner.validate_arguments(other)
            path.write_text(json.dumps(dict(probe_sample_attempts=10)), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.load_probe_config(args)
            path.write_text(json.dumps(dict(full, max_probe_candidates=1)), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.validate_arguments(args)  # the probe budget must be able to fill the first cohort


class ProbedRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args(["--selector-config", str(EXAMPLE),
            "--discovery-policy", PROBED, "--live-candidate-count", "2", "--duration-seconds", "4"])
        self.config, self.evidence = runner.load_selector_config(EXAMPLE)
        self.exchange = OfflineValidatedMexc()
        for market, base in zip(self.exchange.fixture_markets.values(), ("A", "B", "C", "D")):
            market["base"] = base
        self.calls = []

    async def run_case(self, observe, probe=ProbeConfig(), **kwargs):
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe)) as mock, \
                patch.object(runner, "load_probe_config", return_value=probe):
            result = await runner.run_selection(self.args, self.config, self.evidence, [], exchange=self.exchange,
                                                **kwargs)
        return result, mock

    def observer(self, quiet=(), fractions=None):
        """Records each call; quiet symbols never warm up; fractions[s] = recorded/attempts in a probe."""
        fractions = fractions or {}

        async def observe(exchange, symbols, diagnostics, **kwargs):
            self.calls.append(dict(symbols=list(symbols), attempts=kwargs["sample_attempts"],
                                   on_market_state=kwargs["on_market_state"],
                                   freshness=(kwargs["max_ticker_age_ms"], kwargs["max_depth_age_ms"],
                                              kwargs["max_flow_age_ms"])))
            attempts, out = kwargs["sample_attempts"], []
            for s in symbols:
                if s in quiet:
                    diagnostics[s] = dict(warmup_status="FAILED", warmup_failure_reason=QUIET,
                                          sample_attempts=0, recorded_samples=0)
                    continue
                diagnostics[s] = dict(warmup_status="READY", sample_attempts=attempts,
                                      recorded_samples=int(attempts * fractions.get(s, 1.0)))
                out.append(profile(s))
            if not out:
                raise TimeoutError("No pair completed the warm-up in time.")
            return out
        return observe

    async def test_probe_then_one_frozen_window_with_native_limits(self):
        result, mock = await self.run_case(self.observer())
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])
        probe, final = self.calls
        self.assertEqual(probe["attempts"], 60)
        self.assertIsNone(probe["on_market_state"])
        self.assertEqual(final["attempts"], 8)
        self.assertEqual(probe["freshness"], final["freshness"])
        self.assertEqual(probe["freshness"], (2000, 2000, 2000))
        evidence = result["discovery"]
        self.assertEqual(evidence["policy"], PROBED)
        self.assertEqual(evidence["probe"]["admitted"], final["symbols"])
        self.assertEqual(final["symbols"], probe["symbols"][:2])  # allocation order, first passes
        self.assertEqual(len(evidence["observation_windows"]), 1)
        self.assertEqual(result["live_observation_symbols"], final["symbols"])
        self.assertEqual({r["symbol"] for r in result["profiles"]}, set(final["symbols"]))
        self.assertEqual(self.exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])

    async def test_quiet_and_low_coverage_candidates_are_rejected_before_the_window(self):
        order = []

        async def first(exchange, symbols, diagnostics, **kwargs):
            order.extend(symbols)
            raise TimeoutError("record order only")
        await self.run_case(first)
        quiet, thin = order[0], order[1]
        self.calls.clear()
        result, mock = await self.run_case(self.observer(quiet={quiet}, fractions={thin: 0.5}))
        probe = result["discovery"]["probe"]
        self.assertEqual(probe["rejected"], {quiet: "WARMUP_NOT_READY_OR_FRESH",
                                             thin: "INSUFFICIENT_READY_FRESH_OBSERVATION"})
        self.assertEqual(self.calls[-1]["symbols"], order[2:4])
        rows = {r["symbol"]: r for r in result["prescreen_candidates"]}
        self.assertEqual(rows[quiet]["status"], "PROBE_REJECTED")
        self.assertFalse(rows[thin]["selected_for_live_observation"])
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])

    async def test_probe_batches_and_budget_are_bounded(self):
        result, mock = await self.run_case(self.observer(quiet={"A/USDT", "B/USDT", "C/USDT", "D/USDT"}),
                                           probe=ProbeConfig(probe_batch_size=1, max_probe_candidates=3))
        self.assertEqual([len(c["symbols"]) for c in self.calls], [1, 1, 1])
        self.assertEqual(result["discovery"]["probe"]["probed_candidates"], 3)
        self.assertEqual(result["discovery"]["probe"]["outcome"], "PROBE_BUDGET_OR_POOL_EXHAUSTED")
        self.assertEqual(result["metadata"]["status"], "NO_CANDIDATES")
        self.assertEqual(result["selector_results"], [])

    async def test_probing_stops_once_the_cohort_is_filled(self):
        result, mock = await self.run_case(self.observer(), probe=ProbeConfig(probe_batch_size=1))
        self.assertEqual([c["attempts"] for c in self.calls], [60, 60, 8])
        self.assertEqual(len(result["discovery"]["probe"]["unprobed_remaining"]), 2)

    async def test_technical_probe_failure_stops_acquisition(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            self.calls.append(symbols)
            diagnostics[symbols[0]] = dict(runtime_stream_failure_reason="broken sequence")
            raise RuntimeError("broken sequence")
        result, mock = await self.run_case(observe)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["metadata"]["status"], "OBSERVATION_FAILED")
        self.assertEqual(result["discovery"]["probe"]["batches"][0]["status"], "TECHNICAL_FAILURE")
        self.assertEqual(result["selector_results"], [])

    async def test_technical_diagnosis_without_exception_is_not_hidden(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            for s in symbols:
                diagnostics[s] = dict(warmup_status="FAILED", warmup_failure_reason="BookIntegrityError: GAP")
            raise TimeoutError("No pair completed the warm-up in time.")
        result, mock = await self.run_case(observe)
        self.assertEqual(mock.await_count, 1)
        self.assertEqual(result["metadata"]["status"], "OBSERVATION_FAILED")

    async def test_window_callback_once_and_probe_samples_never_reach_activity(self):
        windows, states = [], []
        result, mock = await self.run_case(self.observer(), on_market_state=states.append,
                                           on_observation_window=windows.append)
        self.assertEqual(windows, [self.calls[-1]["symbols"]])
        self.assertIsNone(self.calls[0]["on_market_state"])
        self.assertEqual(self.calls[-1]["on_market_state"], states.append)

    async def test_history_checked_once_per_probed_candidate(self):
        self.args.min_market_history_days = 10

        async def history(exchange, symbol, config):
            return dict(history_gate_status="PASS_HISTORY_PROVEN", failure_reason=None)
        with patch.object(runner, "fetch_market_history_evidence", AsyncMock(side_effect=history)) as fetch:
            result, mock = await self.run_case(self.observer())
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])
        self.assertEqual(fetch.await_count, 4)  # one batch of the whole pool, none again for the final window
        self.assertEqual(result["pipeline_counts"]["history_pass_count"], 4)

    async def test_selector_outcome_never_changes_acquisition(self):
        await self.run_case(self.observer())
        baseline = [c["symbols"] for c in self.calls]
        self.calls.clear()
        with patch.object(runner, "select_pairs", return_value=[]):
            await self.run_case(self.observer())
        self.assertEqual([c["symbols"] for c in self.calls], baseline)

    async def test_final_window_failure_stays_partial_without_replacement(self):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            out = await self.observer()(exchange, symbols, diagnostics, **kwargs)
            if kwargs["sample_attempts"] != 60:  # final window: the first member goes quiet
                diagnostics[symbols[0]] = dict(warmup_status="FAILED", warmup_failure_reason=QUIET)
                return out[1:]
            return out
        result, mock = await self.run_case(observe)
        self.assertEqual(result["metadata"]["status"], "PARTIAL")
        self.assertEqual(len(result["discovery"]["observation_windows"]), 1)
        self.assertEqual(result["discovery"]["replacements"], [])

    async def test_region_members_compete_on_observability_within_a_finite_budget(self):
        allocation = []

        async def first(exchange, symbols, diagnostics, **kwargs):
            raise TimeoutError("record only")
        self.exchange.fixture_tickers["B/USDT"]["quoteVolume"] = 50001  # same region as A in a 1x1 grid
        with patch.object(runner, "load_discovery_config", return_value=DiscoveryConfig(spread_bins=1, volume_bins=1)):
            result, mock = await self.run_case(self.observer(fractions={"A/USDT": 0.85, "B/USDT": 0.95,
                                                                        "C/USDT": 0.9, "D/USDT": 1.0}),
                                               probe=ProbeConfig(members_per_cell=3, probe_batch_size=5))
        probe = result["discovery"]["probe"]
        self.assertEqual(len(probe["queue"]), 3)               # one region, three members probed, never four
        self.assertEqual(probe["probed_candidates"], 3)
        best = max(probe["queue"], key=lambda s: probe["results"][s]["recorded_fraction"])
        self.assertEqual(probe["admitted"], [best])            # one representative per region
        self.assertEqual(self.calls[-1]["symbols"], [best])
        others = [s for s in probe["queue"] if s != best]
        rows = {r["symbol"]: r for r in result["prescreen_candidates"]}
        self.assertTrue(all(rows[s]["status"] == "PROBE_PASSED_NOT_CHOSEN" for s in others))

    async def test_trade_feasibility_vetoes_only_near_impossible_candidates(self):
        def trades(rate_per_side):
            count = int(rate_per_side * 2 * 100)
            return [dict(timestamp=int(i * 100_000 / max(count, 1)), side="buy" if i % 2 else "sell")
                    for i in range(count + 1)]
        quiet = [dict(timestamp=0, side="sell"), dict(timestamp=100_000, side="buy")]  # 0.01 trades/s per side
        samples = {"A/USDT": trades(1.0), "B/USDT": quiet, "C/USDT": [], "D/USDT": trades(1.0)}
        requests = []

        async def fetch_trades(symbol, limit=None):
            requests.append((symbol, limit))
            return samples[symbol]
        self.exchange.fetch_trades = fetch_trades
        result, mock = await self.run_case(self.observer(), probe=ProbeConfig(min_post_fill_feasibility=0.05,
                                                                              trade_sample_limit=300))
        probe = result["discovery"]["probe"]
        self.assertTrue(all(limit == 300 for _, limit in requests))
        self.assertEqual(probe["rejected"].get("B/USDT"), "POST_FILL_SAMPLES_INFEASIBLE_IN_WINDOW")
        self.assertEqual(probe["rejected"].get("C/USDT"), "TRADE_RATE_UNAVAILABLE")
        self.assertEqual(sorted(probe["admitted"]), ["A/USDT", "D/USDT"])
        self.assertEqual(probe["trade_feasibility"]["A/USDT"]["feasibility"]["required_per_side"], 3)
        self.assertEqual(probe["trade_feasibility"]["A/USDT"]["feasibility"]["duration_seconds"], 4.0)

    async def test_trade_request_failure_is_technical(self):
        self.exchange.fetch_trades = AsyncMock(side_effect=OSError("network"))
        result, mock = await self.run_case(self.observer(), probe=ProbeConfig(min_post_fill_feasibility=0.05))
        self.assertEqual(result["metadata"]["status"], "OBSERVATION_FAILED")
        mock.assert_not_awaited()

    async def test_balanced_and_legacy_reports_carry_no_probe(self):
        for policy in (BALANCED, LEGACY):
            self.args.discovery_policy = policy
            self.calls.clear()
            result, mock = await self.run_case(self.observer())
            self.assertNotIn("probe", result.get("discovery", {}))
            self.assertTrue(all(c["attempts"] == 8 for c in self.calls))


if __name__ == "__main__":
    unittest.main()
