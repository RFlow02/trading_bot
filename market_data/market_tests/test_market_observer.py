import math
import ccxt
import pytest

from market_data.market_files.market_state import build_market_state
from market_data.market_files.market_observer import (
    create_observation_buffer,
    record_market_state,
    MarketState,
    get_market_tick_size,
)
from research.research_files.directional_validation import (
    find_future_mid,
    build_directional_return_samples,
    extract_signal_return_samples,
    build_directional_validation_profile,
)
from pair_selection.selector_files.pair_metrics_updated import directional_hit_summary

from pair_selection.selector_files.pair_metrics_updated import log_return_bps

from market_data.market_files.market_observer import notify_market_state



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



def test_record_market_state_adds_directional_sample():
    buffer = create_observation_buffer("TEST/USDT")

    state = MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=1000,

        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,

        depth_timestamp_ms=1000,
        depth_received_ms=1000,

        trade_timestamp_ms=1000,
        trade_received_ms=1000,

        best_bid=99.0,
        best_ask=101.0,
        bid_quantity=1.0,
        ask_quantity=1.0,

        bid_depth=300.0,
        ask_depth=100.0,

        buy_volume_5s=15.0,
        sell_volume_5s=5.0,
    )

    record_market_state(buffer, state)

    assert buffer["directional_samples"] == [
        (1.0, 100.0, 0.5, 0.5)
    ]


def test_record_market_state_keeps_sample_when_flow_is_missing():
    buffer = create_observation_buffer("TEST/USDT")

    state = MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=1000,

        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,

        depth_timestamp_ms=1000,
        depth_received_ms=1000,

        trade_timestamp_ms=1000,
        trade_received_ms=1000,

        best_bid=99.0,
        best_ask=101.0,
        bid_quantity=1.0,
        ask_quantity=1.0,

        bid_depth=300.0,
        ask_depth=100.0,

        buy_volume_5s=None,
        sell_volume_5s=None,
    )

    record_market_state(buffer, state)

    timestamp, mid, flow, obi = buffer["directional_samples"][0]

    assert timestamp == 1.0
    assert mid == 100.0
    assert flow is None
    assert obi == 0.5


def test_record_market_state_keeps_sample_when_depth_is_missing():
    buffer = create_observation_buffer("TEST/USDT")

    state = MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=1000,

        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,

        depth_timestamp_ms=None,
        depth_received_ms=None,

        trade_timestamp_ms=1000,
        trade_received_ms=1000,

        best_bid=99.0,
        best_ask=101.0,
        bid_quantity=1.0,
        ask_quantity=1.0,

        bid_depth=None,
        ask_depth=None,

        buy_volume_5s=15.0,
        sell_volume_5s=5.0,
    )

    record_market_state(buffer, state)

    timestamp, mid, flow, obi = buffer["directional_samples"][0]

    assert timestamp == 1.0
    assert mid == 100.0
    assert flow == 0.5
    assert obi is None


