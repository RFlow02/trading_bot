"""Public exporter contracts; real pinned constructor/parser, stubbed endpoints."""

import asyncio
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import timedelta
from io import StringIO
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

import ccxt

from market_data.market_files.book_integrity import RecoveryPolicy
from market_data.market_files.validated_mexc import ValidatedMexc, CCXT_VERSION, SOURCE_PINS
from pair_selection.selector_files.market_history import DAY_MS, evaluate_market_history, market_history_configuration
from pair_selection.selector_files.market_universe_updated import filter_gate0
from research import discovery_manager as manager
from research import export_discovery_inputs as cli
from research.research_files import discovery_input_export as exporter
from research.research_files.discovery_state import Registry, atomic_write, campaign, encoded, read_artifact, utc
from research.research_files.market_history_gate import fetch_market_history_evidence

NOW = utc("2026-10-06T12:00:00Z")
REFERENCE = int(NOW.timestamp() * 1000)
CUTOFF = REFERENCE - 30 * DAY_MS
SYMBOLS = ("DOT/USDT", "NMR/USDT", "INJ/USDT")


def fixture_markets():
    return {symbol: {"symbol": symbol, "id": f"native-{index}-usdt", "base": symbol.split("/")[0],
                    "quote": "USDT", "spot": True, "active": True,
                    "info": {"orderTypes": ["LIMIT", "LIMIT_MAKER"], "price": 123, "volume": 999},
                    "bid": 100, "ask": 101, "spread_bps": 99, "quoteVolume": 999}
            for index, symbol in enumerate(SYMBOLS)}


class OfflineExportMexc(ValidatedMexc):
    def __init__(self):
        super().__init__({"enableRateLimit": True, "options": {"defaultType": "spot", "maxRetriesOnFailure": 0}})
        self.calls = []
        self.raw_markets = fixture_markets()
        self.candles = {symbol: [[CUTOFF, 10, 12, 9, 11, 0], [CUTOFF - DAY_MS, 11, 12, 9, 10, 5]]
                        for symbol in SYMBOLS}
        self.errors = {}
        self.inflight = self.max_inflight = 0
        self.closed_count = 0

    async def load_markets(self, *args, **kwargs):
        self.calls.append("load_markets")
        return deepcopy(self.raw_markets)

    async def spotPublicGetDefaultSymbols(self):
        self.calls.append("default_symbols")
        return {"data": [market["id"] for market in self.raw_markets.values()]}

    async def fetch_ohlcv(self, symbol, **kwargs):
        self.calls.append((symbol, deepcopy(kwargs)))
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        # Yield one event-loop turn without clocks/sleeps or network activity.
        turn = asyncio.get_running_loop().create_future()
        asyncio.get_running_loop().call_soon(turn.set_result, None)
        try:
            await turn
            if symbol in self.errors:
                raise self.errors[symbol]
            return deepcopy(self.candles[symbol])
        finally:
            self.inflight -= 1

    async def fetch(self, *args, **kwargs):
        raise AssertionError("network forbidden")

    async def create_order(self, *args, **kwargs):
        raise AssertionError("orders forbidden")

    async def fetch_balance(self, *args, **kwargs):
        raise AssertionError("private endpoint forbidden")

    async def fetch_tickers(self, *args, **kwargs):
        raise AssertionError("ticker acquisition forbidden")

    async def close(self):
        self.closed_count += 1
        await super().close()


class ExportTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.exchange = OfflineExportMexc()
        self.addAsyncCleanup(self.exchange.close)
        self.universe = self.root / "universe.json"
        self.history = self.root / "history.json"
        self.prescreen = self.root / "prescreen.json"
        self.revision = patch.object(exporter, "git_head", return_value="fixture-git-head")
        self.revision.start()
        self.addCleanup(self.revision.stop)
        self.network = patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)
        self.write_universe()
        self.write_prescreen()

    def write_universe(self, markets=None):
        atomic_write(self.universe, {**exporter.metadata(exporter.UNIVERSE_SOURCE, NOW),
            "markets": exporter.structural_markets(markets or fixture_markets()),
            "api_symbols": [market["id"] for market in fixture_markets().values()]})

    def write_prescreen(self, rows=None):
        rows = rows if rows is not None else [{"symbol": symbol, "prescreen_rank": index,
            "spread_bps": 20 - index, "quote_volume": 500000,
            "selected_for_live_observation": index == 1, "within_prescreen_count": index == 1}
            for index, symbol in enumerate(SYMBOLS, 1)]
        atomic_write(self.prescreen, {"metadata": {"format": "pair_selector_live_runner_v1",
            "entrypoint": "python -B -m research.run_pair_selection", "git_head": "selector-revision",
            "utc_start": "2026-10-06T10:00:00Z", "utc_end": "2026-10-06T10:30:00Z"},
            "pipeline_counts": {"eligible_markets": 1500, "prescreen_candidate_count": len(rows)},
            "configuration": {"prescreen": {"prescreen_count": 1, "live_candidate_count": 1}},
            "prescreen_candidates": rows})

    async def history_case(self, **overrides):
        options = dict(prescreen=self.prescreen, exchange=self.exchange)
        options.update(overrides)
        return await exporter.export_history(self.history, self.universe, 30, NOW, **options)


class PublicSafetyTests(ExportTestCase):
    async def test_stock_exchange_is_rejected_and_closed(self):
        exchange = AsyncMock()
        with self.assertRaisesRegex(ValueError, "ValidatedMexc"):
            await exporter.export_universe(self.root / "new.json", NOW, exchange=exchange)
        exchange.close.assert_awaited_once()
        exchange.load_markets.assert_not_awaited()

    async def test_each_credential_is_rejected_before_requests_and_closed(self):
        for key in ("apiKey", "secret", "password", "uid"):
            with self.subTest(key=key):
                exchange = OfflineExportMexc()
                setattr(exchange, key, "fixture-credential")
                with self.assertRaisesRegex(ValueError, "credentials"):
                    await exporter.export_universe(self.root / "new.json", NOW, exchange=exchange)
                self.assertEqual(exchange.calls, [])
                self.assertEqual(exchange.closed_count, 1)

    async def test_nonspot_and_disabled_rate_limit_and_retries_rejected(self):
        for change, message in (("spot", "spot"), ("limit", "enableRateLimit"), ("retry", "retries")):
            with self.subTest(change=change):
                exchange = OfflineExportMexc()
                if change == "spot":
                    exchange.options["defaultType"] = "swap"
                elif change == "limit":
                    exchange.enableRateLimit = False
                else:
                    exchange.options["maxRetriesOnFailure"] = 1
                with self.assertRaisesRegex(ValueError, message):
                    await exporter.export_universe(self.root / "new.json", NOW, exchange=exchange)
                self.assertEqual(exchange.closed_count, 1)

    async def test_existing_fail_stop_supervision_is_required(self):
        self.exchange.book_supervisor.book_policy = RecoveryPolicy.SYMBOL_INVALIDATE_RESEED
        with self.assertRaisesRegex(ValueError, "FAIL_STOP"):
            await exporter.export_universe(self.root / "new.json", NOW, exchange=self.exchange)
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_factory_is_pinned_spot_public_rate_limited_without_credentials(self):
        exchange = exporter.create_public_exchange()
        try:
            exporter.require_public_exchange(exchange)
            self.assertIsInstance(exchange, ValidatedMexc)
            self.assertEqual(exchange.options["defaultType"], "spot")
            self.assertIs(exchange.enableRateLimit, True)
            self.assertFalse(any(getattr(exchange, key, None) for key in ("apiKey", "secret", "password", "uid")))
        finally:
            await exchange.close()

    async def test_source_pin_validation_cannot_be_bypassed(self):
        with patch("market_data.market_files.validated_mexc.SOURCE_PINS", {**SOURCE_PINS, "mexc": "wrong"}):
            with self.assertRaisesRegex(ValueError, "source differs"):
                exporter.create_public_exchange()


