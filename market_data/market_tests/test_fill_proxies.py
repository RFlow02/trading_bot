from collections import deque

from market_data.market_files.market_observer import (
    create_observation_buffer,
    consume_trade_events,
)


def test_trade_events_become_fill_proxies():
    buffer = create_observation_buffer(
        "TEST/USDT"
    )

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

    consume_trade_events(
        buffer,
        trade_events,
    )

    assert len(
        trade_events
    ) == 0

    proxies = buffer[
        "fill_proxy_samples"
    ]

    assert len(proxies) == 2

    assert proxies[0][
        "fill_time"
    ] == 1.0

    assert proxies[0][
        "fill_price"
    ] == 100.0

    assert proxies[0][
        "side"
    ] == "BID"

    assert proxies[0][
        "amount"
    ] == 0.25

    assert proxies[1][
        "fill_time"
    ] == 2.0

    assert proxies[1][
        "fill_price"
    ] == 101.0

    assert proxies[1][
        "side"
    ] == "ASK"

    assert proxies[1][
        "amount"
    ] == 0.10


def main():
    test_trade_events_become_fill_proxies()

    print(
        "PASS - trade events converted to fill proxies"
    )

    print(
        "\nAll fill-proxy tests passed."
    )


if __name__ == "__main__":
    main()