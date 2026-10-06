"""Offline causal/lifecycle contracts, independent of Paper or live market data."""

from collections import Counter
from decimal import Decimal, localcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pair_selection.selector_files.pair_metrics_updated import markout_curve
from replay.replay_files.raw_market_models import (
    RawRecordType, ReceiveTiming, SessionEnd, TradeData, raw_market_record_to_dict,
)
from replay.replay_files.validated_market_models import (
    ValidatedBookData, ValidatedRawMarketRecord, ValidatedSessionStart,
)
from research.analyze_quote_distance_fill_proxy import main
from research.research_files.quote_distance_fill_proxy import (
    AnalyzerConfig, CaptureEvent, analyze_events, load_capture, placement_relation,
    quote_price, validate_summary, write_outputs,
)

SYMBOL = "TEST/USDT"


def book(index, time=0, bid=99.0, ask=101.0):
    return CaptureEvent(index, "MARKET_BOOK", SYMBOL, time, (time + 1) * 1_000_000,
                        time, 1, lineage=1, transport=1, bid=bid, ask=ask)


def trade(index, time=100, side="SELL", price=99.99, quantity=1, trade_id=None):
    return CaptureEvent(index, "MARKET_TRADE", SYMBOL, time, (time + 1) * 1_000_000,
                        time, 1, side=side, price=price, quantity=quantity, trade_id=trade_id)


def run(events, config=None):
    return analyze_events(events, config or AnalyzerConfig((SYMBOL,)), {}, {"session_id": "test"})


def scenario(report, distance=1, delay=500, mode="CONTINUOUS"):
    return next(s for s in report["stateful_queue_free_proxy"]["scenarios"]
                if s["distance_bps"] == distance and s["rearm_delay_ms"] == delay and s["tick_mode"] == mode)


def fills(ledger, side="BID", distance=1, delay=500, mode="CONTINUOUS"):
    return [f for f in ledger if f["side"] == side and f["distance_bps"] == distance
            and f["rearm_delay_ms"] == delay and f["tick_mode"] == mode]


def summary(counts=None):
    return {"format": "MEXC_VALIDATED_CAPTURE_V1", "schema_version": 2, "status": "COMPLETE",
            "error": None, "session_id": "test", "symbols": [SYMBOL], "record_truncated": False,
            "book_policy": "FAIL_STOP", "transport_policy": "FAIL_STOP",
            "recorder_health": {"dropped_event_count": 0, "rejected_event_count": 0,
                                "writer_failure": None, "complete": True},
            "final_states": {SYMBOL: {"state": "ACTIVE", "book_lineage_id": 1, "transport_generation": 1}},
            "recovery_attempts": {"TRANSPORT": 0}, "breaker_trips": {"TRANSPORT": 0},
            "blocked_invalid_records": 0, "record_counts": counts or {kind.value: 0 for kind in RawRecordType}}


def capture_files(folder, events):
    start = ValidatedSessionStart(symbols=(SYMBOL,), started_wall_clock_ms=0, queue_capacity=100,
                                  python_version="test", ccxt_source_sha256="0" * 64)
    records = [raw_market_record_to_dict(ValidatedRawMarketRecord(
        record_type=RawRecordType.SESSION_START,
        session_id="test", payload=start))]
    # Canonical serializers create fixtures; mutations below exercise rejection only.
    for event in events:
        kind = RawRecordType(event.kind)
        payload = (ValidatedBookData(bids=((event.bid, 1.0),), asks=((event.ask, 1.0),), nonce=event.file_index,
                                    book_lineage_id=1, transport_generation=1,
                                    recorded_bid_touch=event.bid, recorded_ask_touch=event.ask)
                   if event.kind == "MARKET_BOOK" else TradeData(event.side.lower(), event.price, event.quantity, event.trade_id))
        timing = ReceiveTiming(event.exchange_ms, event.wall_ms, event.monotonic_ns, event.monotonic_ns)
        records.append(raw_market_record_to_dict(ValidatedRawMarketRecord(kind, "test", payload, SYMBOL, 1, timing)))
    counts = Counter({kind.value: 0 for kind in RawRecordType})
    counts.update(r["record_type"] for r in records)
    end = SessionEnd(10000, 0, counts["MARKET_BOOK"], counts["MARKET_TRADE"], 0, 0,
                     0, 0, 0, 0, None, True, "DURATION_REACHED", ())
    records.append(raw_market_record_to_dict(ValidatedRawMarketRecord(RawRecordType.SESSION_END, "test", end)))
    counts["SESSION_END"] += 1
    raw_path, summary_path = Path(folder) / "capture.jsonl", Path(folder) / "summary.json"
    raw_path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    summary_path.write_text(json.dumps(summary(dict(counts))), encoding="utf-8")
    return raw_path, summary_path, records


