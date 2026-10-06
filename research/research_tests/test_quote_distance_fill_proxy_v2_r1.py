"""R1 latency boundaries, frozen-baseline regressions and auditable quantities."""

from dataclasses import replace
from decimal import Decimal, ROUND_UP, localcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research.analyze_quote_distance_fill_proxy_v2_r1 import main
from research.research_files import quote_distance_fill_proxy as v1
from research.research_files import quote_distance_fill_proxy_v2 as r0
from research.research_files.quote_distance_fill_proxy_v2_r1 import (
    AnalyzerConfig, REQUOTE_LATENCIES_MS, analyze_events, load_capture, write_outputs,
)
from research.research_tests import test_quote_distance_fill_proxy as fixtures
from research.research_tests import test_quote_distance_fill_proxy_v2 as r0_fixtures

SYMBOL = fixtures.SYMBOL
book, trade = fixtures.book, fixtures.trade


def run(events, config=None):
    return analyze_events(events, config or AnalyzerConfig((SYMBOL,)), {}, {"session_id": "test"})


def scenario(report, latency=250, distance=1, delay=500, mode="CONTINUOUS", symbol=SYMBOL):
    return next(value for value in report["stateful_queue_free_proxy"]["scenarios"]
                if (value["symbol"], value["requote_latency_ms"], value["distance_bps"], value["rearm_delay_ms"], value["tick_mode"])
                == (symbol, latency, distance, delay, mode))


def rows(ledger, kind, side="BID", latency=250, distance=1, delay=500, mode="CONTINUOUS", symbol=SYMBOL):
    return [row for row in ledger if row["event_type"] == kind and (side is None or row["side"] == side)
            and (row["symbol"], row["requote_latency_ms"], row["distance_bps"], row["rearm_delay_ms"], row["tick_mode"])
            == (symbol, latency, distance, delay, mode)]


def pending_events():
    return [book(1), book(2, 50, 89, 91)]


def invalid(index, time, bid=99, ask=101):
    return replace(book(index, time, bid, ask), kind="INVALID_BOOK", invalid_reason="NON_ACTIVE")


def tick_config():
    return AnalyzerConfig((SYMBOL,), tick_sizes=((SYMBOL, Decimal(".1")),))


def equivalence_events():
    return [book(1), trade(2, 10, price=95, quantity=.02), book(3, 50, 109, 111),
            trade(4, 60, price=100, quantity=.03), book(5, 70, 89, 91), trade(6, 80, price=80),
            trade(7, 90, "BUY", 100, quantity=.02), book(8, 800), trade(9, 801, price=95, quantity=.02),
            book(10, 1091, 100, 102), book(11, 1802, 100, 102),
            book(12, 5091, 101, 103), book(13, 5802, 101, 103)]


