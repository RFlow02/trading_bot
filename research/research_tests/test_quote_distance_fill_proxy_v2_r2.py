"""Finite spot capital, causal re-enable, evidence and streaming regressions."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from decimal import Context, Decimal, localcontext
from functools import lru_cache
from io import StringIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research.analyze_quote_distance_fill_proxy_v2_r2 import main
from research.research_files import quote_distance_fill_proxy_v2_r1 as r1
from research.research_files import quote_distance_fill_proxy_v2_r2 as r2
from research.research_tests import test_quote_distance_fill_proxy as fixtures
from research.research_tests import test_quote_distance_fill_proxy_v2_r1 as r1_fixtures

SYMBOL = fixtures.SYMBOL
book, trade = fixtures.book, fixtures.trade
invalid = r1_fixtures.invalid
D = Decimal


@lru_cache(maxsize=6)
def _cached_run(events, budget, tick):
    config = r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=budget,
                               tick_sizes=((SYMBOL, tick),) if tick is not None else ())
    return r2.analyze_events(list(events), config, {}, {"session_id": "test"})


def run(events, budget=20, tick=None):
    return _cached_run(tuple(events), D(str(budget)), tick)


def scenario(report, holdoff=0, delay=0, distance=1, mode="CONTINUOUS", symbol=SYMBOL):
    return r1_fixtures.scenario(report, holdoff, distance, delay, mode, symbol)


def rows(ledger, kind, side="BID", holdoff=0, delay=0, distance=1, mode="CONTINUOUS"):
    return r1_fixtures.rows(ledger, kind, side, holdoff, distance, delay, mode)


def cycling_events():
    return [book(1), trade(2, 10, price=95, quantity=.04), book(3, 20),
            trade(4, 30, price=95), book(5, 600), trade(6, 610, "BUY", 105, .03),
            book(7, 620, 109, 111), trade(8, 630, price=90, quantity=.025),
            trade(9, 640, "BUY", 150), book(10, 1700), book(11, 5700)]


def blocked_events():
    # The first acquired lot is insufficient for this lower-price ASK target.
    # After two BID fills the ASK sells enough base to release >= 10 of capacity.
    return [book(1), trade(2, 10, price=95), book(3, 20, 98.9, 100.9),
            trade(4, 30, price=95), book(5, 40, 98.9, 100.9), trade(6, 50, "BUY", 105),
            book(7, 60)]


def stream(folder, mode, events=None, budget=20):
    paths = [Path(folder) / name for name in ("out.json", "out.md", "out.jsonl")]
    config = r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=D(str(budget)))
    report = r2.analyze_events_to_outputs(events if events is not None else cycling_events(), config,
                                          {}, {"session_id": "test"}, *paths, journal_mode=mode)
    return report, paths


class SpotInventoryR2Tests(unittest.TestCase):
    def assert_balances(self, ledger, budget=20):
        with localcontext(Context(prec=50)):
            for row in ledger:
                spot = row["spot"]
                for key in ("free_quote_usdt", "reserved_quote_usdt", "free_base", "reserved_base",
                            "inventory_cost_basis_usdt", "remaining_inventory_capacity_usdt"):
                    self.assertGreaterEqual(D(spot[f"{key}_decimal"]), 0, (row["event_type"], key))
                self.assertEqual(D(spot["total_quote_usdt_decimal"]),
                                 D(spot["free_quote_usdt_decimal"]) + D(spot["reserved_quote_usdt_decimal"]))
                self.assertEqual(D(spot["total_base_decimal"]),
                                 D(spot["free_base_decimal"]) + D(spot["reserved_base_decimal"]))
                self.assertEqual(D(str(budget)), D(spot["inventory_cost_basis_usdt_decimal"])
                                 + D(spot["remaining_inventory_capacity_usdt_decimal"]))

    def test_budget_is_required_in_config(self):
        with self.assertRaises(TypeError):
            r2.AnalyzerConfig((SYMBOL,))

    def test_initial_quote_equals_each_configured_budget(self):
        for budget in (20, 30, "25.75"):
            with self.subTest(budget=budget):
                report, _ = run([], budget)
                inventory = scenario(report)["inventory"]
                self.assertEqual(D(inventory["initial_quote_balance_usdt_decimal"]), D(str(budget)))
                self.assertEqual(inventory["initial_quote_balance_usdt"], float(budget))

    def test_initial_base_and_reservations_are_zero(self):
        report, _ = run([])
        inventory = scenario(report)["inventory"]
        for key in ("initial_base", "total_base", "reserved_base", "reserved_quote_usdt"):
            self.assertEqual(inventory[key], 0)

    def test_initial_bid_is_fundable_and_has_frozen_target(self):
        _, ledger = run([book(1)])
        placement, = rows(ledger, "PLACE")
        self.assertEqual(placement["target_notional"], 10)
        self.assertEqual(placement["quote_price_decimal"], "99.99000")
        with localcontext(Context(prec=50)):
            self.assertEqual(D(placement["target_base_quantity_decimal"]), D(10) / D("99.99"))

    def test_initial_ask_is_blocked_with_zero_base(self):
        report, ledger = run([book(1)])
        self.assertEqual(rows(ledger, "PLACE", "ASK"), [])
        self.assertEqual(scenario(report)["sides"]["ASK"]["spot_blocked_reasons"], ["ASK_BLOCKED_INSUFFICIENT_BASE"])

    def test_budget_below_full_notional_does_not_resize_bid(self):
        report, ledger = run([book(1)], 9)
        self.assertEqual(rows(ledger, "PLACE"), [])
        self.assertEqual(scenario(report)["inventory"]["total_quote_usdt"], 9)

    def test_bid_placement_reserves_exact_quote(self):
        _, ledger = run([book(1)])
        placement, = rows(ledger, "PLACE")
        spot = placement["spot"]
        self.assertEqual(D(spot["reserved_quote_usdt_decimal"]), 10)
        self.assertEqual(D(spot["free_quote_usdt_decimal"]), 10)

    def test_bid_partial_fill_consumes_reservation_and_creates_base(self):
        _, ledger = run([book(1), trade(2, 10, price=95, quantity=.02)])
        fill, = rows(ledger, "FILL")
        spot = fill["spot"]
        self.assertEqual(D(spot["total_quote_usdt_decimal"]), D("18.0002"))
        self.assertEqual(D(spot["reserved_quote_usdt_decimal"]), D("8.0002"))
        self.assertEqual(D(spot["free_base_decimal"]), D(".02"))

    def test_bid_full_fill_spends_correct_quote_and_releases_reservation(self):
        report, ledger = run([book(1), trade(2, 10, price=95)])
        fill, = rows(ledger, "FILL")
        self.assertEqual(D(fill["spot"]["total_quote_usdt_decimal"]), 10)
        self.assertEqual(D(fill["spot"]["reserved_quote_usdt_decimal"]), 0)
        self.assertEqual(scenario(report)["inventory"]["bid_spent_quote_usdt"], 10)

    def test_bid_reprice_down_releases_quote(self):
        _, ledger = run([book(1), book(2, 10, 89, 91)])
        replacement, = rows(ledger, "REPLACE_EFFECTIVE")
        self.assertEqual(D(replacement["spot"]["reserved_quote_usdt_decimal"]), 9)
        self.assertEqual(D(replacement["spot"]["free_quote_usdt_decimal"]), 11)

    def test_bid_reprice_up_reserves_additional_quote(self):
        _, ledger = run([book(1), book(2, 10, 109, 111)])
        replacement, = rows(ledger, "REPLACE_EFFECTIVE")
        self.assertEqual(D(replacement["spot"]["reserved_quote_usdt_decimal"]), 11)
        self.assertEqual(D(replacement["spot"]["free_quote_usdt_decimal"]), 9)

    def test_unfundable_replace_disables_bid_and_releases_old_reservation(self):
        report, ledger = run([book(1), book(2, 10, 299, 301)])
        disabled, = rows(ledger, "BID_DISABLED")
        self.assertEqual(D(disabled["spot"]["reserved_quote_usdt_decimal"]), 0)
        self.assertEqual(D(disabled["spot"]["free_quote_usdt_decimal"]), 20)
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "SPOT_DISABLED")
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE"), [])

    def test_disabled_bid_cannot_fill_stale_price(self):
        _, ledger = run([book(1), book(2, 10, 299, 301), trade(3, 20, price=95)])
        self.assertEqual(rows(ledger, "FILL"), [])

    def test_partial_fill_and_reprice_reconcile_exact_residual(self):
        _, ledger = run([book(1), trade(2, 5, price=95, quantity=.02), book(3, 10, 109, 111)])
        fill, = rows(ledger, "FILL")
        replacement, = rows(ledger, "REPLACE_EFFECTIVE")
        with localcontext(Context(prec=50)):
            remaining = D(fill["remaining_base_quantity_decimal"])
            self.assertEqual(D(replacement["residual_base_transferred_decimal"]), remaining)
            self.assertEqual(D(replacement["spot"]["reserved_quote_usdt_decimal"]), remaining * D("109.989"))
        self.assert_balances(ledger)

    def test_disabled_bid_resumes_same_id_target_and_residual(self):
        _, ledger = run([book(1), trade(2, 5, price=95, quantity=.02), book(3, 10, 299, 301), book(4, 20)])
        original, = rows(ledger, "PLACE")
        resumed, = rows(ledger, "BID_RESUMED")
        partial, = rows(ledger, "FILL")
        self.assertEqual(original["logical_order_id"], resumed["logical_order_id"])
        self.assertEqual(original["target_base_quantity_decimal"], resumed["target_base_quantity_decimal"])
        self.assertEqual(partial["remaining_base_quantity_decimal"], resumed["remaining_base_quantity_decimal"])
        self.assertEqual(resumed["event_file_index"], 4)

    def test_resumption_is_immediate_but_subsequent_replace_keeps_holdoff(self):
        _, ledger = run([book(1), book(2, 10, 299, 301), trade(3, 200, price=95),
                         book(4, 210), book(5, 220, 109, 111), trade(6, 250, price=95, quantity=.01)])
        resumed, = rows(ledger, "BID_RESUMED", holdoff=100)
        self.assertEqual(resumed["event_file_index"], 4)
        last_fill, = rows(ledger, "FILL", holdoff=100)
        self.assertEqual(last_fill["quote_price_decimal"], "99.99000")
        requests = rows(ledger, "REQUOTE_REQUEST", holdoff=100)
        self.assertEqual(requests[-1]["pending_deadline_monotonic_ns"], book(5, 220).monotonic_ns + 100_000_000)

    def test_ask_requires_full_target_not_partial_owned_base(self):
        _, ledger = run([book(1), trade(2, 10, price=95, quantity=.02), book(3, 20)])
        self.assertEqual(rows(ledger, "PLACE", "ASK"), [])

    def test_bid_fill_does_not_place_ask_on_same_trade(self):
        _, ledger = run([book(1), trade(2, 10, price=95)])
        self.assertEqual(rows(ledger, "PLACE", "ASK"), [])
        self.assertEqual(rows(ledger, "SPOT_REENABLED", "ASK")[0]["event_file_index"], 2)

    def test_ask_places_on_first_later_valid_book(self):
        _, ledger = run([book(1), trade(2, 10, price=95), invalid(3, 15), book(4, 20)])
        placement, = rows(ledger, "PLACE", "ASK")
        self.assertEqual(placement["event_file_index"], 4)

    def test_ask_reserves_exact_full_owned_target(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20)])
        placement, = rows(ledger, "PLACE", "ASK")
        self.assertEqual(D(placement["spot"]["reserved_base_decimal"]), D(placement["target_base_quantity_decimal"]))
        self.assertGreaterEqual(D(placement["spot"]["free_base_decimal"]), 0)

    def test_ask_partial_fill_credits_exact_proceeds(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105, .02)])
        fill, = rows(ledger, "FILL", "ASK")
        self.assertEqual(D(fill["spot"]["total_quote_usdt_decimal"]), D("12.0002"))
        self.assertEqual(D(fill["spot"]["free_quote_usdt_decimal"]), D("2.0002"))

    def test_ask_full_fill_preserves_nonnegative_owned_base(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105)])
        fill, = rows(ledger, "FILL", "ASK")
        self.assertEqual(D(fill["spot"]["reserved_base_decimal"]), 0)
        self.assertGreater(D(fill["spot"]["total_base_decimal"]), 0)
        self.assert_balances(ledger)

    def test_ask_reprice_keeps_exact_reserved_residual(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                         trade(4, 30, "BUY", 105, .02), book(5, 40, 89, 91)])
        partial, = rows(ledger, "FILL", "ASK")
        replacement, = rows(ledger, "REPLACE_EFFECTIVE", "ASK")
        self.assertEqual(replacement["spot"]["reserved_base_decimal"], partial["remaining_base_quantity_decimal"])

    def test_alternating_fills_never_short_or_borrow(self):
        _, ledger = run(cycling_events())
        self.assert_balances(ledger)

    def test_cost_basis_increases_by_actual_bid_fill_notional(self):
        _, ledger = run([book(1), trade(2, 10, price=95, quantity=.02)])
        fill, = rows(ledger, "FILL")
        self.assertEqual(D(fill["spot"]["inventory_cost_basis_usdt_decimal"]), D(fill["simulated_filled_notional_decimal"]))

    def test_ask_cost_basis_reduces_proportionally_to_total_owned_base(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105, .02)])
        fill, = rows(ledger, "FILL", "ASK")
        before = fill["spot_before_fill"]
        with localcontext(Context(prec=50)):
            basis = D(before["inventory_cost_basis_usdt_decimal"])
            expected = basis - basis * (D(".02") / D(before["total_base_decimal"]))
        self.assertEqual(D(fill["spot"]["inventory_cost_basis_usdt_decimal"]), expected)

    def test_cost_basis_never_exceeds_budget_in_each_case(self):
        for budget in (20, 30):
            with self.subTest(budget=budget):
                _, ledger = run(blocked_events(), budget)
                self.assert_balances(ledger, budget)

    def test_remaining_full_target_blocks_bid_at_capacity(self):
        report, ledger = run(blocked_events()[:5])
        inventory = scenario(report)["inventory"]
        self.assertEqual(inventory["inventory_cost_basis_usdt"], 20)
        self.assertEqual(inventory["bid_block_counts"]["BID_BLOCKED_INVENTORY_CAP"], 1)
        self.assertEqual(len(rows(ledger, "PLACE")), 2)

    def test_capital_recovers_on_ask_fill_but_bid_waits_for_book(self):
        _, ledger = run(blocked_events())
        placements = rows(ledger, "PLACE")
        self.assertEqual([row["event_file_index"] for row in placements], [1, 3, 7])
        reenabled, = rows(ledger, "SPOT_REENABLED")
        self.assertEqual(reenabled["event_file_index"], 6)

    def test_budget_changes_only_capacity_blocking_point(self):
        events = blocked_events()[:5]
        report20, ledger20 = run(events, 20)
        report30, ledger30 = run(events, 30)
        self.assertEqual(len(rows(ledger20, "PLACE")), 2)
        self.assertEqual(len(rows(ledger30, "PLACE")), 3)
        for first, second in zip(rows(ledger20, "PLACE"), rows(ledger30, "PLACE")):
            self.assertEqual(first["quote_price_decimal"], second["quote_price_decimal"])
            self.assertEqual(first["target_base_quantity_decimal"], second["target_base_quantity_decimal"])
        self.assertEqual(report20["configuration"]["requote_latencies_ms"], report30["configuration"]["requote_latencies_ms"])

    def test_inventory_cap_can_block_when_quote_funding_is_sufficient(self):
        report, _ = run([book(1), trade(2, 10, price=95), book(3, 20),
                          trade(4, 30, "BUY", 105), book(5, 40)], 10)
        reasons = scenario(report)["sides"]["BID"]["spot_blocked_reasons"]
        self.assertEqual(reasons, ["BID_BLOCKED_INVENTORY_CAP"])

    def test_quote_funding_and_cap_reasons_remain_distinct(self):
        scenario_state = {"spot": r2._Spot(D(30), D(9))}
        self.assertEqual(r2._funding_reasons(scenario_state, "BID", D(".1"), D(100)),
                         frozenset({"BID_BLOCKED_QUOTE_FUNDING"}))

    def test_overlap_reasons_count_independently_but_duration_once(self):
        report, _ = run([book(1), book(2, 10, 299, 301), trade(3, 20, price=95), book(4, 110)])
        inventory = scenario(report)["inventory"]
        self.assertEqual(inventory["bid_blocked_ms"], 100)
        self.assertEqual(list(inventory["bid_block_counts"].values()), [1, 1])

    def test_cooldown_and_spot_block_remain_independent(self):
        report, _ = run([book(1), trade(2, 10, price=95), book(3, 20)], 10)
        side = scenario(report, delay=500)["sides"]["BID"]
        self.assertEqual(side["end_state"], "COOLDOWN")
        self.assertIn("BID_BLOCKED_QUOTE_FUNDING", side["spot_blocked_reasons"])

    def test_expired_cooldown_does_not_bypass_missing_capital(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 1000)], 10)
        self.assertEqual(len(rows(ledger, "PLACE", delay=500)), 1)

    def test_capacity_recovery_does_not_bypass_unexpired_cooldown(self):
        events = [book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105),
                  book(5, 40), book(6, 510)]
        _, ledger = run(events, "10.1")
        self.assertEqual([row["event_file_index"] for row in rows(ledger, "PLACE", delay=500)], [1, 6])

    def test_first_eligible_book_requires_both_rearm_and_funding(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                         trade(4, 30, "BUY", 105), book(5, 500), book(6, 510)], "10.1")
        self.assertEqual([row["event_file_index"] for row in rows(ledger, "PLACE", delay=500)], [1, 6])

    def test_bid_sell_exact_displayed_bid_is_touch_evidence(self):
        _, ledger = run([book(1), trade(2, 10, price=99, quantity=.01)])
        self.assertEqual(rows(ledger, "FILL")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[0])

    def test_bid_sell_below_displayed_bid_is_touch_evidence(self):
        _, ledger = run([book(1), trade(2, 10, price=98, quantity=.01)])
        self.assertEqual(rows(ledger, "FILL")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[0])

    def test_bid_sell_inside_spread_remains_fillable(self):
        _, ledger = run([book(1), trade(2, 10, price=99.9, quantity=.01)])
        self.assertEqual(rows(ledger, "FILL")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[1])

    def test_ask_buy_exact_displayed_ask_is_touch_evidence(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 101, .01)])
        self.assertEqual(rows(ledger, "FILL", "ASK")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[0])

    def test_ask_buy_above_displayed_ask_is_touch_evidence(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 102, .01)])
        self.assertEqual(rows(ledger, "FILL", "ASK")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[0])

    def test_ask_buy_inside_spread_remains_fillable(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 100.1, .01)])
        self.assertEqual(rows(ledger, "FILL", "ASK")[0]["fill_evidence_class"], r2.EVIDENCE_CLASSES[1])

    def test_invalid_book_leaves_evidence_unavailable_without_removing_fill(self):
        _, ledger = run([book(1), invalid(2, 5), trade(3, 10, price=95, quantity=.01)])
        fill, = rows(ledger, "FILL")
        self.assertEqual(fill["fill_evidence_class"], "UNAVAILABLE")
        self.assertIsNone(fill["pre_fill_mid"])

    def test_missing_book_evidence_is_unavailable(self):
        self.assertEqual(r2.fill_evidence_class("BID", trade(2), None), "UNAVAILABLE")

    def test_future_book_is_not_pre_trade_evidence(self):
        self.assertEqual(r2.fill_evidence_class("BID", trade(2), book(3, 101)), "UNAVAILABLE")

    def test_unusual_displayed_relation_is_not_forced_to_touch_or_inside(self):
        _, ledger = run([book(1), book(2, 50, 89, 91), trade(3, 100, price=95, quantity=.01)])
        fill, = rows(ledger, "FILL", holdoff=250)
        self.assertEqual(fill["fill_evidence_class"], "OTHER_DISPLAYED_BOOK_RELATION")

    def test_evidence_does_not_change_r1_fill_quantity_or_price(self):
        events = [book(1), trade(2, 10, price=99, quantity=.02), trade(3, 20, price=99.9, quantity=.02)]
        _, ledger = run(events)
        _, baseline = r1.analyze_events(events, r1.AnalyzerConfig((SYMBOL,)), {}, {})
        keys = ("trade_file_index", "filled_base_quantity_decimal", "simulated_filled_notional_decimal", "quote_price_decimal")
        self.assertEqual([tuple(row[key] for key in keys) for row in rows(ledger, "FILL")],
                         [tuple(row[key] for key in keys) for row in rows(baseline, "FILL")])

    def test_evidence_strata_reconcile_to_total_fill_metrics(self):
        report, _ = run(cycling_events())
        for side in r2.SIDES:
            metrics = scenario(report)["sides"][side]
            strata = metrics["fill_evidence"].values()
            self.assertEqual(sum(value["fill_count"] for value in strata), metrics["ALL"]["fill_event_count"])
            self.assertAlmostEqual(sum(value["filled_base"] for value in strata), metrics["ALL"]["total_filled_base"])
            self.assertAlmostEqual(sum(value["filled_notional"] for value in strata), metrics["ALL"]["total_simulated_filled_notional"])

    def test_evidence_negative_ratios_use_only_valid_samples(self):
        report, _ = run(cycling_events())
        for metrics in scenario(report)["sides"]["BID"]["fill_evidence"].values():
            for horizon in (1, 5):
                self.assertEqual(metrics[f"valid_post_fill_move_{horizon}s_samples"],
                                 metrics[f"post_fill_move_{horizon}s_bps"]["count"])
                if not metrics[f"valid_post_fill_move_{horizon}s_samples"]:
                    self.assertIsNone(metrics[f"negative_post_fill_move_{horizon}s_ratio"])

    def test_touch_supported_ratio_matches_evidence_counts(self):
        report, _ = run([book(1), trade(2, 10, price=99, quantity=.02), trade(3, 20, price=99.9, quantity=.02)])
        self.assertEqual(scenario(report)["sides"]["BID"]["touch_supported_fill_ratio"], .5)

    def test_every_lifecycle_balance_reconciles(self):
        _, ledger = run(cycling_events())
        self.assert_balances(ledger)

    def test_total_assets_follow_actual_fill_cashflows_only(self):
        report, ledger = run(cycling_events())
        with localcontext(Context(prec=50)):
            bid = sum((D(row["simulated_filled_notional_decimal"]) for row in rows(ledger, "FILL")), D(0))
            ask = sum((D(row["simulated_filled_notional_decimal"]) for row in rows(ledger, "FILL", "ASK")), D(0))
            inventory = scenario(report)["inventory"]
            self.assertEqual(D(inventory["total_quote_usdt_decimal"]), D(20) - bid + ask)

    def test_repeated_requotes_never_create_or_destroy_assets(self):
        report, ledger = run([book(1), book(2, 10, 109, 111), book(3, 20, 89, 91), book(4, 30)])
        self.assert_balances(ledger)
        inventory = scenario(report)["inventory"]
        self.assertEqual(D(inventory["total_quote_usdt_decimal"]), 20)
        self.assertEqual(D(inventory["total_base_decimal"]), 0)

    def test_completion_tolerance_releases_quote_without_invented_fill(self):
        with localcontext(Context(prec=50)):
            target = D(10) / D("99.99")
            quantity = float(target * (1 - D("5e-10")))
        _, ledger = run([book(1), trade(2, 10, price=95, quantity=quantity)])
        fill, = rows(ledger, "FILL")
        self.assertEqual(fill["partial_or_complete"], "COMPLETE")
        self.assertGreater(D(fill["tolerance_reservation_released_decimal"]), 0)
        self.assertEqual(D(fill["spot"]["reserved_quote_usdt_decimal"]), 0)
        self.assertEqual(D(fill["spot"]["total_base_decimal"]), D(str(quantity)))

    def test_completion_tolerance_releases_base_without_invented_sell(self):
        with localcontext(Context(prec=50)):
            target = D(10) / D("100.01")
            quantity = float(target * (1 - D("5e-10")))
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105, quantity)])
        fill, = rows(ledger, "FILL", "ASK")
        self.assertEqual(fill["partial_or_complete"], "COMPLETE")
        self.assertGreater(D(fill["tolerance_reservation_released_decimal"]), 0)
        self.assertEqual(D(fill["spot"]["reserved_base_decimal"]), 0)
        self.assertGreater(D(fill["spot"]["free_base_decimal"]), 0)

    def test_end_balances_include_active_reservations(self):
        report, ledger = run(cycling_events())
        ending, = rows(ledger, "INVENTORY_END", None)
        for key, value in ending["spot"].items():
            self.assertEqual(scenario(report)["inventory"][key], value)

    def test_deterministic_rerun_has_identical_report_and_rows(self):
        events = cycling_events()
        config = r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=D(20))
        self.assertEqual(r2.analyze_events(events, config, {}, {}), r2.analyze_events(events, config, {}, {}))

    def test_large_budget_still_has_initial_owned_base_restriction(self):
        events = [book(1), trade(2, 10, "BUY", 105)]
        report, ledger = run(events, 1_000_000)
        _, baseline = r1.analyze_events(events, r1.AnalyzerConfig((SYMBOL,)), {}, {})
        self.assertEqual(rows(ledger, "FILL", "ASK"), [])
        self.assertEqual(len(rows(baseline, "FILL", "ASK")), 1)
        self.assertEqual(scenario(report)["sides"]["ASK"]["fill_event_comparison_vs_r1"]["r1_only_fill_event_count"], 1)

    def test_markout_formulas_and_lookup_match_r1_for_shared_bid_fills(self):
        events = [book(1), trade(2, 100, price=95, quantity=.02), book(3, 1100, 98, 100), book(4, 5100, 101, 103)]
        _, ledger = run(events)
        _, baseline = r1.analyze_events(events, r1.AnalyzerConfig((SYMBOL,)), {}, {})
        keys = ("markout_1s_bps", "markout_5s_bps", "post_fill_move_1s_bps", "post_fill_move_5s_bps")
        self.assertEqual([tuple(fill[key] for key in keys) for fill in rows(ledger, "FILL")],
                         [tuple(fill[key] for key in keys) for fill in rows(baseline, "FILL")])

    def test_holdoff_exact_deadline_stays_market_first(self):
        _, ledger = run([book(1), book(2, 50, 89, 91), trade(3, 300, price=95, quantity=.02),
                         trade(4, 300, price=95, quantity=.02)])
        fills = rows(ledger, "FILL", holdoff=250)
        self.assertEqual([fill["trade_file_index"] for fill in fills], [3])
        self.assertEqual(rows(ledger, "REPLACE_EFFECTIVE", holdoff=250)[0]["activation_phase"], "AFTER")

    def test_invalid_book_cannot_activate_overdue_pending_replacement(self):
        _, ledger = run([book(1), book(2, 50, 89, 91), invalid(3, 500), trade(4, 600, price=89, quantity=.02)])
        replacement, = rows(ledger, "REPLACE_EFFECTIVE", holdoff=250)
        self.assertEqual(replacement["event_file_index"], 4)
        self.assertEqual(replacement["activation_phase"], "BEFORE")

    def test_latest_target_updates_without_resetting_deadline(self):
        _, ledger = run([book(1), book(2, 50, 89, 91), book(3, 100, 79, 81), trade(4, 300, price=95, quantity=.02)])
        update, = rows(ledger, "REQUOTE_TARGET_UPDATE", holdoff=250)
        replacement, = rows(ledger, "REPLACE_EFFECTIVE", holdoff=250)
        self.assertEqual(update["pending_deadline_monotonic_ns"], 301_000_000)
        self.assertEqual(replacement["price_after_replacement_decimal"], "79.99200")

    def test_blocked_time_uses_monotonic_receive_not_wall_or_exchange(self):
        events = [book(1), book(2, 10, 299, 301), book(3, 1000)]
        changed = [replace(event, wall_ms=event.wall_ms * 10, exchange_ms=999999,
                           monotonic_ns=(index + 1) * 1_000_000) for index, event in enumerate(events)]
        report, _ = run(changed)
        self.assertEqual(scenario(report)["inventory"]["bid_blocked_ms"], 1)

    def test_open_block_duration_is_right_censored_at_last_symbol_event(self):
        report, _ = run([book(1), trade(2, 50, "BUY", 105)])
        inventory = scenario(report)["inventory"]
        self.assertEqual(inventory["ask_blocked_ms"], 50)
        self.assertTrue(inventory["ask_open_block_right_censored"])
        self.assertEqual(inventory["ask_blocked_observation_fraction"], 1)

    def test_inventory_notional_uses_causal_mid_and_never_changes_cap(self):
        report, _ = run([book(1), trade(2, 10, price=95), book(3, 20, 199, 201)], 30)
        inventory = scenario(report)["inventory"]
        self.assertAlmostEqual(inventory["max_observed_inventory_notional_at_causal_mid_usdt"],
                               inventory["max_observed_base_inventory"] * 200)
        self.assertEqual(inventory["inventory_cost_basis_usdt"], 10)

    def test_invalid_mid_cannot_value_inventory_at_fill(self):
        report, _ = run([book(1), invalid(2, 5), trade(3, 10, price=95)])
        self.assertEqual(scenario(report)["inventory"]["max_observed_inventory_notional_at_causal_mid_usdt"], 0)

    def test_each_symbol_and_counterfactual_owns_full_budget(self):
        second = "OTHER/USDT"
        config = r2.AnalyzerConfig((SYMBOL, second), capital_budget_usdt=D(30))
        events = [book(1), replace(book(2), symbol=second), trade(3, 10, price=95)]
        report, _ = r2.analyze_events(events, config, {}, {})
        self.assertEqual(scenario(report, symbol=second)["inventory"]["total_quote_usdt"], 30)
        self.assertEqual(scenario(report)["inventory"]["total_quote_usdt"], 20)
        for case in report["stateful_queue_free_proxy"]["scenarios"]:
            self.assertEqual(case["inventory"]["initial_quote_balance_usdt"], 30)

    def test_tick_modes_are_separate_and_round_outwards(self):
        report, ledger = run([book(1)], tick=D(".1"))
        self.assertEqual(len(report["stateful_queue_free_proxy"]["scenarios"]), 200)
        self.assertEqual(rows(ledger, "PLACE", mode="USER_SUPPLIED")[0]["quote_price_decimal"], "99.9")

    def test_frozen_axes_and_notional_cannot_be_changed(self):
        for kwargs in ({"order_notional": 9}, {"distances_bps": (1,)}, {"rearm_delays_ms": (0,)},
                       {"requote_latencies_ms": (0,)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=D(20), **kwargs)

    def test_nonfinite_negative_zero_and_malformed_budgets_rejected(self):
        for budget in (0, -1, "NaN", "sNaN", "Infinity", "-Infinity", "oops", True, None):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=budget)

    def test_no_forced_exit_or_artificial_quote_proceeds_at_end(self):
        report, ledger = run([book(1), trade(2, 10, price=95)])
        inventory = scenario(report)["inventory"]
        self.assertGreater(inventory["total_base"], 0)
        self.assertEqual(inventory["ask_received_quote_usdt"], 0)
        self.assertEqual(rows(ledger, "PLACE", "ASK"), [])
        self.assertEqual(rows(ledger, "INVENTORY_END", None)[0]["reason"], "NO_FORCED_UNWIND")

    def test_inventory_flat_return_is_counted_without_forced_exit(self):
        events = [book(1), trade(2, 10, price=95, quantity=.1), book(3, 20, 98.99, 100.99),
                  trade(4, 30, "BUY", 105)]
        report, ledger = run(events, tick=D(".01"))
        inventory = scenario(report, mode="USER_SUPPLIED")["inventory"]
        self.assertEqual(inventory["inventory_effectively_flat_returns"], 1)
        self.assertEqual(inventory["total_base"], 0)
        self.assertEqual(inventory["inventory_cost_basis_usdt"], 0)
        self.assertEqual(len(rows(ledger, "FILL", "ASK", mode="USER_SUPPLIED")), 1)

    def test_invalid_book_ask_fill_also_has_unavailable_evidence(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                         invalid(4, 25), trade(5, 30, "BUY", 105, .01)])
        self.assertEqual(rows(ledger, "FILL", "ASK")[0]["fill_evidence_class"], "UNAVAILABLE")

    def test_other_relation_is_possible_for_stale_ask_without_filtering(self):
        _, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                         book(4, 50, 109, 111), trade(5, 100, "BUY", 105, .01)])
        self.assertEqual(rows(ledger, "FILL", "ASK", holdoff=250)[0]["fill_evidence_class"], "OTHER_DISPLAYED_BOOK_RELATION")

    def test_inventory_path_records_fills_blocks_recovery_and_end(self):
        _, ledger = run(blocked_events())
        for kind in ("FILL", "SPOT_BLOCK", "SPOT_REENABLED", "INVENTORY_END"):
            self.assertTrue(rows(ledger, kind, None), kind)

    def test_paired_public_indices_reconcile_both_directions(self):
        report, ledger = run(blocked_events())
        for side in r2.SIDES:
            comparison = scenario(report)["sides"][side]["fill_event_comparison_vs_r1"]
            self.assertEqual(comparison["r1_fill_event_count"], comparison["shared_fill_event_count"] + comparison["r1_only_fill_event_count"])
            self.assertEqual(comparison["r2_fill_event_count"], comparison["shared_fill_event_count"] + comparison["r2_only_fill_event_count"])
            fills = rows(ledger, "FILL", side)
            self.assertEqual(sum(fill["r1_fills_same_public_trade"] for fill in fills), comparison["shared_fill_event_count"])

    def test_order_ids_distinguish_separate_r2_model(self):
        _, ledger = run([book(1)])
        self.assertIn(":v2-R2:", rows(ledger, "PLACE")[0]["logical_order_id"])

    def test_caller_decimal_context_does_not_change_analysis(self):
        config = r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=D(20))
        expected = r2.analyze_events(cycling_events(), config, {}, {})
        with localcontext(Context(prec=6)):
            self.assertEqual(r2.analyze_events(cycling_events(), config, {}, {}), expected)

    def test_precision_tail_in_partial_reserve_is_audited_without_negative_cash(self):
        events = [book(1), trade(2, 10, price=95), book(3, 20),
                  trade(4, 30, price=95, quantity=.01)]
        report, ledger = run(events)
        case = scenario(report, distance=3)
        self.assertGreater(case["inventory"]["numerical_reconciliation_counts"]["quote_reservation"], 0)
        self.assertEqual(case["inventory"]["free_quote_usdt"], 0)
        self.assert_balances(ledger)

    def test_precision_tail_at_full_completion_keeps_frozen_fill_values(self):
        events = [book(1), trade(2, 10, price=95), book(3, 20),
                  trade(4, 30, price=95, quantity=.01), trade(5, 40, price=95)]
        report, ledger = run(events)
        _, baseline = r1.analyze_events(events, r1.AnalyzerConfig((SYMBOL,)), {}, {})
        keys = ("filled_base_quantity_decimal", "simulated_filled_notional_decimal", "quote_price_decimal")
        self.assertEqual([tuple(fill[key] for key in keys) for fill in rows(ledger, "FILL", distance=3)],
                         [tuple(fill[key] for key in keys) for fill in rows(baseline, "FILL", distance=3)])
        inventory = scenario(report, distance=3)["inventory"]
        self.assertEqual(inventory["total_quote_usdt"], 0)
        self.assertEqual(inventory["inventory_cost_basis_usdt"], 20)
        self.assertIn("quote_balance", inventory["numerical_reconciliation_counts"])
        self.assert_balances(ledger)

    def test_economically_significant_deficit_cannot_be_reconciled(self):
        state = {"spot": r2._Spot(D(20), D(0))}
        with self.assertRaises(ArithmeticError):
            r2._nonnegative_numeric(state, D("-1e-20"), "BID", D(100), "quote_balance")
        self.assertEqual(state["spot"].rounding_adjustments, {})

    def test_base_rounding_at_full_sale_uses_pre_fill_inventory_scale(self):
        state = {"spot": r2._Spot(D(20), D(20), total_base=D("-1e-51"))}
        with localcontext(Context(prec=50)):
            result = r2._nonnegative_numeric(state, D("-1e-51"), "ASK", D(100),
                                             "base_balance", reference=D(".1"))
        self.assertEqual(result, 0)
        self.assertEqual(state["spot"].rounding_adjustments["base_balance"], D("1e-51"))

    def test_zero_base_never_funds_whole_high_price_target_via_tolerance(self):
        state = {"spot": r2._Spot(D(20), D(20))}
        self.assertEqual(r2._funding_reasons(state, "ASK", D("1e-199"), D("1e200")),
                         frozenset({"ASK_BLOCKED_INSUFFICIENT_BASE"}))

    def test_rounding_tolerance_has_relative_and_absolute_quote_limits(self):
        with localcontext(Context(prec=50)):
            state = {"spot": r2._Spot(D("1e100"), D("1e100"))}
            self.assertEqual(r2._numerical_tolerance(state, "BID", D(10), D(100)), D("1e-40"))
            small = {"spot": r2._Spot(D("1e-100"), D("1e-100"))}
            self.assertEqual(r2._numerical_tolerance(small, "BID", D("1e-100"), D(100)), D("1e-145"))

    def test_receive_clock_regressions_and_bad_file_order_still_fail(self):
        for events in ([book(2), trade(1)], [book(1, 100), trade(2, 10)]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                run(events)


class InventoryReleaseMetricR2Tests(unittest.TestCase):
    @staticmethod
    def release_events():
        return [book(1), trade(2, 10, price=95), book(3, 20),
                trade(4, 30, "BUY", 105, .02), trade(5, 40, "BUY", 105),
                book(6, 50), trade(7, 60, price=95), book(8, 70),
                trade(9, 80, "BUY", 105, .03), trade(10, 90, "BUY", 105)]

    def assert_releases(self, report, ledger, count):
        inventory = scenario(report)["inventory"]
        fills = rows(ledger, "FILL", "ASK")
        completed = {fill["logical_order_id"] for fill in fills
                     if fill["partial_or_complete"] == "COMPLETE"}
        self.assertEqual(len(completed), count)
        self.assertEqual(inventory["completed_ask_logical_orders"], count)
        with localcontext(Context(prec=50)):
            base, basis = D(0), D(0)
            for order_id in sorted(completed):
                order_base, order_basis = D(0), D(0)
                for fill in fills:
                    if fill["logical_order_id"] != order_id:
                        continue
                    quantity = D(fill["filled_base_quantity_decimal"])
                    before = fill["spot_before_fill"]
                    released = D(before["inventory_cost_basis_usdt_decimal"]) * (
                        quantity / D(before["total_base_decimal"]))
                    order_base += quantity
                    order_basis += released
                base += order_base
                basis += order_basis
        self.assertEqual(D(inventory["completed_ask_released_base_decimal"]), base)
        self.assertEqual(D(inventory["completed_ask_released_cost_basis_usdt_decimal"]), basis)
        self.assertEqual(inventory["completed_ask_released_base"], float(base))
        self.assertEqual(inventory["completed_ask_released_cost_basis_usdt"], float(basis))

    def test_full_ask_counts_despite_residual_owned_base_dust(self):
        report, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                              trade(4, 30, "BUY", 105)])
        self.assert_releases(report, ledger, 1)
        inventory = scenario(report)["inventory"]
        self.assertGreater(D(inventory["total_base_decimal"]), 0)
        self.assertEqual(inventory["inventory_effectively_flat_returns"], 0)

    def test_partial_ask_excludes_all_completed_release_metrics(self):
        report, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                              trade(4, 30, "BUY", 105, .02)])
        self.assert_releases(report, ledger, 0)
        self.assertGreater(scenario(report)["inventory"]["ask_released_base"], 0)

    def test_no_ask_fill_has_zero_completed_release_metrics(self):
        report, ledger = run([book(1), trade(2, 10, price=95), book(3, 20)])
        self.assertTrue(rows(ledger, "FILL", "BID"))
        self.assertEqual(rows(ledger, "FILL", "ASK"), [])
        self.assert_releases(report, ledger, 0)

    def test_two_completions_include_prior_partials_and_reset_current_totals(self):
        report, ledger = run(self.release_events())
        self.assert_releases(report, ledger, 2)
        self.assertEqual(len(rows(ledger, "FILL", "ASK")), 4)

    def test_later_partial_order_does_not_leak_into_completed_totals(self):
        events = self.release_events() + [book(11, 100), trade(12, 110, price=95),
                                         book(13, 120), trade(14, 130, "BUY", 105, .01)]
        report, ledger = run(events)
        self.assert_releases(report, ledger, 2)
        inventory = scenario(report)["inventory"]
        self.assertGreater(inventory["ask_released_base"], inventory["completed_ask_released_base"])

    def test_partial_then_repriced_completion_uses_all_actual_fills(self):
        events = [book(1), trade(2, 10, price=95), book(3, 20),
                  trade(4, 30, "BUY", 105, .02), book(5, 40, 109, 111),
                  trade(6, 50, "BUY", 150)]
        report, ledger = run(events)
        self.assert_releases(report, ledger, 1)
        fills = rows(ledger, "FILL", "ASK")
        self.assertNotEqual(fills[0]["quote_price_decimal"], fills[1]["quote_price_decimal"])

    def test_fungible_inventory_from_multiple_bids_uses_existing_average_cost(self):
        report, ledger = run(blocked_events())
        self.assertEqual(len(rows(ledger, "FILL", "BID")), 2)
        self.assert_releases(report, ledger, 1)
        fill, = rows(ledger, "FILL", "ASK")
        with localcontext(Context(prec=50)):
            before = D(fill["spot_before_fill"]["inventory_cost_basis_usdt_decimal"])
            after = D(fill["spot"]["inventory_cost_basis_usdt_decimal"])
            released = D(scenario(report)["inventory"]["completed_ask_released_cost_basis_usdt_decimal"])
            self.assertLessEqual(abs((before - after) - released), D("1e-48"))

    def test_frozen_completion_tolerance_excludes_unfilled_residual(self):
        report, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                              trade(4, 30, "BUY", 105, .09999000095)])
        self.assert_releases(report, ledger, 1)
        fill, = rows(ledger, "FILL", "ASK")
        self.assertGreater(D(fill["remaining_base_quantity_after_fill_decimal"]), 0)
        self.assertEqual(D(scenario(report)["inventory"]["completed_ask_released_base_decimal"]),
                         D(".09999000095"))
        self.assertLess(D(fill["filled_base_quantity_decimal"]), D(fill["target_base_quantity_decimal"]))

    def test_above_frozen_completion_tolerance_still_partial(self):
        report, ledger = run([book(1), trade(2, 10, price=95), book(3, 20),
                              trade(4, 30, "BUY", 105, .0999900008)])
        self.assert_releases(report, ledger, 0)
        self.assertEqual(rows(ledger, "FILL", "ASK")[0]["partial_or_complete"], "PARTIAL")

    def test_empty_capture_exposes_zero_metrics_in_every_scenario(self):
        report, ledger = run([])
        self.assert_releases(report, ledger, 0)
        for case in report["stateful_queue_free_proxy"]["scenarios"]:
            self.assertEqual(case["inventory"]["completed_ask_logical_orders"], 0)

    def test_json_markdown_and_all_journal_modes_expose_identical_metrics(self):
        with TemporaryDirectory() as folder:
            reports = []
            for mode in r2.JOURNAL_MODES:
                report, paths = stream(Path(folder) / mode, mode, self.release_events())
                parsed = json.loads(paths[0].read_text())
                self.assertEqual(scenario(parsed)["inventory"], scenario(report)["inventory"])
                markdown = paths[1].read_text()
                for key in ("inventory_effectively_flat_returns", "completed_ask_logical_orders",
                            "completed_ask_released_base", "completed_ask_released_cost_basis_usdt"):
                    self.assertIn(key, markdown)
                self.assertIn("not P&L, matched round trips or evidence of profitability", markdown)
                self.assertEqual(scenario(report)["inventory"]["completed_ask_logical_orders"], 2)
                reports.append(report)
            for report in reports[1:]:
                self.assertEqual(reports[0]["stateful_queue_free_proxy"], report["stateful_queue_free_proxy"])

    def test_reporting_state_uses_only_scalars_without_new_order_history(self):
        original = r2._apply_spot_fill
        observed = []
        def inspect(case, row):
            original(case, row)
            state = case["states"][row["side"]]
            self.assertIsInstance(state.ask_order_released_base, D)
            self.assertIsInstance(state.ask_order_released_cost_basis_usdt, D)
            self.assertEqual(set(vars(state)) - set(vars(r1._SideState())), {
                "blocked_reasons", "block_counts", "blocked_since_ns", "closed_blocked_ns",
                "desired", "disabled", "disabled_file_index", "disabled_count", "resumed_count",
                "ask_order_released_base", "ask_order_released_cost_basis_usdt"})
            if row["side"] == "ASK" and row["partial_or_complete"] == "COMPLETE":
                self.assertEqual(state.ask_order_released_base, 0)
                self.assertEqual(state.ask_order_released_cost_basis_usdt, 0)
                observed.append(row["logical_order_id"])
        with TemporaryDirectory() as folder, patch.object(r2, "_apply_spot_fill", inspect):
            stream(folder, "none", self.release_events())
        self.assertTrue(observed)

    def test_all_legacy_report_and_journal_bytes_match_starting_commit(self):
        # Golden SHA-256 captured from 958c146 before this reporting change.
        # Covers every grid/tick case: fills, counts, balances, basis, blocks,
        # disable/resume, holdoff, cooldown, evidence and old flatness metric.
        cases = [cycling_events(), blocked_events(),
                 [book(1), book(2, 10, 299, 301), trade(3, 200, price=95),
                  book(4, 210), book(5, 220, 109, 111), trade(6, 250, price=95, quantity=.01)],
                 [book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105, .02),
                  book(5, 40, 109, 111), trade(6, 50, "BUY", 150)],
                 [book(1), trade(2, 10, price=95), book(3, 20), trade(4, 30, "BUY", 105, .09999000095)]]
        outputs = []
        added = {"completed_ask_logical_orders", "completed_ask_released_base",
                 "completed_ask_released_base_decimal", "completed_ask_released_cost_basis_usdt",
                 "completed_ask_released_cost_basis_usdt_decimal"}
        for events in cases:
            config = r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt=D(20),
                                       tick_sizes=((SYMBOL, D(".01")),))
            report, ledger = r2.analyze_events(events, config, {}, {"session_id": "test"})
            del report["window_spread_p50_bps"]
            del report["configuration"]["inventory_reporting_definitions"]
            for case in report["stateful_queue_free_proxy"]["scenarios"]:
                for key in added:
                    del case["inventory"][key]
            outputs.append((report, ledger))
        encoded = json.dumps(outputs, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(),
                         "f4e6d901431a413d70d9a24d4b79f6eaba05fa781bdc81154bd53b7bfc93d065")


class SpotInventoryR2JournalTests(unittest.TestCase):
    def test_invalid_decimal_config_and_cli_preserve_caller_flags(self):
        with localcontext() as context:
            context.clear_flags()
            original = context.flags.copy()
            with self.assertRaises(ValueError):
                r2.AnalyzerConfig((SYMBOL,), capital_budget_usdt="bad")
            self.assertEqual(context.flags, original)
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(["--input", "missing", "--summary", "missing", "--symbols", SYMBOL,
                      "--capital-budget-usdt", "bad", "--output-json", "out.json", "--output-md", "out.md"])
            self.assertEqual(context.flags, original)
    def test_fills_mode_uses_no_spool_or_lifecycle_materialization(self):
        original = r2._Journal.append
        def inspect(journal, row):
            self.assertIsNone(journal.rows)
            self.assertIsNone(journal.spool)
            original(journal, row)
        with TemporaryDirectory() as folder, patch.object(r2._Journal, "append", inspect):
            stream(folder, "fills", [book(1)])

    def test_arbitrary_large_finite_budget_retains_decimal_without_json_infinity(self):
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "none", [], "1e400")
            parsed = json.loads(paths[0].read_text())
        self.assertEqual(parsed["configuration"]["capital_budget_usdt_decimal"], "1E+400")
        self.assertIsNone(scenario(report)["inventory"]["total_quote_usdt"])
        self.assertEqual(D(scenario(report)["inventory"]["total_quote_usdt_decimal"]), D("1e400"))
    def test_full_fills_none_have_identical_economic_metrics(self):
        with TemporaryDirectory() as folder:
            reports = [stream(Path(folder) / mode, mode)[0] for mode in r2.JOURNAL_MODES]
        for report in reports[1:]:
            self.assertEqual(reports[0]["stateful_queue_free_proxy"], report["stateful_queue_free_proxy"])
            self.assertEqual(reports[0]["journal"]["event_counts"], report["journal"]["event_counts"])

    def test_full_streams_to_spool_without_lifecycle_list(self):
        original = r2._Journal.append
        observed = []
        def inspect(journal, row):
            original(journal, row)
            self.assertIsNone(journal.rows)
            self.assertIsNotNone(journal.spool)
            if row["event_type"] == "SPOT_BLOCK":
                observed.append(journal.spool.tell())
        with TemporaryDirectory() as folder, patch.object(r2._Journal, "append", inspect):
            stream(folder, "full", [book(1)])
        self.assertTrue(observed)
        self.assertTrue(all(size > 0 for size in observed))

    def test_fills_only_rows_preserve_inventory_evidence_and_block_context(self):
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "fills")
            ledger = [json.loads(line) for line in paths[2].read_text().splitlines()]
        self.assertTrue(ledger)
        for fill in ledger:
            self.assertEqual(fill["event_type"], "FILL")
            self.assertIn("spot", fill)
            self.assertIn("spot_before_fill", fill)
            self.assertIn("fill_evidence_class", fill)
            self.assertIn("spot_block_context", fill)
        self.assertEqual(len(ledger), report["journal"]["persisted_row_count"])

    def test_none_builds_report_without_journal_or_spool(self):
        original = r2._Journal.append
        def inspect(journal, row):
            self.assertIsNone(journal.rows)
            self.assertIsNone(journal.spool)
            original(journal, row)
        with TemporaryDirectory() as folder, patch.object(r2._Journal, "append", inspect):
            report, paths = stream(folder, "none")
            self.assertFalse(paths[2].exists())
            self.assertTrue(paths[0].exists())
            self.assertTrue(paths[1].exists())
        self.assertEqual(report["journal"]["persisted_row_count"], 0)
        self.assertIsNone(report["journal"]["path"])

    def test_none_leaves_existing_journal_untouched(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "out.jsonl"
            target.write_bytes(b"existing evidence\n")
            stream(folder, "none")
            self.assertEqual(target.read_bytes(), b"existing evidence\n")

    def test_full_includes_end_inventory_snapshots_and_all_event_counts(self):
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "full")
            ledger = [json.loads(line) for line in paths[2].read_text().splitlines()]
        self.assertEqual(Counter(row["event_type"] for row in ledger),
                         Counter({key: value for key, value in report["journal"]["event_counts"].items() if value}))
        self.assertEqual(sum(row["event_type"] == "INVENTORY_END" for row in ledger), 100)

    def test_output_bytes_are_deterministic_for_full_and_fills(self):
        with TemporaryDirectory() as folder:
            for mode in ("full", "fills"):
                report, paths = stream(Path(folder) / mode, mode)
                expected = [path.read_bytes() for path in paths]
                report2, paths2 = stream(Path(folder) / mode, mode)
                self.assertEqual(report, report2)
                self.assertEqual(expected, [path.read_bytes() for path in paths2])

    def test_output_is_strict_finite_json_and_contains_capital_metadata(self):
        with TemporaryDirectory() as folder:
            report, paths = stream(folder, "full", budget="25.75")
            def reject(value):
                raise AssertionError(value)
            json.loads(paths[0].read_text(), parse_constant=reject)
            for line in paths[2].read_text().splitlines():
                json.loads(line, parse_constant=reject)
        self.assertEqual(report["metadata"]["capital_budget_usdt_decimal"], "25.75")

    def test_invalid_journal_mode_fails_before_output_creation(self):
        with TemporaryDirectory() as folder, self.assertRaises(ValueError):
            stream(folder, "bad")

    def test_spool_closes_and_original_failure_propagates(self):
        failure = RuntimeError("synthetic output failure")
        observed = []
        original = r2._Journal.__enter__
        def enter(journal):
            observed.append(journal)
            return original(journal)
        with TemporaryDirectory() as folder, patch.object(r2._Journal, "__enter__", enter), \
                patch.object(r2, "_analyze_events", side_effect=failure):
            with self.assertRaises(RuntimeError) as raised:
                stream(folder, "full")
        self.assertIs(raised.exception, failure)
        self.assertTrue(observed[0].spool.closed)

    def test_cli_requires_capital_before_loading_any_evidence(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as raised:
            main(["--input", "missing", "--summary", "missing", "--symbols", SYMBOL,
                  "--output-json", "out.json", "--output-md", "out.md"])
        self.assertEqual(raised.exception.code, 2)

    def test_cli_rejects_all_invalid_capital_values(self):
        for budget in ("0", "-1", "NaN", "Infinity", "bad"):
            with self.subTest(budget=budget), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as raised:
                main(["--input", "missing", "--summary", "missing", "--symbols", SYMBOL,
                      "--capital-budget-usdt", budget, "--output-json", "out.json", "--output-md", "out.md"])
            self.assertEqual(raised.exception.code, 2)

    def test_cli_uses_frozen_loader_and_streaming_modes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            raw, summary, _ = fixtures.capture_files(root, [book(1), trade(2, 10, price=95), book(3, 20)])
            for mode in r2.JOURNAL_MODES:
                out = root / mode
                with redirect_stdout(StringIO()):
                    result = main(["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                                   "--capital-budget-usdt", "30", "--journal-mode", mode,
                                   "--output-json", str(out / "out.json"), "--output-md", str(out / "out.md")])
                self.assertEqual(result, 0)
                report = json.loads((out / "out.json").read_text())
                self.assertEqual(report["metadata"]["capital_budget_usdt_decimal"], "30")
                self.assertTrue(report["capture_validation"]["counts_match"])
                self.assertEqual((out / "out.ledger.jsonl").exists(), mode != "none")

    def test_cli_cannot_overwrite_capture_evidence(self):
        with TemporaryDirectory() as folder:
            raw, summary, _ = fixtures.capture_files(folder, [book(1)])
            before = raw.read_bytes()
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(["--input", str(raw), "--summary", str(summary), "--symbols", SYMBOL,
                      "--capital-budget-usdt", "20", "--output-json", str(raw), "--output-md", str(Path(folder) / "out.md")])
            self.assertEqual(raw.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
