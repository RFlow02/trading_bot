"""Mocked public history scanning before observation; never connects to MEXC."""

import asyncio
import contextlib
from dataclasses import asdict
import io
import json
import unittest
from unittest.mock import AsyncMock, patch

import ccxt

from pair_selection.selector_files.market_history import DAY_MS, market_history_configuration
from pair_selection.selector_files.pair_selector import select_pairs
from research import run_pair_selection as runner
from research.research_files.market_history_gate import fetch_market_history_evidence
from research.research_tests.test_pair_selection_runner import EXAMPLE, OfflineValidatedMexc, profile

REFERENCE = 1_800_000_123_456
CUTOFF = REFERENCE - 30 * DAY_MS


def candle(timestamp=CUTOFF):
    return [timestamp, 10, 12, 9, 11, 5]


class HistoryExchange(OfflineValidatedMexc):
    def __init__(self):
        super().__init__()
        self.responses = {}
        self.history_calls = []
        self.inflight = self.max_inflight = 0

    async def fetch_ohlcv(self, symbol, **kwargs):
        self.history_calls.append((symbol, kwargs))
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        try:
            await asyncio.sleep(0)
            response = self.responses.get(symbol, [candle()])
            if isinstance(response, Exception):
                raise response
            return response
        finally:
            self.inflight -= 1


class MarketHistoryRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--live-candidate-count", "2"])
        self.config, self.config_evidence = runner.load_selector_config(EXAMPLE)

    async def run_case(self, exchange=None):
        exchange = exchange or HistoryExchange()

        async def observe(exchange, symbols, diagnostics, **kwargs):
            return [profile(symbol) for symbol in symbols]

        mock = AsyncMock(side_effect=observe)
        with patch.object(runner, "observe_pair_profiles", mock), \
                patch.object(runner, "git_head", return_value="offline-head"), \
                patch.object(runner, "utc_now", side_effect=["start", "end"]), \
                patch.object(runner, "utc_now_ms", return_value=REFERENCE) as clock, \
                patch.object(runner, "monotonic", side_effect=[0.0, 1.0]):
            report = await runner.run_selection(self.args, self.config, self.config_evidence, [], exchange=exchange)
        return report, exchange, mock, clock

    async def test_omitted_argument_and_legacy_namespaces_preserve_run1_run2(self):
        self.assertIsNone(self.args.min_market_history_days)
        for ratio in (.01, .06666666666666667):
            with self.subTest(ratio=ratio):
                self.args.max_depth_participation_ratio = ratio
                report, exchange, observe, clock = await self.run_case()
                self.assertEqual(exchange.history_calls, [])
                clock.assert_not_called()
                self.assertEqual(report["live_observation_symbols"], ["A/USDT", "B/USDT"])
                self.assertEqual(exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])
                self.assertNotIn("history_gate_status", report["prescreen_candidates"][0])
                self.assertEqual(report["configuration"]["market_history"], {"status": "DISABLED", "min_market_history_days": None})
                self.assertEqual(observe.call_args.kwargs["max_warmup_attempts"], 60)
                self.assertEqual(observe.call_args.kwargs["max_depth_participation_ratio"], ratio)
                self.assertEqual(report["selector_results"], [asdict(r) for r in select_pairs([profile("A/USDT"), profile("B/USDT")], self.config)])
                del self.args.min_market_history_days
                legacy_report, _, _, _ = await self.run_case()
                self.assertEqual(report, legacy_report)
                self.args.min_market_history_days = None

    def test_cli_accepts_30_and_rejects_bad_values(self):
        args = runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--min-market-history-days", "30"])
        self.assertEqual(args.min_market_history_days, 30)
        runner.validate_arguments(args)
        for value in (0, -1, 30.0, 30.5, True, False, "30"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                args.min_market_history_days = value
                runner.validate_arguments(args)
        for value in ("30.5", "True"):
            with self.subTest(cli=value), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--min-market-history-days", value])

    async def test_failed_pair_stays_visible_and_does_not_consume_live_slot(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.responses["A/USDT"] = []
        report, exchange, observe, clock = await self.run_case(exchange)
        self.assertEqual(report["live_observation_symbols"], ["B/USDT", "C/USDT"])
        self.assertEqual(observe.call_args.args[1], ["B/USDT", "C/USDT"])
        self.assertEqual([s for s, _ in exchange.history_calls], ["A/USDT", "B/USDT", "C/USDT"])
        rows = report["prescreen_candidates"]
        self.assertEqual([r["prescreen_rank"] for r in rows], [1, 2, 3, 4])
        self.assertEqual(rows[0]["history_gate_status"], "AGE_UNAVAILABLE")
        self.assertFalse(rows[0]["selected_for_live_observation"])
        self.assertTrue(rows[0]["request_succeeded"])
        self.assertEqual(rows[3]["history_gate_status"], "HISTORY_NOT_CHECKED_TARGET_REACHED")
        clock.assert_called_once_with()
        self.assertEqual(report["metadata"]["status"], "COMPLETE", report["metadata"]["errors"])

    async def test_fetch_failure_excludes_symbol_and_continues(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.responses["A/USDT"] = ccxt.NetworkError("offline failure")
        report, exchange, _, _ = await self.run_case(exchange)
        self.assertEqual(report["live_observation_symbols"], ["B/USDT", "C/USDT"])
        row = report["prescreen_candidates"][0]
        self.assertTrue(row["request_attempted"])
        self.assertFalse(row["request_succeeded"])
        self.assertIn("NetworkError", row["failure_reason"])
        self.assertEqual(row["history_gate_status"], "AGE_UNAVAILABLE")

    async def test_newer_only_and_malformed_responses_are_excluded(self):
        self.args.min_market_history_days = 30
        for response in ([candle(CUTOFF + 1)], None, {"data": [candle()]}, [candle(), [CUTOFF]]):
            with self.subTest(response=response):
                exchange = HistoryExchange(); exchange.responses["A/USDT"] = response
                report, _, _, _ = await self.run_case(exchange)
                row = report["prescreen_candidates"][0]
                self.assertEqual(row["history_gate_status"], "AGE_UNAVAILABLE")
                self.assertEqual(report["live_observation_symbols"], ["B/USDT", "C/USDT"])
                self.assertFalse(row["selected_for_live_observation"])

    async def test_scan_exact_rank_order_until_five_passes_and_no_further_requests(self):
        self.args.min_market_history_days = 30
        self.args.live_candidate_count, self.args.prescreen_count, self.args.min_spread_bps = 5, 8, 0
        exchange = HistoryExchange()
        for symbol, spread in zip(("E/USDT", "F/USDT", "G/USDT", "H/USDT", "I/USDT"), (4, 3, 2, 1, .5)):
            exchange.fixture_markets[symbol] = {**exchange.fixture_markets["A/USDT"], "symbol": symbol, "id": symbol.replace("/", "")}
            exchange.fixture_tickers[symbol] = {"bid": 100 - spread / 200, "ask": 100 + spread / 200, "quoteVolume": 50000}
        exchange.responses.update({"B/USDT": [], "D/USDT": ccxt.RequestTimeout("offline timeout")})
        report, exchange, observe, _ = await self.run_case(exchange)
        self.assertEqual([s for s, _ in exchange.history_calls], [f"{s}/USDT" for s in "ABCDEFG"])
        self.assertEqual(exchange.max_inflight, 1)
        self.assertEqual(report["live_observation_symbols"], [f"{s}/USDT" for s in "ACEFG"])
        self.assertEqual(observe.call_args.args[1], [f"{s}/USDT" for s in "ACEFG"])
        rows = report["prescreen_candidates"]
        self.assertEqual([r["prescreen_rank"] for r in rows], list(range(1, 10)))
        self.assertEqual(rows[7]["history_gate_status"], "HISTORY_NOT_CHECKED_TARGET_REACHED")
        self.assertEqual(rows[8]["history_gate_status"], "PRESCREEN_COUNT_CUTOFF")
        self.assertFalse(rows[7]["request_attempted"])
        self.assertIsNone(rows[7]["request_succeeded"])
        self.assertFalse(rows[8]["request_attempted"])
        counts = report["pipeline_counts"]
        self.assertEqual(counts["prescreen_candidate_count"], 9)
        self.assertEqual(counts["history_candidates_checked"], 7)
        self.assertEqual(counts["history_pass_count"], 5)
        self.assertEqual(counts["history_unavailable_count"], 2)
        self.assertEqual(counts["history_not_checked_after_target_count"], 1)
        self.assertTrue(all(r["history_gate_status"] == "PASS_HISTORY_PROVEN" for r in rows if r["selected_for_live_observation"]))

    async def test_no_query_beyond_prescreen_even_when_live_target_not_reached(self):
        self.args.min_market_history_days, self.args.prescreen_count = 30, 2
        exchange = HistoryExchange(); exchange.responses = {s: [] for s in exchange.fixture_markets}
        report, exchange, observe, _ = await self.run_case(exchange)
        self.assertEqual([s for s, _ in exchange.history_calls], ["A/USDT", "B/USDT"])
        self.assertEqual([r["history_gate_status"] for r in report["prescreen_candidates"]],
                         ["AGE_UNAVAILABLE", "AGE_UNAVAILABLE", "PRESCREEN_COUNT_CUTOFF", "PRESCREEN_COUNT_CUTOFF"])
        self.assertEqual(report["metadata"]["status"], "NO_CANDIDATES")
        self.assertEqual(report["live_observation_symbols"], [])
        observe.assert_not_awaited()
        self.assertEqual(exchange.calls[-1], "close")

    async def test_fewer_proven_symbols_observed_without_filling_slots_with_failures(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.responses.update({s: [] for s in ("A/USDT", "C/USDT", "D/USDT")})
        report, _, observe, _ = await self.run_case(exchange)
        self.assertEqual(report["live_observation_symbols"], ["B/USDT"])
        self.assertEqual(observe.call_args.args[1], ["B/USDT"])
        self.assertIn("only 1 history-proven", report["configuration"]["live_count_availability"])

    async def test_reference_is_frozen_once_at_prescreen_start_and_provenance_is_exact(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange()
        original_load = exchange.load_markets

        async def load():
            clock.assert_called_once_with()
            return await original_load()

        async def observe(exchange, symbols, diagnostics, **kwargs):
            return [profile(s) for s in symbols]

        with patch.object(runner, "utc_now_ms", return_value=REFERENCE) as clock, \
                patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe)):
            exchange.load_markets = load
            report = await runner.run_selection(self.args, self.config, self.config_evidence, [], exchange=exchange)
        clock.assert_called_once_with()
        config = report["configuration"]["market_history"]
        self.assertEqual(config, market_history_configuration(REFERENCE, 30))
        for symbol, request in exchange.history_calls:
            self.assertEqual(request, {"timeframe": "1d", "since": config["request_since_ms"], "limit": 2,
                                       "params": {"endTime": CUTOFF + 1, "paginate": False}})
        for row in report["prescreen_candidates"][:2]:
            self.assertEqual(row["cutoff_ms"], CUTOFF)
            self.assertEqual(row["proof_candle_open_ms"], CUTOFF)
            self.assertEqual(row["oldest_returned_candle_open_ms"], CUTOFF)
            self.assertEqual(row["candle_count_returned"], 1)
            self.assertEqual(row["proof_candle_open_utc"], config["cutoff_time_utc"])
        json.dumps(runner.strict_report(report), allow_nan=False)
        self.assertNotIn('"listing_timestamp', json.dumps(report))

    async def test_programming_failure_is_global_visible_and_never_observes(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.responses["A/USDT"] = TypeError("offline invariant failure")
        report, exchange, observe, _ = await self.run_case(exchange)
        self.assertEqual(report["metadata"]["status"], "MARKET_HISTORY_FAILED")
        self.assertIn("TypeError", report["metadata"]["errors"][0])
        self.assertEqual(len(exchange.history_calls), 1)
        observe.assert_not_awaited()
        self.assertEqual(exchange.calls[-1], "close")

    async def test_unsupported_owned_adapter_fails_visibly_without_request(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.has["fetchOHLCV"] = False
        report, exchange, observe, _ = await self.run_case(exchange)
        self.assertEqual(report["metadata"]["status"], "MARKET_HISTORY_FAILED")
        self.assertEqual(exchange.history_calls, [])
        observe.assert_not_awaited()

    async def test_terminal_reports_history_as_lower_bound_and_keeps_failed_symbol(self):
        self.args.min_market_history_days = 30
        exchange = HistoryExchange(); exchange.responses["A/USDT"] = []
        report, _, _, _ = await self.run_case(exchange)
        with patch.object(runner, "configure_console_output"), contextlib.redirect_stdout(io.StringIO()) as stream:
            runner.print_summary(report)
        text = stream.getvalue()
        self.assertIn("lower-bound proof", text)
        self.assertIn("HISTORY STATUS", text)
        self.assertIn("AGE_UNAVAILABLE", text)
        self.assertIn("A/USDT", text)
        self.assertIn("PASS_HISTORY_PROVEN", text)
        self.assertIn("not an exact listing timestamp", text)

    async def test_installed_ccxt_spot_query_and_parser_contract_without_network(self):
        exchange = OfflineValidatedMexc()
        await exchange.load_markets()
        symbol = "A/USDT"
        exchange.markets[symbol]["type"] = "spot"
        configuration = market_history_configuration(REFERENCE, 30)
        since = configuration["request_since_ms"]
        exchange.options["fetchOHLCV"] = {"paginate": True}
        # Out-of-order raw spot rows, including an older out-of-window row.
        rows = [[t, "10", "12", "9", "11", "5", t + DAY_MS, "55"]
                for t in (CUTOFF, since - DAY_MS, since)]
        exchange.spotPublicGetKlines = AsyncMock(return_value=rows)
        result = await fetch_market_history_evidence(exchange, symbol, configuration)
        self.assertEqual(result["history_gate_status"], "PASS_HISTORY_PROVEN")
        self.assertEqual(result["candle_count_returned"], 2)
        self.assertEqual(result["oldest_returned_candle_open_ms"], since)
        self.assertEqual(exchange.spotPublicGetKlines.await_count, 1)
        request = exchange.spotPublicGetKlines.call_args.args[0]
        self.assertEqual(request["startTime"], since)
        self.assertEqual(request["endTime"], CUTOFF + 1)
        self.assertEqual(request["limit"], 2)
        self.assertNotIn("paginate", request)
        self.assertNotIn("until", request)
        # Seconds are not guessed/reinterpreted as milliseconds by CCXT: since
        # filtering removes them and no positive proof is manufactured.
        exchange.spotPublicGetKlines.return_value = [[CUTOFF // 1000, "10", "12", "9", "11", "5"]]
        result = await fetch_market_history_evidence(exchange, symbol, configuration)
        self.assertEqual(result["history_gate_status"], "AGE_UNAVAILABLE")
        self.assertEqual(result["candle_count_returned"], 0)
        await exchange.close()


if __name__ == "__main__":
    unittest.main()
