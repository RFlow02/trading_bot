import math

from market_data.market_files.market_state import build_market_state
from market_data.market_files.market_observer import (
    create_observation_buffer,
    record_market_state,
)


def build_fake_raw_state(
    best_bid,
    best_ask,
    bid_depth,
    ask_depth,
):
    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "bid_quantity": 1.0,
        "ask_quantity": 2.0,

        "bid_depth": bid_depth,
        "ask_depth": ask_depth,

        "buy_volume_5s": 0.5,
        "sell_volume_5s": 0.3,

        "ticker_timestamp_ms": 1000,
        "ticker_received_ms": 1000,

        "depth_timestamp_ms": 1000,
        "depth_received_ms": 1000,

        "trade_timestamp_ms": 1000,
        "trade_received_ms": 1000,

        "flow_updated_ms": 1000,
    }


def test_record_market_states():
    buffer = create_observation_buffer(
        "BTC/USDT"
    )

    raw_state_1 = build_fake_raw_state(
        best_bid=100.0,
        best_ask=101.0,
        bid_depth=1000.0,
        ask_depth=1200.0,
    )

    state_1 = build_market_state(
        symbol="BTC/USDT",
        raw_state=raw_state_1,
        local_timestamp_ms=1000,
    )

    record_market_state(
        buffer,
        state_1,
    )

    raw_state_2 = build_fake_raw_state(
        best_bid=102.0,
        best_ask=103.0,
        bid_depth=1100.0,
        ask_depth=1300.0,
    )

    state_2 = build_market_state(
        symbol="BTC/USDT",
        raw_state=raw_state_2,
        local_timestamp_ms=2000,
    )

    record_market_state(
        buffer,
        state_2,
    )

    # Finestra temporale
    assert buffer["window_start"] == 1.0
    assert buffer["window_end"] == 2.0

    # Numero di campioni
    assert len(buffer["spread_samples"]) == 2
    assert len(buffer["bid_depth_samples"]) == 2
    assert len(buffer["ask_depth_samples"]) == 2
    assert len(buffer["mid_samples"]) == 2

    # Mid-price
    assert buffer["mid_samples"] == [
        (1.0, 100.5),
        (2.0, 102.5),
    ]

    # Depth
    assert buffer["bid_depth_samples"] == [
        (1.0, 1000.0),
        (2.0, 1100.0),
    ]

    assert buffer["ask_depth_samples"] == [
        (1.0, 1200.0),
        (2.0, 1300.0),
    ]

    # Spread in basis points
    expected_spread_1 = (
        (101.0 - 100.0)
        * 10000
        / 100.5
    )

    expected_spread_2 = (
        (103.0 - 102.0)
        * 10000
        / 102.5
    )

    assert math.isclose(
        buffer["spread_samples"][0][1],
        expected_spread_1,
    )

    assert math.isclose(
        buffer["spread_samples"][1][1],
        expected_spread_2,
    )


def main():
    test_record_market_states()

    print("PASS - market states recorded correctly")
    print("\nAll market observer tests passed.")


if __name__ == "__main__":
    main()