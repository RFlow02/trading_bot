from dataclasses import replace
from pair_selection.selector_files.pair_selector import (
    SelectorConfig,
    build_pair_profile,
)
import math
import unittest

config = SelectorConfig(
    min_window_duration=3600.0,
    min_coverage_ratio=0.90,
    min_spread_mean_bps=5.0,
    min_spread_persistence_ratio=0.75,
    min_two_sided_depth_persistence=0.80,
    max_volatility_to_spread_ratio=0.60,
    markout_horizon_seconds=1.0,
    min_markout_samples_per_side=3,
)


times = [
    0.0,
    600.0,
    1200.0,
    1800.0,
    2400.0,
    3000.0,
    3600.0,
]


# ============================================================
# PROFILE A
# Buona depth e replenishment, spread buono
# ============================================================

spread_samples_a = list(
    zip(
        times,
        [8.0, 7.0, 9.0, 8.0, 7.0, 8.0, 9.0],
    )
)

bid_depth_samples_a = list(
    zip(
        times,
        [1000.0, 900.0, 1100.0, 950.0, 1050.0, 900.0, 1000.0],
    )
)

ask_depth_samples_a = list(
    zip(
        times,
        [900.0, 850.0, 1000.0, 900.0, 950.0, 850.0, 950.0],
    )
)

profile_a = build_pair_profile(
    symbol="TESTAUSDT",
    window_start=0.0,
    window_end=3600.0,
    spread_samples=spread_samples_a,
    bid_depth_samples=bid_depth_samples_a,
    ask_depth_samples=ask_depth_samples_a,
    returns=[0.5, -0.4, 0.3, -0.2, 0.4, -0.3],
    volatilities=[1.0, 1.2, 1.1, 1.3, 1.0],
    spread_threshold_bps=5.0,
    order_notional=20.0,
    max_depth_participation_ratio=0.05,
    volatility_thresholds_bps=[2.0, 5.0, 10.0],
    volatility_horizon_seconds=5.0,
    volatility_window_size=3,
    max_gap_seconds=600.0,
)

# ============================================================
# PROFILE B
# Spread migliore, depth più debole
# ============================================================

spread_samples_b = list(
    zip(
        times,
        [11.0, 10.0, 12.0, 11.0, 10.0, 12.0, 11.0],
    )
)

bid_depth_samples_b = list(
    zip(
        times,
        [650.0, 500.0, 620.0, 480.0, 600.0, 520.0, 610.0],
    )
)

ask_depth_samples_b = list(
    zip(
        times,
        [600.0, 470.0, 560.0, 450.0, 580.0, 500.0, 590.0],
    )
)

profile_b = build_pair_profile(
    symbol="TESTBUSDT",
    window_start=0.0,
    window_end=3600.0,
    spread_samples=spread_samples_b,
    bid_depth_samples=bid_depth_samples_b,
    ask_depth_samples=ask_depth_samples_b,
    returns=[0.7, -0.6, 0.5, -0.4, 0.6, -0.5],
    volatilities=[1.4, 1.6, 1.5, 1.7, 1.4],
    spread_threshold_bps=5.0,
    order_notional=20.0,
    max_depth_participation_ratio=0.05,
    volatility_thresholds_bps=[2.0, 5.0, 10.0],
    volatility_horizon_seconds=5.0,
    volatility_window_size=3,
    max_gap_seconds=600.0,
)


# ============================================================
# PROFILE C
# Eligible, ma complessivamente inferiore ad A e B
# ============================================================

spread_samples_c = list(
    zip(
        times,
        [6.0, 5.5, 6.5, 5.8, 6.2, 5.4, 6.0],
    )
)

bid_depth_samples_c = list(
    zip(
        times,
        [550.0, 500.0, 520.0, 480.0, 490.0, 460.0, 470.0],
    )
)

ask_depth_samples_c = list(
    zip(
        times,
        [520.0, 470.0, 500.0, 450.0, 480.0, 440.0, 460.0],
    )
)

profile_c = build_pair_profile(
    symbol="TESTCUSDT",
    window_start=0.0,
    window_end=3600.0,
    spread_samples=spread_samples_c,
    bid_depth_samples=bid_depth_samples_c,
    ask_depth_samples=ask_depth_samples_c,
    returns=[0.8, -0.7, 0.6, -0.5, 0.7, -0.6],
    volatilities=[1.8, 2.0, 1.9, 2.1, 1.8],
    spread_threshold_bps=5.0,
    order_notional=20.0,
    max_depth_participation_ratio=0.05,
    volatility_thresholds_bps=[2.0, 5.0, 10.0],
    volatility_horizon_seconds=5.0,
    volatility_window_size=3,
    max_gap_seconds=600.0,
)


