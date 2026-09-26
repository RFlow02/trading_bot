from pair_selection.selector_files.pair_metrics_updated import (
    pearson_correlation,
    rank_values,
    spearman_correlation,
    directional_hit_rate,
    signal_bucket,
    bucket_return_profile,
    thin_overlapping_samples,
    price_move_ticks,
)

import math

def test_pearson_correlation_perfect_positive():
    samples = [
        (0.0, 1.0, 2.0),
        (1.0, 2.0, 4.0),
        (2.0, 3.0, 6.0),
    ]

    result = pearson_correlation(samples)

    assert math.isclose(result, 1.0)


def test_pearson_correlation_perfect_negative():
    samples = [
        (0.0, 1.0, 6.0),
        (1.0, 2.0, 4.0),
        (2.0, 3.0, 2.0),
    ]

    result = pearson_correlation(samples)

    assert math.isclose(result, -1.0)


def test_pearson_correlation_returns_none_for_constant_signal():
    samples = [
        (0.0, 0.5, 1.0),
        (1.0, 0.5, 2.0),
        (2.0, 0.5, 3.0),
    ]

    result = pearson_correlation(samples)

    assert result is None


def test_pearson_correlation_returns_none_with_less_than_two_samples():
    samples = [
        (0.0, 0.5, 1.0),
    ]

    result = pearson_correlation(samples)

    assert result is None


def test_rank_values_without_ties():
    values = [30, 10, 20]

    result = rank_values(values)

    assert result == [3.0, 1.0, 2.0]


def test_rank_values_with_ties():
    values = [10, 20, 20, 40]

    result = rank_values(values)

    assert result == [1.0, 2.5, 2.5, 4.0]


def test_rank_values_all_equal():
    values = [5, 5, 5]

    result = rank_values(values)

    assert result == [2.0, 2.0, 2.0]


def test_rank_values_preserves_original_order():
    values = [40, 10, 20, 20]

    result = rank_values(values)

    assert result == [4.0, 1.0, 2.5, 2.5]

def test_spearman_correlation_perfect_positive_nonlinear():
    samples = [
        (0.0, 1.0, 1.0),
        (1.0, 2.0, 4.0),
        (2.0, 3.0, 9.0),
        (3.0, 4.0, 16.0),
    ]

    result = spearman_correlation(samples)

    assert math.isclose(result, 1.0)

def test_spearman_correlation_perfect_negative():
    samples = [
        (0.0, 1.0, 40.0),
        (1.0, 2.0, 30.0),
        (2.0, 3.0, 20.0),
        (3.0, 4.0, 10.0),
    ]

    result = spearman_correlation(samples)

    assert math.isclose(result, -1.0)


def test_spearman_correlation_with_ties():
    samples = [
        (0.0, 1.0, 10.0),
        (1.0, 2.0, 20.0),
        (2.0, 2.0, 20.0),
        (3.0, 4.0, 30.0),
    ]

    result = spearman_correlation(samples)

    assert math.isclose(result, 1.0)


def test_spearman_correlation_returns_none_for_constant_signal():
    samples = [
        (0.0, 0.5, 1.0),
        (1.0, 0.5, 2.0),
        (2.0, 0.5, 3.0),
    ]

    result = spearman_correlation(samples)

    assert result is None


def test_directional_hit_rate_mixed():
    samples = [
        (0.0, 0.8, 2.0),    # hit
        (1.0, -0.5, -1.0),  # hit
        (2.0, 0.3, -2.0),   # miss
    ]

    result = directional_hit_rate(samples)

    assert math.isclose(result, 2 / 3)


def test_directional_hit_rate_perfect():
    samples = [
        (0.0, 0.8, 1.0),
        (1.0, -0.4, -2.0),
        (2.0, 0.2, 0.5),
    ]

    result = directional_hit_rate(samples)

    assert result == 1.0


def test_directional_hit_rate_ignores_zero_values():
    samples = [
        (0.0, 0.0, 2.0),
        (1.0, 0.5, 0.0),
        (2.0, 0.5, 1.0),
    ]

    result = directional_hit_rate(samples)

    assert result == 1.0


def test_directional_hit_rate_returns_none_when_no_usable_samples():
    samples = [
        (0.0, 0.0, 2.0),
        (1.0, 0.5, 0.0),
    ]

    result = directional_hit_rate(samples)

    assert result is None


def test_signal_bucket_strong_negative():
    assert signal_bucket(-0.9) == "strong_negative"


def test_signal_bucket_negative():
    assert signal_bucket(-0.4) == "negative"


def test_signal_bucket_neutral():
    assert signal_bucket(0.0) == "neutral"


def test_signal_bucket_positive():
    assert signal_bucket(0.4) == "positive"


def test_signal_bucket_strong_positive():
    assert signal_bucket(0.9) == "strong_positive"


def test_signal_bucket_boundaries():
    assert signal_bucket(-0.6) == "negative"
    assert signal_bucket(-0.2) == "neutral"
    assert signal_bucket(0.2) == "neutral"
    assert signal_bucket(0.6) == "positive"


