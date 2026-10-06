"""Persistence policies, exact frozen R1 economics and holdoff interpretation."""

from array import array
from collections import Counter
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research.analyze_quote_distance_fill_proxy_v2_r1 import main
from research.profile_quote_distance_fill_proxy_v2_r1 import economic_digest, main as profile_main, synthetic_events
from research.research_files import quote_distance_fill_proxy_v2_r1 as r1
from research.research_tests import test_quote_distance_fill_proxy_v2_r1 as fixtures


def cases():
    return {
        "cycles_ticks_markouts": (fixtures.equivalence_events(), fixtures.tick_config()),
        "pending_cancel_invalid_boundary": (
            fixtures.pending_events() + [fixtures.trade(3, 100, price=95, quantity=.02),
            fixtures.book(4, 150, 79, 81), fixtures.book(5, 200), fixtures.book(6, 250, 89, 91),
            fixtures.invalid(7, 500), fixtures.trade(8, 500, price=95, quantity=.02),
            fixtures.trade(9, 500, price=89, quantity=.02), fixtures.book(10, 1600), fixtures.book(11, 5600)],
            fixtures.tick_config()),
        "empty": ([], fixtures.tick_config()),
    }


# Captured directly from bf57568707867b2e15cb1e1c53f58c4839ba35ce before refactoring.
# Economic hashes include every scenario/side/relation metric and rearm comparison.
# Journal hashes include all existing fields, row ordering and finished markouts.
GOLDEN = {
    "cycles_ticks_markouts": (
        "2ad95431260e37061503a824f044c3623c7d6c7fd9c62b94d21b12447d2a65f8",
        "7d134571b646b52e2457526e09e81b38df4fef3fd3dc8bbab66263426013fe93",
    ),
    "pending_cancel_invalid_boundary": (
        "d1f4c188caaa8ce4541db4c87462c95b420ca834b108ee5209bca578bd37c606",
        "0a1a7e1026827c89d2bdf61faef487b13d09abdff9949a6a7297583bb1608732",
    ),
    "empty": (
        "d8384b8d9c95920c50cd4dd2bc159ee3fd400c3fc0088c13976dce753d471de8",
        "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    ),
}


def workload():
    return cases()["pending_cancel_invalid_boundary"]


def in_memory(events=None, config=None):
    default_events, default_config = workload()
    return r1.analyze_events(default_events if events is None else events,
                             config or default_config, {}, {"session_id": "test"})


def stream(folder, mode="full", events=None, config=None, validation=None):
    default_events, default_config = workload()
    paths = [Path(folder) / name for name in ("out.json", "out.md", "out.ledger.jsonl")]
    report = r1.analyze_events_to_outputs(default_events if events is None else events,
                                          config or default_config, validation or {}, {"session_id": "test"},
                                          *paths, journal_mode=mode)
    return report, paths


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class QuoteDistanceFillProxyR1JournalTests(unittest.TestCase):
    def test_full_persists_every_event_with_unchanged_order_and_fields(self):
        _, expected = in_memory()
        with TemporaryDirectory() as folder:
            report, paths = stream(folder)
            self.assertEqual(read_rows(paths[2]), expected)
            self.assertEqual(set(row["event_type"] for row in expected), set(r1.JOURNAL_EVENTS))
            self.assertEqual(report["ledger"]["event_types"], list(r1.JOURNAL_EVENTS))

    def test_fills_persists_only_completed_fill_rows_in_original_order(self):
        _, ledger = in_memory()
        expected = [row for row in ledger if row["event_type"] == "FILL"]
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "fills")
            actual = read_rows(paths[2])
            self.assertEqual(actual, expected)
            self.assertTrue(all("markout_1s_bps" in row and "r0_fills_same_public_trade" in row for row in actual))
            self.assertEqual(report["ledger"]["event_types"], ["FILL"])

    def test_none_persists_complete_report_without_a_journal_file(self):
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "none")
            self.assertTrue(paths[0].exists() and paths[1].exists())
            self.assertFalse(paths[2].exists())
            self.assertEqual(report["journal"]["persisted_row_count"], 0)
            self.assertIsNone(report["ledger"]["path"])
            self.assertIsNone(report["ledger"]["sha256"])

    def test_none_leaves_any_existing_journal_artifact_untouched(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "out.ledger.jsonl"
            path.write_bytes(b"previous forensic evidence\n")
            stream(folder, "none")
            self.assertEqual(path.read_bytes(), b"previous forensic evidence\n")

    def test_every_economic_metric_is_identical_across_persistence_modes(self):
        expected, _ = in_memory()
        for mode in r1.JOURNAL_MODES:
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                actual, _ = stream(folder, mode)
                self.assertEqual(actual["stateful_queue_free_proxy"], expected["stateful_queue_free_proxy"])
                self.assertEqual(economic_digest(actual), economic_digest(expected))
                self.assertEqual(actual["configuration"], expected["configuration"])

    def test_aggregate_event_counts_are_identical_in_all_modes(self):
        _, ledger = in_memory()
        expected = Counter(row["event_type"] for row in ledger)
        for mode in r1.JOURNAL_MODES:
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                report, _ = stream(folder, mode)
                self.assertEqual(report["journal"]["event_counts"], {kind: expected[kind] for kind in r1.JOURNAL_EVENTS})
                self.assertEqual(report["journal"]["full_lifecycle_event_count"], len(ledger))
                self.assertEqual(report["journal"]["fill_event_count"], expected["FILL"])

    def test_streaming_full_emits_during_execution_without_a_materialized_list(self):
        original = r1._Journal.append
        observations = []

        def observe(journal, row):
            self.assertIsNone(journal.rows)
            original(journal, row)
            if journal.mode == "full" and row["event_type"] == "PLACE":
                observations.append(journal.spool.tell())
            elif journal.mode != "full":
                self.assertIsNone(journal.spool)

        for mode in r1.JOURNAL_MODES:
            with self.subTest(mode=mode), TemporaryDirectory() as folder, patch.object(r1._Journal, "append", observe):
                report, _ = stream(folder, mode)
        self.assertTrue(observations and all(position > 0 for position in observations))
        self.assertIsInstance(report, dict)

    def test_full_output_is_byte_identical_across_independent_reruns(self):
        with TemporaryDirectory() as folder:
            _, paths = stream(folder)
            before = [path.read_bytes() for path in paths]
            stream(folder)
            self.assertEqual([path.read_bytes() for path in paths], before)

    def test_fills_output_is_byte_identical_across_independent_reruns(self):
        with TemporaryDirectory() as folder:
            _, paths = stream(folder, "fills")
            before = [path.read_bytes() for path in paths]
            stream(folder, "fills")
            self.assertEqual([path.read_bytes() for path in paths], before)

    def test_all_persisted_json_is_strict_and_finite(self):
        def reject(value):
            self.fail(f"Non-finite JSON constant: {value}")

        for mode in r1.JOURNAL_MODES:
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                _, paths = stream(folder, mode)
                json.loads(paths[0].read_text(), parse_constant=reject)
                if paths[2].exists():
                    for line in paths[2].read_text().splitlines():
                        json.loads(line, parse_constant=reject)

    def test_nonfinite_report_values_are_rejected_in_all_modes(self):
        for mode in r1.JOURNAL_MODES:
            for value in (float("nan"), float("inf")):
                with self.subTest(mode=mode, value=value), TemporaryDirectory() as folder:
                    with self.assertRaises(ValueError):
                        stream(folder, mode, validation={"invalid_number": value})

    def test_metadata_counts_describe_persisted_detail_separately(self):
        _, ledger = in_memory()
        fills = sum(row["event_type"] == "FILL" for row in ledger)
        for mode, count, content in (("full", len(ledger), "FULL_LIFECYCLE"),
                                     ("fills", fills, "FILLS_ONLY"), ("none", 0, "NONE")):
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                report, paths = stream(folder, mode)
                self.assertEqual(report["metadata"]["journal_mode"], mode)
                self.assertEqual(report["journal"]["mode"], mode)
                self.assertEqual(report["journal"]["content"], content)
                self.assertEqual(report["journal"]["persisted_row_count"], count)
                self.assertEqual(report["ledger"]["row_count"], count)
                self.assertEqual(paths[0].read_bytes(),
                                 (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"))
                if mode != "none":
                    self.assertEqual(report["journal"]["sha256"], r1.v1.sha256_file(paths[2]))

    def test_none_keeps_lifecycle_counts_even_when_no_rows_are_persisted(self):
        with TemporaryDirectory() as folder:
            report, _ = stream(folder, "none")
            self.assertGreater(report["journal"]["full_lifecycle_event_count"], report["journal"]["fill_event_count"])
            self.assertTrue(all(count > 0 for count in report["journal"]["event_counts"].values()))

    def test_every_economic_report_field_matches_frozen_pre_refactor_r1(self):
        for name, (events, config) in cases().items():
            with self.subTest(name=name):
                report, _ = in_memory(events, config)
                self.assertEqual(economic_digest(report), GOLDEN[name][0])

    def test_full_journal_matches_frozen_pre_refactor_r1_including_fill_fields(self):
        for name, (events, config) in cases().items():
            with self.subTest(name=name):
                _, ledger = in_memory(events, config)
                actual = hashlib.sha256(json.dumps(ledger, sort_keys=True, allow_nan=False).encode()).hexdigest()
                self.assertEqual(actual, GOLDEN[name][1])

    def test_order_history_retains_only_current_objects_and_exact_compact_samples(self):
        original = r1._fill_metrics
        observed = []

        def observe(orders, *args):
            for order in orders:
                self.assertEqual(len(order.revisions), 1)
                self.assertFalse(hasattr(order, "replacements"))
                self.assertFalse(hasattr(order, "pending_episodes"))
                self.assertIsInstance(order.closed_revision_lifetimes, array)
                self.assertIsInstance(order.closed_pending_lifetimes, array)
                self.assertIsInstance(order.revision_signature, bytearray)
                self.assertIsInstance(order.pending_signature, bytearray)
                observed.append(len(order.transferred_quantities))
            return original(orders, *args)

        symbols, events = synthetic_events(20, 1)
        with TemporaryDirectory() as folder, patch.object(r1, "_fill_metrics", observe):
            stream(folder, "none", events, r1.AnalyzerConfig(symbols))
        self.assertTrue(any(count > 1 for count in observed))

    def test_stream_spool_closes_and_original_failure_propagates(self):
        failure = RuntimeError("synthetic execution failure")
        observed = []
        original = r1._Journal.__enter__

        def observe(journal):
            observed.append(journal.spool)
            return original(journal)

        with TemporaryDirectory() as folder, patch.object(r1._Journal, "__enter__", observe):
            with patch.object(r1, "_on_book", side_effect=failure):
                with self.assertRaises(RuntimeError) as caught:
                    stream(folder)
        self.assertIs(caught.exception, failure)
        self.assertTrue(observed[0].closed)

    def test_timing_is_explicit_decision_holdoff_with_zero_execution_latency(self):
        report, _ = in_memory()
        self.assertEqual(report["configuration"]["timing_semantics"], "DECISION_HOLDOFF")
        self.assertEqual(report["configuration"]["execution_latency_ms"], 0)
        self.assertEqual(report["configuration"]["decision_holdoff_grid_ms"], [0, 100, 250, 500, 1000])
        self.assertIn("requote_latency_ms", report["stateful_queue_free_proxy"]["scenarios"][0])
        self.assertIn("DECISION_HOLDOFF", r1.markdown_report(report))
        document = Path(__file__).resolve().parents[2] / "docs/QUOTE_DISTANCE_FILL_PROXY_V2_R1.md"
        self.assertIn("DECISION_HOLDOFF", document.read_text(encoding="utf-8"))

    def test_invalid_journal_mode_is_rejected_before_output_creation(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                stream(folder, "unknown")
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_cli_default_remains_full_and_uses_the_streaming_path(self):
        with TemporaryDirectory() as folder:
            events = fixtures.equivalence_events()
            raw, summary, _ = fixtures.fixtures.capture_files(folder, events)
            output = Path(folder) / "out.json"
            with patch.object(r1, "analyze_events", side_effect=AssertionError("materialized API used")):
                self.assertEqual(main(["--input", str(raw), "--summary", str(summary), "--symbols", fixtures.SYMBOL,
                                       "--output-json", str(output), "--output-md", str(Path(folder) / "out.md")]), 0)
            report = json.loads(output.read_text())
            self.assertEqual(report["journal"]["mode"], "full")
            self.assertEqual(report["ledger"]["row_count"], report["journal"]["full_lifecycle_event_count"])

    def test_cli_exposes_all_modes_and_creates_no_none_journal(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.fixtures.capture_files(folder, fixtures.equivalence_events())
            for mode in r1.JOURNAL_MODES:
                with self.subTest(mode=mode):
                    output = Path(folder) / mode / "out.json"
                    self.assertEqual(main(["--input", str(raw), "--summary", str(summary), "--symbols", fixtures.SYMBOL,
                                           "--output-json", str(output), "--output-md", str(output.with_suffix(".md")),
                                           "--journal-mode", mode]), 0)
                    report = json.loads(output.read_text())
                    self.assertEqual(report["journal"]["mode"], mode)
                    self.assertEqual(output.with_suffix(".ledger.jsonl").exists(), mode != "none")

    def test_synthetic_profile_workload_is_deterministic_and_receive_ordered(self):
        self.assertEqual(synthetic_events(60, 3), synthetic_events(60, 3))
        symbols, events = synthetic_events(60, 3)
        self.assertEqual(len(symbols), 3)
        self.assertTrue(all(a.file_index < b.file_index and a.monotonic_ns <= b.monotonic_ns
                            for a, b in zip(events, events[1:])))
        self.assertLess(sum(event.kind == "MARKET_TRADE" for event in events), len(events) // 10)
        for args in ((0, 1), (1, 26)):
            with self.assertRaises(ValueError):
                synthetic_events(*args)

    def test_profile_command_compares_four_modes_without_a_ram_threshold(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            output = Path(folder) / "profile.json"
            self.assertEqual(profile_main(["--books-per-symbol", "2", "--symbols", "1", "--output-json", str(output)]), 0)
            data = json.loads(output.read_text())
            self.assertTrue(data["economic_metrics_identical"] and data["full_journal_bytes_identical"])
            self.assertEqual([result["mode"] for result in data["results"]], ["in_memory", "full", "fills", "none"])
            self.assertEqual(data["results"][-1]["journal_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