# ============================================================
# PROFILE D
# Deve essere rejected per spread insufficiente
# ============================================================

spread_samples_d = list(
    zip(
        times,
        [4.0, 3.5, 4.5, 4.0, 3.8, 4.2, 4.0],
    )
)

bid_depth_samples_d = list(
    zip(
        times,
        [1000.0, 950.0, 1050.0, 900.0, 1000.0, 950.0, 1050.0],
    )
)

ask_depth_samples_d = list(
    zip(
        times,
        [950.0, 900.0, 1000.0, 850.0, 950.0, 900.0, 1000.0],
    )
)

profile_d = build_pair_profile(
    symbol="TESTDUSDT",
    window_start=0.0,
    window_end=3600.0,
    spread_samples=spread_samples_d,
    bid_depth_samples=bid_depth_samples_d,
    ask_depth_samples=ask_depth_samples_d,
    returns=[0.4, -0.3, 0.3, -0.2, 0.3, -0.2],
    volatilities=[0.9, 1.0, 1.1, 1.0, 0.9],
    spread_threshold_bps=5.0,
    order_notional=20.0,
    max_depth_participation_ratio=0.05,
    volatility_thresholds_bps=[2.0, 5.0, 10.0],
    volatility_horizon_seconds=5.0,
    volatility_window_size=3,
    max_gap_seconds=600.0,
)


# The current selector requires observed markouts. Give the four synthetic
# profiles identical statistics, so this category is neutral in their ranking.
def sample_markout_profile():
    return {
        side: {1.0: {"count": 3, "median_markout_bps": 1.0, "negative_ratio": 0.0}}
        for side in ("BID", "ASK")
    }


profile_a = replace(profile_a, markout_profile=sample_markout_profile(), post_fill_move_profile=sample_markout_profile(),)
profile_b = replace(profile_b, markout_profile=sample_markout_profile(), post_fill_move_profile=sample_markout_profile(),)
profile_c = replace(profile_c, markout_profile=sample_markout_profile(), post_fill_move_profile=sample_markout_profile(),)
profile_d = replace(profile_d, markout_profile=sample_markout_profile(), post_fill_move_profile=sample_markout_profile(),)

profiles = [
    profile_a,
    profile_b,
    profile_c,
    profile_d,
]


