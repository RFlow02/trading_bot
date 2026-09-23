import math

from market_data.market_files.market_observer import (
    build_markout_samples,
    build_post_fill_move_samples,
)

from pair_selection.selector_files.pair_metrics_updated import (
    markout_bps,
)


def test_build_markout_samples():
    fill_proxy_samples = [
        {
            "fill_time": 100.0,
            "fill_price": 100.0,
            "side": "BID",
        },
        {
            "fill_time": 200.0,
            "fill_price": 100.0,
            "side": "ASK",
        },
    ]

    mid_samples = [
        # BID fill horizons
        (101.003, 101.0),
        (105.004, 102.0),

        # ASK fill horizons
        (201.002, 99.0),
        (205.003, 98.0),
    ]

    horizons = [
        1.0,
        5.0,
    ]

    result = build_markout_samples(
        fill_proxy_samples=fill_proxy_samples,
        mid_samples=mid_samples,
        horizons=horizons,
        max_lag_seconds=0.25,
    )

    expected_bid_1s = markout_bps(
        100.0,
        101.0,
        "BID",
    )

    expected_bid_5s = markout_bps(
        100.0,
        102.0,
        "BID",
    )

    expected_ask_1s = markout_bps(
        100.0,
        99.0,
        "ASK",
    )

    expected_ask_5s = markout_bps(
        100.0,
        98.0,
        "ASK",
    )

    assert len(
        result["BID"][1.0]
    ) == 1

    assert len(
        result["BID"][5.0]
    ) == 1

    assert len(
        result["ASK"][1.0]
    ) == 1

    assert len(
        result["ASK"][5.0]
    ) == 1

    assert math.isclose(
        result["BID"][1.0][0],
        expected_bid_1s,
    )

    assert math.isclose(
        result["BID"][5.0][0],
        expected_bid_5s,
    )

    assert math.isclose(
        result["ASK"][1.0][0],
        expected_ask_1s,
    )

    assert math.isclose(
        result["ASK"][5.0][0],
        expected_ask_5s,
    )


def test_missing_horizon_stays_empty():
    fill_proxy_samples = [
        {
            "fill_time": 100.0,
            "fill_price": 100.0,
            "side": "BID",
        },
    ]

    mid_samples = [
        # 1s disponibile
        (101.003, 101.0),

        # Nessun campione vicino a 5s
        (106.000, 103.0),
    ]

    result = build_markout_samples(
        fill_proxy_samples=fill_proxy_samples,
        mid_samples=mid_samples,
        horizons=[
            1.0,
            5.0,
        ],
        max_lag_seconds=0.25,
    )

    assert len(
        result["BID"][1.0]
    ) == 1

    assert result["BID"][5.0] == []

    assert result["ASK"][1.0] == []
    assert result["ASK"][5.0] == []


def test_post_fill_move_removes_entry_edge():
    fill_proxy_samples = [
        {"fill_time": 100.0, "fill_price": 99.95, "entry_mid": 100.0, "side": "BID"},
    ]

    mid_samples = [
        (101.003, 100.0),
    ]

    result = build_post_fill_move_samples(
        fill_proxy_samples=fill_proxy_samples,
        mid_samples=mid_samples,
        horizons=[1.0],
        max_lag_seconds=0.25,
    )

    assert len(result["BID"][1.0]) == 1
    assert math.isclose(result["BID"][1.0][0], 0.0, abs_tol=1e-12)


def test_post_fill_move_skips_missing_entry_mid():
    fill_proxy_samples = [
        {"fill_time": 100.0, "fill_price": 99.95, "entry_mid": None, "side": "BID"},
    ]

    mid_samples = [
        (101.003, 100.0),
    ]

    result = build_post_fill_move_samples(fill_proxy_samples, mid_samples, [1.0], 0.25)

    assert result["BID"][1.0] == []
    assert result["ASK"][1.0] == []


def main():
    test_build_markout_samples()

    print(
        "PASS - BID/ASK markout samples built correctly"
    )

    test_missing_horizon_stays_empty()

    print(
        "PASS - missing horizons remain empty"
    )

    print(
        "\nAll markout-sample tests passed."
    )

    test_post_fill_move_removes_entry_edge()
    print("PASS - post-fill move removes entry edge")

    test_post_fill_move_skips_missing_entry_mid()
    print("PASS - missing entry mid produces no post-fill sample")


if __name__ == "__main__":
    main()