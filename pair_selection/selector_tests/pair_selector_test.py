from dataclasses import replace
import math
import unittest

from pair_selection.selector_files import pair_selector as selector

from pair_selection.selector_files.pair_selector import (
    rank_descending,
    build_selection_result,
    select_pairs,
)

from pair_selection.selector_tests.test_profiles import (
    profile_a,
    profiles,
    config,
)


def test_rank_descending_ties():
    values = {
        "A": 10.0,
        "B": 10.0,
        "C": 5.0,
    }

    ranks = rank_descending(values)

    assert ranks == {
        "A": 1,
        "B": 1,
        "C": 3,
    }


def test_eligible_but_unrankable():
    profile = replace(
        profile_a,
        two_sided_replenishment_ratio=None,
    )

    result = build_selection_result(profile, config)

    assert result.eligible is True
    assert result.rankable is False

    assert "two_sided_replenishment_ratio" in result.missing_ranking_features

    assert result.score is None
    assert result.rank is None


def test_end_to_end_ranking():
    results = select_pairs(profiles, config)

    by_symbol = {result.symbol: result for result in results}

    # A, B e C devono passare gli hard gates
    assert by_symbol["TESTAUSDT"].eligible is True
    assert by_symbol["TESTBUSDT"].eligible is True
    assert by_symbol["TESTCUSDT"].eligible is True

    # D deve essere rejected
    assert by_symbol["TESTDUSDT"].eligible is False
    assert by_symbol["TESTDUSDT"].rankable is False
    assert by_symbol["TESTDUSDT"].score is None
    assert by_symbol["TESTDUSDT"].rank is None

    # With five equally weighted categories and identical markouts, B's better volatility ratio
    # balances A's depth/replenishment advantage: competition ranks 1, 1, 3.
    assert by_symbol["TESTAUSDT"].rank == 1
    assert by_symbol["TESTBUSDT"].rank == 1
    assert by_symbol["TESTCUSDT"].rank == 3

    expected = {
        "TESTAUSDT": {
            "spread": 2 / 3,
            "depth": 1,
            "replenishment": 1,
            "volatility": 2 / 3,
            "post_fill_move": 1,
        },
        "TESTBUSDT": {
            "spread": 1,
            "depth": 2 / 3,
            "replenishment": 2 / 3,
            "volatility": 1,
            "post_fill_move": 1,
        },
        "TESTCUSDT": {
            "spread": 1 / 3,
            "depth": 1 / 3,
            "replenishment": 1 / 3,
            "volatility": 1 / 3,
            "post_fill_move": 1,
        },
    }
    for symbol, categories in expected.items():
        assert set(by_symbol[symbol].category_scores) == set(categories)
        for category, score in categories.items():
            assert math.isclose(by_symbol[symbol].category_scores[category], score)
        assert math.isclose(by_symbol[symbol].score, sum(categories.values()) / 5)
    assert by_symbol["TESTAUSDT"].score == by_symbol["TESTBUSDT"].score
    assert by_symbol["TESTBUSDT"].score > by_symbol["TESTCUSDT"].score


