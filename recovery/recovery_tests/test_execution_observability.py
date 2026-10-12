"""D1.4B-10 Gates A/D: unmodeled fill opportunities become verifiable diagnostic evidence.

Native owners only (pinned driver, adapter, Clock-owned Recovery, QuoteEngine/Risk/OMS/
PaperExchange/Accounting, WAL journal) on offline synthetic frames. The fixture's bid
is 99.96; a 99.96 level published at cycle 0 and never refreshed is ~1.5 s old at the
order's arrival (2937), so PaperExchange's queue is UNKNOWN, as in Trial 4. Refreshing
it every cycle makes the queue KNOWN.
"""
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import re

from market_data.market_tests.test_mexc_d1_decoder import deal, depth, wrapper
from recovery.recovery_files.supervised_trial import DIAGNOSTICS_SCHEMA, LEVEL_AGE_NOT_EXPOSED
from recovery.recovery_files.trial_evidence import TrialEvidence, read_evidence, verify_trial_evidence
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests import test_supervised_trial as fixture
from recovery.recovery_tests.test_supervised_trial import observation
from recovery.recovery_tests.test_timed_session import timed_market

ARRIVAL = 2937  # the fixture's PLACE_ARRIVAL; the order rests until its CANCEL_EFFECTIVE


def sell(trade_id, time, price="99.96", quantity="0.4"):
    return dict(price=price, quantity=quantity, side=2, time=time, trade_id=trade_id)  # taker SELL hits our BID


