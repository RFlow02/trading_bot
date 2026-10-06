"""Single additive spread field; every older R2 field and journal remains frozen."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pair_selection.selector_files.pair_selector import build_spread_fields
from pair_selection.selector_files.pair_metrics_updated import spread_bps
from research.research_files.discovery_gate import SPREAD_DEFINITION
from research.research_tests.test_quote_distance_fill_proxy_v2_r2 import book, run, cycling_events, stream, SYMBOL


class DiscoverySpreadReportingTests(unittest.TestCase):
    def test_old_report_fields_and_every_journal_row_match_a7d80e8(self):
        report, ledger = run(cycling_events())
        report = dict(report)
        del report["window_spread_p50_bps"]
        data = json.dumps((report, ledger), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        self.assertEqual(hashlib.sha256(data).hexdigest(), "fad04a00c09c14ec0460b50c31af86e82fddf86310c0a6ab36ed39329678b571")

    def test_window_spread_uses_existing_duration_weighted_selector_definition(self):
        events = [book(1, 0, 99.95, 100.05), book(2, 900, 99.8, 100.2),
                  book(3, 950, 99.8, 100.2), book(4, 1000, 99.8, 100.2)]
        report, _ = run(events)
        expected = build_spread_fields([(event.wall_ms / 1000, spread_bps(event.bid, event.ask))
                                       for event in events], 1, 1)["spread_p50_bps"]
        self.assertEqual(report["window_spread_p50_bps"]["values"][SYMBOL], expected)
        self.assertAlmostEqual(expected, 10)
        self.assertEqual(report["window_spread_p50_bps"]["definition"], SPREAD_DEFINITION)

    def test_long_gaps_invalid_books_and_final_sample_have_no_weight(self):
        events = [book(1, 0, 99.95, 100.05), book(2, 2000, 99.8, 100.2),
                  replace(book(3, 2200), kind="INVALID_BOOK", bid=None, ask=None),
                  book(4, 2300, 99.8, 100.2)]
        report, _ = run(events)
        self.assertAlmostEqual(report["window_spread_p50_bps"]["values"][SYMBOL], 40)

    def test_no_weighted_window_spread_is_unavailable(self):
        report, _ = run([book(1)])
        self.assertIsNone(report["window_spread_p50_bps"]["values"][SYMBOL])

    def test_all_journal_modes_have_identical_spread_and_fills_bytes(self):
        with TemporaryDirectory() as directory:
            reports, fill_bytes = [], []
            for mode in ("full", "fills", "none"):
                report, paths = stream(Path(directory) / mode, mode)
                reports.append(report["window_spread_p50_bps"])
                if mode != "none":
                    fill_bytes.append([line for line in paths[2].read_bytes().splitlines()
                                       if json.loads(line)["event_type"] == "FILL"])
            self.assertEqual(reports[0], reports[1])
            self.assertEqual(reports[0], reports[2])
            self.assertEqual(fill_bytes[0], fill_bytes[1])


if __name__ == "__main__":
    unittest.main()
