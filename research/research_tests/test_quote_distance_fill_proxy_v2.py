"""Deterministic v2-R0 contracts; canonical fixtures come from frozen v1 tests."""

from dataclasses import replace
from decimal import Decimal, ROUND_UP, localcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research.analyze_quote_distance_fill_proxy_v2 import main
from research.research_files import quote_distance_fill_proxy as v1
from research.research_files.quote_distance_fill_proxy_v2 import (
    AnalyzerConfig, analyze_events, load_capture, write_outputs,
)
from research.research_tests import test_quote_distance_fill_proxy as fixtures

SYMBOL = fixtures.SYMBOL
book = fixtures.book
trade = fixtures.trade


def run(events, config=None):
    return analyze_events(events, config or AnalyzerConfig((SYMBOL,)), {}, {"session_id": "test"})


def scenario(report, distance=1, delay=500, mode="CONTINUOUS"):
    return fixtures.scenario(report, distance, delay, mode)


def rows(ledger, event_type, side="BID", distance=1, delay=500, mode="CONTINUOUS"):
    return [row for row in ledger if row["event_type"] == event_type and row["side"] == side
            and row["distance_bps"] == distance and row["rearm_delay_ms"] == delay
            and row["tick_mode"] == mode]


def tick_config():
    return AnalyzerConfig((SYMBOL,), tick_sizes=((SYMBOL, Decimal(".1")),))