class UniverseTests(ExportTestCase):
    async def test_required_contract_provenance_identity_and_api_ids(self):
        output = self.root / "new-universe.json"
        result = await exporter.export_universe(output, NOW, exchange=self.exchange)
        artifact, identity = read_artifact(output)
        self.assertEqual(result["sha256"], identity["sha256"])
        self.assertEqual(artifact["artifact_schema_version"], 1)
        self.assertEqual(artifact["source_id"], exporter.UNIVERSE_SOURCE)
        self.assertEqual(artifact["generated_at_utc"], exporter.stamp(NOW))
        self.assertEqual(artifact["source_version"]["git_head"], "fixture-git-head")
        self.assertEqual(artifact["ccxt_version"], CCXT_VERSION)
        self.assertEqual(artifact["source_pins"], SOURCE_PINS)
        self.assertIn("ValidatedMexc", artifact["validated_mexc_adapter"])
        self.assertEqual(artifact["api_symbols"], sorted(m["id"] for m in fixture_markets().values()))
        for symbol, raw in self.exchange.raw_markets.items():
            self.assertEqual(artifact["markets"][symbol]["id"], raw["id"])
        self.assertEqual(result["structural_fields_available"]["info.orderTypes"], 3)
        self.assertEqual(self.exchange.calls, ["load_markets", "default_symbols"])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_dynamic_data_is_not_exported_even_in_raw_info(self):
        output = self.root / "new.json"
        await exporter.export_universe(output, NOW, exchange=self.exchange)
        artifact, _ = read_artifact(output)
        for market in artifact["markets"].values():
            self.assertEqual(set(market), {"symbol", "id", "base", "quote", "spot", "active", "info"})
            self.assertEqual(set(market["info"]), {"orderTypes"})

    async def test_missing_optional_capabilities_remain_ineligible_and_importable(self):
        for key in ("spot", "active", "info"):
            self.exchange.raw_markets[SYMBOLS[0]].pop(key, None)
        output = self.root / "new.json"
        await exporter.export_universe(output, NOW, exchange=self.exchange)
        artifact, _ = read_artifact(output)
        self.assertIsNone(artifact["markets"][SYMBOLS[0]]["spot"])
        self.assertEqual(artifact["markets"][SYMBOLS[0]]["info"]["orderTypes"], [])
        eligible, _ = filter_gate0(artifact["markets"], artifact["api_symbols"])
        self.assertNotIn(SYMBOLS[0], eligible)

    async def test_malformed_identity_fails_without_artifact_and_closes(self):
        for field in ("id", "base", "quote"):
            with self.subTest(field=field):
                exchange = OfflineExportMexc()
                exchange.raw_markets[SYMBOLS[0]][field] = None
                with self.assertRaisesRegex(ValueError, "identity"):
                    await exporter.export_universe(self.root / "new.json", NOW, exchange=exchange)
                self.assertFalse((self.root / "new.json").exists())
                self.assertEqual(exchange.closed_count, 1)

    async def test_symbol_identity_mismatch_fails_closed(self):
        self.exchange.raw_markets[SYMBOLS[0]]["symbol"] = "wrong"
        with self.assertRaisesRegex(ValueError, "identity"):
            await exporter.export_universe(self.root / "new.json", NOW, exchange=self.exchange)

    async def test_public_acquisition_failure_closes_without_partial_output(self):
        self.exchange.spotPublicGetDefaultSymbols = AsyncMock(side_effect=ccxt.NetworkError("fixture transport"))
        with self.assertRaises(ccxt.NetworkError):
            await exporter.export_universe(self.root / "new.json", NOW, exchange=self.exchange)
        self.assertFalse((self.root / "new.json").exists())
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_invalid_api_response_fails_closed_and_closes(self):
        self.exchange.spotPublicGetDefaultSymbols = AsyncMock(return_value={"data": "invalid"})
        with self.assertRaisesRegex(ValueError, "invalid response"):
            await exporter.export_universe(self.root / "new.json", NOW, exchange=self.exchange)
        self.assertFalse((self.root / "new.json").exists())
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_deterministic_serialization_for_fixed_input_clock_and_revision(self):
        outputs = [self.root / "one.json", self.root / "two.json"]
        for output in outputs:
            exchange = OfflineExportMexc()
            exchange.raw_markets = dict(reversed(list(exchange.raw_markets.items())))
            await exporter.export_universe(output, NOW, exchange=exchange)
        self.assertEqual(outputs[0].read_bytes(), outputs[1].read_bytes())


