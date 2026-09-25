import math

import pytest

from market_data.market_files.mexc_client import (
    calculate_sampled_volatility_bps,
    create_raw_state, 
    update_volatility_sample,
)


def test_sampled_volatility_is_zero_for_stationary_market():
    history = [
        (0, 100.0),
        (1000, 100.0),
        (2000, 100.0),
        (3000, 100.0),
        (4000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    assert volatility == pytest.approx(0.0)


def test_sampled_volatility_detects_price_variation():
    history = [
        (0, 100.0),
        (1000, 101.0),
        (2000, 100.0),
        (3000, 101.0),
        (4000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    expected = 10000 * math.log(1.01)

    assert volatility == pytest.approx(expected)


def test_sampled_volatility_requires_full_window():
    history = [
        (0, 100.0),
        (1000, 101.0),
        (2000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    assert volatility is None


def test_update_volatility_sample_records_stationary_market():
    raw_state = create_raw_state()

    raw_state["best_bid"] = 99.0
    raw_state["best_ask"] = 101.0

    for timestamp_ms in (0, 1000, 2000, 3000, 4000):
        update_volatility_sample(
            raw_state,
            timestamp_ms,
            window_size=4,
        )

    assert raw_state["volatility_bps"] == pytest.approx(0.0)
    assert raw_state["volatility_updated_ms"] == 4000


def test_update_volatility_sample_detects_market_movement():
    raw_state = create_raw_state()

    mids = [
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
    ]

    for index, mid in enumerate(mids):
        raw_state["best_bid"] = mid - 0.5
        raw_state["best_ask"] = mid + 0.5

        update_volatility_sample(
            raw_state,
            index * 1000,
            window_size=4,
        )

    assert raw_state["volatility_bps"] > 0
    assert raw_state["volatility_updated_ms"] == 4000


def test_update_volatility_sample_skips_invalid_top_of_book():
    raw_state = create_raw_state()

    raw_state["best_bid"] = None
    raw_state["best_ask"] = None

    volatility = update_volatility_sample(
        raw_state,
        sample_timestamp_ms=1000,
        window_size=4,
    )

    assert volatility is None
    assert len(raw_state["volatility_mid_history"]) == 0
    assert raw_state["volatility_bps"] is None
    assert raw_state["volatility_updated_ms"] is None