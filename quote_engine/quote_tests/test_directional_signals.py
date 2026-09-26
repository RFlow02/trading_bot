import math

from quote_engine.quote_files.directional_signals import calculate_flow_imbalance, calculate_order_book_imbalance


def assert_raises_value_error(function, *args):
    try:
        function(*args)
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def test_flow_imbalance_balanced_flow():
    result = calculate_flow_imbalance(10, 10)

    assert result == 0.0


def test_flow_imbalance_buy_pressure():
    result = calculate_flow_imbalance(15, 5)

    assert result == 0.5


def test_flow_imbalance_max_sell_pressure():
    result = calculate_flow_imbalance(0, 20)

    assert result == -1.0


def test_flow_imbalance_max_buy_pressure():
    result = calculate_flow_imbalance(20, 0)

    assert result == 1.0


def test_flow_imbalance_no_flow_returns_none():
    result = calculate_flow_imbalance(0, 0)

    assert result is None


def test_flow_imbalance_rejects_negative_values():
    assert_raises_value_error(calculate_flow_imbalance, -1, 10)
    assert_raises_value_error(calculate_flow_imbalance, 10, -1)


def test_flow_imbalance_rejects_nonfinite_values():
    assert_raises_value_error(calculate_flow_imbalance, math.nan, 10)
    assert_raises_value_error(calculate_flow_imbalance, 10, math.inf)


def test_flow_imbalance_rejects_invalid_types():
    assert_raises_value_error(calculate_flow_imbalance, True, 10)
    assert_raises_value_error(calculate_flow_imbalance, "10", 10)


def test_order_book_imbalance_balanced_depth():
    result = calculate_order_book_imbalance(100, 100)

    assert result == 0.0


def test_order_book_imbalance_bid_pressure():
    result = calculate_order_book_imbalance(300, 100)

    assert result == 0.5


def test_order_book_imbalance_max_ask_pressure():
    result = calculate_order_book_imbalance(0, 50)

    assert result == -1.0


def test_order_book_imbalance_max_bid_pressure():
    result = calculate_order_book_imbalance(50, 0)

    assert result == 1.0


def test_order_book_imbalance_no_depth_returns_none():
    result = calculate_order_book_imbalance(0, 0)

    assert result is None


def test_order_book_imbalance_rejects_negative_values():
    assert_raises_value_error(calculate_order_book_imbalance, -1, 100)
    assert_raises_value_error(calculate_order_book_imbalance, 100, -1)


def test_order_book_imbalance_rejects_nonfinite_values():
    assert_raises_value_error(calculate_order_book_imbalance, math.nan, 100)
    assert_raises_value_error(calculate_order_book_imbalance, 100, math.inf)


def test_order_book_imbalance_rejects_invalid_types():
    assert_raises_value_error(calculate_order_book_imbalance, True, 100)
    assert_raises_value_error(calculate_order_book_imbalance, "100", 100)