class HistorySourceTests(ExportTestCase):
    async def test_complete_prescreen_is_acquired_in_rank_order(self):
        result = await self.history_case()
        artifact, _ = read_artifact(self.history)
        self.assertEqual([r["symbol"] for r in artifact["records"]], list(SYMBOLS))
        self.assertEqual(result["total_public_ohlcv_requests"], 3)
        self.assertNotIn("load_markets", self.exchange.calls)
        self.assertNotIn("default_symbols", self.exchange.calls)
        provenance = artifact["prescreen_artifact"]
        self.assertEqual(provenance["sha256"], read_artifact(self.prescreen)[1]["sha256"])
        self.assertEqual(provenance["path"], str(self.prescreen.resolve()))
        self.assertEqual(provenance["selector_format"], "pair_selector_live_runner_v1")
        self.assertEqual(provenance["selector_git_head"], "selector-revision")
        self.assertEqual(provenance["selector_utc_end"], "2026-10-06T10:30:00Z")

    async def test_explicit_symbols_preserve_order_and_authoritative_id(self):
        await self.history_case(prescreen=None, symbols=[SYMBOLS[2], SYMBOLS[0]])
        artifact, _ = read_artifact(self.history)
        self.assertEqual([r["symbol"] for r in artifact["records"]], [SYMBOLS[2], SYMBOLS[0]])
        self.assertEqual(artifact["records"][0]["market_id"], "native-2-usdt")
        self.assertNotEqual(artifact["records"][0]["market_id"], SYMBOLS[2].replace("/", ""))

    async def test_duplicate_explicit_symbols_rejected_before_acquisition(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            await self.history_case(prescreen=None, symbols=[SYMBOLS[0], SYMBOLS[0]])
        self.assertEqual(self.exchange.calls, [])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_duplicate_prescreen_symbols_rejected(self):
        document, _ = read_artifact(self.prescreen)
        document["prescreen_candidates"][1]["symbol"] = SYMBOLS[0]
        atomic_write(self.prescreen, document)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            await self.history_case()
        self.assertEqual(self.exchange.calls, [])

    async def test_truncated_prescreen_cohort_rejected(self):
        document, _ = read_artifact(self.prescreen)
        document["prescreen_candidates"] = document["prescreen_candidates"][:1]
        atomic_write(self.prescreen, document)
        with self.assertRaisesRegex(ValueError, "FULL_PRESCREEN_REQUIRED"):
            await self.history_case()

    async def test_absent_universe_symbol_rejected_without_inference(self):
        with self.assertRaisesRegex(ValueError, "absent"):
            await self.history_case(prescreen=None, symbols=["MISSING/USDT"])
        self.assertEqual(self.exchange.calls, [])

    async def test_malformed_universe_and_duplicate_json_keys_fail_closed(self):
        for contents in ('{"markets":{}}', '{"source_id":"a","source_id":"b"}', '[]', '{"markets":'):
            with self.subTest(contents=contents):
                self.universe.write_text(contents, encoding="utf-8")
                with self.assertRaises(ValueError):
                    await self.history_case()
        self.assertFalse(self.history.exists())

    async def test_nonspot_history_symbol_rejected_before_request(self):
        markets = fixture_markets()
        markets[SYMBOLS[0]]["spot"] = False
        self.write_universe(markets)
        with self.assertRaisesRegex(ValueError, "spot"):
            await self.history_case()

    async def test_symbol_sources_are_mutually_exclusive(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            await self.history_case(symbols=[SYMBOLS[0]])


class HistoryRequestTests(ExportTestCase):
    async def test_frozen_reference_and_request_equal_existing_configuration(self):
        await self.history_case()
        artifact, _ = read_artifact(self.history)
        expected = market_history_configuration(REFERENCE, 30)
        self.assertEqual(artifact["request_configuration"], expected)
        self.assertEqual(artifact["reference_time_ms"], REFERENCE)
        self.assertEqual(int(utc(artifact["generated_at_utc"]).timestamp() * 1000), REFERENCE)
        self.assertEqual(len(self.exchange.calls), 3)
        for symbol, kwargs in self.exchange.calls:
            self.assertEqual(kwargs, {"timeframe": "1d", "since": expected["request_since_ms"], "limit": 2,
                                      "params": {"endTime": CUTOFF + 1, "paginate": False}})
        self.assertEqual(self.exchange.max_inflight, 1)
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_raw_canonical_rows_numeric_values_and_order_are_preserved(self):
        await self.history_case()
        artifact, _ = read_artifact(self.history)
        for record in artifact["records"]:
            self.assertEqual(record["candles"], self.exchange.candles[record["symbol"]])
            self.assertEqual(record["acquisition_status"], "SUCCESS")
            self.assertIsNone(record["failure_reason"])
            self.assertNotIn("history_gate_status", record)

    async def test_one_clock_read_and_millisecond_boundary_for_whole_cohort(self):
        with patch.object(exporter, "utc", return_value=NOW + timedelta(microseconds=789)) as clock:
            await exporter.export_history(self.history, self.universe, 30, prescreen=self.prescreen, exchange=self.exchange)
        # Includes one additional input timestamp validation, never a per-symbol clock read.
        self.assertEqual(clock.call_args_list[0].args, (None,))
        self.assertEqual(sum(call.args == (None,) for call in clock.call_args_list), 1)
        artifact, _ = read_artifact(self.history)
        self.assertEqual(artifact["reference_time_ms"], REFERENCE)
        self.assertEqual(artifact["generated_at_utc"], exporter.stamp(NOW))

    async def test_errors_are_unavailable_rows_without_retry_or_omission(self):
        self.exchange.errors = {SYMBOLS[0]: ccxt.RateLimitExceeded("fixture rate limit"),
                                SYMBOLS[1]: OSError("fixture transport")}
        result = await self.history_case()
        artifact, _ = read_artifact(self.history)
        self.assertEqual(result["successful_acquisitions"], 1)
        self.assertEqual(result["unavailable_acquisitions"], 2)
        self.assertEqual(result["total_public_ohlcv_requests"], 3)
        self.assertEqual(len(self.exchange.calls), 3)
        for record in artifact["records"][:2]:
            self.assertEqual(record["acquisition_status"], "UNAVAILABLE")
            self.assertTrue(record["failure_reason"])
            self.assertEqual(record["candles"], [])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_empty_malformed_and_nonfinite_rows_remain_strict_unavailable_evidence(self):
        self.exchange.candles = {SYMBOLS[0]: [], SYMBOLS[1]: [[CUTOFF, 1, 2]],
                                SYMBOLS[2]: [[CUTOFF, 10, float("nan"), 9, 11, 0]]}
        result = await self.history_case()
        artifact, _ = read_artifact(self.history)
        self.assertEqual(result["unavailable_acquisitions"], 3)
        self.assertTrue(all(row["candles"] == [] for row in artifact["records"]))
        self.assertNotIn(b"NaN", self.history.read_bytes())

    async def test_programming_error_aborts_without_valid_looking_snapshot_and_closes(self):
        self.exchange.errors[SYMBOLS[1]] = TypeError("fixture programming defect")
        with self.assertRaises(TypeError):
            await self.history_case()
        self.assertFalse(self.history.exists())
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_single_installed_ccxt_spot_endpoint_parser_and_no_metadata_request(self):
        # Exercise pinned CCXT fetch_ohlcv, not the fixture's acquisition stub.
        self.exchange.fetch_ohlcv = ValidatedMexc.fetch_ohlcv.__get__(self.exchange)
        config = market_history_configuration(REFERENCE, 30)
        since = config["request_since_ms"]
        self.exchange.options["fetchOHLCV"] = {"paginate": True}
        self.exchange.spotPublicGetKlines = AsyncMock(return_value=[
            [t, "10", "12", "9", "11", "5", t + DAY_MS, "55"]
            for t in (CUTOFF, since - DAY_MS, since)])
        await self.history_case(prescreen=None, symbols=[SYMBOLS[0]])
        self.exchange.spotPublicGetKlines.assert_awaited_once_with({
            "symbol": "native-0-usdt", "interval": "1d", "startTime": since,
            "endTime": CUTOFF + 1, "limit": 2})
        artifact, _ = read_artifact(self.history)
        self.assertEqual(artifact["records"][0]["candles"], [[since, 10, 12, 9, 11, 5], [CUTOFF, 10, 12, 9, 11, 5]])
        self.assertEqual(self.exchange.calls, [])

    async def test_exporter_raw_primitive_matches_existing_selector_request(self):
        configuration = market_history_configuration(REFERENCE, 30)
        original = await fetch_market_history_evidence(self.exchange, SYMBOLS[0], configuration)
        original_call = self.exchange.calls[-1]
        candles = await exporter.fetch_market_history_candles(self.exchange, SYMBOLS[0], configuration)
        self.assertEqual(self.exchange.calls[-1], original_call)
        self.assertEqual(original, {**evaluate_market_history(candles, REFERENCE, 30),
                                    "request_attempted": True, "request_succeeded": True})

    async def test_existing_selector_transport_result_and_request_are_unchanged(self):
        configuration = market_history_configuration(REFERENCE, 30)
        self.exchange.errors[SYMBOLS[0]] = ccxt.NetworkError("fixture unavailable")
        original = await fetch_market_history_evidence(self.exchange, SYMBOLS[0], configuration)
        original_call = self.exchange.calls[-1]
        with self.assertRaises(ccxt.NetworkError):
            await exporter.fetch_market_history_candles(self.exchange, SYMBOLS[0], configuration)
        self.assertEqual(self.exchange.calls[-1], original_call)
        self.assertEqual(original["history_gate_status"], "AGE_UNAVAILABLE")
        self.assertFalse(original["request_succeeded"])


class CompatibilityTests(ExportTestCase):
    def configuration(self):
        registry = Registry(self.root / "manager-state")
        manager.init_campaign(registry, "fixture-campaign", NOW, 30, min_market_history_days=30)
        return registry, campaign(registry.load(), "fixture-campaign")

    async def test_universe_import_unchanged_and_gate0_matches_raw_fixture(self):
        self.exchange.raw_markets[SYMBOLS[0]]["active"] = False
        self.exchange.raw_markets[SYMBOLS[1]]["info"]["orderTypes"] = []
        output = self.root / "new-universe.json"
        await exporter.export_universe(output, NOW, exchange=self.exchange)
        registry, config = self.configuration()
        before = registry.path.read_bytes()
        manager.refresh_universe(registry.path.parent, output, NOW, config)
        cache = manager.load_cache(registry.path.parent)
        eligible, stats = filter_gate0(self.exchange.raw_markets, [m["id"] for m in self.exchange.raw_markets.values()])
        self.assertEqual({s for s, m in cache["universe"]["markets"].items() if m["eligible"]}, set(eligible))
        self.assertEqual(cache["universe"]["statistics"], stats)
        self.assertEqual(registry.path.read_bytes(), before)

    async def test_structural_projection_preserves_all_gate0_rejections(self):
        for fields in ({"spot": False}, {"quote": "BTC"}, {"active": False}, {"info": None},
                       {"info": {"orderTypes": None}}, {"info": {"orderTypes": []}}):
            with self.subTest(fields=fields):
                markets = fixture_markets()
                markets[SYMBOLS[0]].update(fields)
                for ids in ([], [market["id"] for market in markets.values()]):
                    self.assertEqual(filter_gate0(exporter.structural_markets(markets), ids)[1],
                                     filter_gate0(markets, ids)[1])

    async def test_history_import_unchanged_matches_direct_evaluation_and_weaker_proof_cannot_satisfy_stronger(self):
        await self.history_case()
        registry, config = self.configuration()
        before = registry.path.read_bytes()
        manager.refresh_universe(registry.path.parent, self.universe, NOW, config)
        manager.refresh_history(registry.path.parent, self.history, NOW, config)
        cache = manager.load_cache(registry.path.parent)
        artifact, _ = read_artifact(self.history)
        for row in artifact["records"]:
            self.assertEqual(cache["history"][row["symbol"]]["evidence"],
                             evaluate_market_history(row["candles"], REFERENCE, 30))
            self.assertTrue(manager.history_hit(cache, row["symbol"], 30, NOW, config))
            self.assertFalse(manager.history_hit(cache, row["symbol"], 90, NOW, config))
        self.assertEqual(registry.path.read_bytes(), before)

    async def test_unavailable_rows_import_safely_without_cached_pass_and_preserve_cohort(self):
        self.exchange.errors[SYMBOLS[1]] = ccxt.NetworkError("fixture unavailable")
        await self.history_case()
        registry, config = self.configuration()
        manager.refresh_universe(registry.path.parent, self.universe, NOW, config)
        result = manager.refresh_history(registry.path.parent, self.history, NOW, config)
        self.assertEqual(result["cache_misses"], 3)
        cache = manager.load_cache(registry.path.parent)
        self.assertNotIn(SYMBOLS[1], cache["history"])
        self.assertEqual(len(read_artifact(self.history)[0]["records"]), 3)

    async def test_export_does_not_mutate_registry_cache_or_input_files(self):
        registry, config = self.configuration()
        manager.refresh_universe(registry.path.parent, self.universe, NOW, config)
        paths = [registry.path, manager.cache_path(registry.path.parent), self.universe, self.prescreen]
        before = {path: path.read_bytes() for path in paths}
        await self.history_case()
        self.assertEqual({path: path.read_bytes() for path in paths}, before)


class OutputAndCLITests(ExportTestCase):
    async def test_existing_output_is_never_overwritten_and_no_requests_occur(self):
        before = self.universe.read_bytes()
        with self.assertRaisesRegex(ValueError, "already exists"):
            await exporter.export_universe(self.universe, NOW, exchange=self.exchange)
        self.assertEqual(self.universe.read_bytes(), before)
        self.assertEqual(self.exchange.calls, [])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_raw_captures_reports_selector_and_registry_are_protected(self):
        for name in ("capture.raw.jsonl", "pair_selection.json", "r2.report.json", "exploration_registry.jsonl", "market_universe_cache.json"):
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(b"existing evidence")
                with self.assertRaises(ValueError):
                    exporter.write_snapshot(path, {"value": 1})
                self.assertEqual(path.read_bytes(), b"existing evidence")

    async def test_nonfinite_output_refused_before_file_creation(self):
        for value in (float("nan"), float("inf"), -float("inf")):
            with self.assertRaises(ValueError):
                exporter.write_snapshot(self.root / "new.json", {"value": value})
        self.assertFalse((self.root / "new.json").exists())

    async def test_publish_failure_leaves_no_partial_output_or_temporary_file_and_closes(self):
        with patch.object(exporter.os, "link", side_effect=OSError("fixture publish failure")):
            with self.assertRaises(OSError):
                await self.history_case()
        self.assertFalse(self.history.exists())
        self.assertEqual(list(self.root.glob("*.tmp")), [])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_fsync_failure_never_publishes_and_closes(self):
        with patch.object(exporter.os, "fsync", side_effect=OSError("fixture fsync failure")):
            with self.assertRaises(OSError):
                await self.history_case()
        self.assertFalse(self.history.exists())
        self.assertEqual(list(self.root.glob("*.tmp")), [])
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_universe_write_failure_closes_exchange(self):
        with patch.object(exporter.os, "link", side_effect=OSError("fixture publish failure")):
            with self.assertRaises(OSError):
                await exporter.export_universe(self.root / "new.json", NOW, exchange=self.exchange)
        self.assertFalse((self.root / "new.json").exists())
        self.assertEqual(self.exchange.closed_count, 1)

    async def test_publication_race_cannot_overwrite_another_artifact(self):
        link = exporter.os.link
        def competing_write(source, target):
            Path(target).write_bytes(b"other writer evidence")
            return link(source, target)
        with patch.object(exporter.os, "link", side_effect=competing_write):
            with self.assertRaises(FileExistsError):
                await self.history_case()
        self.assertEqual(self.history.read_bytes(), b"other writer evidence")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    async def test_artifact_is_utf8_and_canonical_deterministic_json(self):
        await self.history_case()
        artifact, _ = read_artifact(self.history)
        self.assertEqual(self.history.read_bytes(), encoded(artifact))
        self.assertEqual(json.loads(self.history.read_text(encoding="utf-8")), artifact)

    async def test_cli_history_days_are_required_positive_integer_and_sources_exclusive(self):
        base = ["history", "--output", str(self.history), "--universe-snapshot", str(self.universe), "--symbols", SYMBOLS[0]]
        for value in (None, "0", "-1", "1.5"):
            with self.subTest(value=value), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                cli.parser().parse_args(base + ([] if value is None else ["--min-market-history-days", value]))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli.parser().parse_args(base + ["--min-market-history-days", "30", "--prescreen", str(self.prescreen)])

    async def test_cli_runs_both_exports_and_prints_summaries(self):
        def run_cli(arguments, exchange):
            output = StringIO()
            with patch.object(exporter, "create_public_exchange", return_value=exchange), redirect_stdout(output):
                self.assertEqual(cli.main(arguments), 0)
            return json.loads(output.getvalue())
        universe_result = await asyncio.to_thread(run_cli, ["universe", "--output", str(self.root / "new-universe.json"),
            "--now", "2026-10-06T12:00:00Z"], self.exchange)
        self.assertEqual(universe_result["markets_loaded"], 3)
        exchange = OfflineExportMexc()
        history_result = await asyncio.to_thread(run_cli, ["history", "--output", str(self.history),
            "--prescreen", str(self.prescreen), "--universe-snapshot", str(self.universe),
            "--min-market-history-days", "30", "--now", "2026-10-06T12:00:00Z"], exchange)
        self.assertEqual(history_result["successful_acquisitions"], 3)
        self.assertEqual(exchange.closed_count, 1)

    async def test_cli_module_import_and_help_need_no_network_or_state(self):
        result = subprocess.run([sys.executable, "-B", "-m", "research.export_discovery_inputs", "--help"],
                                cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("universe", result.stdout)
        self.assertIn("history", result.stdout)


if __name__ == "__main__":
    unittest.main()