class QuoteDistanceFillProxyR1Tests(unittest.TestCase):
    def zero_pair(self):
        events = equivalence_events()
        config = tick_config()
        return (r0.analyze_events(events, r0.AnalyzerConfig((SYMBOL,), tick_sizes=config.tick_sizes), {}, {"session_id": "test"}),
                run(events, config))

    def assert_conserved(self, ledger):
        with localcontext() as context:
            context.prec = 50
            consumed, targets = {}, {}
            for row in ledger:
                identity = row["logical_order_id"]
                target = Decimal(row["target_base_quantity_decimal"])
                if row["event_type"] == "PLACE":
                    self.assertNotIn(identity, targets)
                    targets[identity], consumed[identity] = target, Decimal(0)
                elif row["event_type"] == "FILL":
                    consumed[identity] += Decimal(row["filled_base_quantity_decimal"])
                self.assertEqual(target, targets[identity])
                remaining = Decimal(row["remaining_base_quantity_decimal"])
                self.assertGreaterEqual(remaining, 0)
                self.assertLessEqual(consumed[identity], target)
                self.assertLessEqual(abs(consumed[identity] + remaining - target), target * Decimal("1e-9"))

    def test_zero_latency_matches_r0_placements(self):
        (_, before), (_, after) = self.zero_pair()
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in v1.DISTANCES_BPS:
                for delay in v1.REARM_DELAYS_MS:
                    for side in v1.SIDES:
                        actual = rows(after, "PLACE", side, 0, distance, delay, mode)
                        expected = r0_fixtures.rows(before, "PLACE", side, distance, delay, mode)
                        self.assertEqual([(row["event_file_index"], row["quote_price_decimal"], row["target_base_quantity_decimal"], row["placement_relation"])
                                          for row in actual],
                                         [(row["event_file_index"], row["quote_price_decimal"], row["target_base_quantity_decimal"], row["placement_relation"])
                                          for row in expected])

    def test_zero_latency_matches_r0_fills_and_completion(self):
        (_, before), (_, after) = self.zero_pair()
        keys = ("trade_file_index", "quote_price_decimal", "filled_base_quantity_decimal", "target_base_quantity_decimal",
                "simulated_filled_notional_decimal", "partial_or_complete", "order_age_ms", "revision_age_ms")
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in v1.DISTANCES_BPS:
                for delay in v1.REARM_DELAYS_MS:
                    for side in v1.SIDES:
                        actual = rows(after, "FILL", side, 0, distance, delay, mode)
                        expected = r0_fixtures.rows(before, "FILL", side, distance, delay, mode)
                        self.assertEqual([tuple(row[key] for key in keys) for row in actual],
                                         [tuple(row[key] for key in keys) for row in expected])

    def test_zero_latency_matches_r0_residual_conservation(self):
        (_, before), (_, after) = self.zero_pair()
        self.assert_conserved(after)
        for side in v1.SIDES:
            actual = rows(after, "FILL", side, latency=0)
            expected = r0_fixtures.rows(before, "FILL", side)
            self.assertEqual([row["remaining_base_quantity_after_fill_decimal"] for row in actual],
                             [row["remaining_base_quantity_after_fill_decimal"] for row in expected])

    def test_zero_latency_matches_r0_revision_prices(self):
        (_, before), (_, after) = self.zero_pair()
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in v1.DISTANCES_BPS:
                for side in v1.SIDES:
                    actual = rows(after, "REPLACE_EFFECTIVE", side, 0, distance, mode=mode)
                    expected = r0_fixtures.rows(before, "REPLACE", side, distance, mode=mode)
                    keys = ("source_book_file_index", "revision_number", "price_before_replacement_decimal",
                            "price_after_replacement_decimal", "residual_base_transferred_decimal")
                    self.assertEqual([tuple(row[key] for key in keys) for row in actual],
                                     [tuple(row[key] for key in keys) for row in expected])

    def test_zero_latency_matches_r0_markouts_entry_and_post_fill_move(self):
        (_, before), (_, after) = self.zero_pair()
        keys = ("markout_1s_bps", "markout_5s_bps", "post_fill_move_1s_bps", "post_fill_move_5s_bps", "entry_edge_bps")
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in v1.DISTANCES_BPS:
                for delay in v1.REARM_DELAYS_MS:
                    for side in v1.SIDES:
                        actual = rows(after, "FILL", side, 0, distance, delay, mode)
                        expected = r0_fixtures.rows(before, "FILL", side, distance, delay, mode)
                        self.assertEqual([tuple(row[key] for key in keys) for row in actual],
                                         [tuple(row[key] for key in keys) for row in expected])
                        for horizon in (1, 5):
                            self.assertTrue(any(row[f"markout_{horizon}s_bps"] is not None for row in actual))

    def test_zero_latency_matches_existing_r0_metrics_for_entire_grid(self):
        (before, _), (after, _) = self.zero_pair()
        for expected in before["stateful_queue_free_proxy"]["scenarios"]:
            actual = scenario(after, 0, expected["distance_bps"], expected["rearm_delay_ms"], expected["tick_mode"])
            for side in v1.SIDES:
                self.assertEqual(actual["sides"][side]["end_state"], expected["sides"][side]["end_state"])
                for relation in (*v1.RELATIONS, "ALL"):
                    for key, value in expected["sides"][side][relation].items():
                        self.assertEqual(actual["sides"][side][relation][key], value, (side, relation, key))
            self.assertEqual(actual["net_filled_base_bid_minus_ask"], expected["net_filled_base_bid_minus_ask"])

    def test_stale_detection_does_not_immediately_change_active_price(self):
        report, ledger = run(pending_events())
        request = rows(ledger, "REQUOTE_REQUEST")[0]
        self.assertEqual(request["active_price"], 99.99)
        self.assertEqual(Decimal(request["pending_target_price_decimal"]), Decimal("89.991"))
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "REQUOTE_PENDING")

    def test_trade_before_deadline_sees_old_quote(self):
        _, ledger = run(pending_events() + [trade(3, 299, price=95, quantity=.02)])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["quote_price"], 99.99)
        self.assertEqual(fill["revision_number"], 0)
        self.assertEqual(fill["pending_age_at_fill_ms"], 249)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])

    def test_trade_strictly_after_deadline_sees_new_quote(self):
        _, ledger = run(pending_events() + [trade(3, 301, price=89, quantity=.02)])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["quote_price"], 89.991)
        self.assertEqual(fill["revision_number"], 1)
        self.assertEqual(fill["revision_age_ms"], 0)
        self.assertIsNone(fill["pending_age_at_fill_ms"])
        replacement = rows(ledger, "REPLACE_EFFECTIVE")[0]
        self.assertEqual(replacement["activation_phase"], "BEFORE")
        self.assertLess(ledger.index(replacement), ledger.index(fill))

    def test_trade_exactly_at_deadline_sees_old_quote(self):
        _, ledger = run(pending_events() + [trade(3, 300, price=95, quantity=.02)])
        self.assertEqual(rows(ledger, "FILL")[0]["quote_price"], 99.99)
        self.assertEqual(rows(ledger, "FILL")[0]["revision_number"], 0)

    def test_exact_deadline_effective_transition_is_after_market_event(self):
        _, ledger = run(pending_events() + [trade(3, 300, price=95, quantity=.02)])
        fill, replacement = rows(ledger, "FILL")[0], rows(ledger, "REPLACE_EFFECTIVE")[0]
        self.assertEqual(replacement["activation_phase"], "AFTER")
        self.assertEqual(replacement["actual_activation_file_index"], fill["trade_file_index"])
        self.assertGreater(ledger.index(replacement), ledger.index(fill))
        self.assertEqual(replacement["residual_base_transferred_decimal"], fill["remaining_base_quantity_after_fill_decimal"])

    def test_second_trade_with_exact_deadline_timestamp_sees_new_quote(self):
        _, ledger = run(pending_events() + [trade(3, 300, price=95, quantity=.02), trade(4, 300, price=95)])
        self.assertEqual([row["trade_file_index"] for row in rows(ledger, "FILL")], [3])
        self.assertEqual(len(rows(ledger, "REPLACE_EFFECTIVE")), 1)

    def test_both_sides_activate_before_any_strictly_later_market_trade(self):
        _, ledger = run(pending_events() + [trade(3, 301, price=89, quantity=.02)])
        fill = rows(ledger, "FILL")[0]
        for replacement in rows(ledger, "REPLACE_EFFECTIVE", side=None):
            self.assertLess(ledger.index(replacement), ledger.index(fill))

    def test_multiple_books_update_only_one_pending_request(self):
        report, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 150, 69, 71)])
        self.assertEqual(len(rows(ledger, "REQUOTE_REQUEST")), 1)
        self.assertEqual(len(rows(ledger, "REQUOTE_TARGET_UPDATE")), 2)
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["pending_requotes_at_end"], 1)

    def test_latest_target_has_one_effective_replacement(self):
        _, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 150, 69, 71), trade(5, 301, price=60, quantity=.02)])
        replacements = rows(ledger, "REPLACE_EFFECTIVE")
        self.assertEqual(len(replacements), 1)
        self.assertEqual(replacements[0]["price_after_replacement"], 69.993)
        self.assertEqual(replacements[0]["source_book_file_index"], 4)

    def test_no_obsolete_targets_activate_after_latest_target(self):
        _, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 150, 69, 71),
                                          trade(5, 301, price=60, quantity=.02), trade(6, 1000, price=60, quantity=.02)])
        self.assertEqual([row["price_after_replacement"] for row in rows(ledger, "REPLACE_EFFECTIVE")], [69.993])

    def test_identical_pending_target_does_not_emit_redundant_update(self):
        _, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 150, 78, 82)])
        self.assertEqual(len(rows(ledger, "REQUOTE_TARGET_UPDATE")), 1)

    def test_first_stale_detection_sets_monotonic_deadline(self):
        _, ledger = run(pending_events())
        request = rows(ledger, "REQUOTE_REQUEST")[0]
        self.assertEqual(request["pending_deadline_monotonic_ns"], book(2, 50).monotonic_ns + 250_000_000)

    def test_target_updates_never_reset_deadline(self):
        _, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 250, 69, 71), trade(5, 301, price=60, quantity=.02)])
        relevant = rows(ledger, "REQUOTE_REQUEST") + rows(ledger, "REQUOTE_TARGET_UPDATE") + rows(ledger, "REPLACE_EFFECTIVE")
        self.assertEqual({row["pending_deadline_monotonic_ns"] for row in relevant}, {301_000_000})

    def test_moving_market_cannot_postpone_effective_replacement(self):
        _, ledger = run(pending_events() + [book(3, 100, 79, 81), book(4, 299, 69, 71), trade(5, 301, price=60, quantity=.02)])
        replacement = rows(ledger, "REPLACE_EFFECTIVE")[0]
        self.assertEqual(replacement["actual_activation_file_index"], 5)
        self.assertEqual(replacement["pending_lifetime_ms"], 251)

    def test_latency_uses_monotonic_even_when_wall_interval_is_short(self):
        event = replace(trade(3, 60, price=89, quantity=.02), monotonic_ns=302_000_000)
        _, ledger = run(pending_events() + [event])
        self.assertEqual(rows(ledger, "FILL")[0]["quote_price"], 89.991)

    def test_large_wall_interval_cannot_expire_monotonic_deadline(self):
        event = replace(trade(3, 1000, price=95, quantity=.02), monotonic_ns=52_000_000)
        _, ledger = run(pending_events() + [event])
        self.assertEqual(rows(ledger, "FILL")[0]["quote_price"], 99.99)
        self.assertEqual(rows(ledger, "FILL")[0]["pending_age_at_fill_ms"], 1)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])

    def test_desired_return_to_active_price_cancels_pending_auditably(self):
        report, ledger = run(pending_events() + [book(3, 200), trade(4, 301, price=95, quantity=.02)])
        cancelled = rows(ledger, "REQUOTE_CANCELLED")
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(cancelled[0]["reason"], "DESIRED_RETURNED_TO_ACTIVE_PRICE")
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "ACTIVE")

    def test_cancelled_pending_never_reappears_after_its_old_deadline(self):
        _, ledger = run(pending_events() + [book(3, 200), trade(4, 301, price=95, quantity=.02),
                                          trade(5, 1000, price=95, quantity=.02)])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertTrue(all(row["revision_number"] == 0 for row in rows(ledger, "FILL")))

    def test_new_stale_episode_after_cancellation_has_a_new_anchored_deadline(self):
        _, ledger = run(pending_events() + [book(3, 200), book(4, 250, 79, 81)])
        self.assertEqual([row["pending_deadline_monotonic_ns"] for row in rows(ledger, "REQUOTE_REQUEST")],
                         [301_000_000, 501_000_000])

    def test_exact_deadline_book_can_cancel_before_activation(self):
        _, ledger = run(pending_events() + [book(3, 300)])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(rows(ledger, "REQUOTE_CANCELLED")[0]["reason"], "DESIRED_RETURNED_TO_ACTIVE_PRICE")

    def test_exact_deadline_book_updates_target_before_activation(self):
        _, ledger = run(pending_events() + [book(3, 300, 79, 81)])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE")[0]["price_after_replacement"], 79.992)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE")[0]["activation_phase"], "AFTER")

    def test_strictly_later_book_cannot_change_pre_event_effective_target(self):
        _, ledger = run(pending_events() + [book(3, 301, 79, 81)])
        replacement = rows(ledger, "REPLACE_EFFECTIVE")[0]
        self.assertEqual(replacement["price_after_replacement"], 89.991)
        self.assertEqual(replacement["source_book_file_index"], 2)
        self.assertEqual(replacement["activation_phase"], "BEFORE")
        requests = rows(ledger, "REQUOTE_REQUEST")
        self.assertEqual(len(requests), 2)
        self.assertEqual(Decimal(requests[-1]["pending_target_price_decimal"]), Decimal("79.992"))

    def test_partial_fill_before_deadline_reduces_transfer_exactly(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), trade(4, 301, price=89, quantity=.02)])
        first = rows(ledger, "FILL")[0]
        replacement = rows(ledger, "REPLACE_EFFECTIVE")[0]
        self.assertEqual(replacement["residual_base_transferred_decimal"], first["remaining_base_quantity_after_fill_decimal"])
        self.assert_conserved(ledger)

    def test_multiple_pending_interval_partial_fills_conserve_quantity(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), trade(4, 150, price=95, quantity=.03),
                                          trade(5, 300, price=95, quantity=.01)])
        selected = rows(ledger, "FILL")
        self.assertEqual(len(selected), 3)
        self.assertTrue(all(row["partial_or_complete"] == "PARTIAL" for row in selected))
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE")[0]["residual_base_transferred_decimal"],
                         selected[-1]["remaining_base_quantity_after_fill_decimal"])
        self.assert_conserved(ledger)

    def test_pending_target_updates_never_replenish_remaining_quantity(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 150, 79, 81),
                                          book(5, 250, 69, 71), trade(6, 301, price=60, quantity=.02)])
        remaining = rows(ledger, "FILL")[0]["remaining_base_quantity_after_fill_decimal"]
        self.assertTrue(all(row["remaining_base_quantity_decimal"] == remaining for row in rows(ledger, "REQUOTE_TARGET_UPDATE")))
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE")[0]["residual_base_transferred_decimal"], remaining)
        self.assert_conserved(ledger)

    def test_full_fill_before_deadline_kills_pending_and_enters_cooldown(self):
        report, ledger = run(pending_events() + [trade(3, 100, price=95), trade(4, 400, price=80)])
        self.assertEqual(len(rows(ledger, "FILL")), 1)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(rows(ledger, "REQUOTE_CANCELLED")[0]["reason"], "LOGICAL_ORDER_COMPLETED")
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "COOLDOWN")

    def test_full_fill_exactly_at_deadline_prevents_replacement(self):
        _, ledger = run(pending_events() + [trade(3, 300, price=95)])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(rows(ledger, "FILL")[0]["partial_or_complete"], "COMPLETE")

    def test_full_fill_rearms_fresh_cycle_only_on_first_eligible_later_book(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95), book(4, 599), book(5, 600), trade(6, 601, price=95)])
        placed = rows(ledger, "PLACE")
        self.assertEqual([row["event_file_index"] for row in placed], [1, 5])
        self.assertNotEqual(placed[0]["logical_order_id"], placed[1]["logical_order_id"])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assert_conserved(ledger)

    def test_zero_rearm_still_requires_causally_later_book_and_discards_excess(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=100), trade(4, 100, price=95),
                                          book(5, 100), trade(6, 100, price=95)])
        selected = rows(ledger, "FILL", delay=0)
        self.assertEqual([row["trade_file_index"] for row in selected], [3, 6])
        self.assertAlmostEqual(sum(row["simulated_filled_notional"] for row in selected), 20)

    def test_completion_tolerance_never_invents_fill_or_activates_pending(self):
        report, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=10 / 99.99 * (1 - 5e-10))])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["partial_or_complete"], "COMPLETE")
        self.assertGreater(Decimal(fill["remaining_base_quantity_decimal"]), 0)
        self.assertLess(fill["simulated_filled_notional"], 10)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertGreater(scenario(report)["sides"]["BID"]["ALL"]["completion_tolerance_unfilled_base"], 0)

    def test_bid_pending_while_ask_stays_active_on_same_tick(self):
        report, ledger = run([book(1), book(2, 50, 99.02, 101.02)], tick_config())
        selected = scenario(report, mode="USER_SUPPLIED")
        self.assertEqual(selected["sides"]["BID"]["end_state"], "REQUOTE_PENDING")
        self.assertEqual(selected["sides"]["ASK"]["end_state"], "ACTIVE")
        self.assertEqual(rows(ledger, "REQUOTE_REQUEST", "ASK", mode="USER_SUPPLIED"), [])

    def test_ask_pending_while_bid_is_in_cooldown(self):
        report, ledger = run([book(1), trade(2), book(3, 200, 109, 111)])
        selected = scenario(report)
        self.assertEqual(selected["sides"]["BID"]["end_state"], "COOLDOWN")
        self.assertEqual(selected["sides"]["ASK"]["end_state"], "REQUOTE_PENDING")
        self.assertEqual(rows(ledger, "REQUOTE_REQUEST"), [])

    def test_one_side_completion_does_not_cancel_other_side_pending(self):
        report, ledger = run(pending_events() + [trade(3, 100, price=95)])
        self.assertEqual(rows(ledger, "REQUOTE_CANCELLED", "ASK"), [])
        self.assertEqual(scenario(report)["sides"]["ASK"]["end_state"], "REQUOTE_PENDING")

    def test_sides_have_independent_deadlines_and_targets(self):
        _, ledger = run([book(1), book(2, 50, 99.02, 101.02), book(3, 100, 100.09, 100.11)], tick_config())
        bid = rows(ledger, "REQUOTE_REQUEST", mode="USER_SUPPLIED")[0]
        ask = rows(ledger, "REQUOTE_REQUEST", "ASK", mode="USER_SUPPLIED")[0]
        self.assertEqual(bid["pending_deadline_monotonic_ns"], 301_000_000)
        self.assertEqual(ask["pending_deadline_monotonic_ns"], 351_000_000)
        self.assertNotEqual(bid["pending_target_price_decimal"], ask["pending_target_price_decimal"])

    def test_invalid_book_cannot_place_or_start_pending(self):
        _, ledger = run([invalid(1, 0), trade(2)])
        self.assertEqual(ledger, [])
        _, ledger = run([book(1), invalid(2, 50, 89, 91)])
        self.assertEqual(rows(ledger, "REQUOTE_REQUEST"), [])

    def test_invalid_book_cannot_update_pending_target(self):
        _, ledger = run(pending_events() + [invalid(3, 100, 79, 81), trade(4, 301, price=89, quantity=.02)])
        self.assertEqual(rows(ledger, "REQUOTE_TARGET_UPDATE"), [])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE")[0]["price_after_replacement"], 89.991)

    def test_invalid_book_cannot_cancel_pending_when_its_payload_matches_active(self):
        report, ledger = run(pending_events() + [invalid(3, 100)])
        self.assertEqual(rows(ledger, "REQUOTE_CANCELLED"), [])
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "REQUOTE_PENDING")

    def test_invalid_book_beyond_deadline_cannot_activate_pending(self):
        report, ledger = run(pending_events() + [invalid(3, 400)])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["pending_requotes_at_end"], 1)
        _, later = run(pending_events() + [invalid(3, 400), trade(4, 401, price=89, quantity=.02)])
        self.assertEqual(rows(later, "REPLACE_EFFECTIVE")[0]["actual_activation_file_index"], 4)
        self.assertEqual(rows(later, "REPLACE_EFFECTIVE")[0]["activation_phase"], "BEFORE")

    def test_strict_file_order_is_rejected_not_sorted(self):
        with self.assertRaisesRegex(ValueError, "file order"):
            run([book(2), trade(1)])

    def test_future_book_does_not_modify_earlier_pending_interval_fill(self):
        prefix = pending_events() + [trade(3, 100, price=95, quantity=.02)]
        _, before = run(prefix)
        _, after = run(prefix + [book(4, 200, 79, 81)])
        keys = ("quote_price_decimal", "filled_base_quantity_decimal", "remaining_base_quantity_decimal",
                "revision_number", "pending_age_at_fill_ms", "stale_displacement_bps_at_fill")
        self.assertEqual(tuple(rows(before, "FILL")[0][key] for key in keys),
                         tuple(rows(after, "FILL")[0][key] for key in keys))

    def test_same_recorder_timestamp_uses_deterministic_file_order(self):
        events = pending_events() + [trade(3, 300, price=95, quantity=.02), book(4, 300, 79, 81),
                                    trade(5, 300, price=85, quantity=.02)]
        self.assertEqual(run(events), run(events))
        _, ledger = run(events)
        self.assertEqual([row["revision_number"] for row in rows(ledger, "FILL")], [0, 1])

    def test_exchange_timestamps_do_not_schedule_pending_deadlines(self):
        events = [replace(event, exchange_ms=1_700_000_000_000 - event.file_index) for event in pending_events()]
        _, ledger = run(events + [replace(trade(3, 301, price=89, quantity=.02), exchange_ms=0)])
        self.assertEqual(rows(ledger, "FILL")[0]["quote_price"], 89.991)
        self.assertEqual(rows(ledger, "FILL")[0]["exchange_timestamp_ms"], 0)

    def test_receive_clock_regressions_fail_closed(self):
        for event in (trade(3, 49), replace(trade(3, 100), monotonic_ns=1)):
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, "receive clock regressed"):
                run(pending_events() + [event])

    def test_stale_displacement_is_zero_when_active_equals_causal_desired(self):
        _, ledger = run([book(1), trade(2, quantity=.02)])
        fill = rows(ledger, "FILL")[0]
        self.assertEqual(fill["stale_displacement_bps_at_fill"], 0)
        self.assertEqual(fill["stale_fraction_of_half_spread_at_fill"], 0)

    def test_stale_displacement_grows_with_latest_causal_desired(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02),
                                          book(4, 150, 79, 81), trade(5, 200, price=95, quantity=.02)])
        first, second = rows(ledger, "FILL")
        self.assertGreater(second["stale_displacement_bps_at_fill"], first["stale_displacement_bps_at_fill"])
        self.assertGreater(second["stale_fraction_of_half_spread_at_fill"], first["stale_fraction_of_half_spread_at_fill"])
        self.assertAlmostEqual(first["stale_displacement_bps_at_fill"], abs(99.99 - 89.991) / 90 * 10000)

    def test_stale_displacement_is_null_without_causal_valid_book(self):
        _, ledger = run(pending_events() + [invalid(3, 100), trade(4, 200, price=95, quantity=.02)])
        fill = rows(ledger, "FILL")[0]
        self.assertIsNone(fill["pre_fill_mid"])
        self.assertIsNone(fill["stale_displacement_bps_at_fill"])
        self.assertIsNone(fill["stale_fraction_of_half_spread_at_fill"])
        self.assertIsNone(fill["entry_edge_bps"])

    def test_post_fill_move_preserves_existing_formula_and_favorable_sign(self):
        _, ledger = run([book(1), trade(2), book(3, 1100, 100, 102), book(4, 5100, 101, 103)])
        fill = rows(ledger, "FILL")[0]
        for horizon in (1, 5):
            self.assertAlmostEqual(fill[f"post_fill_move_{horizon}s_bps"], fill[f"markout_{horizon}s_bps"] - fill["entry_edge_bps"])
            self.assertGreater(fill[f"post_fill_move_{horizon}s_bps"], 0)

    def test_negative_post_fill_ratios_use_only_valid_samples_by_side_and_horizon(self):
        report, _ = run([book(1), trade(2, quantity=.02), trade(3, 110, "BUY", 101, quantity=.02),
                         trade(4, 200, quantity=.02), book(5, 1100, 89, 91), book(6, 1110, 89, 91), book(7, 5110, 109, 111)])
        for side, negatives in (("BID", (1, 0)), ("ASK", (0, 1))):
            metrics = scenario(report)["sides"][side]["ALL"]
            for horizon, ratio in zip((1, 5), negatives):
                self.assertEqual(metrics[f"valid_post_fill_move_{horizon}s_samples"], 1)
                self.assertEqual(metrics[f"negative_post_fill_move_{horizon}s_ratio"], ratio)

    def test_gross_markout_stays_present_but_primary_metric_is_post_fill_move(self):
        report, ledger = run([book(1), trade(2), book(3, 1100, 100, 102)])
        self.assertIn("markout_1s_bps", rows(ledger, "FILL")[0])
        self.assertEqual(report["configuration"]["primary_adverse_selection_metrics"],
                         ["post_fill_move_1s_bps", "post_fill_move_5s_bps"])

    def test_pending_lifetimes_and_actual_closed_stale_duration_match_boundaries(self):
        report, _ = run(pending_events() + [trade(3, 400, price=89, quantity=.02)])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["closed_pending_requote_lifetime_ms"]["p50"], 350)
        self.assertEqual(metrics["actual_stale_duration_ms"]["p50"], 350)
        self.assertEqual(metrics["right_censored_pending_requote_count"], 0)

    def test_open_pending_is_censored_without_synthetic_deadline_flush(self):
        report, ledger = run(pending_events() + [invalid(3, 400)])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["pending_requote_lifetime_ms"]["p50"], 350)
        self.assertEqual(metrics["actual_stale_duration_ms"]["count"], 0)
        self.assertEqual(metrics["right_censored_pending_requote_count"], 1)
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])

    def test_pending_cancellation_counts_reconcile_with_request_journal(self):
        report, ledger = run(pending_events() + [book(3, 100), book(4, 150, 79, 81), trade(5, 200, price=95)])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["requote_request_count"], 2)
        self.assertEqual(metrics["cancelled_pending_requote_count"], len(rows(ledger, "REQUOTE_CANCELLED")))
        self.assertEqual(metrics["pending_return_to_active_cancellation_count"], 1)
        self.assertEqual(metrics["pending_requotes_completed_by_fill_before_activation_count"], 1)
        self.assertEqual(metrics["requote_request_count"], metrics["effective_replacement_count"]
                         + metrics["cancelled_pending_requote_count"] + metrics["pending_requotes_at_end"])

    def test_effective_replacement_and_update_counts_reconcile_with_journal(self):
        report, ledger = run(pending_events() + [book(3, 100, 79, 81), trade(4, 301, price=70, quantity=.02)])
        for side in v1.SIDES:
            metrics = scenario(report)["sides"][side]["ALL"]
            self.assertEqual(metrics["effective_replacement_count"], len(rows(ledger, "REPLACE_EFFECTIVE", side)))
            self.assertEqual(metrics["quote_replacement_count"], metrics["effective_replacement_count"])
            self.assertEqual(metrics["pending_target_update_count"], len(rows(ledger, "REQUOTE_TARGET_UPDATE", side)))

    def test_residual_transfer_total_matches_exact_journal_strings(self):
        report, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 300, 79, 81),
                                               book(5, 400, 69, 71), trade(6, 651, price=60, quantity=.02)])
        with localcontext() as context:
            context.prec = 50
            total = sum((Decimal(row["residual_base_transferred_decimal"]) for row in rows(ledger, "REPLACE_EFFECTIVE")), Decimal(0))
            self.assertEqual(Decimal(scenario(report)["sides"]["BID"]["ALL"]["total_base_transferred_through_replacements_decimal"]), total)
        self.assert_conserved(ledger)

    def test_logical_target_never_changes_through_pending_updates_and_replacement(self):
        _, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 150, 79, 81),
                                          trade(5, 301, price=70, quantity=.02)])
        identity = rows(ledger, "PLACE")[0]["logical_order_id"]
        selected = [row for row in ledger if row["logical_order_id"] == identity]
        self.assertEqual(len({row["target_base_quantity_decimal"] for row in selected}), 1)
        self.assert_conserved(ledger)

    def test_public_trade_fill_overlap_with_r0_is_explicitly_paired(self):
        report, ledger = run(pending_events() + [trade(3, 100, price=95, quantity=.02), trade(4, 301, price=89, quantity=.02)])
        comparison = scenario(report)["sides"]["BID"]["fill_event_comparison_vs_r0"]
        self.assertEqual(comparison["r0_fill_event_count"], 1)
        self.assertEqual(comparison["r1_fill_event_count"], 2)
        self.assertEqual(comparison["shared_fill_event_count"], 1)
        self.assertEqual(comparison["r1_only_fill_event_count"], 1)
        self.assertEqual([row["r0_fills_same_public_trade"] for row in rows(ledger, "FILL")], [False, True])

    def test_all_five_latency_cases_keep_rearm_as_an_independent_axis(self):
        report, _ = run([book(1)])
        cases = report["stateful_queue_free_proxy"]["scenarios"]
        self.assertEqual(len(cases), 100)
        self.assertEqual({(value["rearm_delay_ms"], value["requote_latency_ms"]) for value in cases},
                         {(delay, latency) for delay in v1.REARM_DELAYS_MS for latency in REQUOTE_LATENCIES_MS})

    def test_full_report_and_journal_are_deterministic(self):
        events = pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 200, 79, 81), trade(5, 301, price=70, quantity=.02)]
        self.assertEqual(run(events, tick_config()), run(events, tick_config()))

    def test_outputs_are_byte_identical_across_independent_reruns(self):
        events = pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 200, 79, 81), trade(5, 301, price=70, quantity=.02)]
        with TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("out.json", "out.md", "out.ledger.jsonl")]
            report, ledger = run(events)
            write_outputs(report, ledger, *paths)
            before = [path.read_bytes() for path in paths]
            report, ledger = run(events)
            write_outputs(report, ledger, *paths)
            self.assertEqual(before, [path.read_bytes() for path in paths])
            data = json.loads(paths[0].read_text())
            self.assertEqual(data["ledger"]["sha256"], v1.sha256_file(paths[2]))
            self.assertEqual(data["ledger"]["row_count"], len(ledger))
            self.assertIn("Primary adverse-selection diagnostics", paths[1].read_text())

    def test_journal_retains_file_order_and_boundary_phase_information(self):
        _, ledger = run(pending_events() + [trade(3, 300, price=95, quantity=.02), trade(4, 300, price=89, quantity=.02)])
        self.assertEqual([row["event_file_index"] for row in ledger], sorted(row["event_file_index"] for row in ledger))
        identity = rows(ledger, "PLACE")[0]["logical_order_id"]
        selected = [row for row in ledger if row["logical_order_id"] == identity]
        self.assertEqual([row["event_type"] for row in selected], ["PLACE", "REQUOTE_REQUEST", "FILL", "REPLACE_EFFECTIVE", "FILL"])
        self.assertEqual([row["revision_number"] for row in selected], [0, 0, 0, 1, 1])

    def test_caller_decimal_context_cannot_change_latency_economics(self):
        events = pending_events() + [trade(3, 100, price=95, quantity=.02), book(4, 200, 79, 81), trade(5, 301, price=70, quantity=.02)]
        expected = run(events)
        with localcontext() as context:
            context.prec, context.rounding = 6, ROUND_UP
            self.assertEqual(run(events), expected)

    def test_tick_modes_remain_separate_with_outward_prices(self):
        report, ledger = run([book(1), book(2, 50, 99.005, 101.005)], tick_config())
        self.assertEqual(len(report["stateful_queue_free_proxy"]["scenarios"]), 200)
        self.assertEqual(rows(ledger, "REQUOTE_REQUEST", mode="USER_SUPPLIED"), [])
        self.assertEqual(len(rows(ledger, "REQUOTE_REQUEST")), 1)
        self.assertEqual(Decimal(rows(ledger, "PLACE", mode="USER_SUPPLIED")[0]["quote_price_decimal"]), Decimal("99.9"))
        self.assertEqual(Decimal(rows(ledger, "PLACE", "ASK", mode="USER_SUPPLIED")[0]["quote_price_decimal"]), Decimal("100.1"))

    def test_symbol_event_cannot_activate_another_symbols_pending_request(self):
        other = "OTHER/USDT"
        events = pending_events() + [replace(book(3, 400), symbol=other)]
        report, ledger = run(events, AnalyzerConfig((SYMBOL, other)))
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "REQUOTE_PENDING")

    def test_markout_lookup_max_lag_and_missing_values_stay_frozen(self):
        for horizon in (1, 5):
            for lag, valid in ((250, True), (251, False)):
                with self.subTest(horizon=horizon, lag=lag):
                    report, ledger = run([book(1), trade(2), book(3, 100 + horizon * 1000 + lag, 100, 102)])
                    fill = rows(ledger, "FILL")[0]
                    self.assertEqual(fill[f"post_fill_move_{horizon}s_bps"] is not None, valid)
                    self.assertEqual(fill[f"markout_{horizon}s_bps"] is not None, valid)
                    self.assertEqual(scenario(report)["sides"]["BID"]["ALL"][f"valid_post_fill_move_{horizon}s_samples"], int(valid))

    def test_fail_stop_health_count_and_provenance_validation_is_reused(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, pending_events() + [trade(3, 100, price=95, quantity=.02)])
            config = AnalyzerConfig((SYMBOL,))
            events, validation, metadata = load_capture(raw, summary, config)
            self.assertTrue(validation["counts_match"])
            self.assertEqual(metadata["raw_sha256"], v1.sha256_file(raw))
            self.assertEqual(metadata["summary_sha256"], v1.sha256_file(summary))
            self.assertEqual(metadata["analyzer"], "QUOTE_DISTANCE_FILL_PROXY_V2_R1")
            report, _ = analyze_events(events, config, validation, metadata)
            self.assertEqual(report["capture_validation"], validation)
            original = json.loads(summary.read_text())
            for key, value in (("status", "INCOMPLETE"), ("book_policy", "RECOVER"), ("transport_policy", "RECOVER")):
                with self.subTest(key=key):
                    summary.write_text(json.dumps({**original, key: value}))
                    with self.assertRaises(ValueError):
                        load_capture(raw, summary, config)
            broken = {**original, "record_counts": {**original["record_counts"], "MARKET_BOOK": 999}}
            summary.write_text(json.dumps(broken))
            with self.assertRaisesRegex(ValueError, "counts disagree"):
                load_capture(raw, summary, config)

    def test_capture_invalid_lineage_does_not_update_or_activate_pending(self):
        with TemporaryDirectory() as folder:
            raw, summary, records = fixtures.capture_files(folder, pending_events() + [book(3, 400, 79, 81)])
            records[3]["payload"]["book_lineage_id"] = 2
            raw.write_text("\n".join(json.dumps(row) for row in records) + "\n")
            config = AnalyzerConfig((SYMBOL,))
            events, validation, metadata = load_capture(raw, summary, config)
            _, ledger = analyze_events(events, config, validation, metadata)
            self.assertEqual(rows(ledger, "REQUOTE_TARGET_UPDATE"), [])
            self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])

    def test_fixed_latency_grid_notional_and_other_grids_cannot_be_optimized(self):
        for kwargs in ({"requote_latencies_ms": (0, 50)}, {"requote_latencies_ms": (False, 100, 250, 500, 1000)},
                       {"order_notional": 20}, {"distances_bps": (2,)}, {"rearm_delays_ms": (100,)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                AnalyzerConfig((SYMBOL,), **kwargs)

    def test_cli_is_offline_and_emits_independent_latency_axis(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, pending_events() + [trade(3, 300, price=95, quantity=.02)])
            output = Path(folder) / "out.json"
            args = ["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                    "--output-json", str(output), "--output-md", str(Path(folder) / "out.md")]
            self.assertEqual(main(args), 0)
            data = json.loads(output.read_text())
            self.assertEqual(data["configuration"]["requote_latencies_ms"], list(REQUOTE_LATENCIES_MS))
            self.assertTrue(output.with_suffix(".ledger.jsonl").exists())
            with self.assertRaises(SystemExit):
                main(args + ["--requote-latencies-ms", "0", "50"])

    def test_cli_cannot_overwrite_capture_evidence(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, [book(1)])
            original = raw.read_bytes()
            with self.assertRaises(SystemExit):
                main(["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                      "--output-json", str(raw), "--output-md", str(Path(folder) / "out.md")])
            self.assertEqual(raw.read_bytes(), original)

    def test_nonfinite_output_numbers_are_rejected(self):
        report, ledger = run(pending_events())
        ledger[0]["active_price"] = float("nan")
        with TemporaryDirectory() as folder, self.assertRaises(ValueError):
            write_outputs(report, ledger, Path(folder) / "out.json", Path(folder) / "out.md", Path(folder) / "out.jsonl")

    def test_empty_capture_has_explicit_zero_counts_and_null_sample_ratios(self):
        report, ledger = run([])
        self.assertEqual(ledger, [])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertEqual(metrics["requote_request_count"], 0)
        self.assertEqual(metrics["actual_stale_duration_ms"]["count"], 0)
        self.assertIsNone(metrics["negative_post_fill_move_1s_ratio"])


if __name__ == "__main__":
    unittest.main()
