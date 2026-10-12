"""D1.4B-10.1 adversarial evidence tests; native offline fixture, never live execution."""
import copy
from dataclasses import replace
from decimal import Decimal
import json
import math
from recovery.recovery_files.execution_evidence import captured_events
from recovery.recovery_files.trial_evidence import read_evidence

from recovery.recovery_tests import test_execution_observability as fixture
from research import execution_quality_report as report


class EvidenceIntegrityTests(fixture.ExecutionObservabilityTests):
    def unknown(self, count=3):
        return self.scenario(level=self.stale_level, trades=lambda c, f:
            tuple(fixture.sell(f"u{i}", f + 50) for i in range(count)) if c == 9 else ())

    def test_semantic_forgery_is_refused(self):
        self.unknown()
        changes = {
            "price": lambda i: i["trade"].update(price="999.0"),
            "taker_side": lambda i: i["trade"].update(taker_side="BUY"),
            "order_side": lambda i: i["order"].update(side="ASK"),
            "trade_quantity": lambda i: i["trade"].update(quantity="100.0"),
            "available_quantity": lambda i: (i["trade"].update(quantity="100.0"), i.update(available_quantity="50.0")),
            "wrong_order": lambda i: i.update(client_order_id="another-order"),
            "provenance": lambda i: i["provenance"].update(raw_sha256="0" * 64),
            "availability": lambda i: i["available"].update(monotonic_after_ns=10 ** 18),
            "unprocessed_trade": lambda i: i["trade"].update(trade_id="not-processed"),
            "order_arrival": lambda i: i["order"].update(arrival_at_ms=0),
        }
        for name, mutate in changes.items():
            with self.subTest(name=name):
                def change(kind, payload):
                    if kind == "CYCLE":
                        for item in payload["execution_diagnostics"]["unmodeled"]["recorded"]:
                            mutate(item)
                    return payload
                result = self.forge(name, change)
                self.assertEqual(result["status"], "UNQUALIFIED", result)

    def test_duplicate_with_new_contiguous_index_is_refused(self):
        self.unknown()
        cursor, inserted = 0, False
        def change(kind, payload):
            nonlocal cursor, inserted
            if kind == "CYCLE":
                u = payload["execution_diagnostics"]["unmodeled"]
                if u["recorded"] and not inserted:
                    u["recorded"].append(copy.deepcopy(u["recorded"][0]))
                    inserted = True
                u["first_index"] = cursor
                for item in u["recorded"]:
                    item["index"] = cursor
                    cursor += 1
                u["total"] = cursor
            return payload
        result = self.forge("new-index-duplicate", change)
        self.assertEqual(result["status"], "UNQUALIFIED", result)

    def test_changed_trade_prices_never_replay_faithfully(self):
        self.unknown()
        self.report(replay=False)  # persists only this temporary fixture's captured bytes
        events, _ = report.frame_events(self.root / "frames.ndjson")
        changed = [replace(e, price=e.price + .01) if getattr(e, "trade_id", "").startswith("u") else e for e in events]
        replayed = report.native_replay(report.read_journal(self.journal), changed, .1)
        self.assertNotEqual(replayed["status"], "FAITHFUL", replayed)

    def test_malformed_inner_diagnostics_are_controlled(self):
        self.unknown()
        for field in ("trade", "order", "available", "provenance"):
            with self.subTest(field=field):
                def change(kind, payload):
                    if kind == "CYCLE":
                        for item in payload["execution_diagnostics"]["unmodeled"]["recorded"]:
                            item.pop(field)
                    return payload
                result = self.forge("missing-" + field, change)
                self.assertEqual(result["status"], "UNQUALIFIED", result)

    def test_shadow_without_cycles_has_a_controlled_replay_result(self):
        self.boot(execution=False)
        self.step()
        self.trial.finish("DISABLED_TEST")
        result = self.report()
        self.assertEqual(result["model_diagnostic"]["native_replay"]["status"], "NO_CYCLES")

    def test_truncated_report_preserves_total_count_and_volume(self):
        self.unknown(count=66)
        result = self.report()
        model = result["model_diagnostic"]
        self.assertEqual(model["unmodeled_opportunities"], 66)
        self.assertEqual((model["detailed_opportunities"], model["truncated_opportunities"]), (64, 2))
        self.assertEqual(Decimal(model["unmodeled_available_volume"]), Decimal("26.4"))
        self.assertEqual(Decimal(model["truncated_available_volume"]), Decimal("0.8"))
        self.assertFalse(result["orders"][0]["model_diagnostic"]["event_details_complete"])

    def test_source_backed_payload_mutations_are_rejected_without_tolerance(self):
        self.unknown()
        source = captured_events(data=self.output.getvalue())
        records = report.read_journal(self.journal)
        rows = read_evidence(self.evidence_path)
        mutations = (
            lambda e: replace(e, price=math.nextafter(e.price, math.inf)),
            lambda e: replace(e, taker_side="BUY"),
            lambda e: replace(e, quantity=.5),
            lambda e: replace(e, exchange_timestamp_ms=e.exchange_timestamp_ms + 1),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                timed = tuple(replace(i, event=mutate(i.event)) if getattr(i.event, "trade_id", "").startswith("u") else i
                              for i in source.timed)
                value = report.native_replay(records, replace(source, timed=timed), .1, evidence_rows=rows, expected_final_sha256=self.trial.evidence.previous)
                self.assertEqual(value["status"], "NOT_FAITHFUL", value)
                self.assertIn("EVENT_PAYLOAD_DIFFERS_FROM_CAPTURE", value["mismatches"])

    def test_incomplete_semantic_proof_is_never_faithful(self):
        self.unknown()
        rows = read_evidence(self.evidence_path)
        for row in rows:
            if row["kind"] == "CYCLE": row["payload"]["execution_diagnostics"].pop("inputs_sha256")
        value = report.native_replay(report.read_journal(self.journal), captured_events(data=self.output.getvalue()), .1,
                                     evidence_rows=rows)
        self.assertEqual(value["status"], "INSUFFICIENT_EVIDENCE", value)
        self.assertIsNone(value["unmodeled"])
        self.assertIsNone(value["queue_at_arrival"])

    def test_full_response_and_processing_metadata_are_checked(self):
        self.unknown()
        records = report.read_journal(self.journal)
        source = captured_events(data=self.output.getvalue())
        rows = read_evidence(self.evidence_path)
        for field in ("reason", "fill_id", "sequence_id", "priority"):
            with self.subTest(field=field):
                changed = copy.deepcopy(records)
                for _, kind, payload in changed:
                    if kind != "PAPER_FEEDBACK_OBSERVED": continue
                    if field in ("reason", "fill_id") and payload["execution_responses"]:
                        payload["execution_responses"][0][field] = "altered"
                        break
                    if field in ("sequence_id", "priority") and payload["processed_event_metadata"]:
                        payload["processed_event_metadata"][0][field] += 1
                        break
                value = report.native_replay(changed, source, .1, evidence_rows=rows, expected_final_sha256=self.trial.evidence.previous)
                self.assertEqual(value["status"], "NOT_FAITHFUL", value)

    def test_capture_envelope_prefix_and_timing_tampering_are_refused(self):
        self.unknown()
        self.assertEqual(self.report(replay=False)["evidence"]["status"], "QUALIFIED_EVIDENCE")
        path = self.root / "frames.ndjson"
        original = self.output.getvalue()
        mutations = (
            lambda f: f.update(prefix_sha256="0" * 64),
            lambda f: f["envelope"].update(send_time_ms=f["envelope"]["send_time_ms"] + 1),
            lambda f: f["available_at"].update(monotonic_after_ns=0),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                frames = [json.loads(line) for line in original.splitlines()]
                mutate(frames[-1])
                path.write_text("".join(json.dumps(f) + "\n" for f in frames))
                value = report.execution_quality_report(self.root, journal_path=self.journal, replay=False)
                self.assertEqual(value["evidence"]["status"], "UNQUALIFIED", value)
        path.write_bytes(original)

    def test_truncation_capacity_boundary_and_missing_per_order_totals(self):
        for count in (63, 64, 65):
            with self.subTest(count=count):
                self.setUp()
                self.unknown(count)
                value = self.report()
                model = value["model_diagnostic"]
                self.assertTrue(model["totals_verified"], value["evidence"])
                self.assertEqual((model["unmodeled_opportunities"], model["detailed_opportunities"],
                                  model["truncated_opportunities"]), (count, min(64, count), max(0, count - 64)))
                self.assertEqual(Decimal(model["unmodeled_available_volume"]), Decimal("0.4") * count)
                if count > 64:
                    self.assertIsNone(value["orders"][0]["model_diagnostic"]["unmodeled_count"])

    def test_malformed_counter_and_numeric_values_are_controlled(self):
        self.unknown()
        for name, mutate in (
            ("counter", lambda u: u.update(total=-1)),
            ("counter_type", lambda u: u.update(total=True)),
            ("volume", lambda u: u["recorded"][0].update(available_quantity="NaN")),
            ("aggregate", lambda u: u.update(truncated_available_quantity="Infinity")),
        ):
            with self.subTest(name=name):
                def change(kind, payload):
                    if kind == "CYCLE" and (name != "volume" or payload["execution_diagnostics"]["unmodeled"]["recorded"]):
                        mutate(payload["execution_diagnostics"]["unmodeled"])
                    return payload
                self.assertEqual(self.forge(name, change)["status"], "UNQUALIFIED")

    def test_semantic_proof_and_capture_cannot_be_omitted(self):
        self.unknown()
        for name in ("inputs_sha256", "paper_orders_sha256", "base_latency"):
            with self.subTest(name=name):
                def change(kind, payload):
                    if kind == "CYCLE": payload["execution_diagnostics"].pop(name)
                    return payload
                self.assertEqual(self.forge(name, change)["status"], "UNQUALIFIED")

    def test_input_state_hashes_and_capture_scope_cannot_be_forged(self):
        self.unknown()
        for name in ("inputs_sha256", "paper_orders_sha256", "capture_first_sequence"):
            with self.subTest(name=name):
                def change(kind, payload):
                    if kind == "CYCLE" and payload["cycle_id"].endswith(":9"):
                        payload["execution_diagnostics"][name] = 999 if name == "capture_first_sequence" else "0" * 64
                    return payload
                self.assertEqual(self.forge(name, change)["status"], "UNQUALIFIED")

    def test_complete_but_unanchored_proof_is_insufficient(self):
        self.unknown()
        value = report.native_replay(report.read_journal(self.journal), captured_events(data=self.output.getvalue()), .1,
                                     evidence_rows=read_evidence(self.evidence_path))
        self.assertEqual(value["status"], "INSUFFICIENT_EVIDENCE", value)
        self.assertIsNone(value["unmodeled"])

    def test_truncated_aggregate_requires_native_confirmation(self):
        self.unknown(66)
        def change(kind, payload):
            if kind == "CYCLE" and payload["execution_diagnostics"]["unmodeled"]["truncated"]:
                payload["execution_diagnostics"]["unmodeled"]["truncated_available_quantity"] = "1.2"
            return payload
        value = self.forge("false-aggregate", change)
        self.assertEqual(value["status"], "UNQUALIFIED", value)
        self.assertTrue(any("TRUNCATED_AGGREGATE_DIFFERS" in p for p in value["problems"]))

    def test_diagnostic_fault_never_becomes_zero_opportunities(self):
        def fault(cycle):
            if cycle == 9:
                self.trial._collect_diagnostics = lambda *_: (_ for _ in ()).throw(RuntimeError("diagnostic fault"))
        self.scenario(level=self.stale_level,
            trades=lambda c, f: (fixture.sell("unknown", f + 50),) if c == 9 else (), before_cycle=fault)
        value = self.report()
        self.assertEqual(value["evidence"]["status"], "UNQUALIFIED")
        self.assertIsNone(value["model_diagnostic"]["unmodeled_opportunities"])
        self.assertIsNone(value["model_diagnostic"]["unmodeled_available_volume"])
        self.assertEqual(value["certified"]["fills"], 0)

    def test_numeric_and_boolean_type_contracts_are_exact(self):
        self.unknown()
        records = copy.deepcopy(report.read_journal(self.journal))
        for _, kind, payload in records:
            if kind == "OMS_PREPARED_BATCH" and payload["commands"]:
                payload["commands"][0]["order"].update(price={"type": "int", "value": "12"},
                                                        original_quantity={"type": "int", "value": "10"})
        orders, _, _, _ = report.lifecycle(records)
        first = next(iter(orders.values()))
        self.assertEqual((first["price"], first["quantity"]), (12, 10))
        source = captured_events(data=self.output.getvalue())
        changed = copy.deepcopy(report.read_journal(self.journal))
        for _, kind, payload in changed:
            if kind == "PAPER_FEEDBACK_OBSERVED":
                for event in payload["processed_event_metadata"]:
                    if event["priority"] == 0:
                        event["priority"] = False
        value = report.native_replay(changed, source, .1, evidence_rows=read_evidence(self.evidence_path),
                                     expected_final_sha256=self.trial.evidence.previous)
        self.assertEqual(value["status"], "NOT_FAITHFUL")
        frames = [json.loads(line) for line in self.output.getvalue().splitlines()]
        frames[0]["receipt"]["sequence"] = True
        with self.assertRaises(ValueError):
            captured_events(data="".join(json.dumps(f) + "\n" for f in frames).encode())


for _parent in EvidenceIntegrityTests.__mro__[1:]:
    for _name in vars(_parent):
        if _name.startswith("test_") and _name not in EvidenceIntegrityTests.__dict__:
            setattr(EvidenceIntegrityTests, _name, None)