def test_signal_bucket_rejects_out_of_range():
    try:
        signal_bucket(1.1)
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_signal_bucket_rejects_nonfinite():
    try:
        signal_bucket(float("nan"))
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_bucket_return_profile_groups_and_summarizes_returns():
    samples = [
        (0.0, -0.8, -2.0),
        (1.0, -0.7, -1.0),
        (2.0, -0.4, -0.5),
        (3.0,  0.0,  0.2),
        (4.0,  0.4,  1.5),
        (5.0,  0.8,  3.0),
        (6.0,  0.9,  5.0),
    ]

    result = bucket_return_profile(samples)

    assert result["strong_negative"]["count"] == 2
    assert result["strong_negative"]["mean_return_bps"] == -1.5
    assert result["strong_negative"]["median_return_bps"] == -1.5

    assert result["negative"]["count"] == 1
    assert result["negative"]["mean_return_bps"] == -0.5
    assert result["negative"]["median_return_bps"] == -0.5

    assert result["neutral"]["count"] == 1
    assert result["neutral"]["mean_return_bps"] == 0.2
    assert result["neutral"]["median_return_bps"] == 0.2

    assert result["positive"]["count"] == 1
    assert result["positive"]["mean_return_bps"] == 1.5
    assert result["positive"]["median_return_bps"] == 1.5

    assert result["strong_positive"]["count"] == 2
    assert result["strong_positive"]["mean_return_bps"] == 4.0
    assert result["strong_positive"]["median_return_bps"] == 4.0


def test_bucket_return_profile_empty_samples():
    result = bucket_return_profile([])

    for bucket_name in (
        "strong_negative",
        "negative",
        "neutral",
        "positive",
        "strong_positive",
    ):
        assert result[bucket_name]["count"] == 0
        assert result[bucket_name]["mean_return_bps"] is None
        assert result[bucket_name]["median_return_bps"] is None


def test_bucket_return_profile_respects_bucket_boundaries():
    samples = [
        (0.0, -0.6, -2.0),
        (1.0, -0.2, -1.0),
        (2.0,  0.2,  1.0),
        (3.0,  0.6,  2.0),
    ]

    result = bucket_return_profile(samples)

    assert result["strong_negative"]["count"] == 0

    assert result["negative"]["count"] == 1
    assert result["negative"]["mean_return_bps"] == -2.0

    assert result["neutral"]["count"] == 2
    assert result["neutral"]["mean_return_bps"] == 0.0
    assert result["neutral"]["median_return_bps"] == 0.0

    assert result["positive"]["count"] == 1
    assert result["positive"]["mean_return_bps"] == 2.0

    assert result["strong_positive"]["count"] == 0


def test_thin_overlapping_samples_keeps_spaced_samples():
    samples = [
        (0.0, 0.5, 1.0),
        (1.0, 0.4, 0.8),
        (5.0, -0.3, -1.0),
        (10.0, 0.7, 2.0),
    ]

    result = thin_overlapping_samples(
        samples,
        min_spacing_seconds=5.0,
    )

    assert result == [
        (0.0, 0.5, 1.0),
        (5.0, -0.3, -1.0),
        (10.0, 0.7, 2.0),
    ]


def test_thin_overlapping_samples_keeps_exact_boundary():
    samples = [
        (0.0, 0.5, 1.0),
        (5.0, 0.4, 0.8),
    ]

    result = thin_overlapping_samples(
        samples,
        min_spacing_seconds=5.0,
    )

    assert result == samples


def test_thin_overlapping_samples_empty_input():
    result = thin_overlapping_samples(
        [],
        min_spacing_seconds=5.0,
    )

    assert result == []


def test_thin_overlapping_samples_zero_spacing_keeps_all():
    samples = [
        (0.0, 0.5, 1.0),
        (1.0, 0.4, 0.8),
        (2.0, -0.3, -1.0),
    ]

    result = thin_overlapping_samples(
        samples,
        min_spacing_seconds=0.0,
    )

    assert result == samples


def test_thin_overlapping_samples_rejects_invalid_spacing():
    try:
        thin_overlapping_samples(
            [],
            min_spacing_seconds=-1.0,
        )
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_price_move_ticks_positive():
    result = price_move_ticks(
        start_mid=1.000,
        future_mid=1.003,
        tick_size=0.001,
    )

    assert math.isclose(result, 3.0)


def test_price_move_ticks_negative():
    result = price_move_ticks(
        start_mid=1.000,
        future_mid=0.998,
        tick_size=0.001,
    )

    assert math.isclose(result, -2.0)


def test_price_move_ticks_zero_move():
    result = price_move_ticks(
        start_mid=1.000,
        future_mid=1.000,
        tick_size=0.001,
    )

    assert result == 0.0


def test_price_move_ticks_returns_none_for_zero_tick_size():
    result = price_move_ticks(
        start_mid=1.000,
        future_mid=1.003,
        tick_size=0.0,
    )

    assert result is None


def test_price_move_ticks_returns_none_for_negative_tick_size():
    result = price_move_ticks(
        start_mid=1.000,
        future_mid=1.003,
        tick_size=-0.001,
    )

    assert result is None


def test_price_move_ticks_returns_none_for_invalid_mid():
    assert price_move_ticks(
        start_mid=0.0,
        future_mid=1.003,
        tick_size=0.001,
    ) is None

    assert price_move_ticks(
        start_mid=1.000,
        future_mid=-1.0,
        tick_size=0.001,
    ) is None


def test_price_move_ticks_returns_none_for_nonfinite_values():
    assert price_move_ticks(
        start_mid=float("nan"),
        future_mid=1.003,
        tick_size=0.001,
    ) is None

    assert price_move_ticks(
        start_mid=1.000,
        future_mid=float("inf"),
        tick_size=0.001,
    ) is None

    assert price_move_ticks(
        start_mid=1.000,
        future_mid=1.003,
        tick_size=float("nan"),
    ) is None