def test_find_future_mid_exact_target():
    mid_samples = [
        (0.0, 100.0),
        (1.0, 101.0),
        (2.0, 102.0),
    ]

    result = find_future_mid(
        mid_samples,
        start_time=0.0,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    assert result == 101.0


def test_find_future_mid_accepts_sample_within_lag():
    mid_samples = [
        (0.0, 100.0),
        (0.8, 101.0),
        (1.15, 102.0),
    ]

    result = find_future_mid(
        mid_samples,
        start_time=0.0,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    assert result == 102.0


def test_find_future_mid_rejects_sample_too_late():
    mid_samples = [
        (0.0, 100.0),
        (1.40, 102.0),
    ]

    result = find_future_mid(
        mid_samples,
        start_time=0.0,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    assert result is None


def test_find_future_mid_returns_none_when_no_future_sample():
    mid_samples = [
        (0.0, 100.0),
        (0.5, 101.0),
    ]

    result = find_future_mid(
        mid_samples,
        start_time=0.0,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    assert result is None




def test_extract_signal_return_samples_flow():
    directional_return_samples = [
        {
            "timestamp": 1.0,
            "mid": 100.0,
            "flow_imbalance": 0.5,
            "obi": 0.2,
            "returns_bps": {
                1.0: 2.0,
                5.0: 3.0,
            },
        },
        {
            "timestamp": 2.0,
            "mid": 101.0,
            "flow_imbalance": -0.4,
            "obi": -0.1,
            "returns_bps": {
                1.0: -1.5,
                5.0: -2.0,
            },
        },
    ]

    result = extract_signal_return_samples(
        directional_return_samples,
        signal_name="flow_imbalance",
        horizon=1.0,
    )

    assert result == [
        (1.0, 0.5, 2.0),
        (2.0, -0.4, -1.5),
    ]


def test_extract_signal_return_samples_obi():
    directional_return_samples = [
        {
            "timestamp": 1.0,
            "mid": 100.0,
            "flow_imbalance": 0.5,
            "obi": 0.25,
            "returns_bps": {
                5.0: 4.0,
            },
        },
    ]

    result = extract_signal_return_samples(
        directional_return_samples,
        signal_name="obi",
        horizon=5.0,
    )

    assert result == [
        (1.0, 0.25, 4.0),
    ]


def test_extract_signal_return_samples_skips_unusable_samples():
    directional_return_samples = [
        {
            "timestamp": 1.0,
            "mid": 100.0,
            "flow_imbalance": None,
            "obi": 0.2,
            "returns_bps": {1.0: 2.0},
        },
        {
            "timestamp": 2.0,
            "mid": 100.0,
            "flow_imbalance": 0.5,
            "obi": 0.2,
            "returns_bps": {1.0: None},
        },
        {
            "timestamp": 3.0,
            "mid": 100.0,
            "flow_imbalance": float("nan"),
            "obi": 0.2,
            "returns_bps": {1.0: 1.0},
        },
        {
            "timestamp": 4.0,
            "mid": 100.0,
            "flow_imbalance": 0.7,
            "obi": 0.2,
            "returns_bps": {1.0: 3.0},
        },
    ]

    result = extract_signal_return_samples(
        directional_return_samples,
        signal_name="flow_imbalance",
        horizon=1.0,
    )

    assert result == [
        (4.0, 0.7, 3.0),
    ]


def test_extract_signal_return_samples_rejects_unknown_signal():
    try:
        extract_signal_return_samples(
            [],
            signal_name="random_signal",
            horizon=1.0,
        )
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_build_directional_return_samples_complete():
    directional_samples = [
        (0.0, 100.0, 0.5, 0.25),
    ]

    mid_samples = [
        (0.0, 100.0),
        (1.0, 101.0),
        (5.0, 102.0),
        (10.0, 103.0),
    ]

    result = build_directional_return_samples(
        directional_samples=directional_samples,
        mid_samples=mid_samples,
        horizons=(1.0, 5.0, 10.0),
        max_lag_seconds=0.25,
        tick_size=1.0,
    )

    assert len(result) == 1

    sample = result[0]

    assert sample["timestamp"] == 0.0
    assert sample["mid"] == 100.0
    assert sample["flow_imbalance"] == 0.5
    assert sample["obi"] == 0.25

    assert sample["returns_bps"][1.0] == log_return_bps(100.0, 101.0)
    assert sample["returns_bps"][5.0] == log_return_bps(100.0, 102.0)
    assert sample["returns_bps"][10.0] == log_return_bps(100.0, 103.0)

    assert sample["moves_ticks"][1.0] == 1.0
    assert sample["moves_ticks"][5.0] == 2.0
    assert sample["moves_ticks"][10.0] == 3.0


def test_build_directional_return_samples_keeps_missing_horizon():
    directional_samples = [
        (0.0, 100.0, 0.5, 0.25),
    ]

    mid_samples = [
        (0.0, 100.0),
        (1.0, 101.0),
        (5.0, 102.0),
    ]

    result = build_directional_return_samples(
        directional_samples=directional_samples,
        mid_samples=mid_samples,
        horizons=(1.0, 5.0, 10.0),
        max_lag_seconds=0.25,
        tick_size=1.0,
    )

    sample = result[0]

    assert sample["returns_bps"][1.0] == log_return_bps(100.0, 101.0)
    assert sample["returns_bps"][5.0] == log_return_bps(100.0, 102.0)
    assert sample["returns_bps"][10.0] is None

    assert sample["moves_ticks"][1.0] == 1.0
    assert sample["moves_ticks"][5.0] == 2.0
    assert sample["moves_ticks"][10.0] is None


def test_build_directional_return_samples_keeps_missing_signals():
    directional_samples = [
        (0.0, 100.0, None, None),
    ]

    mid_samples = [
        (0.0, 100.0),
        (1.0, 101.0),
    ]

    result = build_directional_return_samples(
        directional_samples=directional_samples,
        mid_samples=mid_samples,
        horizons=(1.0,),
        max_lag_seconds=0.25,
        tick_size=1.0,
    )

    sample = result[0]

    assert sample["flow_imbalance"] is None
    assert sample["obi"] is None

    assert sample["returns_bps"][1.0] == log_return_bps(100.0, 101.0)
    assert sample["moves_ticks"][1.0] == 1.0


def test_get_market_tick_size_returns_valid_tick():
    class FakeExchange:
        precisionMode = ccxt.TICK_SIZE

        def market(self, symbol):
            return {
                "precision": {
                    "price": 0.001,
                }
            }

    exchange = FakeExchange()

    result = get_market_tick_size(
        exchange,
        "TEST/USDT",
    )

    assert result == 0.001


def test_get_market_tick_size_rejects_wrong_precision_mode():
    class FakeExchange:
        precisionMode = -999

        def market(self, symbol):
            return {
                "precision": {
                    "price": 0.001,
                }
            }

    exchange = FakeExchange()

    try:
        get_market_tick_size(
            exchange,
            "TEST/USDT",
        )
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_get_market_tick_size_rejects_missing_precision():
    class FakeExchange:
        precisionMode = ccxt.TICK_SIZE

        def market(self, symbol):
            return {}

    exchange = FakeExchange()

    try:
        get_market_tick_size(
            exchange,
            "TEST/USDT",
        )
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_get_market_tick_size_rejects_invalid_tick():
    class FakeExchange:
        precisionMode = ccxt.TICK_SIZE

        def market(self, symbol):
            return {
                "precision": {
                    "price": 0.0,
                }
            }

    exchange = FakeExchange()

    try:
        get_market_tick_size(
            exchange,
            "TEST/USDT",
        )
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_build_directional_validation_profile_computes_statistics():
    samples = [
        {
            "timestamp": 0.0,
            "mid": 100.0,
            "flow_imbalance": -1.0,
            "obi": 1.0,
            "returns_bps": {1: -4.0},
            "moves_ticks": {1: -2.0},
        },
        {
            "timestamp": 1.0,
            "mid": 100.0,
            "flow_imbalance": -0.5,
            "obi": 0.5,
            "returns_bps": {1: -2.0},
            "moves_ticks": {1: -1.0},
        },
        {
            "timestamp": 2.0,
            "mid": 100.0,
            "flow_imbalance": 0.5,
            "obi": -0.5,
            "returns_bps": {1: 2.0},
            "moves_ticks": {1: 1.0},
        },
        {
            "timestamp": 3.0,
            "mid": 100.0,
            "flow_imbalance": 1.0,
            "obi": -1.0,
            "returns_bps": {1: 4.0},
            "moves_ticks": {1: 2.0},
        },
    ]

    profile = build_directional_validation_profile(
        samples,
        horizons=(1,),
    )

    flow = profile["flow_imbalance"][1]

    assert flow["raw_count"] == 4
    assert flow["count"] == 4
    assert flow["usable_count"] == 4
    assert flow["pearson"] == pytest.approx(1.0)
    assert flow["spearman"] == pytest.approx(1.0)
    assert flow["hit_rate"] == pytest.approx(1.0)

    assert flow["buckets"]["strong_negative"]["count"] == 1
    assert flow["buckets"]["negative"]["count"] == 1
    assert flow["buckets"]["neutral"]["count"] == 0
    assert flow["buckets"]["positive"]["count"] == 1
    assert flow["buckets"]["strong_positive"]["count"] == 1

    obi = profile["obi"][1]

    assert obi["raw_count"] == 4
    assert obi["count"] == 4
    assert obi["pearson"] == pytest.approx(-1.0)
    assert obi["spearman"] == pytest.approx(-1.0)
    assert obi["hit_rate"] == pytest.approx(0.0)


def test_build_directional_validation_profile_handles_no_usable_samples():
    samples = [
        {
            "timestamp": 0.0,
            "mid": 100.0,
            "flow_imbalance": None,
            "obi": None,
            "returns_bps": {1: 2.0},
            "moves_ticks": {1: 1.0},
        },
        {
            "timestamp": 1.0,
            "mid": 100.0,
            "flow_imbalance": None,
            "obi": None,
            "returns_bps": {1: None},
            "moves_ticks": {1: None},
        },
    ]

    profile = build_directional_validation_profile(
        samples,
        horizons=(1,),
    )

    for signal_name in ("flow_imbalance", "obi"):
        result = profile[signal_name][1]

        assert result["raw_count"] == 0
        assert result["count"] == 0
        assert result["pearson"] is None
        assert result["spearman"] is None
        assert result["hit_rate"] is None

        for bucket in result["buckets"].values():
            assert bucket["count"] == 0
            assert bucket["mean_return_bps"] is None
            assert bucket["median_return_bps"] is None


def test_directional_hit_summary_reports_usable_count():
    samples = [
        (0.0, 1.0, 2.0),
        (1.0, -1.0, -2.0),
        (2.0, 0.0, 3.0),
        (3.0, 1.0, 0.0),
    ]

    summary = directional_hit_summary(samples)

    assert summary["usable_count"] == 2
    assert summary["hit_rate"] == 1.0



def test_notify_market_state_calls_hook():
    state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=50.0,
        sell_volume_5s=50.0,
        volatility_bps=2.0,
        volatility_updated_ms=999_800,
    )

    received_states = []

    def hook(received_state):
        received_states.append(received_state)

    notify_market_state(state, hook)

    assert received_states == [state]


def test_notify_market_state_accepts_no_hook():
    state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=50.0,
        sell_volume_5s=50.0,
        volatility_bps=2.0,
        volatility_updated_ms=999_800,
    )

    notify_market_state(state, None)