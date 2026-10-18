"""Differential and adversarial temporal qualification. No public/private exchange calls."""
import asyncio
from collections import deque
import contextlib
import copy
from dataclasses import asdict
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from market_data.market_files import mexc_client as client
from market_data.market_files.attempt_telemetry import AttemptTelemetry, REASONS, UPDATE_FIELDS, classify, safe, encoded
from market_data.market_files.market_observer import create_observation_buffer
from market_data.market_files.book_integrity import BookStatus, BookValidity
from research import run_pair_selection as runner
from research import temporal_sampling_diagnostic as readout
from research.markout_tolerance_diagnostic import canonical
from research.temporal_observability_fixture import CONFIG, VirtualClock, run_fixture
from research.research_tests.test_targeted_research import exchange_fixture
from research.research_tests.test_pair_selection_runner import profile


def raw_state():
    raw = {name: 1 for name in client.REQUIRED_READY_FIELDS}
    raw.update(ticker_received_ms=8000, depth_received_ms=8000, flow_updated_ms=8000)
    return raw


def reasons(result):
    return {name for i, name in enumerate(REASONS) if result["reasons"] & (1 << i)}


class ClassificationTests(unittest.TestCase):
    def classify(self, raw, now=10000):
        ready = client.is_state_ready(raw)
        fresh = client.is_state_fresh(raw, now, 2000, 2000, 2000)
        return classify(raw, now, (2000, 2000, 2000), ready, fresh)

    def test_exact_boundary_is_fresh_all_three_channels(self):
        self.assertEqual(reasons(self.classify(raw_state())), set())

    def test_individual_stale_causes_and_inclusive_limit(self):
        for clock, reason in zip(("ticker_received_ms", "depth_received_ms", "flow_updated_ms"), REASONS[:3]):
            raw = raw_state(); raw[clock] = 7999
            self.assertIn(reason, reasons(self.classify(raw)))

    def test_all_simultaneous_causes_preserved(self):
        raw = raw_state()
        raw.update(ticker_received_ms=7999, depth_received_ms=7999, flow_updated_ms=7999, best_bid=None)
        self.assertEqual(reasons(self.classify(raw)), {"TICKER_STALE", "DEPTH_STALE", "FLOW_STALE", "NOT_READY"})

    def test_missing_channels_identified_by_mask(self):
        for i, field in enumerate(("ticker_received_ms", "depth_received_ms", "flow_updated_ms")):
            raw = raw_state(); raw[field] = None
            r = self.classify(raw)
            self.assertIn("CLOCK_MISSING", reasons(r))
            self.assertEqual(r["missing_clock_mask"], 1 << i)

    def test_future_clocks_and_negative_source_clock_are_not_conflated(self):
        raw = raw_state(); raw["ticker_received_ms"] = 10001
        self.assertEqual(reasons(self.classify(raw)), {"CLOCK_FUTURE"})
        raw["ticker_received_ms"] = -1
        r = self.classify(raw)
        self.assertEqual(r["ages"][0], 10001)
        self.assertIn("TICKER_STALE", reasons(r))

    def test_negative_wall_clock_can_have_valid_age_native_semantics_preserved(self):
        raw = raw_state()
        raw.update(ticker_received_ms=-1000, depth_received_ms=-1000, flow_updated_ms=-1000)
        self.assertEqual(reasons(self.classify(raw, -500)), set())

    def test_trade_age_is_separate_from_flow_and_not_a_veto(self):
        r = self.classify(raw_state())
        self.assertEqual(r["ages"][3], 9999)
        self.assertEqual(reasons(r), set())

    def test_nonconsumable_book_exposes_overlap(self):
        raw = raw_state(); raw["_book_status"] = BookStatus("FIXTURE/USDT", state=BookValidity.INVALID)
        self.assertEqual(reasons(self.classify(raw)), {"BOOK_NONCONSUMABLE", "NOT_READY"})

    def test_already_warmed_symbol_not_silently_reevaluated(self):
        raw = raw_state(); raw["ticker_received_ms"] = None
        r = classify(raw, 10000, (2000, 2000, 2000), None, None)
        self.assertEqual(reasons(r), set())

    def test_nonfinite_clock_is_unavailable_not_zero(self):
        raw = raw_state(); raw["ticker_received_ms"] = math.nan
        r = self.classify(raw)
        self.assertIn("CLOCK_INVALID", reasons(r))
        self.assertIsNone(r["ages"][0])


