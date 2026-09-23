from collections import deque

from market_data.market_files.mexc_client import (
    calculate_flow_5s,
)


def test_trade_window_and_trade_events_are_independent():
    flow_event = (
        1000,
        900,
        "sell",
        0.25,
        100.0,
    )

    trade_event = (
        1000,
        900,
        "sell",
        0.25,
        100.0,
        100.5,
    )

    trade_window = deque([flow_event])
    trade_events = deque([trade_event])

    assert len(trade_window) == 1
    assert len(trade_events) == 1

    buy_volume, sell_volume = calculate_flow_5s(trade_window, now_ms=7000)

    assert buy_volume == 0.0
    assert sell_volume == 0.0
    assert len(trade_window) == 0
    assert len(trade_events) == 1
    assert trade_events[0] == trade_event


def test_trade_events_can_be_consumed_separately():
    trade_events = deque([
        (
            1000,
            900,
            "sell",
            0.25,
            100.0,
            100.5,
        ),
        (
            2000,
            1900,
            "buy",
            0.10,
            101.0,
            100.5,
        ),
    ])

    first_event = trade_events.popleft()

    assert first_event == (
        1000,
        900,
        "sell",
        0.25,
        100.0,
        100.5,
    )

    assert len(trade_events) == 1

    assert trade_events[0] == (
        2000,
        1900,
        "buy",
        0.10,
        101.0,
        100.5,
    )


def main():
    test_trade_window_and_trade_events_are_independent()

    print(
        "PASS - trade window and trade events are independent"
    )

    test_trade_events_can_be_consumed_separately()

    print(
        "PASS - trade events can be consumed independently"
    )

    print(
        "\nAll trade-event tests passed."
    )


if __name__ == "__main__":
    main()