class ExecutionObservabilityTests(fixture.SupervisedTrialTests):
    level = None          # cycle -> extra bid levels published with that cycle's depth
    late_receipts = None  # cycle -> trades received after that cycle's decision

    def publish(self, at, *, trades=()):
        """The parent's publication plus optional extra bid levels and late-received trades."""
        cycle = self.owner.session_snapshot.completed_cycles if self.trial.armed else -1
        self.source.clock_sampler = lambda: observation(at - 10)
        nonce = self.source.orderbooks["ETH/USDT"]["nonce"]
        bids = (("99.95", str(10 + (at // 200) % 2)),) + tuple((self.level or (lambda _: ()))(cycle))
        self.source.handle_message(self.feed.client, wrapper(depth(head=str(nonce + 1), tail=str(nonce + 1),
            bids=bids, asks=(("100.05", "10"),)), "depth", send=self.cutoff(at) - 5))
        trades = (dict(price="100.00", quantity="0.1", side=1, time=self.cutoff(at) - 4, trade_id=f"t{at}"),) + tuple(trades)
        self.source.handle_message(self.feed.client, wrapper(b"".join(deal(**t) for t in trades), send=self.cutoff(at) - 3))
        late = (self.late_receipts or (lambda *_: ()))(cycle, self.cutoff(at))
        if late:
            self.source.clock_sampler = lambda: observation(at + 50)  # received and available after D
            self.source.handle_message(self.feed.client, wrapper(b"".join(deal(**t) for t in late), send=self.cutoff(at) + 70))
        _, self.consumed, self.written = self.adapter.drain(self.output, count=self.consumed, written_bytes=self.written,
            max_frames=10000, max_bytes=1 << 24, metrics=defaultdict(list))
        top = self.source.health_book().top
        return replace(timed_market(at), best_bid=top[0], best_ask=top[1], bid_quantity=top[2], ask_quantity=top[3])

    def scenario(self, *, level, trades=lambda cycle, frontier: (), late=None, before_cycle=None):
        self.boot()
        self.level, self.late_receipts = level, late
        for _ in range(45):
            cycle = self.owner.session_snapshot.completed_cycles if self.trial.armed else -1
            if before_cycle is not None:
                before_cycle(cycle)
            self.step(trades=trades(cycle, private_session(self.owner).paper.current_time_ms))
            if self.trial.stop_reason:
                break
        summary = self.trial.finish()
        rows = read_evidence(self.evidence_path)
        cycles = [r["payload"] for r in rows if r["kind"] == "CYCLE"]
        verification = verify_trial_evidence(self.evidence_path, self.journal, expected_final_sha256=self.trial.evidence.previous)
        return summary, rows, cycles, verification

    @staticmethod
    def unmodeled(cycles):
        return [item for c in cycles for item in c["execution_diagnostics"]["unmodeled"]["recorded"]]

    def responses(self, cycles, kind):
        return [r for c in cycles for r in c["responses"] if r["type"] == kind]

    def stale_level(self, cycle):
        return (("99.96", "5"),) if cycle == 0 else ()

    def fresh_level(self, cycle):
        return (("99.96", "0.5"),) if cycle >= 0 else ()

    # -- UNKNOWN queue, stale level, CANCEL_PENDING -------------------------------------------
    def test_unknown_queue_trades_are_recorded_and_never_filled(self):
        summary, rows, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10, 12) else ())
        self.assertEqual((summary["stop_reason"], summary["halt"]), ("DRAINED", "CLEAN"))
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(verification["diagnostics"], DIAGNOSTICS_SCHEMA)
        self.assertEqual(rows[0]["payload"]["execution_diagnostics"], DIAGNOSTICS_SCHEMA)
        items = self.unmodeled(cycles)
        self.assertEqual([i["trade"]["trade_id"] for i in items], ["u9", "u10", "u12"])
        self.assertEqual([i["index"] for i in items], [0, 1, 2])  # each exactly once, in order
        for item in items:
            self.assertEqual((item["reason"], item["queue_at_trade"], item["certified_fill"]), ("unknown_queue", "UNKNOWN", False))
            self.assertEqual((item["trade"]["taker_side"], item["trade"]["price"], item["available_quantity"]), ("SELL", "99.96", "0.4"))
            self.assertEqual((item["order"]["side"], item["order"]["price"], item["order"]["arrival_at_ms"]), ("BID", "99.96", ARRIVAL))
            self.assertEqual(item["provenance_status"], "ADMITTED_THIS_CYCLE")
            self.assertEqual(item["provenance"]["time_semantics"], "TRADE_TIME")
            self.assertLessEqual(item["available"]["monotonic_after_ns"], 0 + next(
                c["decision"]["monotonic_before_ns"] for c in cycles if item in c["execution_diagnostics"]["unmodeled"]["recorded"]))
            self.assertEqual((item["level_age_at_arrival_ms"], item["level_age_status"]), (None, LEVEL_AGE_NOT_EXPOSED))
        # CANCEL_PENDING orders still meet trades: recorded with their end-of-cycle state.
        self.assertIn("CANCEL_PENDING", {i["order"]["status"] for i in items})
        self.assertEqual(self.responses(cycles, "FILL_RECEIVED"), [])
        self.assertEqual(Decimal(cycles[-1]["accounting"]["base_quantity"]), 0)
        views = [o for c in cycles for o in c["execution_diagnostics"]["orders"] if o["arrival_at_ms"] is not None]
        self.assertTrue(views and all(o["queue"] == "UNKNOWN" and o["queue_ahead_quantity"] is None for o in views))
        self.assertEqual(views[-1]["status"], "REMOVED")  # the terminal transition is observed once
        self.assertEqual(len(private_session(self.owner).paper.unmodeled_fill_opportunities()), 3)

    def test_trade_before_arrival_or_on_another_price_is_not_an_opportunity(self):
        _, _, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: ((sell("early", f + 50),) if c == 3 else (sell("other", f + 50, price="99.97"),) if c == 9 else ()))
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(self.unmodeled(cycles), [])
        self.assertEqual(self.responses(cycles, "FILL_RECEIVED"), [])

    # -- KNOWN queue: insufficient volume, then a partial fill with residual inventory ---------
    def test_known_queue_is_modeled_never_recorded_as_unmodeled(self):
        summary, _, cycles, verification = self.scenario(level=self.fresh_level,
            trades=lambda c, f: ((sell("small", f + 50, quantity="0.3"),) if c == 9 else
                                 (sell("big", f + 50, quantity="0.8"),) if c == 10 else ()))
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(self.unmodeled(cycles), [])
        views = {c["cycle_id"].rsplit(":", 1)[1]: o for c in cycles for o in c["execution_diagnostics"]["orders"]}
        self.assertEqual((views["8"]["queue"], views["8"]["queue_ahead_quantity"]), ("KNOWN", "0.5"))
        self.assertEqual(views["9"]["queue_ahead_quantity"], "0.2")  # 0.3 traded: still behind, no fill
        fills = self.responses(cycles, "FILL_RECEIVED")
        self.assertEqual([(f["fill_quantity"], f["fill_price"]) for f in fills], [(0.6, 99.96)])  # 0.8 - 0.2 ahead
        self.assertEqual(views["10"]["filled_quantity"], "0.6")
        self.assertTrue(summary["halt"].startswith("HALT_NOT_CLEAN"), summary["halt"])  # residual inventory

    # -- A trade through the limit price fills even an UNKNOWN queue -------------------------
    def test_crossing_trade_is_a_certified_fill_not_an_opportunity(self):
        summary, _, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell("through", f + 50, price="99.90", quantity="0.3"),) if c == 9 else ())
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(self.unmodeled(cycles), [])
        self.assertEqual([(f["fill_quantity"], f["fill_price"]) for f in self.responses(cycles, "FILL_RECEIVED")], [(0.3, 99.96)])
        self.assertTrue(summary["halt"].startswith("HALT_NOT_CLEAN"))

    # -- Availability after D: deferred, recorded in the cycle that admitted it --------------
    def test_late_availability_is_recorded_only_where_admitted(self):
        _, _, cycles, verification = self.scenario(level=self.stale_level,
            late=lambda c, cutoff: (sell("late", cutoff + 60),) if c == 9 else ())
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        items = self.unmodeled(cycles)
        self.assertEqual([i["trade"]["trade_id"] for i in items], ["late"])
        recorded_in = next(c for c in cycles if items[0] in c["execution_diagnostics"]["unmodeled"]["recorded"])
        self.assertEqual(recorded_in["cycle_id"].rsplit(":", 1)[1], "10")  # not cycle 9, where it was unavailable
        self.assertLessEqual(items[0]["available"]["monotonic_after_ns"], recorded_in["decision"]["monotonic_before_ns"])
        self.assertGreater(items[0]["available"]["monotonic_after_ns"], cycles[9]["decision"]["monotonic_before_ns"])

    # -- Out-of-order (late) trade: native fail-closed, nothing recorded or filled ----------
    def test_out_of_order_trade_fails_closed_without_diagnostic_or_fill(self):
        summary, rows, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell("behind", f - 10),) if c == 9 else ())
        self.assertEqual(summary["stop_reason"], "CYCLE_FAILED")
        self.assertIn("LATE", next(r["payload"]["error"] for r in rows if r["kind"] == "CYCLE_FAILED"))
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(self.unmodeled(cycles), [])
        self.assertEqual(private_session(self.owner).paper.unmodeled_fill_opportunities(), ())

    # -- Diagnostic fault: latched, never qualified, never changes the owned outcome ---------
    def test_diagnostic_fault_is_latched_and_unqualified_without_changing_the_session(self):
        def fault(cycle):
            if cycle == 9:
                self.trial._collect_diagnostics = lambda *_: (_ for _ in ()).throw(RuntimeError("injected"))
        summary, _, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10) else (), before_cycle=fault)
        self.assertEqual((summary["stop_reason"], summary["halt"]), ("DRAINED", "CLEAN"))  # trading unaffected
        statuses = [c["execution_diagnostics"]["status"] for c in cycles]
        self.assertEqual(statuses[:9], ["RECORDED"] * 9)
        self.assertEqual(statuses[9], "DIAGNOSTIC_FAULT")
        self.assertEqual(set(statuses[10:]), {"DIAGNOSTIC_FAULT_LATCHED"})
        self.assertEqual(verification["status"], "UNQUALIFIED")
        self.assertTrue(all("EXECUTION_DIAGNOSTICS_INCOMPLETE" in p for p in verification["problems"]), verification["problems"])

    # -- The diagnostics do not alter PaperExchange, OMS, Accounting, journal or markers ------
    def normalized_outcome(self):
        snapshot = self.owner.session_snapshot
        directory = Path(self.journal).parent

        def clean(value):
            # Digests over raw content naming the random session id are masked; that content itself stays exact.
            value = re.sub(r'"(covered_prefix_sha256|owners_sha256|state_sha256)":"[0-9a-f]{64}"', lambda m: f'"{m[1]}":"DIGEST"', value)
            return value.replace(snapshot.session_id, "SESSION").replace(str(self.root), "ROOT")
        journal = [(clean(r.record_id), r.event_type, clean(r.payload_json)) for r in records(self.journal)]
        markers = {name: (directory / name).exists() for name in ("clean_halt.json", "quarantine.json")}
        return dict(journal=journal, orders=clean(repr(snapshot.paper_orders)), responses=clean(repr(snapshot.execution_responses)),
                    state=clean(snapshot.state_json), paper_time=snapshot.paper_time_ms, markers=markers,
                    unmodeled=clean(repr(snapshot.unmodeled_fill_opportunities)))

    def test_diagnostics_leave_the_owned_trajectory_identical(self):
        trades = lambda c, f: ((sell(f"u{c}", f + 50),) if c in (9, 10) else
                               (sell("x", f + 50, price="99.90", quantity="0.2"),) if c == 12 else ())
        outcomes = []
        for disabled in (False, True):
            self.setUp()
            before = (lambda c: setattr(self.trial, "_execution_diagnostics", lambda *_: None)) if disabled else None
            self.scenario(level=self.stale_level, trades=trades, before_cycle=before)
            outcomes.append(self.normalized_outcome())
        for key in outcomes[0]:
            self.assertEqual(outcomes[0][key], outcomes[1][key], key)
        self.assertIn("unknown_queue", outcomes[0]["unmodeled"])
        self.assertTrue(outcomes[0]["markers"]["quarantine.json"])  # the 0.2 crossing fill leaves inventory

    # -- Verification refuses forged or incomplete diagnostics; legacy evidence still reads ----
    def forge(self, name, change):
        path = self.root / f"forged-{name}.ndjson"
        forged = TrialEvidence(path, max_bytes=1 << 22)
        for row in read_evidence(self.evidence_path):
            forged.append(row["kind"], change(row["kind"], json.loads(json.dumps(row["payload"]))))
        forged.close()
        return verify_trial_evidence(path, self.journal, expected_final_sha256=forged.previous)

    def test_forged_or_missing_diagnostics_are_unqualified(self):
        self.scenario(level=self.stale_level, trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10) else ())

        def on_item(mutate):
            def change(kind, payload):
                if kind == "CYCLE":
                    for item in payload["execution_diagnostics"]["unmodeled"]["recorded"]:
                        mutate(item)
                return payload
            return change
        cases = dict(
            fill=(on_item(lambda i: i.update(certified_fill=True)), "NOT_A_FILL"),
            trade=(on_item(lambda i: i["trade"].update(trade_id="never-processed")), "TRADE_NOT_PROCESSED_IN_CYCLE"),
            volume=(on_item(lambda i: i.update(available_quantity="0.5")), "VOLUME_EXCEEDS_TRADE"),
            availability=(on_item(lambda i: i["available"].update(monotonic_after_ns=10 ** 18)), "NOT_AVAILABLE_AT_DECISION"),
            order=(on_item(lambda i: i.update(client_order_id="ghost")), "ORDER_NOT_PLACED"),
            arrival=(on_item(lambda i: i["order"].update(arrival_at_ms=10 ** 13)), "BEFORE_ORDER_ARRIVAL"),
            duplicate=(lambda k, p: p | dict(execution_diagnostics=p["execution_diagnostics"] | dict(unmodeled=p[
                "execution_diagnostics"]["unmodeled"] | dict(first_index=0))) if k == "CYCLE" else p, "NOT_CONTIGUOUS"),
            missing=(lambda k, p: {n: v for n, v in p.items() if n != "execution_diagnostics"} if k == "CYCLE" and
                     p["cycle_id"].endswith(":5") else p, "EXECUTION_DIAGNOSTICS_INCOMPLETE"))
        for name, (change, expected) in cases.items():
            with self.subTest(name):
                problems = self.forge(name, change)["problems"]
                self.assertTrue(any(expected in p for p in problems), problems)
        # Historical evidence (no declaration, no per-cycle field) keeps its previous verdict.
        legacy = self.forge("legacy", lambda k, p: {n: v for n, v in p.items() if n != "execution_diagnostics"})
        self.assertEqual((legacy["status"], legacy["diagnostics"]), ("QUALIFIED_EVIDENCE", "NOT_RECORDED"))


    # -- Gate B: execution-quality report separates certified, model, observed and estimate ----
    def report(self, *, replay=True):
        from research.execution_quality_report import execution_quality_report
        (self.root / "summary.json").write_text(json.dumps(dict(evidence_final_sha256=self.trial.evidence.previous)))
        (self.root / "frames.ndjson").write_bytes(self.output.getvalue())
        (self.root / "plan.json").write_text(json.dumps(dict(owner_inputs=dict(execution_constraints=dict(amount_step=0.1)))))
        return execution_quality_report(self.root, journal_path=self.journal, replay=replay)

    def test_report_on_unknown_queue_matches_live_diagnostics_and_native_replay(self):
        _, _, cycles, _ = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10, 12) else ())
        report = self.report()
        self.assertEqual(report["evidence"]["status"], "QUALIFIED_EVIDENCE")
        self.assertEqual(report["certified"] | dict(resting_ms=None, final_frontier_ms=None), dict(orders_created=1,
            orders_accepted=1, orders_rejected=0, orders_cancelled=1, fills=0, filled_quantity="0", resting_ms=None,
            final_frontier_ms=None))
        model = report["model_diagnostic"]
        self.assertEqual((model["source"], model["fifo_unknown"], model["fifo_known"]), ("TRIAL_EXECUTION_DIAGNOSTICS", 1, 0))
        self.assertEqual((model["unmodeled_opportunities"], model["unmodeled_available_volume"]), (3, "1.2"))
        self.assertEqual(model["native_replay"], dict(status="FAITHFUL", mismatches=[]))
        order = report["orders"][0]
        self.assertEqual(order["certified"]["resting_ms"], order["certified"]["events"]["CANCEL_EFFECTIVE"] - ARRIVAL)
        observed = order["observed"]
        self.assertEqual(observed["at_price_impacting"], dict(count=3, volume="1.2"))
        self.assertEqual(observed["through_limit_impacting"], dict(count=0, volume="0"))
        self.assertEqual(observed["position_vs_top_at_arrival"], "AT_BEST")
        self.assertFalse(observed["level_at_arrival"]["fresh_for_paper"])
        self.assertGreater(observed["level_at_arrival"]["age_ms"], 1000)
        self.assertEqual(report["indeterminacy"], dict(UNKNOWN_QUEUE_LEVEL_STALE_AT_ARRIVAL=1))
        self.assertEqual(order["estimate"]["status"], "ESTIMATE_NOT_CERTIFIED")  # never a fill
        self.assertFalse(order["estimate"]["naive_fifo_reaches_order"])  # 1.2 traded behind 5 displayed

    def test_native_replay_reproduces_opportunities_with_complete_semantic_proof(self):
        from research.execution_quality_report import native_replay, frame_events, read_journal
        _, _, cycles, _ = self.scenario(level=self.stale_level,
            trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10, 12) else ())
        (self.root / "frames.ndjson").write_bytes(self.output.getvalue())
        replayed = native_replay(read_journal(self.journal), frame_events(self.root / "frames.ndjson")[0], 0.1,
                                 evidence_rows=read_evidence(self.evidence_path), expected_final_sha256=self.trial.evidence.previous)
        live = self.unmodeled(cycles)
        self.assertEqual(replayed["status"], "FAITHFUL", replayed["mismatches"])
        self.assertEqual([(u["trade_id"], u["available_quantity"]) for u in replayed["unmodeled"]],
                         [(i["trade"]["trade_id"], i["available_quantity"]) for i in live])
        self.assertEqual(list(replayed["queue_at_arrival"].values()), ["UNKNOWN"])

    def test_report_on_known_queue_and_crossing_trade_certifies_only_simulated_fills(self):
        self.scenario(level=self.fresh_level, trades=lambda c, f: ((sell("small", f + 50, quantity="0.3"),) if c == 9 else
            (sell("big", f + 50, quantity="0.8"),) if c == 10 else (sell("through", f + 50, price="99.90", quantity="0.2"),)
            if c == 12 else ()))
        report = self.report()
        model, observed = report["model_diagnostic"], report["orders"][0]["observed"]
        self.assertEqual((model["fifo_known"], model["unmodeled_opportunities"], model["native_replay"]["status"]), (1, 0, "FAITHFUL"))
        self.assertEqual((report["certified"]["fills"], report["certified"]["filled_quantity"]), (2, "0.8"))
        self.assertEqual(observed["through_limit_impacting"], dict(count=1, volume="0.2"))
        self.assertTrue(observed["level_at_arrival"]["fresh_for_paper"])
        self.assertEqual(report["indeterminacy"], {})

    def test_replay_that_does_not_reproduce_the_journal_claims_nothing(self):
        from research.execution_quality_report import native_replay, frame_events, read_journal
        self.scenario(level=self.stale_level, trades=lambda c, f: (sell(f"u{c}", f + 50),) if c in (9, 10) else ())
        (self.root / "frames.ndjson").write_bytes(self.output.getvalue())
        events = [e for e in frame_events(self.root / "frames.ndjson")[0] if getattr(e, "trade_id", None) != "u10"]
        replayed = native_replay(read_journal(self.journal), events, 0.1)
        self.assertEqual((replayed["status"], replayed["unmodeled"], replayed["queue_at_arrival"]), ("NOT_FAITHFUL", None, None))
        self.assertTrue(replayed["mismatches"])


for _name in [name for name in vars(fixture.SupervisedTrialTests) if name.startswith("test_")]:
    setattr(ExecutionObservabilityTests, _name, None)  # reuse the native fixture, not the parent's tests