class WriterTests(unittest.TestCase):
    def test_oversleep_loop_processing_and_cumulative_delay_are_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            clock=VirtualClock(); path=Path(temp)/"timing"
            w=AttemptTelemetry(path, clock=clock, threaded=False)
            raw=raw_state(); raw["ticker_received_ms"]=7999
            w.attach({"FIXTURE/USDT":{"raw_state":raw}})
            buffer=create_observation_buffer("FIXTURE/USDT")
            for i in range(2):
                c=w.begin_cycle("OBSERVATION",i,.5)
                clock.ns+=510_000_000; w.woke(c)
                w.evaluation_start("FIXTURE/USDT")
                w.capture(c,"FIXTURE/USDT",raw,10000,(2000,2000,2000),True,False,0)
                clock.ns+=20_000_000
                w.finish_attempt(c,"FIXTURE/USDT",buffer,"REJECTED_NATIVE")
                w.end_cycle(c)
            self.assertEqual(w.close()["status"],"COMPLETE")
            rows=[json.loads(line) for line in (path/"attempts.ndjson").read_bytes().splitlines()]
            result=readout.summarize_phase(rows)
            self.assertEqual(result["scheduler_oversleep_ms"]["p50"],10.)
            self.assertEqual(result["loop_body_before_dispatch_ms"]["p50"],20.)
            self.assertEqual(result["final_cumulative_wake_delay_ms"],40.)

    def test_failed_stream_attempt_is_retained_without_invented_native_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            clock=VirtualClock();path=Path(temp)/"failed"
            w=AttemptTelemetry(path, clock=clock, threaded=False)
            w.attach({"FIXTURE/USDT":{"raw_state":raw_state()}})
            c=w.begin_cycle("OBSERVATION",0,.5);clock.ns=500_000_000;w.woke(c)
            w.failed_attempt(c,"FIXTURE/USDT",10000,(2000,2000,2000),create_observation_buffer("FIXTURE/USDT"))
            w.end_cycle(c);w.fail("STREAM_FAILURE")
            self.assertEqual(w.close()["status"],"UNAVAILABLE")
            row=json.loads((path/"attempts.ndjson").read_bytes())
            self.assertEqual(row["outcome"],"STREAM_FAILED_NOT_EVALUATED")
            self.assertIsNone(row["ready"]);self.assertIsNone(row["fresh"])

    def test_partial_write_cannot_be_reported_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            class PartialSink:
                def __init__(self,path):self.file=path.open("xb")
                def write(self,value):return self.file.write(value[:-1])
                def close(self):self.file.close()
            w=AttemptTelemetry(Path(temp)/"partial",clock=VirtualClock(),threaded=False,sink_factory=PartialSink)
            w.offer({"x":1})
            self.assertEqual(w.close()["status"],"UNAVAILABLE")

    def test_bounded_queue_never_blocks_or_hides_loss(self):
        with tempfile.TemporaryDirectory() as temp:
            writer = AttemptTelemetry(Path(temp)/"queue", clock=VirtualClock(), threaded=False, queue_rows=1)
            writer.offer({"n":1}); writer.offer({"n":2})
            result = writer.close()
            self.assertEqual(result["status"], "UNAVAILABLE")
            self.assertEqual(result["lost_rows"], 1)
            self.assertEqual(result["queue_peak"], 1)
            self.assertIn("QUEUE_FULL", result["errors"])

    def test_byte_budget_includes_final_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"budget"
            writer = AttemptTelemetry(path, clock=VirtualClock(), threaded=False, max_bytes=32768)
            for _ in range(100): writer.offer({"data":"x"*500})
            r = writer.close()
            self.assertEqual(r["status"], "UNAVAILABLE")
            self.assertIn("DISK_BUDGET", r["errors"])
            self.assertLessEqual(sum(p.stat().st_size for p in path.iterdir()), 32768)

    def test_oversize_row_not_truncated_into_false_valid_data(self):
        with tempfile.TemporaryDirectory() as temp:
            writer = AttemptTelemetry(Path(temp)/"oversize", clock=VirtualClock(), threaded=False, max_row_bytes=256)
            writer.offer({"data":"x"*1000})
            r = writer.close()
            self.assertEqual(r["status"], "UNAVAILABLE")
            self.assertEqual(r["written_rows"], 0)
            self.assertIn("ROW_TOO_LARGE", r["errors"])

    def test_writer_crash_preserves_explicit_incomplete_status(self):
        with tempfile.TemporaryDirectory() as temp:
            class BrokenSink:
                def write(self, payload): raise OSError("synthetic disk failure")
                def close(self): pass
            writer = AttemptTelemetry(Path(temp)/"crash", clock=VirtualClock(), threaded=False,
                                      sink_factory=lambda path: BrokenSink())
            writer.offer({"n":1})
            r = writer.close()
            self.assertEqual(r["status"], "UNAVAILABLE")
            self.assertIn("WRITER_ERROR", r["errors"])
            self.assertEqual(r["lost_rows"], 1)

    def test_slow_writer_timeout_is_unavailable_and_queue_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            entered, release = threading.Event(), threading.Event()
            class SlowSink:
                def __init__(self, path): self.file = path.open("xb")
                def write(self, payload):
                    entered.set(); release.wait(2)
                    return self.file.write(payload)
                def close(self): self.file.close()
            writer = AttemptTelemetry(Path(temp)/"slow", clock=VirtualClock(), queue_rows=2, sink_factory=SlowSink)
            try:
                writer.offer({"n":1})
                self.assertTrue(entered.wait(1))
                for i in range(10): writer.offer({"n":i})
                r = writer.close(timeout=.001)
                self.assertEqual(r["status"], "UNAVAILABLE")
                self.assertIn("WRITER_TIMEOUT", r["errors"])
                self.assertLessEqual(r["queue_peak"], 2)
                self.assertIsNone(r["evidence_sha256"])
            finally:
                release.set(); writer.worker.join(2)

    def test_existing_directory_is_not_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileExistsError): AttemptTelemetry(temp)

    def test_unfinished_attempt_and_no_attempts_cannot_be_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            w = AttemptTelemetry(Path(temp)/"unfinished", clock=VirtualClock(), threaded=False)
            w.begin_cycle("OBSERVATION", 0, .5)
            r = w.close(completed=False)
            self.assertEqual(r["status"], "UNAVAILABLE")
            self.assertIn("UNFINISHED_ATTEMPT", r["errors"])
            self.assertIn("NO_ATTEMPTS", r["errors"])

    def test_diagnostic_exception_is_contained(self):
        class Broken:
            def capture(self): raise ValueError("diagnostic only")
            def fail(self, *args): self.failed = args
        b = Broken()
        self.assertIsNone(safe(b, "capture"))
        self.assertEqual(b.failed[0], "INSTRUMENTATION_ERROR")


