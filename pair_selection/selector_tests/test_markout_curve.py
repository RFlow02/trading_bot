import math

from pair_selection.selector_files.pair_metrics_updated import (
    markout_bps,
    markout_curve,
    post_fill_move_bps,
)


def test_small_lag_is_accepted():
    mid_samples = [
        (100.500, 100.5),
        (101.003, 101.0),
    ]

    result = markout_curve(
        fill_time=100.000,
        fill_price=100.0,
        side="BID",
        mid_samples=mid_samples,
        horizon_seconds=[1.0],
        max_lag_seconds=0.25,
    )

    expected = markout_bps(
        100.0,
        101.0,
        "BID",
    )

    assert 1.0 in result

    assert math.isclose(
        result[1.0],
        expected,
    )


def test_first_sample_after_target_is_used():
    mid_samples = [
        (100.900, 120.0),
        (101.003, 101.0),
        (101.100, 110.0),
    ]

    result = markout_curve(
        fill_time=100.000,
        fill_price=100.0,
        side="BID",
        mid_samples=mid_samples,
        horizon_seconds=[1.0],
        max_lag_seconds=0.25,
    )

    expected = markout_bps(
        100.0,
        101.0,
        "BID",
    )

    assert math.isclose(
        result[1.0],
        expected,
    )


def test_excessive_lag_is_rejected():
    mid_samples = [
        (101.600, 102.0),
    ]

    result = markout_curve(
        fill_time=100.000,
        fill_price=100.0,
        side="BID",
        mid_samples=mid_samples,
        horizon_seconds=[1.0],
        max_lag_seconds=0.25,
    )

    assert 1.0 not in result


def test_multiple_horizons():
    mid_samples = [
        (101.002, 101.0),
        (105.006, 103.0),
    ]

    result = markout_curve(
        fill_time=100.000,
        fill_price=100.0,
        side="BID",
        mid_samples=mid_samples,
        horizon_seconds=[
            1.0,
            5.0,
        ],
        max_lag_seconds=0.25,
    )

    expected_1s = markout_bps(
        100.0,
        101.0,
        "BID",
    )

    expected_5s = markout_bps(
        100.0,
        103.0,
        "BID",
    )

    assert math.isclose(
        result[1.0],
        expected_1s,
    )

    assert math.isclose(
        result[5.0],
        expected_5s,
    )


def test_ask_direction():
    mid_samples = [
        (101.003, 99.0),
    ]

    result = markout_curve(
        fill_time=100.000,
        fill_price=100.0,
        side="ASK",
        mid_samples=mid_samples,
        horizon_seconds=[1.0],
        max_lag_seconds=0.25,
    )

    expected = markout_bps(
        100.0,
        99.0,
        "ASK",
    )

    assert math.isclose(
        result[1.0],
        expected,
    )


def test_post_fill_move_is_zero_when_mid_does_not_move():
    fill_price = 99.95
    entry_mid = 100.0
    future_mid = 100.0

    result = post_fill_move_bps(
        fill_price=fill_price,
        entry_mid=entry_mid,
        future_mid=future_mid,
        side="BID",
    )

    assert math.isclose(
        result,
        0.0,
        abs_tol=1e-12,
    )


def test_post_fill_move_is_negative_for_adverse_bid_move():
    fill_price = 99.95
    entry_mid = 100.0
    future_mid = 99.90

    result = post_fill_move_bps(
        fill_price=fill_price,
        entry_mid=entry_mid,
        future_mid=future_mid,
        side="BID",
    )

    assert result < 0


def test_post_fill_move_is_negative_for_adverse_ask_move():
    fill_price = 100.05
    entry_mid = 100.0
    future_mid = 100.10

    result = post_fill_move_bps(
        fill_price=fill_price,
        entry_mid=entry_mid,
        future_mid=future_mid,
        side="ASK",
    )

    assert result < 0

def main():
    test_small_lag_is_accepted()
    print("PASS - small lag accepted")

    test_first_sample_after_target_is_used()
    print("PASS - first post-target sample used")

    test_excessive_lag_is_rejected()
    print("PASS - excessive lag rejected")

    test_multiple_horizons()
    print("PASS - multiple horizons calculated")

    test_ask_direction()
    print("PASS - ASK direction correct")

    test_post_fill_move_is_zero_when_mid_does_not_move()
    print("PASS - post-fill move zero when mid unchanged")

    test_post_fill_move_is_negative_for_adverse_bid_move()
    print("PASS - adverse BID move is negative")

    test_post_fill_move_is_negative_for_adverse_ask_move()
    print("PASS - adverse ASK move is negative")

    print(
        "\nAll markout-curve tests passed."
    )


if __name__ == "__main__":
    main()