class SelectorTests(unittest.TestCase):
    # Preserve the original tests under both the script and unittest runners.
    def test_existing_competition_ties(self):
        test_rank_descending_ties()

    def test_existing_eligible_but_unrankable(self):
        test_eligible_but_unrankable()

    def test_synthetic_end_to_end_five_categories(self):
        test_end_to_end_ranking()

    def test_single_rankable_pair(self):
        (result,) = select_pairs([profile_a], config)
        self.assertTrue(result.eligible)
        self.assertTrue(result.rankable)
        self.assertEqual(result.rank, 1)
        self.assertEqual(result.score, 1)
        self.assertEqual(
            result.category_scores, dict.fromkeys(selector.RANKING_CATEGORIES, 1)
        )

    def test_every_missing_hard_gate_is_unavailable(self):
        for field in (
            "window_duration",
            "coverage_ratio",
            "spread_mean_bps",
            "spread_persistence_ratio",
            "two_sided_depth_persistence",
            "volatility_to_spread_ratio",
        ):
            with self.subTest(field=field):
                (result,) = select_pairs([replace(profile_a, **{field: None})], config)
                gate = result.gate_results[field]
                self.assertEqual(gate.status, "UNAVAILABLE")
                self.assertIsNone(gate.margin)
                self.assertFalse(result.eligible)
                self.assertFalse(result.rankable)
                self.assertIsNone(result.score)
                self.assertIsNone(result.rank)

    def test_gate_margins_and_boundaries(self):
        for observed, expected_status, expected_margin in (
            (4, "FAIL", -1),
            (5, "PASS", 0),
            (6, "PASS", 1),
        ):
            gate = selector.evaluate_min_gate("minimum", observed, 5)
            self.assertEqual(
                (gate.status, gate.margin, gate.rule),
                (expected_status, expected_margin, "min"),
            )
        for observed, expected_status, expected_margin in (
            (4, "PASS", 1),
            (5, "PASS", 0),
            (6, "FAIL", -1),
        ):
            gate = selector.evaluate_max_gate("maximum", observed, 5)
            self.assertEqual(
                (gate.status, gate.margin, gate.rule),
                (expected_status, expected_margin, "max"),
            )

    def test_rejected_and_unrankable_pairs_do_not_affect_scores(self):
        baseline = select_pairs(profiles[:3], config)
        unrankable = replace(profile_a, symbol="UNRANKED", spread_p25_bps=None)
        extended = select_pairs([profiles[3], unrankable, *profiles[:3]], config)
        self.assertEqual(extended[:3], baseline)
        result = next(r for r in extended if r.symbol == "UNRANKED")
        self.assertTrue(result.eligible)
        self.assertFalse(result.rankable)
        self.assertEqual(result.missing_ranking_features, ("spread_p25_bps",))
        self.assertIsNone(result.score)
        self.assertIsNone(result.rank)

    def test_volatility_is_lower_is_better(self):
        a = replace(profile_a, symbol="A", volatility_to_spread_ratio=0.1)
        b = replace(profile_a, symbol="B", volatility_to_spread_ratio=0.2)
        results = select_pairs([b, a], config)
        self.assertEqual([r.symbol for r in results], ["A", "B"])
        self.assertEqual([r.category_scores["volatility"] for r in results], [1, 0.5])
        self.assertEqual([r.score for r in results], [1, 0.9])
        self.assertEqual([r.rank for r in results], [1, 2])

    def test_volatility_competition_ties(self):
        pairs = [
            replace(profile_a, symbol=name, volatility_to_spread_ratio=ratio)
            for name, ratio in (("C", 0.2), ("B", 0.1), ("A", 0.1))
        ]
        self.assertEqual(
            selector.rank_values(
                {"C": 0.2, "B": 0.1, "A": 0.1}, higher_is_better=False
            ),
            {"A": 1, "B": 1, "C": 3},
        )
        results = select_pairs(pairs, config)
        self.assertEqual([r.rank for r in results], [1, 1, 3])
        for result, expected in zip(results, (1, 1, 1 / 3)):
            self.assertAlmostEqual(result.category_scores["volatility"], expected)

    def test_missing_volatility_respects_required_gate(self):
        (result,) = select_pairs(
            [replace(profile_a, volatility_to_spread_ratio=None)], config
        )
        self.assertEqual(
            result.gate_results["volatility_to_spread_ratio"].status, "UNAVAILABLE"
        )
        self.assertFalse(
            result.eligible
        )  # This gate is mandatory in the actual v1 config.
        self.assertFalse(result.rankable)
        self.assertIn("volatility_to_spread_ratio", result.missing_ranking_features)

    def test_unused_diagnostics_do_not_block_ranking(self):
        diagnostic_fields = (
            "sigma_q50_bps",
            "sigma_q75_bps",
            "sigma_q90_bps",
            "sigma_q95_bps",
            "sigma_q99_bps",
            "heteroskedasticity_ratio",
            "bid_replenishment_ratio",
            "ask_replenishment_ratio",
        )
        # Synthetic already-built profile: retain available aggregate ranking metrics.
        candidate = replace(profile_a, **dict.fromkeys(diagnostic_fields, None))
        (result,) = select_pairs([candidate], config)
        self.assertTrue(result.rankable)
        self.assertEqual(result.missing_ranking_features, ())
        self.assertEqual(len(result.ranking_features), 12)
        self.assertTrue(set(diagnostic_fields).isdisjoint(result.ranking_features))

    def test_ranking_specification_has_exact_membership_and_directions(self):
        self.assertEqual(
            selector.RANKING_CATEGORIES,
            {
                "spread": dict.fromkeys(
                    (
                        "spread_p25_bps",
                        "spread_p50_bps",
                        "spread_p75_bps",
                        "spread_p90_bps",
                    ),
                    "higher",
                ),
                "depth": dict.fromkeys(
                    (
                        "bid_depth_p25",
                        "bid_depth_p50",
                        "ask_depth_p25",
                        "ask_depth_p50",
                    ),
                    "higher",
                ),
                "replenishment": {"two_sided_replenishment_ratio": "higher"},
                "volatility": {"volatility_to_spread_ratio": "lower"},
                "post_fill_move": {
                    "post_fill_move_weaker_median_bps": "higher",
                    "post_fill_move_worst_negative_ratio": "lower",
                },
            },
        )

    def test_order_is_deterministic_including_unranked_results(self):
        candidates = [*profiles, replace(profile_a, symbol="AAAA", spread_p25_bps=None)]
        first = select_pairs(candidates, config)
        self.assertEqual(select_pairs(candidates, config), first)
        self.assertEqual(select_pairs(list(reversed(candidates)), config), first)
        self.assertEqual(
            [r.symbol for r in first],
            ["TESTAUSDT", "TESTBUSDT", "TESTCUSDT", "AAAA", "TESTDUSDT"],
        )

    def test_empty_and_no_rankable_population(self):
        self.assertEqual(select_pairs([], config), [])
        results = select_pairs(
            [profiles[3], replace(profile_a, two_sided_replenishment_ratio=None)],
            config,
        )
        for result in results:
            self.assertFalse(result.rankable)
            self.assertIsNone(result.rank)
            self.assertIsNone(result.score)
            self.assertEqual(result.category_scores, {})

    def test_duplicate_symbol_is_not_silently_overwritten(self):
        for duplicate in (
            profile_a,
            replace(profile_a, window_start=10, window_end=3610),
        ):
            with self.assertRaisesRegex(ValueError, "Duplicate symbol"):
                select_pairs([profile_a, duplicate], config)

    def test_nonfinite_observations_cannot_pass_or_rank(self):
        for value in (math.nan, math.inf, -math.inf):
            result = build_selection_result(
                replace(profile_a, spread_mean_bps=value), config
            )
            self.assertEqual(
                result.gate_results["spread_mean_bps"].status, "UNAVAILABLE"
            )
            self.assertFalse(result.eligible)
            result = build_selection_result(
                replace(profile_a, spread_p25_bps=value), config
            )
            self.assertTrue(result.eligible)
            self.assertFalse(result.rankable)
            self.assertIn("spread_p25_bps", result.missing_ranking_features)
            with self.assertRaises(ValueError):
                rank_descending({"A": value})

    def test_invalid_configuration(self):
        invalid = {
            "min_window_duration": [0, -1, math.nan, math.inf, None, True],
            "min_coverage_ratio": [-0.1, 1.1, math.nan, math.inf],
            "min_spread_mean_bps": [-1, math.nan, math.inf],
            "min_spread_persistence_ratio": [-0.1, 1.1, math.nan, math.inf],
            "min_two_sided_depth_persistence": [-0.1, 1.1, math.nan, math.inf],
            "max_volatility_to_spread_ratio": [-1, math.nan, math.inf],
        }
        for name, values in invalid.items():
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaisesRegex(
                    ValueError, name
                ):
                    replace(config, **{name: value})
        for boundary in (0, 1):
            replace(
                config,
                min_coverage_ratio=boundary,
                min_spread_persistence_ratio=boundary,
                min_two_sided_depth_persistence=boundary,
                max_volatility_to_spread_ratio=0,
                min_spread_mean_bps=0,
            )

    def test_safe_ratio_and_weaker_side(self):
        for numerator, denominator in (
            (None, 1),
            (1, None),
            (1, 0),
            (1, -1),
            (math.nan, 1),
            (1, math.inf),
        ):
            self.assertIsNone(selector.safe_ratio(numerator, denominator))
        self.assertEqual(selector.safe_ratio(2, 4), 0.5)
        self.assertEqual(selector.two_sided_min(0.9, 0.7), 0.7)
        self.assertIsNone(selector.two_sided_min(None, 0.7))
        self.assertIsNone(selector.two_sided_min(0.7, math.nan))

    def test_invalid_gate_threshold(self):
        for evaluate in (selector.evaluate_min_gate, selector.evaluate_max_gate):
            with self.assertRaisesRegex(ValueError, "threshold"):
                evaluate("test", 1, math.nan)

    def test_stale_scores_are_cleared_when_unrankable(self):
        result = build_selection_result(replace(profile_a, spread_p25_bps=None), config)
        stale = replace(result, category_scores={"spread": 1}, score=1, rank=1)
        (cleaned,) = selector.rank_selection_results([stale])
        self.assertEqual(cleaned.category_scores, {})
        self.assertIsNone(cleaned.score)
        self.assertIsNone(cleaned.rank)

    def test_rejected_result_cannot_claim_rankable(self):
        result = build_selection_result(profiles[3], config)
        with self.assertRaisesRegex(ValueError, "rankable while rejected"):
            selector.rank_selection_results([replace(result, rankable=True)])

    def test_markout_sample_gate_and_missing_horizon(self):
        for markouts, expected_status in (
            (None, "UNAVAILABLE"),
            ({"BID": {1.0: None}, "ASK": {1.0: None}}, "UNAVAILABLE"),
            (
                {"BID": {5.0: {"count": 100}}, "ASK": {5.0: {"count": 100}}},
                "UNAVAILABLE",
            ),
            (
                {
                    side: {
                        1.0: {
                            "count": 2,
                            "median_markout_bps": 100,
                            "negative_ratio": 0,
                        }
                    }
                    for side in ("BID", "ASK")
                },
                "FAIL",
            ),
        ):
            with self.subTest(markouts=markouts):
                candidate = replace(profile_a, post_fill_move_profile=markouts)
                (result,) = select_pairs([candidate], config)
                self.assertEqual(
                    result.gate_results["post_fill_move_sample_count"].status, expected_status
                )
                self.assertFalse(result.eligible)
                self.assertFalse(result.rankable)
                self.assertIsNone(result.score)
                self.assertIsNone(result.rank)

    def test_markout_weaker_side_and_ranking_directions(self):
        def markouts(bid_median, ask_median, bid_negative, ask_negative):
            return {
                "BID": {
                    1.0: {
                        "count": 3,
                        "median_markout_bps": bid_median,
                        "negative_ratio": bid_negative,
                    }
                },
                "ASK": {
                    1.0: {
                        "count": 5,
                        "median_markout_bps": ask_median,
                        "negative_ratio": ask_negative,
                    }
                },
            }

        better = replace(profile_a, symbol="A", post_fill_move_profile=markouts(2, 1, 0, 0.1))
        worse = replace(profile_a, symbol="B", post_fill_move_profile=markouts(2, -1, 0, 0.5))
        self.assertEqual(
            selector.build_post_fill_move_fields(better, 1),
            {
                "post_fill_move_min_sample_count": 3,
                "post_fill_move_weaker_median_bps": 1,
                "post_fill_move_worst_negative_ratio": 0.1,
            },
        )
        results = select_pairs([worse, better], config)
        self.assertEqual([r.symbol for r in results], ["A", "B"])
        self.assertEqual([r.category_scores["post_fill_move"] for r in results], [1, 0.5])
        self.assertEqual([r.score for r in results], [1, 0.9])

    def test_selector_uses_post_fill_profile_instead_of_gross_markout(self):
        gross_profile = {
        "BID": {1.0: {"count": 3, "median_markout_bps": 8.0, "negative_ratio": 0.0}},
        "ASK": {1.0: {"count": 4, "median_markout_bps": 7.0, "negative_ratio": 0.0}},
    }

        post_fill_profile = {
        "BID": {1.0: {"count": 3, "median_markout_bps": -2.0, "negative_ratio": 1.0}},
        "ASK": {1.0: {"count": 4, "median_markout_bps": -1.0, "negative_ratio": 0.75}},
    }
        candidate = replace(
        profile_a,
        markout_profile=gross_profile,
        post_fill_move_profile=post_fill_profile,
    )

        fields = selector.build_post_fill_move_fields(candidate, 1.0)

        self.assertEqual(fields["post_fill_move_min_sample_count"], 3)
        self.assertEqual(fields["post_fill_move_weaker_median_bps"], -2.0)
        self.assertEqual(fields["post_fill_move_worst_negative_ratio"], 1.0)

if __name__ == "__main__":
    unittest.main(verbosity=2)