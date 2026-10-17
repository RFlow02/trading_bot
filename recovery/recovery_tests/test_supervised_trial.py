"""D1.4B-7 Gate E: supervised trial engine over native owners, offline synthetic wire and Clock.

Pinned MEXC driver fed with synthetic frames, native adapter, Clock-owned Recovery,
QuoteEngine/Risk/OMS/PaperExchange/Accounting and the WAL journal. No network, no
live Paper: SIMULATED execution here runs only on offline fixtures.
"""
from collections import defaultdict
from dataclasses import asdict, replace
from decimal import Decimal
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from integration.integration_files.causal_clock import ClockQualification, TimedProfile
from integration.integration_files.market_event_adapter import MarketEventAdapter
from integration.integration_files.timing_envelope import timing_envelope, trial_risk_config
from integration.integration_tests.test_causal_clock import MS, observation
from market_data.market_tests.test_mexc_d1_decoder import deal, depth, wrapper
from oms.oms_files.order_normalizer import ExecutionConstraints
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.supervised_trial import (CONSENT_STATEMENT, MarketReadiness, ReadinessPolicy, SupervisedTrial,
    TrialContractError, TrialTiming, canonical_sha256, q0_margin, require_public_only, verify_consent)
from recovery.recovery_files.trial_contract import LastTradeTracker, OpeningWindow, VenueContract
from recovery.recovery_files.trial_evidence import TrialEvidence, read_evidence, verify_trial_evidence, _line
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, runtime
from recovery.recovery_tests.test_supervised_session import NAMES, private_session, records
from recovery.recovery_tests.test_timed_session import cycle_samples, timed_market
from replay.replay_files.raw_market_models import ClockSample
from risk.risk_files.risk_models import ControlInputs

P = 1000


def timing(**changes):
    values = dict(cadence_ms=200, max_step_ms=250, min_spacing_ms=100, publication_delay_ms=P, routing_budget_ms=55,
        feedback_budget_ms=77, expiry_margin_ms=10, opening_cycles=3, opening_deadline_ms=60000, max_trial_cycles=40,
        pending_new_timeout_ms=1877, cancel_pending_timeout_ms=1877, loop_guard_ms=175, shutdown_ms=1000,
        closure_ms=5000, q0_safety_margin_ms=1000, preflight_attempts=2)
    return TrialTiming(**(values | changes))


class Samples:
    def __init__(self):
        self.items = [observation(400)]

    def __call__(self):
        return self.items.pop(0)


