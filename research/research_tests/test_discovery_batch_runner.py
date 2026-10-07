"""One-batch orchestration: real offline manager, synthetic public-I/O executor."""
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import timedelta
from io import StringIO
import hashlib
import json
import math
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
from research import discovery_manager as manager, run_discovery_batch as runner, run_pair_selection as selector
from research.research_files import discovery_input_export as exporter
from research.research_files import discovery_state as state
from research.research_files.quote_distance_fill_proxy_v2_r2 import DISTANCES_BPS, REARM_DELAYS_MS, REQUOTE_LATENCIES_MS
from research.research_tests import test_quote_distance_fill_proxy as capture_fixtures
from research.research_tests import test_discovery_manager as gate_fixtures
from research.research_tests import test_pair_selection_runner as selector_fixtures

NOW = state.utc("2026-10-07T10:00:00Z")
SYMBOLS = ["龙虾/USDT", "MOVR/USDT", "LYN/USDT"]
COHORT = [*SYMBOLS, "UNAVAILABLE/USDT"]
ERROR = "TimeoutError: authoritative seed/two-push integrity gate timed out; not a silence-derived version gap"


class OfflineExecutor:
    def __init__(self, test):
        self.test = test
        self.calls = []
        self.after = None
        self.before = None
        self.shape = "complete"
        self.real_r2 = False
        self.partial_registration = False
        self.rejected_registration = False
        self.empty_prescreen = False
        self.history_omit = False

    def count(self, module, action=None):
        return sum(c[3] == module and (action is None or c[4] == action) for c in self.calls)

    def __call__(self, argv):
        self.calls.append(list(argv))
        module, args = argv[3], argv[4:]
        tag = module + (":" + args[0] if module in ("research.discovery_manager", "research.export_discovery_inputs") else "")
        if self.before == tag:
            self.before = None
            if module == "research.analyze_quote_distance_fill_proxy_v2_r2":
                output = Path(args[args.index("--output-json") + 1])
                output.write_text("partial", encoding="utf-8")
            raise RuntimeError("simulated interruption before " + tag)
        output = StringIO()
        code = 0
        with redirect_stdout(output), redirect_stderr(StringIO()):
            if module == "research.discovery_manager":
                if args[0] == "register-r2" and self.partial_registration:
                    self.partial_registration = False
                    original = state.Registry.append
                    def append(registry, kind, *positional, **keywords):
                        event = original(registry, kind, *positional, **keywords)
                        if kind == "CAPTURE_REGISTERED":
                            raise RuntimeError("interrupted after first registry append")
                        return event
                    with patch.object(state.Registry, "append", append):
                        code = manager.main([*args, "--now", state.stamp(self.test.now)])
                elif args[0] == "register-r2" and self.rejected_registration:
                    code = 2
                    print(json.dumps({"result": "REJECTED", "reason_codes": ["synthetic rejection"]}))
                else:
                    code = manager.main([*args, "--now", state.stamp(self.test.now)])
            elif module == "research.export_discovery_inputs":
                parsed = dict(zip(args[1::2], args[2::2]))
                target = Path(parsed["--output"])
                if args[0] == "universe":
                    markets = {s: {"symbol": s, "id": s.replace("/", ""), "base": s.split("/")[0], "quote": "USDT",
                        "spot": True, "active": True, "info": {"orderTypes": ["LIMIT_MAKER"]}} for s in COHORT}
                    exporter.write_snapshot(target, {**exporter.metadata(exporter.UNIVERSE_SOURCE, self.test.now),
                        "markets": markets, "api_symbols": [m["id"] for m in markets.values()]})
                else:
                    markets, provenance = exporter.history_inputs(Path(parsed["--universe-snapshot"]), prescreen=Path(parsed["--prescreen"]))
                    days = int(parsed["--min-market-history-days"])
                    records = [{"symbol": s, "market_id": m["id"], "requested_history_days": days,
                        "acquisition_status": "UNAVAILABLE" if s == COHORT[-1] else "SUCCESS",
                        "failure_reason": "unavailable fixture" if s == COHORT[-1] else None,
                        "candles": [] if s == COHORT[-1] else [[int((self.test.now - timedelta(days=days)).timestamp()*1000), 10, 11, 9, 10, 1]]}
                        for s, m in markets.items()]
                    if self.history_omit:
                        records = records[:-1]
                    exporter.write_snapshot(target, {**exporter.metadata(exporter.HISTORY_SOURCE, self.test.now), **provenance, "records": records})
            elif module == "research.run_pair_selection":
                parsed = dict(zip(args[1::2], args[2::2]))
                selector_args = selector.parser().parse_args(args)
                rows = [] if self.empty_prescreen else [{"symbol": s, "prescreen_rank": i, "spread_bps": 12, "quote_volume": 500000}
                                                         for i, s in enumerate(COHORT, 1)]
                state.atomic_write(Path(parsed["--output"]), {"metadata": {"format": "pair_selector_live_runner_v1",
                    "execution_mode": "PRESCREEN_ONLY", "status": "PRESCREEN_COMPLETE", "utc_start": state.stamp(self.test.now),
                    "entrypoint": "python -B -m research.run_pair_selection"}, "configuration": {"prescreen": {
                    key: getattr(selector_args, key) for key in ("prescreen_count", "live_candidate_count", "budget", "min_quote_volume", "min_spread_bps", "max_spread_bps")},
                    "max_depth_participation_ratio": selector_args.max_depth_participation_ratio},
                    "pipeline_counts": {"eligible_markets": len(COHORT), "prescreen_candidate_count": len(rows)},
                    "prescreen_candidates": rows, "live_observation_symbols": []})
            elif module == "research.run_mexc_validated_capture":
                symbols = args[1:args.index("--duration-seconds")]
                raw = Path(args[args.index("--output") + 1])
                self.capture(raw, symbols)
                code = 0 if self.shape == "complete" else 1
            elif module == "research.analyze_quote_distance_fill_proxy_v2_r2":
                if self.real_r2:
                    from research.analyze_quote_distance_fill_proxy_v2_r2 import main
                    code = main(args)
                else:
                    self.r2(args)
            else:
                raise AssertionError("unexpected module " + module)
        if self.after == tag:
            self.after = None
            raise RuntimeError("simulated interruption after " + tag)
        return subprocess.CompletedProcess(argv, code, output.getvalue(), "")

    def capture(self, raw, symbols):
        temporary = self.test.root / "fixture_capture"
        temporary.mkdir(exist_ok=True)
        source_raw, _, records = capture_fixtures.capture_files(temporary,
            [capture_fixtures.book(1), capture_fixtures.trade(2, 10, price=95), capture_fixtures.book(3, 20)])
        start = self.test.now + timedelta(seconds=1)
        end = start + timedelta(seconds=1800 if self.shape == "complete" else 93)
        records[0]["payload"].update(symbols=symbols, started_wall_clock_ms=int(start.timestamp()*1000),
            ccxt_version=CCXT_VERSION, ccxt_source_sha256=SOURCE_PINS["mexc"])
        receive = []
        for symbol in symbols:
            for row in records[1:-1]:
                row = deepcopy(row)
                row["symbol"] = symbol
                row["timing"]["local_received_wall_clock_ms"] += int(start.timestamp()*1000)
                receive.append(row)
        counts = Counter({key: 0 for key in capture_fixtures.summary()["record_counts"]})
        all_records = [records[0], *receive, records[-1]]
        counts.update(r["record_type"] for r in all_records)
        records[-1]["payload"].update(ended_wall_clock_ms=int(end.timestamp()*1000), total_book_records=counts["MARKET_BOOK"],
            total_trade_records=counts["MARKET_TRADE"], complete=self.shape == "complete", close_reason="DURATION_REACHED" if self.shape == "complete" else "CAPTURE_ERROR")
        raw.write_text("".join(json.dumps(r) + "\n" for r in all_records), encoding="utf-8")
        self.test.now = end + timedelta(seconds=1)
        if self.shape == "interrupted":
            raise RuntimeError("capture process killed, no summary")
        summary = capture_fixtures.summary(dict(counts))
        summary.update(symbols=symbols, output=str(raw), summary_output=str(raw.with_name("capture.summary.json")),
            session_id="test", requested_duration_seconds=1800, elapsed_seconds=1801 if self.shape == "complete" else 93.5,
            receive_window_seconds=1800 if self.shape == "complete" else 1 if self.shape == "positive_window" else 0,
            status="COMPLETE" if self.shape == "complete" else "FAILED", close_reason="DURATION_REACHED" if self.shape == "complete" else "CAPTURE_ERROR",
            error=None if self.shape == "complete" else "other failure" if self.shape == "other_error" else ERROR,
            record_band_bps=100, record_max_levels_per_side=5000, max_queue_backlog=2, bootstrap_requests=2,
            final_states={s: {"state": "BOOTSTRAPPING" if self.shape != "complete" and i == 1 and self.shape != "all_active" else "ACTIVE",
                              "book_lineage_id": 1, "transport_generation": 1} for i, s in enumerate(symbols)},
            recorded_levels={s: {"bids": 0 if i == 1 else 1, "asks": 0 if i == 1 else 1} for i, s in enumerate(symbols)},
            provenance={"ccxt_version": CCXT_VERSION, "installed_source_sha256": SOURCE_PINS,
                        "repository_source_sha256": runner.capture_source_hashes()})
        if self.shape != "complete":
            summary["recorder_health"]["complete"] = False
        state.atomic_write(raw.with_name("capture.summary.json"), summary)

    def r2(self, args):
        selected = args[args.index("--symbols") + 1:args.index("--capital-budget-usdt")]
        paths = {k: Path(args[args.index(k) + 1]) for k in ("--input", "--summary", "--output-json", "--output-md", "--output-ledger-jsonl", "--profile-json")}
        report = gate_fixtures.passing_report(selected[0])
        report["metadata"].update(session_id="test", input=str(paths["--input"]), summary=str(paths["--summary"]),
            raw_sha256=runner.sha256_file(paths["--input"]), summary_sha256=runner.sha256_file(paths["--summary"]))
        cells = []
        for symbol in selected:
            original = gate_fixtures.passing_report(symbol)["stateful_queue_free_proxy"]["scenarios"][0]
            for distance in DISTANCES_BPS:
                for rearm in REARM_DELAYS_MS:
                    for holdoff in REQUOTE_LATENCIES_MS:
                        cells.append({**deepcopy(original), "distance_bps": distance, "rearm_delay_ms": rearm, "requote_latency_ms": holdoff})
        report["stateful_queue_free_proxy"]["scenarios"] = cells
        report["window_spread_p50_bps"]["values"] = {s: 10 for s in selected}
        report["configuration"].update(symbols=selected, distances_bps=list(DISTANCES_BPS),
            rearm_delays_ms=list(REARM_DELAYS_MS), requote_latencies_ms=list(REQUOTE_LATENCIES_MS))
        paths["--output-ledger-jsonl"].write_bytes(b"")
        journal = {"mode": "fills", "path": str(paths["--output-ledger-jsonl"]), "sha256": hashlib.sha256(b"").hexdigest(),
                   "fill_event_count": 0, "persisted_row_count": 0}
        report.update(journal=journal, ledger={**journal, "row_count": 0})
        state.atomic_write(paths["--output-json"], report)
        paths["--output-md"].write_text("Exploratory/unvalidated fixture\n", encoding="utf-8")
        state.atomic_write(paths["--profile-json"], {"format": "R2_AGGREGATE_PROFILE_V1", "profile_schema_version": 1,
            "journal_mode": "fills", "symbol_count": len(selected), "scenario_count": len(cells), "observed_scenario_count": len(cells),
            "fill_event_count": 0, "persisted_journal_rows": 0,
            "output_bytes": {"json": paths["--output-json"].stat().st_size, "markdown": paths["--output-md"].stat().st_size,
                             "ledger": paths["--output-ledger-jsonl"].stat().st_size}, "instrumentation": {"tracemalloc_enabled": False}})


class DiscoveryBatchRunnerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state_dir = self.root / "state"
        self.output = self.root / "run"
        self.config_path = runner.ROOT / "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"
        self.now = NOW
        self.registry = state.Registry(self.state_dir)
        manager.init_campaign(self.registry, "campaign", NOW, 30, min_market_history_days=30)
        self.executor = OfflineExecutor(self)
        self.args = ["--state-dir", str(self.state_dir), "--campaign-id", "campaign", "--selector-config", str(self.config_path), "--output-dir", str(self.output)]
        network = patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden"))
        network.start()
        self.addCleanup(network.stop)

    def invoke(self, *extra):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors:
            code = runner.main([*self.args, *extra], executor=self.executor, clock=lambda: self.now)
        self.errors = errors.getvalue()
        return code

    def manifest(self):
        return json.loads((self.output / "batch_run_manifest.json").read_text(encoding="utf-8"))

    def summary(self):
        return json.loads((self.output / "batch_run_summary.json").read_text(encoding="utf-8"))

    def real_prescreen(self, *extra):
        """Use the real Pair Selector CLI and JSON writer with public REST fixtures."""
        batch = runner.BatchRunner(runner.parser().parse_args([*self.args, *extra]),
                                   executor=self.executor, clock=lambda: self.now)

        class OfflinePrescreenExchange(selector_fixtures.OfflineValidatedMexc):
            def __init__(self, options=None):
                super().__init__()
                for symbol, market in self.fixture_markets.items():
                    market["base"] = symbol.split("/")[0]
                    self.fixture_tickers[symbol].update(bid=99.94, ask=100.06, quoteVolume=1000000)

        cli_args = ["--prescreen-only", "--selector-config", str(self.config_path),
                    "--output", str(batch.paths["prescreen"])]
        for key in ("budget", "min_quote_volume", "min_spread_bps", "max_spread_bps", "max_depth_participation_ratio"):
            cli_args += ["--" + key.replace("_", "-"), str(getattr(batch.args, key))]
        with patch.object(selector, "ValidatedMexc", OfflinePrescreenExchange), \
                patch.object(selector, "observe_pair_profiles", AsyncMock(side_effect=AssertionError("live observation forbidden"))) as observe, \
                patch.object(selector, "select_pairs", side_effect=AssertionError("live selection forbidden")) as select, \
                patch.object(selector, "fetch_market_history_evidence", AsyncMock(side_effect=AssertionError("history acquisition forbidden"))) as history, \
                patch.object(selector, "utc_now", side_effect=[state.stamp(NOW), state.stamp(NOW + timedelta(seconds=1))]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(selector.main(cli_args), 0)
            observe.assert_not_called()
            select.assert_not_called()
            history.assert_not_called()
        data = json.loads(batch.paths["prescreen"].read_text(encoding="utf-8"))
        self.assertEqual(data["metadata"]["execution_mode"], "PRESCREEN_ONLY")
        self.assertEqual(data["metadata"]["status"], "PRESCREEN_COMPLETE")
        self.assertGreater(len(data["prescreen_candidates"]), 0)
        self.assertEqual(data["live_observation_symbols"], [])
        self.assertEqual(set(data["configuration"]["prescreen"]), {
            "prescreen_count", "live_candidate_count", "budget", "min_quote_volume", "min_spread_bps", "max_spread_bps"})
        self.assertEqual(data["configuration"]["max_depth_participation_ratio"], batch.args.max_depth_participation_ratio)
        return batch, data

    def test_real_pair_selector_prescreen_serialization_validates(self):
        for extra in ((), ("--budget", "12", "--min-quote-volume", "800000", "--min-spread-bps", "10",
                           "--max-spread-bps", "20", "--max-depth-participation-ratio", "0.125")):
            with self.subTest(extra=extra):
                batch, _ = self.real_prescreen(*extra)
                batch.validate_prescreen()

    def test_real_prescreen_canonical_depth_mismatch_fails_exactly(self):
        batch, data = self.real_prescreen()
        # A one-ULP difference must still fail: this contract uses exact comparison.
        data["configuration"]["max_depth_participation_ratio"] = math.nextafter(batch.args.max_depth_participation_ratio, math.inf)
        for nested_shadow in (False, True):
            if nested_shadow:
                data["configuration"]["prescreen"]["max_depth_participation_ratio"] = batch.args.max_depth_participation_ratio
            state.atomic_write(batch.paths["prescreen"], data)
            with self.subTest(nested_shadow=nested_shadow), self.assertRaisesRegex(
                    runner.RunError, "^PRESCREEN_PARAMETER_MISMATCH: max_depth_participation_ratio$"):
                batch.validate_prescreen()

    def test_real_prescreen_missing_canonical_depth_rejects_nested_fallback(self):
        batch, data = self.real_prescreen()
        data["configuration"]["prescreen"]["max_depth_participation_ratio"] = data["configuration"].pop("max_depth_participation_ratio")
        state.atomic_write(batch.paths["prescreen"], data)
        with self.assertRaisesRegex(runner.RunError, "^PRESCREEN_PARAMETER_MISMATCH: max_depth_participation_ratio$"):
            batch.validate_prescreen()

    def test_real_prescreen_nested_parameter_mismatches_still_fail(self):
        batch, data = self.real_prescreen()
        for key in ("budget", "min_quote_volume", "min_spread_bps", "max_spread_bps"):
            changed = deepcopy(data)
            changed["configuration"]["prescreen"][key] = math.nextafter(getattr(batch.args, key), math.inf)
            state.atomic_write(batch.paths["prescreen"], changed)
            with self.subTest(key=key), self.assertRaisesRegex(runner.RunError, f"^PRESCREEN_PARAMETER_MISMATCH: {key}$"):
                batch.validate_prescreen()

    def test_happy_path_exact_cohort_plan_symbols_full_grid_and_gate(self):
        self.assertEqual(self.invoke(), 0, self.errors)
        summary, manifest = self.summary(), self.manifest()
        self.assertEqual(summary["research_outcome"], "BATCH_REGISTERED")
        self.assertEqual(summary["selected_symbols"], SYMBOLS)
        self.assertEqual(summary["prescreen_count"], 4)
        self.assertEqual((summary["history_successes"], summary["history_unavailable"]), (3, 1))
        self.assertEqual(summary["awaiting_confirmation"], sorted(SYMBOLS))
        self.assertEqual(summary["campaign_counts"]["discovery_windows_completed"], 3)
        self.assertTrue(all(s["result"] == "PASS" for s in summary["registrations"].values()))
        self.assertEqual(manifest["manifest_schema_version"], 1)
        self.assertEqual(manifest["parameters"]["prescreen_nonbinding_defaults"]["prescreen_count"], 10)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 1)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-r2"), 3)
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 1)
        capture = next(c for c in self.executor.calls if c[3] == "research.run_mexc_validated_capture")
        self.assertEqual(capture[5:capture.index("--duration-seconds")], SYMBOLS)
        r2 = next(c for c in self.executor.calls if c[3] == "research.analyze_quote_distance_fill_proxy_v2_r2")
        self.assertFalse(set(("--distances-bps", "--rearm-delays-ms", "--requote-latencies-ms", "--tick-size")) & set(r2))
        self.assertIn("--profile-json", r2)
        self.assertEqual(r2[r2.index("--capital-budget-usdt")+1], "30")
        self.assertTrue(all("--now" not in c and "register-profile" not in c and "CONFIRMATION" not in c for c in self.executor.calls))
        self.assertFalse((self.output / "r2.partial").exists())
        self.assertTrue((self.output / "r2/r2.profile.json").exists())
        self.assertFalse((self.state_dir / ".discovery_batch.lock").exists())

    def test_completed_resume_reuses_all_evidence_without_any_command(self):
        self.assertEqual(self.invoke(), 0, self.errors)
        calls, registry = len(self.executor.calls), self.registry.path.read_bytes()
        artifacts = {k: Path(v["path"]).read_bytes() for k, v in self.manifest()["artifacts"].items()}
        self.now += timedelta(hours=1)
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(len(self.executor.calls), calls)
        self.assertEqual(self.registry.path.read_bytes(), registry)
        self.assertEqual(artifacts, {k: Path(v["path"]).read_bytes() for k, v in self.manifest()["artifacts"].items()})

    def test_real_r2_entrypoint_accepts_runner_defaults_and_publishes_valid_outputs(self):
        self.executor.real_r2 = True
        self.assertEqual(self.invoke(), 0, self.errors)
        profile = json.loads((self.output / "r2/r2.profile.json").read_text())
        self.assertEqual(profile["scenario_count"], 300)
        self.assertEqual(profile["grid_sizes"]["symbol_tick_modes"], 3)
        self.assertTrue(all(s["result"] == "NOT_EVALUABLE" for s in self.summary()["registrations"].values()))

    def test_campaign_is_required_without_initialization_or_output_mutation(self):
        self.assertEqual(self.invoke("--campaign-id", "missing"), 2)
        self.assertIn("unknown", self.errors)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.executor.calls, [])

    def test_campaign_history_and_duration_parameters_fail_closed(self):
        for extra in (("--min-market-history-days", "90"), ("--capture-duration-seconds", "3600")):
            self.assertEqual(self.invoke(*extra), 2)
            self.assertIn("CAMPAIGN_PARAMETER_MISMATCH", self.errors)
        self.assertEqual(self.executor.calls, [])

    def test_no_eligible_symbols_stops_after_one_plan_without_capture_or_registration(self):
        self.executor.empty_prescreen = True
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.summary()["research_outcome"], "NO_ELIGIBLE_SYMBOLS")
        self.assertEqual(len(self.registry.load()), 2)
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 0)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 0)
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(len(self.registry.load()), 2)

    def test_operational_batch_size_is_not_hardcoded_to_three(self):
        self.assertEqual(self.invoke("--batch-size", "1"), 0, self.errors)
        self.assertEqual(self.summary()["selected_symbols"], SYMBOLS[:1])
        self.assertEqual(self.summary()["campaign_counts"]["discovery_windows_completed"], 1)

    def test_unvalidated_size_warning_is_nonblocking_without_capacity_capture(self):
        self.executor.empty_prescreen = True
        self.assertEqual(self.invoke("--batch-size", "4"), 0, self.errors)
        self.assertIn("WARNING", self.errors)
        self.assertTrue(self.manifest()["warnings"])
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 0)

    def test_full_history_cohort_cannot_drop_unavailable_rows(self):
        self.executor.history_omit = True
        self.assertEqual(self.invoke(), 2)
        self.assertIn("FULL_COHORT_HISTORY_REQUIRED", self.errors)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 0)

    def test_startup_failure_registered_normally_only_non_active_gets_ttl(self):
        self.executor.shape = "startup_failure"
        self.assertEqual(self.invoke(), 0, self.errors)
        summary = self.summary()
        self.assertEqual(summary["research_outcome"], "ACQUISITION_FAILURE_REGISTERED")
        self.assertEqual(summary["campaign_counts"]["acquisition_attempts_failed"], 1)
        self.assertEqual(summary["campaign_counts"]["distinct_acquisition_failed_symbols"], 1)
        self.assertEqual(summary["campaign_counts"]["discovery_windows_completed"], 0)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 0)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-acquisition-failure"), 1)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 1)
        self.assertEqual(self.manifest()["acquisition_result"]["details"]["failing_symbols"], ["MOVR/USDT"])
        before = self.registry.path.read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_unsupported_capture_never_retries_or_analyzes_on_resume(self):
        self.executor.shape = "positive_window"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.manifest()["research_outcome"], "CAPTURE_FAILED_UNSUPPORTED")
        registry = self.registry.path.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.registry.path.read_bytes(), registry)
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 1)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 0)

    def test_other_error_capture_is_unsupported(self):
        self.executor.shape = "other_error"
        self.assertEqual(self.invoke(), 2)
        self.assertIn("CAPTURE_FAILED_UNSUPPORTED", self.errors)

    def test_unattributable_startup_failure_registration_rejected(self):
        self.executor.shape = "all_active"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 0)
        self.assertFalse(any(e["event_type"] == "ACQUISITION_FAILED" for e in self.registry.load()))
        self.assertEqual(self.manifest()["research_outcome"], "CAPTURE_FAILED_UNSUPPORTED")
        calls = len(self.executor.calls)
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(len(self.executor.calls), calls)

    def test_mid_capture_interruption_is_terminal_and_preserves_raw(self):
        self.executor.shape = "interrupted"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.manifest()["research_outcome"], "CAPTURE_INTERRUPTED")
        raw = (self.output / "capture.raw.jsonl").read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertEqual((self.output / "capture.raw.jsonl").read_bytes(), raw)
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 1)

    def test_resume_after_prescreen_does_not_overwrite_or_rerun_it(self):
        self.executor.after = "research.run_pair_selection"
        self.assertEqual(self.invoke(), 2)
        saved = (self.output / "prescreen_only.json").read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual((self.output / "prescreen_only.json").read_bytes(), saved)
        self.assertEqual(self.executor.count("research.run_pair_selection"), 1)

    def test_resume_after_plan_never_creates_second_batch(self):
        self.executor.after = "research.discovery_manager:plan"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 1)
        self.assertEqual(sum(e["event_type"] == "BATCH_PLANNED" for e in self.registry.load()), 1)

    def test_resume_after_complete_capture_reuses_it(self):
        self.executor.after = "research.run_mexc_validated_capture"
        self.executor.before = "research.analyze_quote_distance_fill_proxy_v2_r2"
        self.assertEqual(self.invoke(), 2)
        before = (self.output / "capture.raw.jsonl").read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual((self.output / "capture.raw.jsonl").read_bytes(), before)
        self.assertEqual(self.executor.count("research.run_mexc_validated_capture"), 1)

    def test_mid_r2_scratch_is_discarded_without_overwriting_published_evidence(self):
        self.executor.before = "research.analyze_quote_distance_fill_proxy_v2_r2"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual((self.output / "r2.partial/r2.json").read_text(), "partial")
        self.assertFalse((self.output / "r2").exists())
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 2)
        self.assertFalse((self.output / "r2.partial").exists())

    def test_resume_after_r2_publication_reuses_published_r2(self):
        self.executor.before = "research.discovery_manager:register-r2"
        self.assertEqual(self.invoke(), 2)
        before = (self.output / "r2/r2.json").read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual((self.output / "r2/r2.json").read_bytes(), before)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 1)

    def test_resume_after_one_registration_skips_complete_symbol(self):
        self.executor.after = "research.discovery_manager:register-r2"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-r2"), 3)
        self.assertEqual(state.counters(self.registry.load())["validated_capture_windows_registered"], 3)

    def test_partial_registration_blocks_entire_cohort_before_any_replay(self):
        self.executor.partial_registration = True
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.manifest()["registrations"][SYMBOLS[0]]["state"], "PARTIAL")
        before = self.registry.path.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("PARTIAL_REGISTRATION", self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-r2"), 1)

    def test_rejected_registration_stops_with_nonzero_exit(self):
        self.executor.rejected_registration = True
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-r2"), 1)

    def test_artifact_hash_or_manual_manifest_alteration_fails_closed(self):
        self.assertEqual(self.invoke(), 0, self.errors)
        raw = self.output / "capture.raw.jsonl"
        before = self.registry.path.read_bytes()
        raw.write_bytes(raw.read_bytes() + b" ")
        self.assertEqual(self.invoke(), 2)
        self.assertIn("ARTIFACT_SHA256_MISMATCH", self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_manual_manifest_change_is_detected_by_checksum(self):
        self.executor.after = "research.run_pair_selection"
        self.invoke()
        path = self.output / "batch_run_manifest.json"
        value = self.manifest()
        value["warnings"].append("manually changed")
        state.atomic_write(path, value)
        before = path.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("MANIFEST_CONTRACT_MISMATCH", self.errors)
        self.assertEqual(path.read_bytes(), before)

    def test_different_campaign_state_or_parameters_cannot_reuse_manifest(self):
        self.assertEqual(self.invoke(), 0, self.errors)
        manager.init_campaign(self.registry, "other", self.now, 30, min_market_history_days=30)
        for extra in (("--campaign-id", "other"), ("--min-quote-volume", "600000")):
            self.assertEqual(self.invoke(*extra), 2)
            self.assertIn("MANIFEST_CONTRACT_MISMATCH", self.errors)
        other_state = self.root / "other_state"
        manager.init_campaign(state.Registry(other_state), "campaign", self.now, 30, min_market_history_days=30)
        self.assertEqual(self.invoke("--state-dir", str(other_state)), 2)
        self.assertIn("MANIFEST_CONTRACT_MISMATCH", self.errors)

    def test_concurrent_and_stale_lock_fail_immediately_without_removal(self):
        lock = self.state_dir / ".discovery_batch.lock"
        with runner.state_lock(self.state_dir, self.output, self.now):
            before = lock.read_bytes()
            self.assertEqual(self.invoke(), 2)
            self.assertIn("LOCK_HELD_OR_STALE", self.errors)
            self.assertEqual(lock.read_bytes(), before)
        lock.write_text("stale owner", encoding="utf-8")
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(lock.read_text(), "stale owner")
        self.assertEqual(self.executor.calls, [])

    def test_capture_source_change_fail_closed_before_registration(self):
        self.executor.before = "research.discovery_manager:register-r2"
        self.invoke()
        before = self.registry.path.read_bytes()
        changed = runner.capture_source_hashes()
        changed[runner.CAPTURE_SOURCES[0]] = "0" * 64
        with patch.object(runner, "capture_source_hashes", return_value=changed):
            self.assertEqual(self.invoke(), 2)
        self.assertIn("CAPTURE_SOURCE_CHANGED", self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)

    def test_nonempty_directory_without_manifest_is_preserved_and_rejected(self):
        self.output.mkdir()
        artifact = self.output / "existing.json"
        artifact.write_bytes(b"preserved")
        self.assertEqual(self.invoke(), 2)
        self.assertIn("OUTPUT_DIRECTORY_IN_USE", self.errors)
        self.assertEqual(artifact.read_bytes(), b"preserved")
        self.assertEqual(self.executor.calls, [])

    def test_runner_cli_has_no_now_option(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            runner.parser().parse_args([*self.args, "--now", state.stamp(NOW)])

    def test_registry_manual_append_is_detected_before_any_command(self):
        self.executor.before = "research.discovery_manager:register-r2"
        self.invoke()
        self.registry.append("REGISTRATION_REJECTED", "campaign", self.now, result="REJECTED")
        calls = len(self.executor.calls)
        self.assertEqual(self.invoke(), 2)
        self.assertIn("REGISTRY_UNEXPECTED_APPEND", self.errors)
        self.assertEqual(len(self.executor.calls), calls)

    def test_scratch_symlink_is_not_deleted_on_resume(self):
        self.executor.before = "research.analyze_quote_distance_fill_proxy_v2_r2"
        self.invoke()
        # Deterministically simulate the filesystem symlink predicate, without
        # requiring Windows developer-mode symlink permissions.
        original = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda p: p.name == "r2.partial" or original(p)):
            self.assertEqual(self.invoke(), 2)
        self.assertIn("UNOWNED_R2_SCRATCH", self.errors)
        self.assertTrue((self.output / "r2.partial/r2.json").exists())

    def test_incompatible_persisted_gate_is_rejected_before_any_mutation(self):
        events = self.registry.load()
        events[0]["details"]["configuration"]["gate"]["max_negative_post_fill_ratio"] = .9
        self.registry.path.write_bytes(b"".join((json.dumps(e, allow_nan=False) + "\n").encode("utf-8") for e in events))
        before = self.registry.path.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("GATE_CONFIG_MISMATCH", self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)
        self.assertFalse(self.output.exists())

    def test_partial_plan_without_artifact_never_replans(self):
        self.executor.after = "research.discovery_manager:plan"
        self.invoke()
        (self.output / "discovery_batch.json").unlink()
        before = self.registry.path.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("PLAN_REGISTRY_DISAGREEMENT", self.errors)
        self.assertEqual(self.registry.path.read_bytes(), before)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 1)

    def test_mid_import_cache_disagreement_is_preserved_without_repair(self):
        self.executor.after = "research.discovery_manager:refresh-universe"
        self.invoke()
        cache = manager.cache_path(self.state_dir)
        before = cache.read_bytes()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("CACHE_CHECKPOINT_MISMATCH", self.errors)
        self.assertEqual(cache.read_bytes(), before)

    def test_acquisition_registration_reconciles_after_append_before_checkpoint(self):
        self.executor.shape = "startup_failure"
        self.executor.after = "research.discovery_manager:register-acquisition-failure"
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual(self.executor.count("research.discovery_manager", "register-acquisition-failure"), 1)
        self.assertEqual(self.summary()["research_outcome"], "ACQUISITION_FAILURE_REGISTERED")

    def test_atomic_r2_rename_before_checkpoint_is_reconciled_without_rerun(self):
        original = runner.os.rename
        def rename(source, destination):
            original(source, destination)
            raise RuntimeError("crash after publication before checkpoint")
        with patch.object(runner.os, "rename", rename):
            self.assertEqual(self.invoke(), 2)
        before = (self.output / "r2/r2.json").read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual((self.output / "r2/r2.json").read_bytes(), before)
        self.assertEqual(self.executor.count("research.analyze_quote_distance_fill_proxy_v2_r2"), 1)

    def test_r2_publication_failure_preserves_capture_and_leaves_owned_scratch(self):
        with patch.object(runner.os, "rename", side_effect=OSError("publication failure")):
            self.assertEqual(self.invoke(), 2)
        self.assertTrue((self.output / "r2.partial/r2.json").is_file())
        self.assertFalse((self.output / "r2").exists())
        before = (self.output / "capture.raw.jsonl").read_bytes()
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertEqual((self.output / "capture.raw.jsonl").read_bytes(), before)

    def test_non_ascii_symbol_round_trips_into_utf8_manifest_argv_and_registry(self):
        self.assertEqual(self.invoke(), 0, self.errors)
        self.assertIn("龙虾/USDT", self.manifest()["selected_symbols"])
        self.assertTrue(any("龙虾/USDT" in c for c in self.executor.calls))
        self.assertTrue(any(e["symbol"] == "龙虾/USDT" for e in self.registry.load()))

    def test_changed_selector_config_cannot_resume_old_parameters(self):
        config_copy = self.root / "selector.json"
        config_copy.write_bytes(self.config_path.read_bytes())
        self.args += ["--selector-config", str(config_copy)]
        self.executor.after = "research.run_pair_selection"
        self.invoke()
        value = json.loads(config_copy.read_text())
        value["min_coverage_ratio"] = .7
        state.atomic_write(config_copy, value)
        self.assertEqual(self.invoke(), 2)
        self.assertIn("MANIFEST_CONTRACT_MISMATCH", self.errors)

    def test_terminal_unsupported_capture_keeps_raw_summary_byte_identical(self):
        self.executor.shape = "positive_window"
        self.invoke()
        paths = [self.output / name for name in ("capture.raw.jsonl", "capture.summary.json")]
        before = [p.read_bytes() for p in paths]
        self.assertEqual(self.invoke(), 2)
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_bad_numeric_parameters_fail_before_commands(self):
        for extra in (("--batch-size", "0"), ("--budget", "nan"), ("--capture-duration-seconds", "inf"),
                      ("--max-depth-participation-ratio", "0"), ("--min-spread-bps", "30")):
            self.assertEqual(self.invoke(*extra), 2)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.executor.calls, [])

    def test_uncertain_plan_invocation_without_artifact_never_runs_again(self):
        self.executor.before = "research.discovery_manager:plan"
        self.invoke()
        self.assertEqual(self.invoke(), 2)
        self.assertIn("PLAN_STAGE_UNCERTAIN", self.errors)
        self.assertEqual(self.executor.count("research.discovery_manager", "plan"), 1)

    def test_concurrent_manual_append_during_read_only_stage_not_absorbed(self):
        original = self.executor
        def executor(argv):
            result = original(argv)
            if argv[3] == "research.run_pair_selection":
                self.registry.append("REGISTRATION_REJECTED", "campaign", self.now, result="REJECTED")
            return result
        self.executor = executor
        self.assertEqual(self.invoke(), 2)
        self.assertIn("REGISTRY_CHECKPOINT_MISMATCH", self.errors)
