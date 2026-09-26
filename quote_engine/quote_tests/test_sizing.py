import pytest
import math

from quote_engine.quote_files.sizing import (
    SizingConfig,
    cap_target_notionals_by_depth,
)


def test_depth_caps_only_thin_side():
    result = cap_target_notionals_by_depth(
        bid_depth=500,
        ask_depth=2000,
        bid_target_notional=10,
        ask_target_notional=10,
        max_depth_participation_ratio=0.01,
    )

    assert result == (5, 10)


def test_abundant_depth_does_not_increase_targets():
    result = cap_target_notionals_by_depth(
        bid_depth=5000,
        ask_depth=5000,
        bid_target_notional=10,
        ask_target_notional=10,
        max_depth_participation_ratio=0.01,
    )

    assert result == (10, 10)


def test_zero_bid_depth_disables_bid():
    result = cap_target_notionals_by_depth(
        bid_depth=0,
        ask_depth=2000,
        bid_target_notional=10,
        ask_target_notional=10,
        max_depth_participation_ratio=0.01,
    )

    assert result == (0, 10)


def test_zero_targets_remain_zero():
    result = cap_target_notionals_by_depth(
        bid_depth=1000,
        ask_depth=1000,
        bid_target_notional=0,
        ask_target_notional=0,
        max_depth_participation_ratio=0.01,
    )

    assert result == (0, 0)


def test_participation_ratio_one_is_valid():
    result = cap_target_notionals_by_depth(
        bid_depth=5,
        ask_depth=20,
        bid_target_notional=10,
        ask_target_notional=10,
        max_depth_participation_ratio=1.0,
    )

    assert result == (5, 10)


def test_negative_bid_depth_raises():
    try:
        cap_target_notionals_by_depth(
            bid_depth=-1,
            ask_depth=1000,
            bid_target_notional=10,
            ask_target_notional=10,
            max_depth_participation_ratio=0.01,
        )
        assert False

    except ValueError:
        pass


def test_negative_ask_depth_raises():
    try:
        cap_target_notionals_by_depth(
            bid_depth=1000,
            ask_depth=-1,
            bid_target_notional=10,
            ask_target_notional=10,
            max_depth_participation_ratio=0.01,
        )
        assert False

    except ValueError:
        pass


def test_negative_target_raises():
    try:
        cap_target_notionals_by_depth(
            bid_depth=1000,
            ask_depth=1000,
            bid_target_notional=-10,
            ask_target_notional=10,
            max_depth_participation_ratio=0.01,
        )
        assert False

    except ValueError:
        pass


def test_zero_participation_ratio_raises():
    try:
        cap_target_notionals_by_depth(
            bid_depth=1000,
            ask_depth=1000,
            bid_target_notional=10,
            ask_target_notional=10,
            max_depth_participation_ratio=0,
        )
        assert False

    except ValueError:
        pass


def test_participation_ratio_above_one_raises():
    try:
        cap_target_notionals_by_depth(
            bid_depth=1000,
            ask_depth=1000,
            bid_target_notional=10,
            ask_target_notional=10,
            max_depth_participation_ratio=1.01,
        )
        assert False

    except ValueError:
        pass


def test_nonfinite_inputs_raise():
    invalid_values = [
        math.nan,
        math.inf,
        -math.inf,
    ]

    for invalid_value in invalid_values:
        try:
            cap_target_notionals_by_depth(
                bid_depth=invalid_value,
                ask_depth=1000,
                bid_target_notional=10,
                ask_target_notional=10,
                max_depth_participation_ratio=0.01,
            )
            assert False

        except ValueError:
            pass

def test_sizing_config_valid_ratio():
    config = SizingConfig(
        max_depth_participation_ratio=0.01,
    )

    assert config.max_depth_participation_ratio == 0.01


def test_sizing_config_rejects_zero_ratio():
    try:
        SizingConfig(
            max_depth_participation_ratio=0,
        )
        assert False

    except ValueError:
        pass


def test_sizing_config_rejects_bool_ratio():
    try:
        SizingConfig(
            max_depth_participation_ratio=True,
        )
        assert False
    except ValueError:
        pass


def test_depth_sizing_rejects_bool_ratio():
    try:
        cap_target_notionals_by_depth(
            bid_depth=1000.0,
            ask_depth=1000.0,
            bid_target_notional=10.0,
            ask_target_notional=10.0,
            max_depth_participation_ratio=True,
        )
        assert False
    except ValueError:
        pass


def test_depth_sizing_rejects_unrepresentable_integer_with_value_error():
    # Before the shared helper, 10**1000 escaped as OverflowError.
    with pytest.raises(ValueError):
        cap_target_notionals_by_depth(
            bid_depth=10**1000,
            ask_depth=1000,
            bid_target_notional=10,
            ask_target_notional=10,
            max_depth_participation_ratio=0.5,
        )
