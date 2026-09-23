from collections import deque

from market_data.market_files.mexc_client import calculate_flow_5s


def build_trade_window():
    return deque([
        (1000, 900, "buy", 0.10, 100.0),
        (2000, 1900, "sell", 0.20, 101.0),
        (4000, 3900, "buy", 0.30, 102.0),
    ])


def test_all_trades_inside_window():
    trade_window = build_trade_window()

    buy_volume, sell_volume = calculate_flow_5s(
        trade_window,
        now_ms=5000,
    )

    assert buy_volume == 0.40
    assert sell_volume == 0.20
    assert len(trade_window) == 3


def test_partial_expiration():
    trade_window = build_trade_window()

    buy_volume, sell_volume = calculate_flow_5s(
        trade_window,
        now_ms=7001,
    )

    assert buy_volume == 0.30
    assert sell_volume == 0.0
    assert len(trade_window) == 1


def test_complete_expiration():
    trade_window = build_trade_window()

    buy_volume, sell_volume = calculate_flow_5s(
        trade_window,
        now_ms=10001,
    )

    assert buy_volume == 0.0
    assert sell_volume == 0.0
    assert len(trade_window) == 0


def main():
    test_all_trades_inside_window()
    print("PASS - all trades inside window")

    test_partial_expiration()
    print("PASS - partial expiration")

    test_complete_expiration()
    print("PASS - complete expiration")

    print("\nAll flow-window tests passed.")


if __name__ == "__main__":
    main()