import math

from pair_selection.selector_files.pair_metrics_updated import (
    markout_profile,
)


def test_markout_profile_summary():
    bid_samples = {
        1.0: [
            1.0,
            2.0,
            -1.0,
        ],
        5.0: [
            3.0,
            -2.0,
        ],
    }

    ask_samples = {
        1.0: [
            0.5,
            -0.5,
            -1.5,
        ],
        5.0: [
            2.0,
            4.0,
        ],
    }

    profile = markout_profile(
        bid_samples,
        ask_samples,
    )

    # -------------------------
    # BID 1s
    # -------------------------

    bid_1s = profile["BID"][1.0]

    assert bid_1s["count"] == 3

    assert math.isclose(
        bid_1s["median_markout_bps"],
        1.0,
    )

    assert math.isclose(
        bid_1s["negative_ratio"],
        1 / 3,
    )

    # -------------------------
    # ASK 1s
    # -------------------------

    ask_1s = profile["ASK"][1.0]

    assert ask_1s["count"] == 3

    assert math.isclose(
        ask_1s["median_markout_bps"],
        -0.5,
    )

    assert math.isclose(
        ask_1s["negative_ratio"],
        2 / 3,
    )

    # -------------------------
    # BID 5s
    # -------------------------

    bid_5s = profile["BID"][5.0]

    assert bid_5s["count"] == 2

    assert math.isclose(
        bid_5s["median_markout_bps"],
        0.5,
    )

    assert math.isclose(
        bid_5s["negative_ratio"],
        0.5,
    )

    # -------------------------
    # ASK 5s
    # -------------------------

    ask_5s = profile["ASK"][5.0]

    assert ask_5s["count"] == 2

    assert math.isclose(
        ask_5s["median_markout_bps"],
        3.0,
    )

    assert math.isclose(
        ask_5s["negative_ratio"],
        0.0,
    )


def test_empty_horizon():
    bid_samples = {
        1.0: [],
    }

    ask_samples = {
        1.0: [],
    }

    profile = markout_profile(
        bid_samples,
        ask_samples,
    )

    assert profile["BID"][1.0] is None
    assert profile["ASK"][1.0] is None


def main():
    test_markout_profile_summary()

    print(
        "PASS - markout profile summary correct"
    )

    test_empty_horizon()

    print(
        "PASS - empty markout horizon handled"
    )

    print(
        "\nAll markout-profile tests passed."
    )


if __name__ == "__main__":
    main()