class QuoteDistanceFillProxyV2Tests(unittest.TestCase):
    def assert_conserved(self, ledger):
        with localcontext() as context:
            context.prec = 50
            filled = {}
            targets = {}
            for row in ledger:
                order_id = row["logical_order_id"]
                target = Decimal(row["target_base_quantity_decimal"])
                if row["event_type"] == "PLACE":
                    self.assertNotIn(order_id, targets)
                    targets[order_id] = target
                    filled[order_id] = Decimal(0)
                    remaining = Decimal(row["remaining_base_quantity_decimal"])
                elif row["event_type"] == "REPLACE":
                    remaining = Decimal(row["residual_base_transferred_decimal"])
                else:
                    filled[order_id] += Decimal(row["filled_base_quantity_decimal"])
                    remaining = Decimal(row["remaining_base_quantity_after_fill_decimal"])
                self.assertEqual(targets[order_id], target)
                self.assertGreaterEqual(remaining, 0)
                self.assertLessEqual(filled[order_id], target)
                self.assertLessEqual(abs(filled[order_id] + remaining - target), target * Decimal("1e-9"))

    def test_initial_placement_matches_v1_prices_targets_and_relations(self):
        config = tick_config()
        events = [book(1), trade(2, price=90, quantity=.02), trade(3, side="BUY", price=110, quantity=.02)]
        report, ledger = run(events, config)
        original_report, original_ledger = fixtures.run(events, v1.AnalyzerConfig(
            (SYMBOL,), tick_sizes=config.tick_sizes
        ))
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in v1.DISTANCES_BPS:
                for side in v1.SIDES:
                    actual = rows(ledger, "FILL", side, distance, mode=mode)[0]
                    expected = fixtures.fills(original_ledger, side, distance, mode=mode)[0]
                    for key in ("quote_price_decimal", "target_base_quantity_decimal", "placement_relation",
                                "filled_base_quantity_decimal", "remaining_base_quantity_after_fill_decimal"):
                        self.assertEqual(actual[key], expected[key])
                    for key, value in scenario(original_report, distance, mode=mode)["sides"][side]["ALL"].items():
                        self.assertEqual(scenario(report, distance, mode=mode)["sides"][side]["ALL"][key], value)

    def test_tick_movement_replaces_bid_only(self):
        _, ledger = run([book(1), book(2, 50, 99.02, 101.02)], tick_config())
        self.assertEqual(len(rows(ledger, "REPLACE", mode="USER_SUPPLIED")), 1)
        self.assertEqual(rows(ledger, "REPLACE", "ASK", mode="USER_SUPPLIED"), [])

    def test_tick_movement_replaces_ask_only(self):
        _, ledger = run([book(1), book(2, 50, 98.98, 100.98)], tick_config())
        self.assertEqual(rows(ledger, "REPLACE", mode="USER_SUPPLIED"), [])
        self.assertEqual(len(rows(ledger, "REPLACE", "ASK", mode="USER_SUPPLIED")), 1)

    def test_book_movement_replaces_both_sides(self):
        report, ledger = run([book(1), book(2, 50, 109, 111)])
        for side in v1.SIDES:
            self.assertEqual(len(rows(ledger, "REPLACE", side)), 1)
        selected = scenario(report)
        self.assertEqual(selected["bid_quote_replacement_count"], 1)
        self.assertEqual(selected["ask_quote_replacement_count"], 1)
        self.assertEqual(selected["quote_replacement_count"], 2)

    def test_unchanged_mid_keeps_both_quotes(self):
        _, ledger = run([book(1), book(2, 50, 98, 102), book(3, 100)])
        self.assertFalse(any(row["event_type"] == "REPLACE" for row in ledger))

    def test_continuous_reprices_exact_change_without_threshold(self):
        _, ledger = run([book(1), book(2, 50, 99.000001, 101.000001)])
        for side in v1.SIDES:
            replacement = rows(ledger, "REPLACE", side)[0]
            self.assertNotEqual(replacement["price_before_replacement_decimal"],
                                replacement["price_after_replacement_decimal"])

    def test_tick_mid_movement_on_same_ticks_keeps_quotes(self):
        _, ledger = run([book(1), book(2, 50, 99.005, 101.005)], tick_config())
        for side in v1.SIDES:
            self.assertEqual(rows(ledger, "REPLACE", side, mode="USER_SUPPLIED"), [])
            self.assertEqual(len(rows(ledger, "REPLACE", side)), 1)

    def test_tick_boundary_change_replaces_and_same_tick_next_book_keeps(self):
        _, ledger = run([book(1), book(2, 50, 99.02, 101.02), book(3, 100, 99.025, 101.025)], tick_config())
        replacements = rows(ledger, "REPLACE", mode="USER_SUPPLIED")
        self.assertEqual([row["source_book_file_index"] for row in replacements], [2])
        self.assertEqual(Decimal(replacements[0]["price_after_replacement_decimal"]), Decimal("100.0"))

    def test_bid_tick_rounding_is_outward_down_as_v1(self):
        _, ledger = run([book(1, bid=99.95, ask=100.05)], tick_config())
        price = Decimal(rows(ledger, "PLACE", mode="USER_SUPPLIED")[0]["quote_price_decimal"])
        self.assertEqual(price, v1.quote_price(100, 1, "BID", Decimal(".1")))
        self.assertEqual(price, Decimal("99.9"))

    def test_ask_tick_rounding_is_outward_up_as_v1(self):
        _, ledger = run([book(1, bid=99.95, ask=100.05)], tick_config())
        price = Decimal(rows(ledger, "PLACE", "ASK", mode="USER_SUPPLIED")[0]["quote_price_decimal"])
        self.assertEqual(price, v1.quote_price(100, 1, "ASK", Decimal(".1")))
        self.assertEqual(price, Decimal("100.1"))

    def test_trade_before_book_fills_old_quote(self):
        _, ledger = run([book(1), trade(2, price=95, quantity=.02), book(3, 100, 89, 91)])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["quote_price"], 99.99)
        self.assertEqual(fill["revision_number"], 0)
        self.assertEqual(fill["pre_fill_mid"], 100)
        self.assertEqual(rows(ledger, "REPLACE")[0]["source_book_file_index"], 3)

    def test_book_before_trade_exposes_new_quote(self):
        _, ledger = run([book(1), book(2, 100, 89, 91), trade(3, 100, price=95)])
        self.assertEqual(rows(ledger, "FILL"), [])
        _, ledger = run([book(1), book(2, 100, 89, 91), trade(3, 100, price=89)])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["quote_price"], 89.991)
        self.assertEqual(fill["revision_number"], 1)

    def test_equal_wall_time_uses_file_order_for_old_and_new_revision(self):
        events = [book(1), trade(2, 100, price=95, quantity=.02),
                  book(3, 100, 89, 91), trade(4, 100, price=95)]
        _, ledger = run(events)
        self.assertEqual([row["trade_file_index"] for row in rows(ledger, "FILL")], [2])

    def test_equal_monotonic_time_allows_only_causally_prior_revision(self):
        events = [book(1, 100), book(2, 100, 109, 111), trade(3, 100, price=100, quantity=.02)]
        _, ledger = run(events)
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["revision_number"], 1)
        self.assertEqual(fill["revision_age_ms"], 0)
        self.assertEqual(fill["order_age_ms"], 0)

    def test_future_book_does_not_retroactively_remove_fill(self):
        prefix = [book(1), trade(2, 100, price=95, quantity=.02)]
        _, first = run(prefix)
        _, later = run(prefix + [book(3, 200, 89, 91)])
        for key in ("quote_price_decimal", "filled_base_quantity_decimal", "remaining_base_quantity_after_fill_decimal",
                    "revision_number", "logical_order_id", "pre_fill_mid"):
            self.assertEqual(rows(first, "FILL")[0][key], rows(later, "FILL")[0][key])

    def test_out_of_file_order_is_rejected_not_sorted(self):
        with self.assertRaisesRegex(ValueError, "file order"):
            run([book(2), trade(1)])

    def test_exchange_time_is_evidence_only_not_execution_order(self):
        events = [replace(book(1), exchange_ms=1_700_000_000_000),
                  replace(book(2, 50, 109, 111), exchange_ms=1),
                  replace(trade(3, 100, price=100), exchange_ms=0)]
        _, ledger = run(events)
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["quote_price"], 109.989)
        self.assertEqual(fill["exchange_timestamp_ms"], 0)

    def test_partial_fill_transfers_exact_residual_on_reprice(self):
        _, ledger = run([book(1), trade(2, quantity=.02), book(3, 200, 109, 111)])
        fill = rows(ledger, "FILL")[0]
        replacement = rows(ledger, "REPLACE")[0]
        self.assertEqual(replacement["residual_base_transferred_decimal"], fill["remaining_base_quantity_after_fill_decimal"])
        self.assertEqual(replacement["logical_order_id"], fill["logical_order_id"])
        self.assert_conserved(ledger)

    def test_multiple_partial_fills_then_replace_conserves_quantity(self):
        _, ledger = run([book(1), trade(2, quantity=.01), trade(3, 101, quantity=.02), book(4, 200, 109, 111)])
        self.assertEqual(len(rows(ledger, "FILL")), 2)
        self.assertEqual(rows(ledger, "REPLACE")[0]["residual_base_transferred_decimal"],
                         rows(ledger, "FILL")[-1]["remaining_base_quantity_after_fill_decimal"])
        self.assert_conserved(ledger)

    def test_repeated_reprices_do_not_replenish_residual(self):
        _, ledger = run([book(1), trade(2, quantity=.04), book(3, 200, 109, 111),
                         book(4, 300, 79, 81), book(5, 400, 119, 121)])
        replacements = rows(ledger, "REPLACE")
        self.assertEqual(len(replacements), 3)
        self.assertEqual(len({row["residual_base_transferred_decimal"] for row in replacements}), 1)
        self.assertEqual(len(rows(ledger, "PLACE")), 1)
        self.assert_conserved(ledger)

    def test_reprice_changes_price_not_ten_usdt_target(self):
        report, ledger = run([book(1), trade(2, quantity=.02), book(3, 200, 199, 201),
                              trade(4, 300, price=190, quantity=1)])
        selected = rows(ledger, "FILL")
        self.assertEqual(len({row["target_base_quantity_decimal"] for row in selected}), 1)
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["total_target_notional_placed"], 10)
        self.assertGreater(metrics["fill_fraction_of_placed_notional"], 1)
        self.assert_conserved(ledger)

    def test_all_journal_events_reconcile_consumed_and_residual_base(self):
        _, ledger = run([book(1), trade(2, quantity=.02), book(3, 150, 109, 111),
                         trade(4, 200, quantity=.03), book(5, 250, 89, 91),
                         trade(6, 300, price=80), trade(7, 301, side="BUY", price=100, quantity=.02)])
        self.assert_conserved(ledger)

    def test_full_completion_after_several_revisions_is_capped_exactly(self):
        report, ledger = run([book(1), trade(2, quantity=.02), book(3, 150, 109, 111),
                              trade(4, 200, quantity=.03), book(5, 250, 89, 91), trade(6, 300, price=80)])
        selected = rows(ledger, "FILL")
        self.assertEqual([row["revision_number"] for row in selected], [0, 1, 2])
        self.assertEqual(selected[-1]["partial_or_complete"], "COMPLETE")
        self.assertEqual(Decimal(selected[-1]["remaining_base_quantity_after_fill_decimal"]), 0)
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["complete_logical_orders"], 1)
        self.assert_conserved(ledger)

    def test_completion_tolerance_never_invents_residual_fill(self):
        report, ledger = run([book(1), trade(2, quantity=10 / 99.99 * (1 - 5e-10)),
                              trade(3, 101, quantity=1e-12)])
        selected = rows(ledger, "FILL")
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["partial_or_complete"], "COMPLETE")
        self.assertGreater(Decimal(selected[0]["remaining_base_quantity_after_fill_decimal"]), 0)
        self.assertLess(selected[0]["simulated_filled_notional"], 10)
        self.assertGreater(scenario(report)["sides"]["BID"]["ALL"]["completion_tolerance_unfilled_base"], 0)
        self.assert_conserved(ledger)

    def test_residual_above_completion_tolerance_remains_active_and_can_reprice(self):
        report, ledger = run([book(1), trade(2, quantity=10 / 99.99 * (1 - 2e-9)), book(3, 200, 109, 111)])
        self.assertEqual(rows(ledger, "FILL")[0]["partial_or_complete"], "PARTIAL")
        self.assertEqual(len(rows(ledger, "REPLACE")), 1)
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "ACTIVE")

    def test_requote_does_not_start_cooldown(self):
        report, ledger = run([book(1), book(2, 50, 109, 111), trade(3, 51, price=100, quantity=.02)])
        self.assertEqual(len(rows(ledger, "FILL")), 1)
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "ACTIVE")

    def test_full_fill_starts_existing_cooldown(self):
        report, ledger = run([book(1), trade(2), book(3, 599, 109, 111), trade(4, 599, price=100)])
        self.assertEqual(len(rows(ledger, "PLACE")), 1)
        self.assertEqual(rows(ledger, "REPLACE"), [])
        self.assertEqual(len(rows(ledger, "FILL")), 1)
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["ignored_during_cooldown_count"], 1)

    def test_first_eligible_later_book_rearms_new_cycle(self):
        _, ledger = run([book(1), trade(2), book(3, 599), book(4, 600, 109, 111), trade(5, 601, price=100)])
        placements = rows(ledger, "PLACE")
        self.assertEqual([row["event_file_index"] for row in placements], [1, 4])
        self.assertNotEqual(placements[0]["logical_order_id"], placements[1]["logical_order_id"])
        self.assertEqual([row["revision_number"] for row in placements], [0, 0])
        self.assertEqual(len(rows(ledger, "FILL")), 2)

    def test_zero_rearm_requires_later_book_and_discards_excess_trade(self):
        _, ledger = run([book(1), trade(2, 100, quantity=100), trade(3, 100), book(4, 100), trade(5, 100)])
        selected = rows(ledger, "FILL", delay=0)
        self.assertEqual([row["trade_file_index"] for row in selected], [2, 5])
        self.assertEqual([row["quote_placed_file_index"] for row in selected], [1, 4])
        self.assertAlmostEqual(sum(row["simulated_filled_notional"] for row in selected), 20)

    def test_bid_and_ask_cooldowns_remain_independent(self):
        report, ledger = run([book(1), trade(2), trade(3, 200, "BUY", 110)])
        self.assertEqual(len(rows(ledger, "FILL")), 1)
        self.assertEqual(len(rows(ledger, "FILL", "ASK")), 1)
        for side in v1.SIDES:
            self.assertEqual(scenario(report)["sides"][side]["end_state"], "COOLDOWN")

    def test_active_side_reprices_while_other_side_is_in_cooldown(self):
        _, ledger = run([book(1), trade(2), book(3, 200, 109, 111), trade(4, 201, "BUY", 120)])
        self.assertEqual(rows(ledger, "REPLACE"), [])
        self.assertEqual(len(rows(ledger, "REPLACE", "ASK")), 1)
        ask_fill = rows(ledger, "FILL", "ASK")[0]
        self.assertEqual(ask_fill["revision_number"], 1)
        self.assertEqual(ask_fill["quote_price"], 110.011)

    def test_invalid_book_never_places_initial_quotes(self):
        invalid = replace(book(1), kind="INVALID_BOOK", bid=None, ask=None, invalid_reason="NON_ACTIVE")
        report, ledger = run([invalid, trade(2)])
        self.assertEqual(ledger, [])
        self.assertEqual(scenario(report)["combined"]["ALL"]["orders_placed"], 0)

    def test_invalid_book_never_reprices_or_cancels_active_quote(self):
        invalid = replace(book(2, 50, 89, 91), kind="INVALID_BOOK", invalid_reason="CROSSED_OR_LOCKED")
        _, ledger = run([book(1), invalid, trade(3, price=95)])
        self.assertEqual(rows(ledger, "REPLACE"), [])
        self.assertEqual(rows(ledger, "FILL")[0]["quote_price"], 99.99)

    def test_invalid_book_clears_fill_reference_mid(self):
        invalid = replace(book(2, 50), kind="INVALID_BOOK", invalid_reason="NON_ACTIVE")
        _, ledger = run([book(1), invalid, trade(3)])
        fill = rows(ledger, "FILL")[0]
        self.assertIsNone(fill["pre_fill_mid"])
        self.assertIsNone(fill["entry_edge_bps"])
        self.assertIsNone(fill["effective_quote_distance_bps_at_fill"])

    def test_fail_stop_capture_health_validation_is_unchanged(self):
        mutations = [("book_policy", "RECOVER"), ("transport_policy", "RECOVER"),
                     ("status", "INCOMPLETE"), ("record_truncated", True), ("schema_version", 1)]
        for key, value in mutations:
            with self.subTest(key=key), TemporaryDirectory() as folder:
                raw, summary, _ = fixtures.capture_files(folder, [book(1), trade(2)])
                data = json.loads(summary.read_text()); data[key] = value
                summary.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_capture(raw, summary, AnalyzerConfig((SYMBOL,)))
        for key, value in (("dropped_event_count", 1), ("rejected_event_count", 1), ("writer_failure", "failure")):
            with self.subTest(key=key), TemporaryDirectory() as folder:
                raw, summary, _ = fixtures.capture_files(folder, [book(1)])
                data = json.loads(summary.read_text()); data["recorder_health"][key] = value
                summary.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_capture(raw, summary, AnalyzerConfig((SYMBOL,)))

    def test_receive_clock_regression_fails_closed_in_loader_and_analyzer(self):
        for event in (trade(2, 99), replace(trade(2, 101), monotonic_ns=1)):
            with self.subTest(event=event):
                events = [book(1, 100), event]
                with self.assertRaisesRegex(ValueError, "receive clock regressed"):
                    run(events)
                with TemporaryDirectory() as folder:
                    raw, summary, _ = fixtures.capture_files(folder, events)
                    with self.assertRaisesRegex(ValueError, "receive clock regressed"):
                        load_capture(raw, summary, AnalyzerConfig((SYMBOL,)))

    def test_canonical_lineage_and_generation_mismatch_books_do_not_reprice(self):
        for field in ("book_lineage_id", "transport_generation"):
            with self.subTest(field=field), TemporaryDirectory() as folder:
                raw, summary, records = fixtures.capture_files(folder, [book(1), book(2, 50, 89, 91), trade(3)])
                records[2]["payload"][field] = 2
                raw.write_text("\n".join(json.dumps(row) for row in records) + "\n")
                config = AnalyzerConfig((SYMBOL,))
                events, validation, metadata = load_capture(raw, summary, config)
                _, ledger = analyze_events(events, config, validation, metadata)
                self.assertEqual(validation["invalid_book_counts"][f"{SYMBOL}:LINEAGE_GENERATION_MISMATCH"], 1)
                self.assertEqual(rows(ledger, "REPLACE"), [])
                self.assertIsNone(rows(ledger, "FILL")[0]["pre_fill_mid"])

    def test_resting_trade_generation_mismatch_still_fails(self):
        with self.assertRaisesRegex(ValueError, "generation mismatch"):
            run([book(1), book(2, 50, 109, 111), replace(trade(3, price=90), generation=2)])

    def test_markout_one_second_matches_v1(self):
        events = [book(1), trade(2), book(3, 1100, 100, 102)]
        _, original = fixtures.run(events)
        _, ledger = run(events)
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["markout_1s_bps"], fixtures.fills(original)[0]["markout_1s_bps"])
        self.assertAlmostEqual(fill["post_fill_move_1s_bps"], fill["markout_1s_bps"] - fill["entry_edge_bps"])

    def test_markout_five_seconds_matches_v1(self):
        events = [book(1), trade(2), book(3, 5100, 100, 102)]
        _, original = fixtures.run(events)
        _, ledger = run(events)
        self.assertEqual(rows(ledger, "FILL")[0]["markout_5s_bps"], fixtures.fills(original)[0]["markout_5s_bps"])

    def test_missing_future_markouts_remain_null(self):
        _, ledger = run([book(1), trade(2)])
        fill = rows(ledger, "FILL")[0]
        for key in ("markout_1s_bps", "markout_5s_bps", "post_fill_move_1s_bps", "post_fill_move_5s_bps"):
            self.assertIsNone(fill[key])

    def test_markout_lag_boundary_250_ms_is_inclusive(self):
        for horizon in (1, 5):
            for lag, present in ((250, True), (251, False)):
                with self.subTest(horizon=horizon, lag=lag):
                    report, ledger = run([book(1), trade(2), book(3, 100 + horizon * 1000 + lag, 100, 102)])
                    value = rows(ledger, "FILL")[0][f"markout_{horizon}s_bps"]
                    self.assertEqual(value is not None, present)
                    self.assertEqual(scenario(report)["sides"]["BID"]["ALL"][f"valid_markout_{horizon}s_samples"], int(present))

    def test_markout_favorable_sign_on_bid_and_ask_is_unchanged(self):
        for side, taker, price, touches in (("BID", "SELL", 99, (100, 102)),
                                           ("ASK", "BUY", 101, (98, 100))):
            with self.subTest(side=side):
                report, ledger = run([book(1), trade(2, side=taker, price=price), book(3, 1100, *touches)])
                self.assertGreater(rows(ledger, "FILL", side)[0]["markout_1s_bps"], 0)
                self.assertEqual(scenario(report)["sides"][side]["ALL"]["negative_markout_1s_ratio"], 0)

    def test_negative_ratios_use_only_valid_samples_per_side_and_horizon(self):
        report, ledger = run([
            book(1), trade(2, quantity=.02), trade(3, 110, "BUY", 101, quantity=.02),
            trade(4, 200, quantity=.02), book(5, 1100, 89, 91),
            book(6, 1110, 89, 91), book(7, 5110, 109, 111),
        ])
        self.assertEqual(len(rows(ledger, "FILL")), 2)
        for side, negatives in (("BID", (1, 0)), ("ASK", (0, 1))):
            metrics = scenario(report)["sides"][side]["ALL"]
            for horizon, ratio in zip((1, 5), negatives):
                self.assertEqual(metrics[f"valid_markout_{horizon}s_samples"], 1)
                self.assertEqual(metrics[f"markout_{horizon}s_bps"]["count"], 1)
                self.assertEqual(metrics[f"negative_markout_{horizon}s_ratio"], ratio)

    def test_symbols_keep_independent_quotes_cycles_and_observation_endpoints(self):
        other = "OTHER/USDT"
        config = AnalyzerConfig((SYMBOL, other))
        events = [book(1), replace(book(2, bid=199, ask=201), symbol=other),
                  book(3, 50, 109, 111), replace(trade(4, price=100), symbol=other),
                  trade(5, 101, price=100)]
        report, ledger = run(events, config)
        selected = [row for row in ledger if row["distance_bps"] == 1 and row["rearm_delay_ms"] == 500]
        other_fills = [row for row in selected if row["symbol"] == other and row["event_type"] == "FILL"]
        self.assertEqual(other_fills[0]["quote_price"], 199.98)
        self.assertEqual(other_fills[0]["revision_number"], 0)
        self.assertFalse(any(row["symbol"] == other and row["event_type"] == "REPLACE" for row in selected))
        self.assertEqual(rows(ledger, "FILL")[-1]["quote_price"], 109.989)
        other_scenario = next(value for value in report["stateful_queue_free_proxy"]["scenarios"]
                              if value["symbol"] == other and value["distance_bps"] == 1
                              and value["rearm_delay_ms"] == 500)
        self.assertEqual(other_scenario["sides"]["ASK"]["ALL"]["quote_revision_lifetime_ms"]["p50"], 100)
        self.assert_conserved(ledger)

    def test_same_events_and_config_produce_identical_report_and_journal(self):
        events = [book(1), trade(2, quantity=.02), book(3, 200, 109, 111), trade(4, 300, price=100), book(5, 1300)]
        self.assertEqual(run(events, tick_config()), run(events, tick_config()))

    def test_output_bytes_are_identical_after_independent_reanalysis(self):
        events = [book(1), trade(2, quantity=.02), book(3, 200, 109, 111), trade(4, 300, price=100)]
        with TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("out.json", "out.md", "out.ledger.jsonl")]
            report, ledger = run(events)
            write_outputs(report, ledger, *paths)
            first = [path.read_bytes() for path in paths]
            report, ledger = run(events)
            write_outputs(report, ledger, *paths)
            self.assertEqual(first, [path.read_bytes() for path in paths])
            output = json.loads(paths[0].read_text())
            self.assertEqual(output["ledger"]["sha256"], v1.sha256_file(paths[2]))
            self.assertEqual(output["ledger"]["row_count"], len(ledger))
            self.assertIn("IDEALIZED CAUSAL REQUOTE BASELINE", paths[1].read_text())

    def test_journal_order_is_file_then_scenario_then_side(self):
        _, ledger = run([book(1), book(2, 50, 109, 111), trade(3, price=100, quantity=.02)])
        self.assertEqual([row["event_file_index"] for row in ledger], sorted(row["event_file_index"] for row in ledger))
        first = [row for row in ledger if row["event_file_index"] == 1]
        self.assertEqual([(row["distance_bps"], row["rearm_delay_ms"], row["side"]) for row in first],
                         [(distance, delay, side) for distance in v1.DISTANCES_BPS
                          for delay in v1.REARM_DELAYS_MS for side in v1.SIDES])

    def test_logical_and_revision_ids_are_stable_across_reprices(self):
        _, ledger = run([book(1), book(2, 50, 109, 111), book(3, 75, 119, 121), trade(4, price=110)])
        selected = rows(ledger, "PLACE") + rows(ledger, "REPLACE") + rows(ledger, "FILL")
        self.assertEqual(len({row["logical_order_id"] for row in selected}), 1)
        self.assertEqual([row["revision_number"] for row in selected], [0, 1, 2, 2])
        self.assertTrue(all(row["revision_id"] == f"{row['logical_order_id']}:r{row['revision_number']}" for row in selected))

    def test_caller_decimal_context_does_not_change_requote_or_fills(self):
        events = [book(1), trade(2, quantity=.02), book(3, 200, 109, 111), trade(4, 300, quantity=.03)]
        expected = run(events)
        with localcontext() as context:
            context.prec = 6
            context.rounding = ROUND_UP
            self.assertEqual(run(events), expected)

    def test_revision_lifetime_and_age_metrics_are_distinct_and_censored(self):
        report, _ = run([book(1), book(2, 50, 109, 111), trade(3, 100, price=100, quantity=.02)])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["logical_order_age_at_fill_ms"]["p50"], 100)
        self.assertEqual(metrics["current_revision_age_at_fill_ms"]["p50"], 50)
        self.assertEqual(metrics["quote_revision_lifetime_ms"]["count"], 2)
        self.assertEqual(metrics["closed_quote_revision_lifetime_ms"]["count"], 1)
        self.assertEqual(metrics["right_censored_revision_count"], 1)
        self.assertEqual(metrics["replacements_per_logical_order"]["p50"], 1)

    def test_replacement_transfer_metrics_count_activity_not_new_exposure(self):
        report, ledger = run([book(1), book(2, 50, 109, 111), book(3, 100, 119, 121)])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["quote_replacement_count"], 2)
        self.assertEqual(metrics["active_quote_stale_book_count"], 2)
        self.assertEqual(metrics["logical_orders_placed"], 1)
        self.assertEqual(metrics["residual_base_transferred_during_replacement"]["count"], 2)
        with localcontext() as context:
            context.prec = 50
            transferred = sum((Decimal(row["residual_base_transferred_decimal"]) for row in rows(ledger, "REPLACE")), Decimal(0))
            self.assertEqual(Decimal(metrics["total_base_transferred_through_replacements_decimal"]), transferred)

    def test_initial_relation_stays_attached_and_revision_relation_is_auditable(self):
        _, ledger = run([book(1), book(2, 50, 109.999, 110.001), trade(3, price=100, quantity=.02)])
        replacement = rows(ledger, "REPLACE")[0]
        self.assertEqual(replacement["placement_relation"], "INSIDE_SPREAD")
        self.assertEqual(replacement["revision_placement_relation"], "AT_OR_BEHIND_TOUCH")
        self.assertEqual(rows(ledger, "FILL")[0]["placement_relation"], "INSIDE_SPREAD")

    def test_v1_audit_location_cadence_and_flow_outputs_are_unchanged(self):
        events = [book(1), trade(2, quantity=.02), book(3, 200, 109, 111), trade(4, 300, price=100)]
        original, _ = fixtures.run(events)
        actual, _ = run(events)
        for key in ("original_fill_proxy_audit", "trade_location_distribution", "trade_arrival_cadence", "crossing_opportunity_upper_bound"):
            self.assertEqual(actual[key], original[key])

    def test_capture_counts_and_provenance_are_reused_without_v1_changes(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, [book(1), trade(2)])
            events, validation, metadata = load_capture(raw, summary, AnalyzerConfig((SYMBOL,)))
            self.assertEqual(len(events), 2)
            self.assertTrue(validation["counts_match"])
            self.assertEqual(metadata["raw_sha256"], v1.sha256_file(raw))
            self.assertEqual(metadata["summary_sha256"], v1.sha256_file(summary))
            self.assertEqual(metadata["analyzer"], "QUOTE_DISTANCE_FILL_PROXY_V2_R0")
            data = json.loads(summary.read_text()); data["record_counts"]["MARKET_BOOK"] += 1
            summary.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "counts disagree"):
                load_capture(raw, summary, AnalyzerConfig((SYMBOL,)))

    def test_fixed_notional_and_grids_cannot_be_optimized(self):
        for kwargs in ({"order_notional": 20}, {"distances_bps": (2,)}, {"rearm_delays_ms": (100,)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                AnalyzerConfig((SYMBOL,), **kwargs)
        with self.assertRaisesRegex(ValueError, "10 USDT"):
            run([book(1)], v1.AnalyzerConfig((SYMBOL,), order_notional=20))

    def test_cli_is_offline_and_writes_full_lifecycle_journal(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, [book(1), book(2, 50, 109, 111), trade(3, price=100)])
            output = Path(folder) / "out.json"
            args = ["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                    "--output-json", str(output), "--output-md", str(Path(folder) / "out.md")]
            self.assertEqual(main(args), 0)
            journal = [json.loads(line) for line in output.with_suffix(".ledger.jsonl").read_text().splitlines()]
            self.assertEqual({row["event_type"] for row in journal}, {"PLACE", "REPLACE", "FILL"})
            with self.assertRaises(SystemExit):
                main(args + ["--order-notional", "20"])

    def test_cli_cannot_overwrite_capture_evidence(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, [book(1)])
            original = raw.read_bytes()
            with self.assertRaises(SystemExit):
                main(["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                      "--output-json", str(raw), "--output-md", str(Path(folder) / "out.md")])
            self.assertEqual(raw.read_bytes(), original)

    def test_output_nonfinite_numbers_are_rejected(self):
        report, ledger = run([book(1)])
        ledger[0]["quote_price"] = float("nan")
        with TemporaryDirectory() as folder, self.assertRaises(ValueError):
            write_outputs(report, ledger, Path(folder) / "out.json", Path(folder) / "out.md", Path(folder) / "out.jsonl")

    def test_no_book_or_no_fill_still_has_explicit_empty_diagnostics(self):
        for events in ([], [trade(1)], [book(1)]):
            with self.subTest(events=events):
                report, _ = run(events)
                metrics = scenario(report)["sides"]["BID"]["ALL"]
                self.assertEqual(metrics["total_filled_base"], 0)
                self.assertEqual(metrics["markout_1s_bps"]["count"], 0)
                self.assertIsNone(metrics["negative_markout_1s_ratio"])


if __name__ == "__main__":
    unittest.main()