class QuoteDistanceFillProxyTests(unittest.TestCase):
    def test_sell_inside_spread_does_not_reach_bid_quote(self):
        _, ledger = run([book(1), trade(2, price=100)])
        self.assertEqual(ledger, [])

    def test_buy_inside_spread_does_not_reach_ask_quote(self):
        _, ledger = run([book(1), trade(2, side="BUY", price=100)])
        self.assertEqual(ledger, [])

    def test_sell_exactly_at_bid_qualifies(self):
        _, ledger = run([book(1), trade(2)])
        self.assertEqual(len(fills(ledger)), 1)

    def test_buy_exactly_at_ask_qualifies(self):
        _, ledger = run([book(1), trade(2, side="BUY", price=100.01)])
        self.assertEqual(len(fills(ledger, "ASK")), 1)

    def test_trade_through_quote_fills_at_quote_not_print(self):
        _, ledger = run([book(1), trade(2, price=90)])
        fill = fills(ledger)[0]
        self.assertEqual(fill["simulated_fill_price"], 99.99)
        self.assertEqual(fill["trade_price"], 90)
        self.assertAlmostEqual(fill["simulated_filled_notional"], 10)

    def test_opposite_trade_never_fills_other_side(self):
        _, ledger = run([book(1), trade(2, side="BUY", price=90)])
        self.assertEqual(fills(ledger), [])

    def test_partial_reduces_remaining_without_starting_cooldown(self):
        report, ledger = run([book(1), trade(2, quantity=.025), trade(3, time=101, quantity=.025)])
        selected = fills(ledger)
        self.assertEqual(len(selected), 2)
        self.assertTrue(all(f["partial_or_complete"] == "PARTIAL" for f in selected))
        self.assertAlmostEqual(selected[-1]["remaining_base_quantity_after_fill"], 10 / 99.99 - .05)
        self.assertEqual(scenario(report)["sides"]["BID"]["end_state"], "ACTIVE")

    def test_many_partial_trades_cannot_overfill_order(self):
        report, ledger = run([book(1)] + [trade(i + 2, time=100 + i, quantity=.04) for i in range(10)])
        selected = fills(ledger)
        self.assertEqual(len(selected), 3)
        self.assertAlmostEqual(sum(f["simulated_filled_notional"] for f in selected), 10)
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["complete_orders"], 1)

    def test_full_fill_starts_cooldown_and_ignores_following_trade(self):
        report, ledger = run([book(1), trade(2), trade(3, time=200)])
        self.assertEqual(len(fills(ledger)), 1)
        state = scenario(report)["sides"]["BID"]
        self.assertEqual(state["end_state"], "COOLDOWN")
        self.assertEqual(state["ALL"]["ignored_during_cooldown_count"], 1)

    def test_first_book_after_expiry_rearms_new_order(self):
        _, ledger = run([book(1), trade(2), book(3, 599), trade(4, 600),
                         book(5, 601, bid=109, ask=111), book(6, 602), trade(7, 603, price=90)])
        selected = fills(ledger)
        self.assertEqual([f["quote_placed_file_index"] for f in selected], [1, 5])
        self.assertNotEqual(selected[0]["order_id"], selected[1]["order_id"])
        self.assertAlmostEqual(selected[1]["simulated_filled_notional"], 10)
        self.assertNotEqual(selected[0]["target_base_quantity"], selected[1]["target_base_quantity"])
        self.assertAlmostEqual(selected[1]["quote_price"], 109.989)

    def test_bid_and_ask_cooldowns_are_independent(self):
        _, ledger = run([book(1), trade(2), trade(3, 200, "BUY", 100.01), trade(4, 300, "BUY", 100.01)])
        self.assertEqual(len(fills(ledger)), 1)
        self.assertEqual(len(fills(ledger, "ASK")), 1)

    def test_zero_rearm_requires_book_and_never_reuses_oversized_trade(self):
        _, ledger = run([book(1), trade(2, quantity=100), trade(3, 100), book(4, 100), trade(5, 100)])
        selected = fills(ledger, delay=0)
        self.assertEqual([f["trade_file_index"] for f in selected], [2, 5])
        self.assertEqual([f["quote_placed_file_index"] for f in selected], [1, 4])
        self.assertAlmostEqual(sum(f["simulated_filled_notional"] for f in selected), 20)

    def test_unbatched_rearm_grid_produces_distinct_deterministic_histories(self):
        events = [book(1), trade(2, 1)]
        for time in (100, 300, 600, 1100, 2100):
            events.extend([book(len(events) + 1, time), trade(len(events) + 2, time + 1)])
        report, ledger = run(events)
        histories = [tuple(f["quote_placed_file_index"] for f in fills(ledger, delay=d)) for d in (0, 250, 500, 1000, 2000)]
        self.assertEqual(len(set(histories)), 5)
        self.assertEqual((report, ledger), run(events))

    def test_no_lookahead_initial_book(self):
        report, ledger = run([trade(1), book(2, 100)])
        self.assertEqual(ledger, [])
        self.assertEqual(report["original_fill_proxy_audit"][SYMBOL]["SELL"]["classifications"], {"NO_CAUSAL_VALID_BOOK": 1})

    def test_causal_pre_fill_mid_can_change_without_repricing_order(self):
        _, ledger = run([book(1), book(2, 50, 89, 91), trade(3, price=90)])
        fill = fills(ledger)[0]
        self.assertEqual(fill["quote_price"], 99.99)
        self.assertEqual(fill["pre_fill_mid"], 90)
        self.assertLess(fill["entry_edge_bps"], 0)
        self.assertGreater(fill["placement_entry_edge_bps"], 0)

    def test_missing_future_mid_is_null_not_zero(self):
        _, ledger = run([book(1), trade(2)])
        fill = fills(ledger)[0]
        for key in ("markout_1s_bps", "markout_5s_bps", "post_fill_move_1s_bps", "post_fill_move_5s_bps"):
            self.assertIsNone(fill[key])

    def test_markouts_reuse_existing_semantics_and_max_lag(self):
        _, ledger = run([book(1), trade(2), book(3, 1100, 100, 102), book(4, 5351, 101, 103)])
        fill = fills(ledger)[0]
        expected = markout_curve(.1, 99.99, "BID", [(1.1, 101), (5.351, 102)], (1, 5), .25)
        self.assertEqual(fill["markout_1s_bps"], expected[1])
        self.assertIsNone(fill["markout_5s_bps"])
        self.assertAlmostEqual(fill["post_fill_move_1s_bps"], fill["markout_1s_bps"] - fill["entry_edge_bps"])

    def test_ask_favorable_markout_is_positive(self):
        _, ledger = run([book(1), trade(2, side="BUY", price=100.01), book(3, 1100, 98, 100)])
        self.assertGreater(fills(ledger, "ASK")[0]["markout_1s_bps"], 0)

    def test_original_audit_distinguishes_inside_touch_and_opposite(self):
        events = [book(1), trade(2, price=100), trade(3, price=99), trade(4, price=101),
                  trade(5, side="BUY", price=100), trade(6, side="BUY", price=101), trade(7, side="BUY", price=99)]
        report, _ = run(events)
        groups = report["original_fill_proxy_audit"][SYMBOL]
        self.assertEqual(groups["SELL"]["classifications"], {"INSIDE_SPREAD": 1, "OPPOSITE_OR_ANOMALOUS": 1, "TOUCH_OR_THROUGH_BID": 1})
        self.assertEqual(groups["BUY"]["classifications"], {"INSIDE_SPREAD": 1, "OPPOSITE_OR_ANOMALOUS": 1, "TOUCH_OR_THROUGH_ASK": 1})

    def test_ledger_reconciles_per_order_and_scenario(self):
        report, ledger = run([book(1), trade(2, quantity=.04), trade(3, quantity=.08), book(4, 700), trade(5, 800, quantity=.05)])
        selected = fills(ledger)
        for order_id in set(f["order_id"] for f in selected):
            group = [f for f in selected if f["order_id"] == order_id]
            with localcontext() as context:
                context.prec = 50
                actual = sum((Decimal(f["filled_base_quantity_decimal"]) for f in group), Decimal(0))
                target = Decimal(group[0]["target_base_quantity_decimal"])
                self.assertLessEqual(actual, target)
                self.assertEqual(actual + Decimal(group[-1]["remaining_base_quantity_after_fill_decimal"]), target)
            self.assertAlmostEqual(sum(f["filled_base_quantity"] for f in group) + group[-1]["remaining_base_quantity_after_fill"], group[0]["target_base_quantity"])
        metrics = scenario(report)["sides"]["BID"]["ALL"]
        self.assertAlmostEqual(metrics["total_filled_base"], sum(f["filled_base_quantity"] for f in selected))
        self.assertAlmostEqual(metrics["total_simulated_filled_notional"], sum(f["simulated_filled_notional"] for f in selected))

    def test_same_timestamp_rearm_must_follow_full_fill_file_index(self):
        _, ledger = run([book(1), book(2, 100), trade(3, 100), trade(4, 100), book(5, 100), trade(6, 100)])
        self.assertEqual([f["quote_placed_file_index"] for f in fills(ledger, delay=0)], [1, 5])

    def test_same_timestamp_trades_keep_file_order_and_unique_ids(self):
        events = [book(1), trade(2, quantity=.04, trade_id="a"), trade(3, quantity=.04, trade_id="b"), trade(4, quantity=.04, trade_id="c")]
        report, ledger = run(events)
        self.assertEqual([f["public_trade_id"] for f in fills(ledger)], ["a", "b", "c"])
        self.assertEqual((report, ledger), run(events))
        self.assertEqual([f["trade_file_index"] for f in ledger], sorted(f["trade_file_index"] for f in ledger))

    def test_placement_relation_both_sides_at_touch_boundary(self):
        reference = book(1, bid=99.99, ask=100.01)
        self.assertEqual(placement_relation(Decimal("99.99"), reference, "BID"), "AT_OR_BEHIND_TOUCH")
        self.assertEqual(placement_relation(Decimal("100.01"), reference, "ASK"), "AT_OR_BEHIND_TOUCH")
        self.assertEqual(placement_relation(Decimal("100"), reference, "BID"), "INSIDE_SPREAD")
        self.assertEqual(placement_relation(Decimal("100"), reference, "ASK"), "INSIDE_SPREAD")

    def test_supplied_ticks_round_outward_and_results_stay_separate(self):
        config = AnalyzerConfig((SYMBOL,), tick_sizes=((SYMBOL, Decimal(".1")),))
        report, ledger = run([book(1, bid=99.95, ask=100.05), trade(2, price=99.9), trade(3, side="BUY", price=100.1)], config)
        self.assertEqual(fills(ledger, mode="USER_SUPPLIED")[0]["quote_price"], 99.9)
        self.assertEqual(fills(ledger, "ASK", mode="USER_SUPPLIED")[0]["quote_price"], 100.1)
        self.assertEqual(fills(ledger, mode="USER_SUPPLIED")[0]["placement_relation"], "AT_OR_BEHIND_TOUCH")
        self.assertEqual(fills(ledger)[0]["placement_relation"], "INSIDE_SPREAD")
        self.assertEqual(len(report["stateful_queue_free_proxy"]["scenarios"]), 40)

    def test_without_supplied_ticks_prices_remain_continuous(self):
        report, ledger = run([book(1), trade(2)])
        self.assertEqual(report["configuration"]["tick_sizes"], {})
        self.assertEqual(report["configuration"]["tick_modes"], ["CONTINUOUS"])
        self.assertEqual(fills(ledger)[0]["quote_price"], 99.99)

    def test_one_sidedness_diagnostic_sign_on_both_sides(self):
        for side, price, sign in (("SELL", 99, 1), ("BUY", 101, -1)):
            with self.subTest(side=side):
                report, _ = run([book(1), trade(2, side=side, price=price)])
                net = scenario(report)["net_filled_base_bid_minus_ask"]
                self.assertGreater(sign * net["base_quantity"], 0)
                self.assertGreater(sign * net["signed_filled_notional"], 0)
                self.assertIn("DIAGNOSTIC_ONLY", net["label"])

    def test_upper_bound_is_causal_flow_not_filled_notional(self):
        report, _ = run([trade(1), book(2, 100), trade(3, 200, price=99), book(4, 300, 199, 201)])
        upper = report["crossing_opportunity_upper_bound"][0]
        self.assertEqual(upper["sides"]["BID"]["crossing_trade_count"], 1)
        self.assertEqual(upper["sides"]["BID"]["no_prior_book_count"], 1)
        self.assertEqual(upper["sides"]["BID"]["total_trade_notional"], 99)
        self.assertNotIn("filled", json.dumps(upper))

    def test_batched_histories_flag_identical_rearm_pairs(self):
        report, _ = run([book(1), trade(2), book(3, 700), trade(4, 800)])
        pairs = report["stateful_queue_free_proxy"]["identical_rearm_scenario_pairs"]
        self.assertTrue(any(p["distance_bps"] == 1 and p["delays_ms"] == [0, 250] for p in pairs))

    def test_distribution_cadence_and_time_weighted_spread(self):
        report, _ = run([book(1), trade(2), trade(3), trade(4, 600), book(5, 1000)])
        cadence = report["trade_arrival_cadence"][SYMBOL]
        self.assertEqual(cadence["distinct_local_receive_timestamp_batches"], 2)
        self.assertEqual(cadence["trades_per_batch"]["mean"], 1.5)
        self.assertEqual(cadence["inter_batch_interval_ms"]["p50"], 500)
        self.assertAlmostEqual(report["trade_location_distribution"][SYMBOL]["time_weighted_quoted_spread_bps"]["p50"], 200)

    def test_completion_tolerance_does_not_invent_residual_fill(self):
        target = 10 / 99.99
        report, ledger = run([book(1), trade(2, quantity=target * (1 - 5e-10)), trade(3, 101, quantity=1e-12)])
        selected = fills(ledger)
        self.assertEqual(len(selected), 1)
        self.assertGreater(selected[0]["remaining_base_quantity_after_fill"], 0)
        self.assertLess(selected[0]["simulated_filled_notional"], 10)
        self.assertGreater(scenario(report)["sides"]["BID"]["ALL"]["completion_tolerance_unfilled_base"], 0)

    def test_residual_above_tolerance_stays_partial(self):
        _, ledger = run([book(1), trade(2, quantity=10 / 99.99 * (1 - 2e-9))])
        self.assertEqual(fills(ledger)[0]["partial_or_complete"], "PARTIAL")

    def test_tiny_target_uses_relative_not_absolute_completion_tolerance(self):
        config = AnalyzerConfig((SYMBOL,), order_notional=1e-20)
        report, ledger = run([book(1), trade(2, quantity=1e-20 / 99.99 / 2)], config)
        self.assertEqual(fills(ledger)[0]["partial_or_complete"], "PARTIAL")
        self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["complete_orders"], 0)

    def test_health_failure_is_fail_closed(self):
        for key, value in (("status", "INCOMPLETE"), ("error", "failure"), ("record_truncated", True), ("schema_version", 1)):
            with self.subTest(key=key):
                evidence = summary(); evidence[key] = value
                with self.assertRaises(ValueError):
                    validate_summary(evidence, (SYMBOL,))
        for key, value in (("dropped_event_count", 1), ("rejected_event_count", 1), ("writer_failure", "error")):
            with self.subTest(key=key):
                evidence = summary(); evidence["recorder_health"][key] = value
                with self.assertRaises(ValueError):
                    validate_summary(evidence, (SYMBOL,))

    def test_canonical_capture_counts_and_hashes(self):
        with TemporaryDirectory() as folder:
            raw, evidence, _ = capture_files(folder, [book(1), trade(2)])
            events, validation, metadata = load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))
            self.assertEqual(len(events), 2)
            self.assertTrue(validation["counts_match"])
            self.assertEqual(len(metadata["raw_sha256"]), 64)
            self.assertEqual(len(metadata["summary_sha256"]), 64)

    def test_invalid_books_are_counted_and_never_used(self):
        for mutation, reason in (({"book_validity": "STALE"}, "NON_ACTIVE"),
                                 ({"recorded_ask_touch": 98}, "CROSSED_OR_LOCKED"),
                                 ({"recorded_bid_touch": None}, "MISSING_OR_INVALID_TOUCH")):
            with self.subTest(reason=reason), TemporaryDirectory() as folder:
                raw, evidence, records = capture_files(folder, [book(1), trade(2)])
                records[1]["payload"].update(mutation)
                raw.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
                events, validation, metadata = load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))
                report, ledger = analyze_events(events, AnalyzerConfig((SYMBOL,)), validation, metadata)
                self.assertEqual(ledger, [])
                self.assertEqual(validation["invalid_book_counts"][f"{SYMBOL}:{reason}"], 1)
                self.assertEqual(report["original_fill_proxy_audit"][SYMBOL]["SELL"]["classifications"], {"NO_CAUSAL_VALID_BOOK": 1})

    def test_invalid_book_cannot_rearm_or_supply_pre_fill_mid(self):
        with TemporaryDirectory() as folder:
            raw, evidence, records = capture_files(folder, [book(1), trade(2), book(3, 700), trade(4, 800),
                                                           book(5, 900), trade(6, 1000)])
            records[3]["payload"]["recorded_bid_touch"] = None
            raw.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
            events, validation, metadata = load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))
            report, ledger = analyze_events(events, AnalyzerConfig((SYMBOL,)), validation, metadata)
            self.assertEqual([f["quote_placed_file_index"] for f in fills(ledger)], [2, 6])
            self.assertEqual(scenario(report)["sides"]["BID"]["ALL"]["ignored_during_cooldown_count"], 1)
            self.assertEqual(report["original_fill_proxy_audit"][SYMBOL]["SELL"]["classifications"]["NO_CAUSAL_VALID_BOOK"], 1)

    def test_lineage_and_generation_mismatches_are_reported(self):
        for field in ("book_lineage_id", "transport_generation"):
            with self.subTest(field=field), TemporaryDirectory() as folder:
                raw, evidence, records = capture_files(folder, [book(1), trade(2)])
                records[1]["payload"][field] = 2
                raw.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
                events, validation, metadata = load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))
                report, ledger = analyze_events(events, AnalyzerConfig((SYMBOL,)), validation, metadata)
                self.assertEqual(ledger, [])
                self.assertEqual(validation["invalid_book_counts"][f"{SYMBOL}:LINEAGE_GENERATION_MISMATCH"], 1)
                self.assertEqual(report["original_fill_proxy_audit"][SYMBOL]["SELL"]["classifications"], {"LINEAGE_GENERATION_MISMATCH": 1})

    def test_bid_and_ask_metric_relations_reconcile_to_all(self):
        report, _ = run([book(1), trade(2), trade(3, side="BUY", price=101), book(4, 700, 99.99, 100.01),
                        trade(5, 800), trade(6, 800, side="BUY", price=101)])
        s = scenario(report)
        for side in ("BID", "ASK"):
            groups = s["sides"][side]
            for field in ("orders_placed", "complete_orders", "total_simulated_filled_notional", "total_filled_base"):
                self.assertAlmostEqual(groups["ALL"][field], groups["INSIDE_SPREAD"][field] + groups["AT_OR_BEHIND_TOUCH"][field])
            self.assertGreater(groups["INSIDE_SPREAD"]["complete_orders"], 0)
            self.assertGreater(groups["AT_OR_BEHIND_TOUCH"]["complete_orders"], 0)

    def test_resting_order_can_fill_without_new_pre_trade_book(self):
        invalid = CaptureEvent(2, "INVALID_BOOK", SYMBOL, 50, 51_000_000, 50, 1, invalid_reason="MISSING_OR_INVALID_TOUCH")
        _, ledger = run([book(1), invalid, trade(3)])
        fill = fills(ledger)[0]
        self.assertIsNone(fill["pre_fill_mid"])
        self.assertIsNone(fill["entry_edge_bps"])
        self.assertEqual(fill["simulated_fill_price"], 99.99)

    def test_recovery_and_inactive_final_state_fail_closed(self):
        for key in ("recovery_attempts", "breaker_trips"):
            evidence = summary(); evidence[key]["TRANSPORT"] = 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_summary(evidence, (SYMBOL,))
        evidence = summary(); evidence["final_states"][SYMBOL]["state"] = "STALE"
        with self.assertRaises(ValueError):
            validate_summary(evidence, (SYMBOL,))

    def test_analysis_is_independent_of_callers_decimal_context(self):
        from decimal import ROUND_UP
        events = [book(1), trade(2, quantity=.04), trade(3, quantity=.08)]
        expected = run(events)
        with localcontext() as context:
            context.prec = 6
            context.rounding = ROUND_UP
            self.assertEqual(run(events), expected)

    def test_raw_summary_count_mismatch_rejected(self):
        with TemporaryDirectory() as folder:
            raw, evidence, _ = capture_files(folder, [book(1)])
            value = json.loads(evidence.read_text()); value["record_counts"]["MARKET_BOOK"] += 1
            evidence.write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))

    def test_receive_clock_regression_rejected_instead_of_sorting(self):
        with TemporaryDirectory() as folder:
            raw, evidence, _ = capture_files(folder, [book(1, 200), trade(2, 100)])
            with self.assertRaisesRegex(ValueError, "receive clock regressed"):
                load_capture(raw, evidence, AnalyzerConfig((SYMBOL,)))

    def test_fixed_grids_cannot_be_optimized_via_cli(self):
        with self.assertRaises(ValueError):
            AnalyzerConfig((SYMBOL,), distances_bps=(2,))
        with self.assertRaises(ValueError):
            AnalyzerConfig((SYMBOL,), rearm_delays_ms=(100,))

    def test_invalid_config_and_ticks_fail_explicitly(self):
        for notional in (0, -1, float("nan"), float("inf"), True):
            with self.subTest(notional=notional), self.assertRaises(ValueError):
                AnalyzerConfig((SYMBOL,), order_notional=notional)
        for tick in (Decimal(0), Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(tick=tick), self.assertRaises(ValueError):
                AnalyzerConfig((SYMBOL,), tick_sizes=((SYMBOL, tick),))
        with self.assertRaises(ValueError):
            quote_price(1, 1, "BID", Decimal(2))

    def test_stable_strict_json_and_ledger_reference(self):
        report, ledger = run([book(1), trade(2)])
        with TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("out.json", "out.md", "out.ledger.jsonl")]
            write_outputs(report, ledger, *paths)
            first = [p.read_bytes() for p in paths]
            write_outputs(report, ledger, *paths)
            self.assertEqual(first, [p.read_bytes() for p in paths])
            result = json.loads(paths[0].read_text())
            self.assertEqual(result["ledger"]["row_count"], len(ledger))
            self.assertNotIn("fills", result)
            self.assertNotIn("NaN", paths[0].read_text())
            self.assertNotIn("Infinity", paths[2].read_text())

    def test_output_nonfinite_value_is_rejected(self):
        report, ledger = run([book(1), trade(2)])
        ledger[0]["quote_price"] = float("nan")
        with TemporaryDirectory() as folder, self.assertRaises(ValueError):
            write_outputs(report, ledger, Path(folder) / "out.json", Path(folder) / "out.md", Path(folder) / "out.jsonl")

    def test_cli_is_offline_and_defaults_to_sibling_ledger(self):
        with TemporaryDirectory() as folder:
            raw, evidence, _ = capture_files(folder, [book(1), trade(2)])
            output = Path(folder) / "out.json"
            self.assertEqual(main(["--input", str(raw), "--summary", str(evidence), "--symbols", SYMBOL,
                                   "--output-json", str(output), "--output-md", str(Path(folder) / "out.md")]), 0)
            self.assertTrue(output.with_suffix(".ledger.jsonl").exists())

    def test_cli_cannot_overwrite_evidence(self):
        with TemporaryDirectory() as folder:
            raw, evidence, _ = capture_files(folder, [book(1)])
            before = raw.read_bytes()
            with self.assertRaises(SystemExit):
                main(["--input", str(raw), "--summary", str(evidence), "--symbols", SYMBOL,
                      "--output-json", str(raw), "--output-md", str(Path(folder) / "out.md")])
            self.assertEqual(raw.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
