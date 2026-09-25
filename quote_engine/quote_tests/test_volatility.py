import pytest

from quote_engine.quote_files.volatility import (
    calculate_current_volatility_to_spread_ratio,
    calculate_volatility_adjusted_k,
    VolatilityConfig,
    calculate_volatility_adjusted_k_from_market,
)


def test_current_volatility_to_spread_ratio():
    ratio = calculate_current_volatility_to_spread_ratio(2.0, 8.0)

    assert ratio == pytest.approx(0.25)


def test_current_volatility_to_spread_ratio_zero_volatility():
    ratio = calculate_current_volatility_to_spread_ratio(0.0, 8.0)

    assert ratio == pytest.approx(0.0)


def test_current_volatility_to_spread_ratio_rejects_negative_volatility():
    with pytest.raises(ValueError):
        calculate_current_volatility_to_spread_ratio(-1.0, 8.0)


def test_current_volatility_to_spread_ratio_rejects_zero_spread():
    with pytest.raises(ValueError):
        calculate_current_volatility_to_spread_ratio(2.0, 0.0)


def test_volatility_adjusted_k_normal_case():
    bid_k, ask_k = calculate_volatility_adjusted_k(
        1.0,
        1.0,
        0.5,
        0.4,
        1.5,
    )

    assert bid_k == pytest.approx(1.2)
    assert ask_k == pytest.approx(1.2)


def test_volatility_adjusted_k_zero_ratio():
    bid_k, ask_k = calculate_volatility_adjusted_k(
        1.0,
        1.0,
        0.0,
        0.4,
        1.5,
    )

    assert bid_k == pytest.approx(1.0)
    assert ask_k == pytest.approx(1.0)


def test_volatility_adjusted_k_respects_max_widening_factor():
    bid_k, ask_k = calculate_volatility_adjusted_k(
        1.0,
        1.0,
        10.0,
        0.4,
        1.5,
    )

    assert bid_k == pytest.approx(1.5)
    assert ask_k == pytest.approx(1.5)


def test_volatility_adjusted_k_rejects_invalid_ratio():
    with pytest.raises(ValueError):
        calculate_volatility_adjusted_k(
            1.0,
            1.0,
            -0.1,
            0.4,
            1.5,
        )


def test_volatility_adjusted_k_from_market_zero_volatility():
    config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    bid_k, ask_k = calculate_volatility_adjusted_k_from_market(
        0.0,
        8.0,
        1.0,
        1.0,
        config,
    )

    assert bid_k == pytest.approx(1.0)
    assert ask_k == pytest.approx(1.0)


def test_volatility_adjusted_k_from_market_normal_case():
    config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    bid_k, ask_k = calculate_volatility_adjusted_k_from_market(
        4.0,
        8.0,
        1.0,
        1.0,
        config,
    )

    assert bid_k == pytest.approx(1.2)
    assert ask_k == pytest.approx(1.2)


def test_volatility_adjusted_k_from_market_respects_cap():
    config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    bid_k, ask_k = calculate_volatility_adjusted_k_from_market(
        80.0,
        8.0,
        1.0,
        1.0,
        config,
    )

    assert bid_k == pytest.approx(1.5)
    assert ask_k == pytest.approx(1.5)

def test_volatility_policy_rejects_invalid_numeric_types_consistently():
    for invalid in (None, True, False, "1", [], float("nan"), float("inf"), 10**1000):
        for kwargs in (dict(widening_strength=invalid, max_widening_factor=1.5),
                       dict(widening_strength=0.4, max_widening_factor=invalid)):
            with pytest.raises(ValueError):
                VolatilityConfig(**kwargs)
        valid = dict(bid_k=1.0, ask_k=1.0, volatility_to_spread_ratio=0.5,
                     widening_strength=0.4, max_widening_factor=1.5)
        for field in valid:
            with pytest.raises(ValueError, match=field):
                calculate_volatility_adjusted_k(**(valid | {field: invalid}))
    with pytest.raises(ValueError, match="config"):
        calculate_volatility_adjusted_k_from_market(1, 10, 1, 1, None)