class SupervisedTrialTests(unittest.TestCase):
    diagnostics = dict()  # SupervisedTrial diagnostics options; the default is the V2 contract

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-d14b7-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)
        self.source = self.feed.driver
        self.consumed, self.written, self.output = self.source.metrics["consumed"], 0, io.BytesIO()
        # Preserve the original bootstrap prefix for semantic evidence verification.
        def binary(value):
            if type(value) is bytes: return {"hex": value.hex()}
            if type(value) is Decimal: return {"decimal": str(value)}
            raise TypeError("unsupported fixture capture value")
        for frame in self.source._fixture_capture_prefix:
            self.output.write((json.dumps(asdict(frame), default=binary, separators=(",", ":")) + "\n").encode())
        self.written = len(self.output.getvalue())

    def boot(self, *, execution=True, trial_timing=None, expires_ms=100000, with_trade=True):
        self.timing = trial_timing or timing()
        self.q = ClockQualification(ClockSample(999980, 10 * MS, 2000, 1000280, 310 * MS), observation(330),
                                    expires_ms * MS, 1, 50, 100, 0, "SYNTHETIC_300MS_RTT_NOT_PUBLIC_QUALIFICATION")
        self.samples, owner = Samples(), RecoveryCoordinator()
        self.owner = owner
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        profile = TimedProfile(qualification=self.q, clock_sampler=self.samples, publication_delay_ms=P,
            routing_budget_ms=55, feedback_budget_ms=77, max_step_ms=250, expiry_margin_ms=10, completeness_ref="SYNTHETIC_P1000")
        values = runtime()
        instrument = InstrumentConstraints(0.01, 1.0)
        execution_constraints = ExecutionConstraints(instrument, 0.1, 0.1)
        values.update(instrument_constraints=instrument, execution_constraints=execution_constraints,
                      market_state=timed_market(400))
        values["risk_session"] = replace(values["risk_session"], risk_config=trial_risk_config(
            values["risk_session"].risk_config, pending_new_ms=1877, cancel_pending_ms=1877))
        self.tracker = LastTradeTracker()
        self.venue = VenueContract(_venue_market(), 2000, self.tracker)
        snapshot = owner.initialize_fresh_session(session_root=self.root / "domain",
            initial_exchange_ms=self.q.exchange_interval(400 * MS)[0] - P, **{n: values[n] for n in NAMES},
            timed_profile=profile, market_data_source=self.source, health_policy=POLICY,
            opening_window=OpeningWindow(self.timing.opening_cycles), venue=self.venue)
        self.journal = snapshot.journal_path
        self.adapter = MarketEventAdapter(self.source, execution_constraints=execution_constraints,
            start_frontier_ms=snapshot.paper_time_ms, session_start=observation(399), max_pending_events=10000,
            last_trades=self.tracker)
        self.evidence_path = self.root / "trial_evidence.ndjson"
        self.now = 600
        consent = dict(consent_sha256="c" * 64, execution="PAPER_SIMULATED_ONLY") if execution else False
        self.trial = SupervisedTrial(owner=owner, adapter=self.adapter, tracker=self.tracker, venue=self.venue,
            timing=self.timing, qualification=self.q, evidence=TrialEvidence(self.evidence_path, max_bytes=1 << 22),
            clock=lambda: observation(self.now + 35), execution_enabled=consent, header=dict(test=True),
            latency=values["latency_config"], **self.diagnostics)
        self.addCleanup(self.trial.evidence.close)
        self.with_trade = with_trade

    def cutoff(self, at):
        return self.q.exchange_interval(at * MS)[0] - P

    def publish(self, at, *, trades=()):
        """One depth publication (and optional deals) received at at-10, before D=at."""
        self.source.clock_sampler = lambda: observation(at - 10)
        nonce = self.source.orderbooks["ETH/USDT"]["nonce"]
        quantity = str(10 + (at // 200) % 2)
        self.source.handle_message(self.feed.client, wrapper(depth(head=str(nonce + 1), tail=str(nonce + 1),
            bids=(("99.95", quantity),), asks=(("100.05", "10"),)), "depth", send=self.cutoff(at) - 5))
        if self.with_trade:
            trades = trades or (dict(price="100.00", quantity="0.1", side=1, time=self.cutoff(at) - 4, trade_id=f"t{at}"),)
        if trades:
            self.source.handle_message(self.feed.client, wrapper(b"".join(deal(**t) for t in trades), send=self.cutoff(at) - 3))
        _, self.consumed, self.written = self.adapter.drain(self.output, count=self.consumed, written_bytes=self.written,
            max_frames=10000, max_bytes=1 << 24, metrics=defaultdict(list))
        top = self.source.health_book().top
        return replace(timed_market(at), best_bid=top[0], best_ask=top[1], bid_quantity=top[2], ask_quantity=top[3])

    def step(self, *, offsets=(10, 15, 20, 30), trades=()):
        at = self.now
        market = self.publish(at, trades=trades)
        (self.root / "frames.ndjson").write_bytes(self.output.getvalue())
        schedule = dict(slot=(at - 400) // 200, due_ns=at * MS, started_ns=at * MS, lateness_ns=0)
        if not self.trial.armed:
            self.samples.items = [observation(at - 1), observation(at)]
            outcome = self.trial.preflight(market, backlog_frames=0, schedule=schedule)
        else:
            self.samples.items = [observation(at - 1), observation(at)] + [observation(at + o) for o in offsets]
            outcome = self.trial.cycle(market, schedule=schedule)
        self.now += 200
        return outcome

    def run_trial(self, *, fill_cycle=None, limit=45):
        for _ in range(limit):
            frontier = private_session(self.owner).paper.current_time_ms
            trades = ()
            if fill_cycle is not None and self.owner.session_snapshot.completed_cycles == fill_cycle:
                trades = (dict(price="99.00", quantity="0.3", side=2, time=frontier + 50, trade_id="fill-1"),)
            self.step(trades=trades)
            if self.trial.stop_reason:
                break
        return self.trial.finish()

    def test_simulated_trial_drains_cleanly_with_verified_evidence(self):
        self.boot()
        summary = self.run_trial()
        self.assertEqual((summary["stop_reason"], summary["halt"]), ("DRAINED", "CLEAN"))
        rows = read_evidence(self.evidence_path)
        cycles = [r["payload"] for r in rows if r["kind"] == "CYCLE"]
        self.assertEqual(len(cycles), summary["completed_cycles"])
        self.assertEqual([r["kind"] for r in rows][:2], ["TRIAL_HEADER", "PREFLIGHT"])
        self.assertTrue(all(c["target_frontier_ms"] <= c["cutoff_ms"] for c in cycles))
        self.assertEqual(cycles[0]["intents"][0][0], "PLACE")
        self.assertTrue(cycles[0]["venue"] and all(v["allowed"] and v["recomputed"] for v in cycles[0]["venue"]))
        self.assertTrue(all(c["opening"]["window_closed"] for c in cycles[3:]))
        self.assertFalse(any(i[0] == "PLACE" for c in cycles[3:] for i in c["intents"]))
        self.assertTrue(any(r["type"] == "CANCEL_CONFIRMED" for c in cycles for r in c["responses"]))
        self.assertTrue(all(r["provenance"] == "PAPER_EXCHANGE_SIMULATED" for c in cycles for r in c["responses"]))
        verification = verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(verification["journal_cycles"], len(cycles))

    def test_residual_inventory_is_halt_not_clean_never_clean(self):
        self.boot()
        summary = self.run_trial(fill_cycle=10)
        self.assertEqual(summary["stop_reason"], "DRAINED")
        self.assertTrue(summary["halt"].startswith("HALT_NOT_CLEAN"), summary["halt"])
        self.assertEqual(Decimal(summary["drain"]["base_quantity"]), Decimal("0.3"))
        self.assertTrue((Path(self.journal).parent / "quarantine.json").exists())
        self.assertFalse((Path(self.journal).parent / "clean_halt.json").exists())
        self.assertEqual(verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)["status"], "QUALIFIED_EVIDENCE")

    def test_economic_report_reads_only_journal_and_evidence(self):
        from research.paper_trial_report import trial_report
        self.boot()
        self.run_trial(fill_cycle=10)
        report = trial_report(self.evidence_path, expected_final_sha256=self.trial.evidence.previous)
        self.assertTrue(report["qualified"])
        self.assertEqual((report["counts"]["place"], report["counts"]["FILL_RECEIVED"]), (1, 1))
        fill = report["fills"][0]
        self.assertEqual((fill["side"], fill["quantity"]), ("BUY", "0.3"))
        self.assertIsNotNone(fill["spread_capture_vs_mid_at_place_bps"])
        self.assertEqual(report["pnl"]["final_base_quantity"], "0.3")
        self.assertTrue(any(value is None for value in fill["markout"].values()) or len(report["inventory"]) > 35)
        self.assertIn("SIMULATED_FILLS_FROM_PAPER_MODEL_NOT_REALIZABLE_FILLS", report["conditions"])
        self.assertEqual(report["events"]["halt"][:14], "HALT_NOT_CLEAN")

    def test_missing_altered_or_unbound_evidence_is_unqualified(self):
        self.boot()
        self.run_trial()
        lines = self.evidence_path.read_bytes().splitlines(keepends=True)
        altered = self.root / "altered.ndjson"
        index = next(i for i, line in enumerate(lines) if b'"PLACE"' in line)
        altered.write_bytes(b"".join(lines[:index]) + lines[index].replace(b'"PLACE"', b'"CANCEL"', 1) + b"".join(lines[index + 1:]))
        self.assertEqual(verify_trial_evidence(altered, self.journal)["status"], "UNQUALIFIED")
        # A field no journal cross-check covers: only the hash chain can reveal it.
        index = next(i for i, line in enumerate(lines) if b'"owner_call":' in line and b'"CYCLE"' in line)
        changed = re.sub(rb'"owner_call":[0-9.eE+-]+', b'"owner_call":0.001', lines[index], count=1)
        self.assertNotEqual(changed, lines[index])
        json.loads(changed)  # still valid canonical JSON: only the chain can reveal it
        retimed = self.root / "retimed.ndjson"
        retimed.write_bytes(b"".join(lines[:index]) + changed + b"".join(lines[index + 1:]))
        self.assertIn("breaks the evidence chain", verify_trial_evidence(retimed, self.journal)["problems"][0])
        # The tail has no successor: only the externally recorded final hash anchors it.
        end = lines[-1].replace(b'"stop_reason":"DRAINED"', b'"stop_reason":"STOPPED"', 1)
        self.assertNotEqual(end, lines[-1])
        retailed = self.root / "retailed.ndjson"
        retailed.write_bytes(b"".join(lines[:-1]) + end)
        anchored = verify_trial_evidence(retailed, self.journal, expected_final_sha256=self.trial.evidence.previous)
        self.assertIn("EVIDENCE_FINAL_HASH_DIFFERS", anchored["problems"])
        self.assertIn("EVIDENCE_TAIL_NOT_ANCHORED", verify_trial_evidence(self.evidence_path, self.journal)["problems"])
        truncated = self.root / "truncated.ndjson"
        truncated.write_bytes(b"".join(lines[:-1]))
        self.assertIn("TRIAL_END_MISSING", verify_trial_evidence(truncated, self.journal)["problems"])
        # A re-chained file without one cycle is internally valid but no longer covers the journal.
        rows = [r for i, r in enumerate(read_evidence(self.evidence_path)) if i != 4]
        rechained = TrialEvidence(self.root / "rechained.ndjson", max_bytes=1 << 22)
        for row in rows:
            rechained.append(row["kind"], row["payload"])
        rechained.close()
        problems = verify_trial_evidence(self.root / "rechained.ndjson", self.journal)["problems"]
        self.assertTrue(any(p.startswith("JOURNAL_CYCLES_NOT_COVERED") for p in problems), problems)
        self.assertEqual(verify_trial_evidence(self.evidence_path)["status"], "UNQUALIFIED")  # journal is required
        # Internally valid chains whose content contradicts the journal: intents and Risk action.
        for name, change in (("intents", lambda p: p | dict(intents=[["CANCEL"] + p["intents"][0][1:]] + p["intents"][1:])),
                             ("Risk action", lambda p: p | dict(risk=p["risk"] | dict(action="HARD_STOP")))):
            forged = TrialEvidence(self.root / f"forged-{name}.ndjson", max_bytes=1 << 22)
            for row in read_evidence(self.evidence_path):
                payload = row["payload"]
                if row["kind"] == "CYCLE" and payload["intents"]:
                    payload = change(payload)
                forged.append(row["kind"], payload)
            forged.close()
            problems = verify_trial_evidence(self.root / f"forged-{name}.ndjson", self.journal)["problems"]
            self.assertTrue(any(name in problem for problem in problems), problems)

    def test_simulated_execution_requires_explicit_latency_before_any_evidence(self):
        self.boot(execution=False)
        consent = dict(consent_sha256="c" * 64, execution="PAPER_SIMULATED_ONLY")
        path = self.root / "refused.ndjson"
        for latency in (None, dict(place_arrival_ms=1)):
            with self.assertRaisesRegex(TrialContractError, "explicit PaperLatencyConfig"):
                SupervisedTrial(owner=self.owner, adapter=self.adapter, tracker=self.tracker, venue=self.venue,
                    timing=self.timing, qualification=self.q, evidence=None, clock=lambda: observation(self.now),
                    execution_enabled=consent, header={}, latency=latency)
        self.assertFalse(path.exists())
        # Execution-disabled keeps its optional latency: the forecast reports it as not declared.
        legacy = SupervisedTrial(owner=self.owner, adapter=self.adapter, tracker=self.tracker, venue=self.venue,
            timing=self.timing, qualification=self.q, evidence=TrialEvidence(path, max_bytes=1 << 16),
            clock=lambda: observation(self.now), execution_enabled=False, header={}, latency=None)
        self.addCleanup(legacy.evidence.close)
        self.assertEqual(legacy.timing_forecast(observation(self.now))["reason"], "FORECAST_LATENCY_NOT_DECLARED")

    def test_execution_disabled_never_starts_a_cycle(self):
        self.boot(execution=False)
        for _ in range(5):
            market = self.publish(self.now)
            self.samples.items = [observation(self.now - 1), observation(self.now)]
            self.assertEqual(self.trial.observe(market, schedule={}), "OBSERVED")
            self.now += 200
        with self.assertRaisesRegex(TrialContractError, "armed"):
            self.trial.cycle(market, schedule={})
        self.samples.items = [observation(self.now - 1), observation(self.now)]
        self.trial.preflight(self.publish(self.now), backlog_frames=0, schedule={})
        self.assertFalse(self.trial.armed)  # a passing preflight cannot arm a disabled trial
        summary = self.trial.finish("DISABLED_HORIZON_COMPLETE")
        self.assertEqual(summary["halt"], "CLEAN")
        self.assertEqual([r.event_type for r in records(self.journal)], ["SESSION_GENESIS"])
        self.assertEqual(verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)["status"], "QUALIFIED_EVIDENCE")

    def test_preflight_refuses_backlog_stale_venue_and_insufficient_q0(self):
        cases = (("backlog", dict(), 5), ("venue", dict(with_trade=False), 0),
                 ("q0", dict(trial_timing=timing(preflight_attempts=1, q0_safety_margin_ms=10**8)), 0),
                 ("forecast", dict(trial_timing=timing(preflight_attempts=1, pending_new_timeout_ms=1000,
                                                       cancel_pending_timeout_ms=1000)), 0))
        for name, options, backlog in cases:
            with self.subTest(name):
                self.setUp()
                self.boot(**(dict(trial_timing=timing(preflight_attempts=1)) | options))
                market = self.publish(self.now)
                self.samples.items = [observation(self.now - 1), observation(self.now)]
                self.assertFalse(self.trial.preflight(market, backlog_frames=backlog, schedule={}))
                self.assertEqual(self.trial.stop_reason, "PREFLIGHT_NOT_SATISFIED")
                checks = read_evidence(self.evidence_path)[-1]["payload"]["checks"]
                failing = {name for name, bad in (("backlog", checks["backlog_frames"] != 0),
                    ("venue", checks["venue"] is not None), ("q0", not checks["q0"]["sufficient"]),
                    ("forecast", not checks["timing"]["sufficient"]), ("health", checks["health"]["status"] != "OBSERVED")) if bad}
                self.assertEqual(failing, {name})  # exactly the injected defect refuses the opening
                self.assertEqual(self.trial.finish()["halt"], "CLEAN")
                self.assertEqual([r.event_type for r in records(self.journal)], ["SESSION_GENESIS"])

    def test_deadline_violation_stays_fail_closed_and_covered(self):
        self.boot()
        self.step()  # preflight
        self.step()
        self.assertEqual(self.step(offsets=(10, 15, 20, 77 + 30)), "CYCLE_FAILED")
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        summary = self.trial.finish()
        self.assertEqual(summary["halt"], "QUARANTINED_BEFORE_HALT")
        verification = verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(verification["failed_cycles"], 1)

    def test_qualification_expiry_stops_through_native_skip(self):
        self.boot(expires_ms=3000, trial_timing=timing(shutdown_ms=0, closure_ms=0, q0_safety_margin_ms=0, max_trial_cycles=10,
                                                         opening_cycles=2))
        # Isolate the native expiry path: this short Q0 could never pass the preflight forecast.
        self.trial.timing_forecast = lambda decision, **_: dict(sufficient=True, reason="TEST_BYPASS_FOR_NATIVE_EXPIRY")
        outcomes = []
        while not self.trial.stop_reason and len(outcomes) < 14:
            outcomes.append(self.step())
            self.now += 200  # repeated stalls: the window cannot finish before the Q0 expiry
        self.assertEqual(self.trial.stop_reason, "QUALIFICATION_EXPIRING", outcomes)
        summary = self.trial.finish()
        self.assertTrue(summary["halt"].startswith("HALT_NOT_CLEAN"), summary)  # active order cannot be abandoned


class ReadinessGatedArmingTests(SupervisedTrialTests):
    """D1.4B-8: forecast from the owned frontier, arming barrier, bounded conversion, session-free readiness."""

    test_simulated_trial_drains_cleanly_with_verified_evidence = None  # inherited fixture only, not re-run
    test_residual_inventory_is_halt_not_clean_never_clean = None
    test_economic_report_reads_only_journal_and_evidence = None
    test_missing_altered_or_unbound_evidence_is_unqualified = None
    test_execution_disabled_never_starts_a_cycle = None
    test_preflight_refuses_backlog_stale_venue_and_insufficient_q0 = None
    test_deadline_violation_stays_fail_closed_and_covered = None
    test_qualification_expiry_stops_through_native_skip = None

    def preflight_at(self, at):
        self.now = at
        market = self.publish(at)
        self.samples.items = [observation(at - 1), observation(at)]
        self.trial.preflight(market, backlog_frames=0, schedule={})
        return read_evidence(self.evidence_path)[-1]["payload"]["checks"]

    def test_preflight_forecast_starts_from_the_owned_frontier(self):
        self.boot()
        checks = self.preflight_at(1800)  # genesis at 400: 1.4 s of owned frontier lag
        self.assertFalse(checks["timing"]["sufficient"])
        self.assertGreaterEqual(checks["timing"]["owned_frontier_lag_ms"], 1300)
        self.assertGreater(checks["timing"]["pending_new_candidate_ms"], 1920)
        self.assertFalse(self.trial.armed)
        # The D1.4B-7 forecast (fresh cutoff at D) would have accepted the same decision.
        stale = timing_envelope(self.q, start=observation(1800), publication_delay_ms=P, routing_budget_ms=55,
            feedback_budget_ms=77, max_step_ms=250, cadence_ms=200, cycles=40, latency=runtime()["latency_config"], margin_ms=277)
        self.assertLessEqual(stale["pending_new_deadline_candidate_ms"], 1920)
        self.assertEqual(self.trial.finish()["halt"], "CLEAN")

    def test_preflight_soon_after_genesis_arms_with_a_small_owned_lag(self):
        self.boot()
        checks = self.preflight_at(600)
        self.assertTrue(checks["timing"]["sufficient"])
        self.assertLess(checks["timing"]["owned_frontier_lag_ms"], 400)
        self.assertTrue(self.trial.armed)

    def test_arming_barrier_refuses_a_stall_before_the_first_start(self):
        self.boot()
        self.step()  # preflight at 600, armed
        self.now += 900  # stall between arming and the first START
        self.assertEqual(self.step(), "ARMING_BARRIER_FRONTIER_LAG")
        row = read_evidence(self.evidence_path)[-1]
        self.assertEqual((row["kind"], row["payload"]["passed"]), ("ARMING_BARRIER", False))
        self.assertEqual([r.event_type for r in records(self.journal)], ["SESSION_GENESIS"])
        summary = self.trial.finish()
        self.assertEqual((summary["stop_reason"], summary["halt"]), ("ARMING_BARRIER_FRONTIER_LAG", "CLEAN"))
        verification = verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])

    def test_arming_barrier_passes_once_on_the_nominal_path(self):
        self.boot()
        summary = self.run_trial()
        self.assertEqual((summary["stop_reason"], summary["halt"]), ("DRAINED", "CLEAN"))
        barriers = [r["payload"] for r in read_evidence(self.evidence_path) if r["kind"] == "ARMING_BARRIER"]
        self.assertEqual([b["passed"] for b in barriers], [True])
        cycles = [r["payload"] for r in read_evidence(self.evidence_path) if r["kind"] == "CYCLE"]
        self.assertLess(cycles[0]["cutoff_ms"] - cycles[0]["previous_frontier_ms"], 600)
        self.assertFalse({"PENDING_NEW_TIMEOUT", "CANCEL_PENDING_TIMEOUT"} & {x for c in cycles for x in c["risk"]["reasons"]})

    def test_conversion_beyond_its_bound_refuses_before_any_start(self):
        self.boot()
        ticks = iter((0, 301_000_000))
        self.assertFalse(self.trial.convert_backlog((), bound_ms=300, timer=lambda: next(ticks)))
        self.assertEqual(self.trial.stop_reason, "CONVERSION_BOUND_EXCEEDED")
        row = read_evidence(self.evidence_path)[-1]["payload"]
        self.assertEqual((row["within"], row["bound_ms"], row["elapsed_ms"]), (False, 300, 301.0))
        self.assertEqual(self.trial.finish()["halt"], "CLEAN")
        self.assertEqual([r.event_type for r in records(self.journal)], ["SESSION_GENESIS"])
        self.setUp()
        self.boot()
        ticks = iter((0, 300_000_000))
        self.assertTrue(self.trial.convert_backlog((), bound_ms=300, timer=lambda: next(ticks)))
        self.assertIsNone(self.trial.stop_reason)

    def readiness(self, expires_ms=100000, required_q0_ms=None, **policy):
        self.timing = timing()
        self.q = ClockQualification(ClockSample(999980, 10 * MS, 2000, 1000280, 310 * MS), observation(330),
                                    expires_ms * MS, 1, 50, 100, 0, "SYNTHETIC_300MS_RTT_NOT_PUBLIC_QUALIFICATION")
        values = dict(max_last_trade_age_ms=1700, max_wait_ms=30000, conversion_bound_ms=300) | policy
        return MarketReadiness(policy=ReadinessPolicy(**values), timing=self.timing, qualification=self.q,
                               market_json=_venue_market(), venue_max_age_ms=2000, required_q0_ms=required_q0_ms)

    def trade_frames(self, at, age_ms):
        """One deals frame received at at-10 whose trade is age_ms older than the Q0 upper bound at at."""
        self.source.clock_sampler = lambda: observation(at - 10)
        upper = self.q.exchange_interval(at * MS)[1]
        self.source.handle_message(self.feed.client, wrapper(deal(price="100.00", quantity="0.1", side=1,
            time=upper - age_ms, trade_id=f"r{at}-{age_ms}"), send=upper - age_ms + 5))
        frames = []
        while self.source._output:
            frames.append(self.source.pop_event())
        return frames

    def market_at(self, at):
        top = self.source.health_book().top
        return replace(timed_market(at), best_bid=top[0], best_ask=top[1], bid_quantity=top[2], ask_quantity=top[3])

    def test_readiness_is_stricter_than_the_venue_gate_and_creates_nothing(self):
        readiness = self.readiness()
        first = readiness.evaluate(observation(5000), self.market_at(5000))
        self.assertEqual((first["ready"], first["venue"]), (False, "VENUE_LAST_TRADE_UNAVAILABLE"))
        readiness.observe_frames(self.trade_frames(5200, 1850))  # fresh for the 2000 ms gate, not for readiness
        stale = readiness.evaluate(observation(5200), self.market_at(5200))
        self.assertEqual((stale["ready"], stale["venue"], stale["expired"]), (False, "VENUE_LAST_TRADE_STALE", False))
        readiness.observe_frames(self.trade_frames(5400, 600))
        ready = readiness.evaluate(observation(5400), self.market_at(5400))
        self.assertTrue(ready["ready"])
        self.assertEqual(ready["last_trade"]["age_upper_ms"], 600)
        self.assertFalse((self.root / "domain").exists())  # no session, journal or GENESIS before readiness
        with self.assertRaisesRegex(TrialContractError, "looser"):
            self.readiness(max_last_trade_age_ms=2001)

    def test_readiness_wait_and_q0_bounds_expire(self):
        readiness = self.readiness(max_wait_ms=1000)
        self.assertFalse(readiness.evaluate(observation(5000), self.market_at(5000))["expired"])
        late = readiness.evaluate(observation(6000), self.market_at(6000))
        self.assertEqual((late["ready"], late["expired"]), (False, True))
        short = self.readiness(expires_ms=15000)  # 10 s left at D, below the 15.087 s this test timing requires
        short.observe_frames(self.trade_frames(5000, 300))  # a fresh reference cannot compensate an insufficient Q0
        readiness_row = short.evaluate(observation(5000), self.market_at(5000))
        self.assertIsNone(readiness_row["venue"])
        self.assertEqual((readiness_row["ready"], readiness_row["q0"]["sufficient"], readiness_row["expired"]), (False, False, True))

    def test_a_multi_epoch_q0_requirement_replaces_only_the_whole_trial_margin(self):
        # 10 s left at D: insufficient for the whole trial (15.087 s), sufficient for a declared 9 s floor.
        for required, sufficient in ((None, False), (9000, True), (10000, True), (10001, False)):
            with self.subTest(required_q0_ms=required):
                self.setUp()  # a fresh feed: the same trade id is a duplicate on the shared one
                readiness = self.readiness(expires_ms=15000, required_q0_ms=required)
                readiness.observe_frames(self.trade_frames(5000, 300))
                row = readiness.evaluate(observation(5000), self.market_at(5000))
                self.assertEqual(row["q0"]["remaining_ms"], 10000)
                self.assertEqual(row["q0"]["required_ms"], 15087 if required is None else required)
                self.assertEqual((row["ready"], row["q0"]["sufficient"]), (sufficient, sufficient))
                self.assertFalse((self.root / "domain").exists())
        for invalid in (0, -1, 1.5, True, "9000"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(TrialContractError, "Q0 requirement"):
                self.readiness(required_q0_ms=invalid)

    def test_readiness_wait_deadline_applies_even_with_a_fresh_trade(self):
        for waited, expected in ((29999, (True, False)), (30000, (False, True)),
                                 (30001, (False, True)), (31000, (False, True))):
            with self.subTest(waited_ms=waited):
                readiness = self.readiness()
                first = readiness.evaluate(observation(5000), self.market_at(5000))
                self.assertEqual((first["ready"], first["expired"]), (False, False))
                at = 5000 + waited
                readiness.observe_frames(self.trade_frames(at, 300))
                row = readiness.evaluate(observation(at), self.market_at(at))
                self.assertIsNone(row["venue"])
                self.assertTrue(row["q0"]["sufficient"])
                self.assertEqual(row["waited_ms"], waited)
                self.assertEqual((row["ready"], row["expired"]), expected)
                self.assertFalse((self.root / "domain").exists())

    def test_readiness_loop_stall_cannot_accept_a_trade_after_the_deadline(self):
        readiness = self.readiness()
        readiness.evaluate(observation(5000), self.market_at(5000))
        before = readiness.evaluate(observation(34999), self.market_at(34999))
        self.assertEqual((before["ready"], before["expired"]), (False, False))
        # No evaluation at the deadline: the loop resumes with a fresh trade at 31 s.
        readiness.observe_frames(self.trade_frames(36000, 300))
        after = readiness.evaluate(observation(36000), self.market_at(36000))
        self.assertIsNone(after["venue"])
        self.assertTrue(after["q0"]["sufficient"])
        self.assertEqual((after["waited_ms"], after["ready"], after["expired"]), (31000, False, True))
        self.assertFalse((self.root / "domain").exists())

    def test_readiness_uses_original_availability_not_receipt_or_decoding(self):
        readiness = self.readiness()
        ticks = iter(range(5000, 5100, 7))
        self.source.clock_sampler = lambda: observation(next(ticks))  # receipt < decoded < available
        upper = self.q.exchange_interval(5050 * MS)[1]
        self.source.handle_message(self.feed.client, wrapper(deal(price="100.00", quantity="0.1", side=1,
            time=upper - 300, trade_id="avail-1"), send=upper - 295))
        frame = self.source.pop_event()
        readiness.observe_frames((frame,))
        decoded, available = frame.decoded_at.monotonic_after_ns, frame.available_at.monotonic_after_ns
        self.assertLess(decoded, available)
        between = observation(available // MS - 1)  # already decoded, not yet available
        self.assertLessEqual(decoded, between.monotonic_before_ns)
        self.assertIsNone(readiness.tracker.reference(between))  # not yet available at this D: no lookahead
        self.assertIsNotNone(readiness.tracker.reference(observation(available // MS + 1)))

    def test_readiness_reference_equals_the_session_reference_on_the_same_frames(self):
        self.boot()
        readiness = MarketReadiness(policy=ReadinessPolicy(1700, 30000, 300), timing=self.timing, qualification=self.q,
                                    market_json=_venue_market(), venue_max_age_ms=2000)
        for at, ages in ((700, (900, 950)), (900, (400,)), (1100, (300, 300))):
            self.source.clock_sampler = lambda: observation(at - 10)
            upper = self.q.exchange_interval(at * MS)[1]
            self.source.handle_message(self.feed.client, wrapper(b"".join(deal(price=f"100.0{i}", quantity="0.1", side=1,
                time=upper - age, trade_id=f"e{at}-{i}") for i, age in enumerate(ages)), send=upper - min(ages) + 5))
            batch, self.consumed, self.written = self.adapter.drain(self.output, count=self.consumed,
                written_bytes=self.written, max_frames=10000, max_bytes=1 << 24, metrics=defaultdict(list))
            readiness.observe_frames(batch)
            for decision in (observation(at - 20), observation(at), observation(at + 50)):
                self.assertEqual(readiness.tracker.reference(decision), self.tracker.reference(decision))


class TrialContractTests(unittest.TestCase):
    def test_timing_relations_are_explicit(self):
        for change in (dict(max_step_ms=150), dict(feedback_budget_ms=200), dict(routing_budget_ms=0),
                       dict(opening_cycles=40), dict(min_spacing_ms=0), dict(preflight_attempts=0), dict(cadence_ms=-1)):
            with self.subTest(change), self.assertRaises(TrialContractError):
                timing(**change)
        self.assertEqual(timing().required_q0_ms(0), 40 * 200 + 77 + 10 + 1000 + 5000 + 1000)

    def test_consent_is_bound_to_plan_runtime_and_time(self):
        consent = dict(statement=CONSENT_STATEMENT, execution="PAPER_SIMULATED_ONLY", plan_sha256="a" * 64,
                       runtime_manifest_sha256="b" * 64, not_after_wall_ms=2000, operator="operator")
        good = dict(plan_sha256="a" * 64, runtime_manifest_sha256="b" * 64, now_wall_ms=1000)
        self.assertEqual(verify_consent(consent, **good)["consent_sha256"], canonical_sha256(consent))
        for change, reason in ((dict(statement="yes"), "STATEMENT"), (dict(execution="LIVE"), "STATEMENT"),
                               (dict(plan_sha256="c" * 64), "PLAN"), (dict(runtime_manifest_sha256="c" * 64), "RUNTIME"),
                               (dict(not_after_wall_ms=999), "EXPIRED"), (dict(operator=" "), "OPERATOR")):
            with self.subTest(reason), self.assertRaisesRegex(TrialContractError, reason):
                verify_consent(consent | change, **good)
        with self.assertRaisesRegex(TrialContractError, "FORMAT"):
            verify_consent(consent | dict(real_orders=True), **good)

    def test_private_credentials_are_refused(self):
        class Client:
            apiKey, secret = "", None
        self.assertTrue(require_public_only(Client()))
        Client.apiKey = "key"
        with self.assertRaisesRegex(TrialContractError, "apiKey"):
            require_public_only(Client())

    def test_plan_requires_readiness_and_a_single_preflight(self):
        from research.run_mexc_supervised_paper import validate_paper_plan
        plan = json.loads((Path(__file__).resolve().parents[2] / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
        self.assertEqual(validate_paper_plan(plan).preflight_attempts, 1)
        for name, change in (("attempts", lambda p: p["trial"].update(preflight_attempts=5)),
                             ("looser", lambda p: p["readiness"].update(max_last_trade_age_ms=2001)),
                             ("bootstrap", lambda p: p["readiness"].update(max_wait_ms=120001)),
                             ("positive", lambda p: p["readiness"].update(conversion_bound_ms=0)),
                             ("complete", lambda p: p.pop("readiness"))):
            broken = json.loads(json.dumps(plan))
            change(broken)
            with self.subTest(name), self.assertRaises(TrialContractError):
                validate_paper_plan(broken)

    def plan(self):
        return json.loads((Path(__file__).resolve().parents[2] / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())

    def test_volatility_freshness_threshold_is_coherent_with_its_producer(self):
        """The 1 Hz volatility feature is up to ~1 s old at any D; a 100 ms veto vetoed ~90 % of decisions."""
        from market_data.market_files.mexc_client import VOLATILITY_SAMPLE_INTERVAL_SECONDS
        risk = self.plan()["risk_config"]
        interval_ms = int(VOLATILITY_SAMPLE_INTERVAL_SECONDS * 1000)
        self.assertGreater(risk["stale_volatility"]["veto_after_ms"], interval_ms)
        self.assertLessEqual(risk["stale_volatility"]["veto_after_ms"], 2 * interval_ms)  # a stalled producer is still vetoed
        self.assertEqual((risk["stale_ticker"]["veto_after_ms"], risk["stale_depth"]["veto_after_ms"]), (100, 100))

    def test_plan_risk_allows_a_one_second_old_volatility_and_vetoes_a_stalled_one(self):
        from integration.integration_files.risk_inputs_builder import build_risk_inputs
        from oms.oms_files.order_normalizer import DesiredOrderSet
        from research.run_mexc_recovery_shadow import risk_config
        from risk.risk_files.risk_engine import evaluate_risk
        from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskLatch
        from integration.integration_files.risk_session_state import start_risk_session
        config = risk_config(self.plan()["risk_config"])
        values = runtime()
        decisions = {}
        for age in (0, 1025, 1500, 1501, 1600):
            local = 1_000_000
            market = replace(values["market_state"], local_timestamp_ms=local, ticker_received_ms=local, depth_received_ms=local,
                             trade_received_ms=local, volatility_updated_ms=local - age)
            session = start_risk_session(values["accounting_state"], market, config, RiskLatch(LatchPhase.NORMAL, None, (), None))
            inputs = build_risk_inputs(symbol=market.symbol, evaluated_at_ms=local, market_state=market,
                accounting_state=values["accounting_state"], active_orders=(), reject_timestamps_ms=(), audit_entries=(),
                desired_orders=DesiredOrderSet(market.symbol, ()), latch=session.latch, control=ControlInputs(False),
                baseline_realized_pnl=session.baseline_realized_pnl, baseline_equity_quote=session.baseline_equity_quote)
            decisions[age] = "STALE_VOLATILITY" in evaluate_risk(inputs, config).reason_codes
        self.assertEqual(decisions, {0: False, 1025: False, 1500: False, 1501: True, 1600: True})

    def test_execution_requires_consent_evidence(self):
        with self.assertRaisesRegex(TrialContractError, "consent"):
            SupervisedTrial(owner=None, adapter=None, tracker=None, venue=None, timing=timing(), qualification=None,
                            evidence=None, clock=None, execution_enabled=True, header={})


if __name__ == "__main__":
    unittest.main()