class DifferentialTests(unittest.IsolatedAsyncioTestCase):
    async def test_semantically_inconsistent_rows_rejected_even_with_relinked_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"original"; report=await run_fixture(path)
            original=(path/"attempts.ndjson").read_bytes()
            original_manifest=(path/"manifest.json").read_bytes()
            for field,value in (("reasons",1),("identical",True),("before_count",999),("ready",None),("outcome","REJECTED_NATIVE")):
                altered=copy.deepcopy(report)
                rows=[json.loads(line) for line in original.splitlines()]
                next(r for r in rows if r["outcome"]=="ACCEPTED")[field]=value
                raw=b"".join(encoded(r) for r in rows)
                (path/"attempts.ndjson").write_bytes(raw)
                manifest=json.loads(original_manifest)
                manifest.update(evidence_sha256=hashlib.sha256(raw).hexdigest(),evidence_bytes=len(raw))
                payload=encoded(manifest);(path/"manifest.json").write_bytes(payload)
                altered["attempt_telemetry"]["manifest_sha256"]=hashlib.sha256(payload).hexdigest()
                with self.subTest(field=field):
                    self.assertEqual(readout.analyze(altered,path)["status"],"UNAVAILABLE")

    async def test_monotonic_corruption_is_not_repaired_using_wall_clock(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"original"; report=await run_fixture(path)
            rows=[json.loads(line) for line in (path/"attempts.ndjson").read_bytes().splitlines()]
            rows[0]["timing"][1]=rows[0]["timing"][0]-1
            raw=b"".join(encoded(r) for r in rows);(path/"attempts.ndjson").write_bytes(raw)
            manifest=json.loads((path/"manifest.json").read_bytes())
            manifest.update(evidence_sha256=hashlib.sha256(raw).hexdigest(),evidence_bytes=len(raw))
            payload=encoded(manifest);(path/"manifest.json").write_bytes(payload)
            report["attempt_telemetry"]["manifest_sha256"]=hashlib.sha256(payload).hexdigest()
            self.assertEqual(readout.analyze(report,path)["status"],"UNAVAILABLE")

    async def test_off_on_exact_buffers_profiles_selector_order_and_callback(self):
        with tempfile.TemporaryDirectory() as temp:
            callbacks = [[], []]
            off = await run_fixture(callback=lambda s: callbacks[0].append(asdict(s)))
            on = await run_fixture(Path(temp)/"on", telemetry_options={"threaded":False},
                                   callback=lambda s: callbacks[1].append(asdict(s)))
            telemetry = on.pop("attempt_telemetry")
            self.assertEqual(telemetry["status"], "COMPLETE")
            self.assertEqual(canonical(off), canonical(on))
            self.assertEqual(callbacks[0], callbacks[1])

    async def test_reproducible_rows_and_manifest_with_deterministic_clocks_and_writer(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp)/"a", Path(temp)/"b"
            for path in (a,b): await run_fixture(path, telemetry_options={"threaded":False})
            for name in ("manifest.json", "attempts.ndjson"):
                self.assertEqual((a/name).read_bytes(), (b/name).read_bytes())

    async def test_reader_matches_native_counts_causes_coverage_and_markouts(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"on"
            report = await run_fixture(path)
            result = readout.analyze(report, path)
            self.assertEqual(result["status"], "COMPLETE_OFFLINE_READOUT", result.get("error"))
            for p in result["pairs"]:
                obs = p["observation"]
                self.assertEqual(obs["reasons"], {"TICKER_STALE":3,"DEPTH_STALE":1,"RECORD_REJECTED":1})
                self.assertEqual(obs["multi_reason_attempts"], 1)
                self.assertTrue(all(p["native_counter_checks"].values()))
                self.assertEqual(p["coverage"]["min_overstatement_seconds"], 0.)
                self.assertEqual(len(p["markouts"]), 8)

    async def test_threaded_writer_failure_does_not_change_native_results(self):
        with tempfile.TemporaryDirectory() as temp:
            class BrokenSink:
                def write(self, payload): raise OSError("offline failure")
                def close(self): pass
            off = await run_fixture()
            on = await run_fixture(Path(temp)/"broken", telemetry_options={"sink_factory":lambda p:BrokenSink()})
            telemetry = on.pop("attempt_telemetry")
            self.assertEqual(telemetry["status"], "UNAVAILABLE")
            self.assertEqual(canonical(off), canonical(on))

    async def test_broken_instrumentation_does_not_change_native_results(self):
        with tempfile.TemporaryDirectory() as temp:
            off = await run_fixture()
            with patch.object(AttemptTelemetry, "capture", side_effect=RuntimeError("synthetic bug")):
                on = await run_fixture(Path(temp)/"bug")
            t = on.pop("attempt_telemetry")
            self.assertEqual(t["status"], "UNAVAILABLE")
            self.assertEqual(canonical(off), canonical(on))

    async def test_native_callback_exception_preserved_and_partial_telemetry_unavailable(self):
        def callback(state): raise ValueError("original callback exception")
        with tempfile.TemporaryDirectory() as temp:
            for output in (None, Path(temp)/"abort"):
                with self.assertRaisesRegex(ValueError, "original callback exception"):
                    await run_fixture(output, callback=callback)
            m=json.loads((Path(temp)/"abort/manifest.json").read_bytes())
            self.assertEqual(m["status"], "UNAVAILABLE")
            self.assertIn("OBSERVER_ABORTED", m["errors"])

    async def test_200ms_uses_native_sampler_with_unchanged_formulas(self):
        with tempfile.TemporaryDirectory() as temp:
            off = await run_fixture(interval=.2, attempts=50)
            on = await run_fixture(Path(temp)/"200", interval=.2, attempts=50)
            self.assertEqual(on.pop("attempt_telemetry")["status"], "COMPLETE")
            self.assertEqual(canonical(off), canonical(on))
            self.assertEqual(on["configuration"]["observation"]["markout_max_lag_seconds"], .25)
            self.assertEqual(on["configuration"]["observation"]["max_gap_seconds"], 1.)

    async def test_tampering_truncation_or_open_manifest_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"on"
            report = await run_fixture(path)
            original = (path/"attempts.ndjson").read_bytes()
            for altered in (original[:-1], original+b'{}\n'):
                (path/"attempts.ndjson").write_bytes(altered)
                self.assertEqual(readout.analyze(report,path)["status"], "UNAVAILABLE")
            (path/"attempts.ndjson").write_bytes(original)
            manifest = json.loads((path/"manifest.json").read_bytes()); manifest["status"]="OPEN"
            (path/"manifest.json").write_text(json.dumps(manifest))
            self.assertEqual(readout.analyze(report,path)["status"], "UNAVAILABLE")

    async def test_cli_offline_linked_report_and_sha_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(temp)/"on"
            report = await run_fixture(path)
            input_path=Path(temp)/"acquisition.json"
            raw=json.dumps(report).encode(); input_path.write_bytes(raw)
            args=["--input",str(input_path),"--output",str(Path(temp)/"readout"),
                  "--expected-input-sha256",hashlib.sha256(raw).hexdigest()]
            with patch("socket.socket",side_effect=AssertionError("network")), patch("socket.getaddrinfo",side_effect=AssertionError("DNS")):
                self.assertEqual(readout.main(args),0)
                self.assertEqual(readout.main(args),2)
                args[-1]="0"*64
                self.assertEqual(readout.main(args),2)


class RunnerTests(unittest.TestCase):
    def args(self, *extra):
        return runner.parser().parse_args(["--selector-config",str(CONFIG),"--target-symbols","IOTX/USDT","ZK/USDT",*extra])

    def test_default_off_defaults_and_legacy_warmup_unchanged(self):
        for interval in (.5,.2):
            args=self.args("--sample-interval-seconds",str(interval))
            p=runner.observation_parameters(args,runner.validate_arguments(args))
            self.assertFalse(args.attempt_telemetry)
            self.assertEqual(p["max_warmup_attempts"],60)
            self.assertEqual(p["markout_max_lag_seconds"],.25)

    def test_explicit_equal_warmup_budget_and_existing_sample_flag(self):
        for interval, attempts, warm in ((.5,1200,60),(.2,3000,150)):
            args=self.args("--duration-seconds","600","--sample-interval-seconds",str(interval),
                "--attempt-telemetry","--experimental-warmup-seconds","30")
            self.assertEqual(runner.validate_arguments(args),attempts)
            self.assertEqual(runner.observation_parameters(args,attempts)["max_warmup_attempts"],warm)

    def test_experimental_warmup_requires_optin_and_valid_budget(self):
        for extra in (("--experimental-warmup-seconds","30"), ("--attempt-telemetry","--experimental-warmup-seconds","0"),
                      ("--attempt-telemetry","--experimental-warmup-seconds","nan")):
            with self.assertRaises(ValueError): runner.validate_arguments(self.args(*extra))

    def test_telemetry_refuses_discovery_and_existing_output_before_acquisition(self):
        args=runner.parser().parse_args(["--selector-config",str(CONFIG),"--attempt-telemetry"])
        with self.assertRaises(ValueError):runner.validate_arguments(args)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"old.json";path.write_bytes(b"original")
            with self.assertRaises(ValueError):runner.validate_arguments(self.args("--attempt-telemetry","--output",str(path)))
            self.assertEqual(path.read_bytes(),b"original")


class RunnerIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_late_native_or_diagnostic_failure_is_unavailable_and_native_results_identical(self):
        with tempfile.TemporaryDirectory() as temp:
            config,evidence=runner.load_selector_config(CONFIG)
            for failure in ("admission","cleanup","diagnostic","executor","bad_errors"):
                native=[]
                for enabled in (False,True):
                    args=RunnerTests().args("--output",str(Path(temp)/f"{failure}_{enabled}.json"),
                                           *(("--attempt-telemetry",) if enabled else ()))
                    exchange=exchange_fixture()
                    if failure == "admission": del exchange.fixture_markets["IOTX/USDT"]
                    if failure == "cleanup": exchange.close=AsyncMock(side_effect=OSError("native cleanup failure"))
                    async def observe(exchange,symbols,diagnostics,**kwargs):
                        for s in symbols: diagnostics[s]=dict(sample_attempts=40,recorded_samples=40)
                        return [profile(s) for s in symbols]
                    recorder=MagicMock()
                    recorder.close.return_value=[] if failure == "diagnostic" else dict(status="COMPLETE",errors={})
                    if failure == "bad_errors": recorder.close.return_value=dict(status="COMPLETE",errors=None)
                    with patch.object(runner,"observe_pair_profiles",side_effect=observe), \
                            patch("market_data.market_files.attempt_telemetry.AttemptTelemetry",return_value=recorder), \
                            patch.object(runner,"utc_now",return_value="FIXED_TIME"), \
                            patch.object(runner,"utc_now_ms",return_value=10000), \
                            patch.object(runner,"monotonic",return_value=0.), \
                            patch.object(runner,"git_head",return_value="FIXED_HEAD"), contextlib.redirect_stdout(io.StringIO()):
                        if failure == "executor" and enabled:
                            with patch.object(runner.asyncio,"to_thread",side_effect=RuntimeError("diagnostic executor")):
                                report=await runner.run_selection(args,config,evidence,[],exchange=exchange)
                        else:
                            report=await runner.run_selection(args,config,evidence,[],exchange=exchange)
                    if enabled:
                        self.assertEqual(report["attempt_telemetry"]["status"],"UNAVAILABLE",failure)
                        self.assertEqual(readout.analyze(report,Path(temp)/"nonexistent")["status"],"UNAVAILABLE")
                    native.append(canonical({k:v for k,v in report.items() if k != "attempt_telemetry"}))
                self.assertEqual(native[0],native[1],failure)

    async def test_writer_setup_failure_is_visible_but_native_profiles_and_selector_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"new.json"; Path(str(output)+".attempts").mkdir()
            args=RunnerTests().args("--attempt-telemetry","--output",str(output))
            config,evidence=runner.load_selector_config(CONFIG)
            async def observe(exchange,symbols,diagnostics,**kwargs):
                self.assertNotIn("attempt_telemetry",kwargs)
                for s in symbols:diagnostics[s]=dict(sample_attempts=40,recorded_samples=40)
                return [profile(s) for s in symbols]
            with patch.object(runner,"observe_pair_profiles",side_effect=observe), contextlib.redirect_stdout(io.StringIO()):
                report=await runner.run_selection(args,config,evidence,[],exchange=exchange_fixture())
            self.assertEqual(report["attempt_telemetry"]["status"],"UNAVAILABLE")
            self.assertEqual(len(report["profiles"]),2)
            self.assertEqual(report["metadata"]["status"],"COMPLETE")


class FeedCounterTests(unittest.IsolatedAsyncioTestCase):
    async def test_depth_returns_include_incomplete_book_without_changing_native_state(self):
        raw=client.create_raw_state();raw["_attempt_update_counts"]={k:0 for k in UPDATE_FIELDS}
        exchange=type("Exchange",(),{})()
        exchange.watch_order_book=AsyncMock(side_effect=[{"timestamp":1000,"bids":[],"asks":[]},asyncio.CancelledError()])
        with self.assertRaises(asyncio.CancelledError):await client.depth_loop(exchange,"FIXTURE/USDT",raw)
        self.assertEqual(raw["_attempt_update_counts"]["depth_returns"],1)
        self.assertIsNone(raw["depth_received_ms"])

    def test_counter_error_is_visible_and_does_not_raise_into_feed(self):
        raw=raw_state();raw["_attempt_update_counts"]={}
        client._count_attempt_update(raw,"ticker_returns")
        self.assertTrue(raw["_attempt_update_error"])

    async def test_watch_returns_and_trade_events_separate_from_values_and_heartbeat(self):
        raw=client.create_raw_state()
        raw["_attempt_update_counts"]={k:0 for k in UPDATE_FIELDS}
        tick=dict(bid=100.,ask=101.,bidVolume=1.,askVolume=1.,timestamp=1000)
        class Exchange: pass
        exchange=Exchange()
        exchange.watch_ticker=AsyncMock(side_effect=[tick,tick,asyncio.CancelledError()])
        with self.assertRaises(asyncio.CancelledError):await client.ticker_loop(exchange,"FIXTURE/USDT",raw)
        self.assertEqual(raw["_attempt_update_counts"]["ticker_returns"],2)
        self.assertEqual(raw["best_bid"],100.)
        exchange.watch_trades=AsyncMock(side_effect=[[dict(timestamp=1000,side="buy",amount=1.,price=100.)],asyncio.CancelledError()])
        with self.assertRaises(asyncio.CancelledError):await client.trade_loop(exchange,"FIXTURE/USDT",raw,deque(),deque())
        self.assertEqual(raw["_attempt_update_counts"]["trade_returns"],1)
        self.assertEqual(raw["_attempt_update_counts"]["trade_events"],1)
        with patch.object(client.asyncio,"sleep",AsyncMock(side_effect=asyncio.CancelledError())), self.assertRaises(asyncio.CancelledError):
            await client.flow_loop(raw,deque())
        self.assertEqual(raw["_attempt_update_counts"]["flow_recomputes"],1)
        self.assertEqual(raw["buy_volume_5s"],0.)

    def test_off_counter_hook_does_not_mutate_raw_or_read_clocks(self):
        raw=raw_state();before=copy.deepcopy(raw)
        with patch.object(client.time,"time",side_effect=AssertionError("extra clock read")):
            client._count_attempt_update(raw,"ticker_returns")
        self.assertEqual(raw,before)


if __name__ == "__main__":
    unittest.main()
