import math

from pair_selection.selector_files.pair_metrics_updated import (
    fixed_horizon_returns,
    log_return_bps,
)


def test_small_lag_is_accepted():
    samples = [
        (100.000, 100.0),
        (101.003, 101.0),
    ]

    returns = fixed_horizon_returns(
        samples,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    expected = log_return_bps(
        100.0,
        101.0,
    )

    assert len(returns) == 1
    assert math.isclose(
        returns[0],
        expected,
    )


def test_lag_inside_tolerance_is_accepted():
    samples = [
        (100.000, 100.0),
        (101.200, 102.0),
    ]

    returns = fixed_horizon_returns(
        samples,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    expected = log_return_bps(
        100.0,
        102.0,
    )

    assert len(returns) == 1
    assert math.isclose(
        returns[0],
        expected,
    )


def test_excessive_lag_is_rejected():
    samples = [
        (100.000, 100.0),
        (101.600, 102.0),
    ]

    returns = fixed_horizon_returns(
        samples,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    assert returns == []


def test_first_sample_after_target_is_used():
    samples = [
        (100.000, 100.0),

        # Troppo presto per horizon 1s
        (100.900, 105.0),

        # Primo sample valido dopo il target
        (101.003, 101.0),

        # Anche questo sarebbe nella tolleranza,
        # ma non deve essere usato
        (101.100, 110.0),
    ]

    returns = fixed_horizon_returns(
        samples,
        horizon_seconds=1.0,
        max_lag_seconds=0.25,
    )

    expected = log_return_bps(
        100.0,
        101.0,
    )

    assert len(returns) == 1
    assert math.isclose(
        returns[0],
        expected,
    )


def main():
    test_small_lag_is_accepted()
    print("PASS - small lag accepted")

    test_lag_inside_tolerance_is_accepted()
    print("PASS - lag inside tolerance accepted")

    test_excessive_lag_is_rejected()
    print("PASS - excessive lag rejected")

    test_first_sample_after_target_is_used()
    print("PASS - first sample after target used")

    print(
        "\nAll fixed-horizon return tests passed."
    )


if __name__ == "__main__":
    main()