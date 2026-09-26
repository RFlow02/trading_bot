import math

from market_data.market_files.mexc_client import calculate_depth


def test_calculate_depth_normal_spread():
    order_book = {
        "bids": [
            [100.0, 2.0],
            [99.7, 3.0],
            [99.4, 4.0],
        ],
        "asks": [
            [100.2, 2.0],
            [100.5, 3.0],
            [100.8, 4.0],
        ],
    }

    bid_depth, ask_depth = calculate_depth(order_book)

    expected_bid_depth = (
        100.0 * 2.0
        + 99.7 * 3.0
    )

    expected_ask_depth = (
        100.2 * 2.0
        + 100.5 * 3.0
    )

    assert math.isclose(
        bid_depth,
        expected_bid_depth,
    )

    assert math.isclose(
        ask_depth,
        expected_ask_depth,
    )


def test_calculate_depth_keeps_liquidity_with_120_bps_spread():
    order_book = {
        "bids": [
            [99.4, 2.0],
            [99.0, 3.0],
            [98.8, 4.0],
        ],
        "asks": [
            [100.6, 2.0],
            [101.0, 3.0],
            [101.2, 4.0],
        ],
    }

    bid_depth, ask_depth = calculate_depth(order_book)

    expected_bid_depth = (
        99.4 * 2.0
        + 99.0 * 3.0
    )

    expected_ask_depth = (
        100.6 * 2.0
        + 101.0 * 3.0
    )

    assert math.isclose(
        bid_depth,
        expected_bid_depth,
    )

    assert math.isclose(
        ask_depth,
        expected_ask_depth,
    )

    assert bid_depth > 0
    assert ask_depth > 0


def test_calculate_depth_keeps_liquidity_with_200_bps_spread():
    order_book = {
        "bids": [
            [99.0, 2.0],
            [98.7, 3.0],
            [98.4, 4.0],
        ],
        "asks": [
            [101.0, 2.0],
            [101.4, 3.0],
            [101.6, 4.0],
        ],
    }

    bid_depth, ask_depth = calculate_depth(order_book)

    expected_bid_depth = (
        99.0 * 2.0
        + 98.7 * 3.0
    )

    expected_ask_depth = (
        101.0 * 2.0
        + 101.4 * 3.0
    )

    assert math.isclose(
        bid_depth,
        expected_bid_depth,
    )

    assert math.isclose(
        ask_depth,
        expected_ask_depth,
    )

    assert bid_depth > 0
    assert ask_depth > 0


def test_calculate_depth_excludes_levels_beyond_touch_band():
    order_book = {
        "bids": [
            [100.0, 1.0],
            [99.6, 2.0],
            [99.4, 100.0],
        ],
        "asks": [
            [101.0, 1.0],
            [101.4, 2.0],
            [101.6, 100.0],
        ],
    }

    bid_depth, ask_depth = calculate_depth(order_book)

    expected_bid_depth = (
        100.0 * 1.0
        + 99.6 * 2.0
    )

    expected_ask_depth = (
        101.0 * 1.0
        + 101.4 * 2.0
    )

    assert math.isclose(
        bid_depth,
        expected_bid_depth,
    )

    assert math.isclose(
        ask_depth,
        expected_ask_depth,
    )


def test_calculate_depth_returns_none_for_incomplete_book():
    missing_bids = {
        "bids": [],
        "asks": [
            [101.0, 1.0],
        ],
    }

    missing_asks = {
        "bids": [
            [100.0, 1.0],
        ],
        "asks": [],
    }

    assert calculate_depth(missing_bids) is None
    assert calculate_depth(missing_asks) is None