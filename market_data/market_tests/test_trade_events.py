from collections import deque

from market_data.market_files.mexc_client import (
    calculate_flow_5s,
)


def test_trade_window_and_trade_events_are_independent():
    event = (
        1000,       # received_ms
        900,        # exchange_timestamp_ms
        "sell",     # taker side
        0.25,       # amount
        100.0,      # price
    )

    trade_window = deque([
        event,
    ])

    trade_events = deque([
        event,
    ])

    assert len(trade_window) == 1
    assert len(trade_events) == 1

    # A now_ms sufficientemente lontano
    # deve far scadere il trade dalla finestra 5s.
    buy_volume, sell_volume = calculate_flow_5s(
        trade_window,
        now_ms=7000,
    )

    assert buy_volume == 0.0
    assert sell_volume == 0.0

    # Il buffer del flow è stato ripulito.
    assert len(trade_window) == 0

    # Il buffer degli eventi invece è indipendente:
    # nessuno lo ha ancora consumato.
    assert len(trade_events) == 1

    assert trade_events[0] == event


def test_trade_events_can_be_consumed_separately():
    trade_events = deque([
        (
            1000,
            900,
            "sell",
            0.25,
            100.0,
        ),
        (
            2000,
            1900,
            "buy",
            0.10,
            101.0,
        ),
    ])

    first_event = trade_events.popleft()

    assert first_event == (
        1000,
        900,
        "sell",
        0.25,
        100.0,
    )

    assert len(trade_events) == 1

    assert trade_events[0] == (
        2000,
        1900,
        "buy",
        0.10,
        101.0,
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