class ProfileBuilderTests(unittest.TestCase):
    def build(self, **overrides):
        arguments = {
            "symbol": "TEST",
            "window_start": 0.0,
            "window_end": 10.0,
            "spread_samples": [(0, 10), (10, 10)],
            "bid_depth_samples": [(0, 800), (5, 200), (10, 600)],
            "ask_depth_samples": [(0, 1000), (5, 900), (10, 1200)],
            "returns": [1, -1, 2],
            "volatilities": [1, 2, 3],
            "spread_threshold_bps": 5,
            "order_notional": 20,
            "max_depth_participation_ratio": 0.05,
            "volatility_thresholds_bps": [2, 5],
            "volatility_horizon_seconds": 1,
            "volatility_window_size": 2,
        }
        arguments.update(overrides)
        return build_pair_profile(**arguments)

    def test_required_depth_and_weaker_side_fields(self):
        profile = self.build()
        self.assertEqual(profile.required_depth, 400)
        self.assertEqual(profile.bid_depth_persistence_ratio, 0.5)
        self.assertEqual(profile.ask_depth_persistence_ratio, 1)
        self.assertEqual(profile.two_sided_depth_persistence, 0.5)
        self.assertAlmostEqual(profile.bid_replenishment_ratio, 2 / 3)
        self.assertEqual(profile.ask_replenishment_ratio, 3)
        self.assertAlmostEqual(profile.two_sided_replenishment_ratio, 2 / 3)
        self.assertAlmostEqual(profile.sigma_q90_bps, 2.8)
        self.assertAlmostEqual(profile.volatility_to_spread_ratio, 0.28)
        self.assertEqual(self.build(order_notional=40).required_depth, 800)

    def test_keeps_gross_markout_and_post_fill_move_profiles_separate(self):
        gross_profile = {
        "BID": {1.0: {"count": 3, "median_markout_bps": 5.0, "negative_ratio": 0.0}},
        "ASK": {1.0: {"count": 3, "median_markout_bps": 4.0, "negative_ratio": 0.0}},
    }

        post_fill_profile = {
        "BID": {1.0: {"count": 3, "median_markout_bps": -1.0, "negative_ratio": 0.67}},
        "ASK": {1.0: {"count": 3, "median_markout_bps": -0.5, "negative_ratio": 0.33}},
    }
        profile = self.build(markout_profile=gross_profile, post_fill_move_profile=post_fill_profile)

        self.assertEqual(profile.markout_profile, gross_profile)
        self.assertEqual(profile.post_fill_move_profile, post_fill_profile)

    def test_coverage_preserves_minimum_valid_time(self):
        profile = self.build(
            bid_depth_samples=[(0, 400), (4, None), (7, 600), (10, 600)],
            ask_depth_samples=[(0, None), (2, 800), (10, 800)],
        )
        self.assertEqual(profile.window_duration, 10)
        self.assertEqual(profile.valid_observation_time, 7)
        self.assertEqual(profile.coverage_ratio, 0.7)
        self.assertEqual(profile.sample_count, 2)

    def test_coverage_approximation_does_not_claim_exact_intersection(self):
        profile = self.build(
            bid_depth_samples=[(0, 400), (5, None), (10, 400)],
            ask_depth_samples=[(0, None), (5, 400), (10, 400)],
        )
        # Opposite missing halves: actual simultaneous valid time is zero,
        # while v1 deliberately preserves min(individual valid durations).
        self.assertEqual(profile.valid_observation_time, 5)
        self.assertEqual(profile.coverage_ratio, 0.5)

    def test_empty_series_have_unavailable_metrics(self):
        profile = self.build(
            spread_samples=[],
            bid_depth_samples=[],
            ask_depth_samples=[],
            returns=[],
            volatilities=[],
        )
        self.assertEqual(profile.valid_observation_time, 0)
        self.assertEqual(profile.coverage_ratio, 0)
        self.assertEqual(profile.sample_count, 0)
        self.assertIsNone(profile.spread_mean_bps)
        self.assertIsNone(profile.two_sided_depth_persistence)
        self.assertIsNone(profile.sigma_q90_bps)
        self.assertIsNone(profile.volatility_to_spread_ratio)

    def test_missing_volatility_distribution_and_zero_spread_are_safe(self):
        self.assertIsNone(
            self.build(returns=None, volatilities=None).volatility_to_spread_ratio
        )
        zero_spread = self.build(spread_samples=[(0, 0), (10, 0)])
        self.assertIsNone(zero_spread.volatility_to_spread_ratio)

    def test_invalid_builder_parameters(self):
        invalid = {
            "window_start": [10, 11, math.nan, math.inf, None],
            "window_end": [0, -1, math.nan, math.inf, None],
            "order_notional": [0, -1, math.nan, math.inf, None, True],
            "max_depth_participation_ratio": [0, -1, math.nan, math.inf, None],
            "spread_threshold_bps": [-1, math.nan, math.inf, None],
            "volatility_horizon_seconds": [0, -1, math.nan, math.inf, None],
            "volatility_window_size": [0, -1, 1.5, math.nan, math.inf, None, True],
            "max_gap_seconds": [0, -1, math.nan, math.inf],
        }
        for name, values in invalid.items():
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(
                    ValueError
                ):
                    self.build(**{name: value})

    def test_invalid_series_timestamps_and_measurements(self):
        invalid_series = (
            [(-1, 10), (10, 10)],
            [(0, 10), (11, 10)],
            [(0, 10), (5, 10), (4, 10)],
            [(math.nan, 10)],
            [(None, 10)],
            [(0, -1)],
            [(0, math.inf)],
            [(0, math.nan)],
        )
        for name in ("spread_samples", "bid_depth_samples", "ask_depth_samples"):
            for samples in invalid_series:
                with self.subTest(name=name, samples=samples), self.assertRaisesRegex(
                    ValueError, name
                ):
                    self.build(**{name: samples})

    def test_invalid_distribution_values(self):
        for name in ("returns", "volatilities", "volatility_thresholds_bps"):
            for values in ([math.nan], [math.inf], [None]):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                    self.build(**{name: values})
        for name in ("volatilities", "volatility_thresholds_bps"):
            with self.assertRaisesRegex(ValueError, name):
                self.build(**{name: [-1]})

    def test_duplicate_timestamps_and_gap_boundary_stay_valid(self):
        profile = self.build(
            spread_samples=[(0, 5), (0, 10), (10, 10)], max_gap_seconds=10
        )
        self.assertEqual(profile.spread_mean_bps, 10)
        self.assertEqual(profile.coverage_ratio, 1)
        self.assertEqual(self.build(max_gap_seconds=4).coverage_ratio, 0)

    def test_zero_volatility_is_available_despite_missing_heteroskedasticity(self):
        profile = self.build(volatilities=[0, 0, 0])
        self.assertEqual(profile.volatility_to_spread_ratio, 0)
        self.assertIsNone(profile.heteroskedasticity_ratio)


if __name__ == "__main__":
    unittest.main(verbosity=2)
