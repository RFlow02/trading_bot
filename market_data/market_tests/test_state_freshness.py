from market_data.market_files.mexc_client import is_state_fresh


def build_raw_state(
    ticker_received_ms=9900,
    depth_received_ms=9900,
    flow_updated_ms=9900,
):
    return {
        "ticker_received_ms": ticker_received_ms,
        "depth_received_ms": depth_received_ms,
        "flow_updated_ms": flow_updated_ms,
    }


def test_all_fresh():
    raw_state = build_raw_state()

    result = is_state_fresh(
        raw_state,
        now_ms=10000,
        max_ticker_age_ms=1000,
        max_depth_age_ms=1000,
        max_flow_age_ms=500,
    )

    assert result is True


def test_stale_ticker():
    raw_state = build_raw_state(
        ticker_received_ms=8000,
    )

    result = is_state_fresh(
        raw_state,
        now_ms=10000,
        max_ticker_age_ms=1000,
        max_depth_age_ms=1000,
        max_flow_age_ms=500,
    )

    assert result is False


def test_stale_depth():
    raw_state = build_raw_state(
        depth_received_ms=8000,
    )

    result = is_state_fresh(
        raw_state,
        now_ms=10000,
        max_ticker_age_ms=1000,
        max_depth_age_ms=1000,
        max_flow_age_ms=500,
    )

    assert result is False


def test_stale_flow():
    raw_state = build_raw_state(
        flow_updated_ms=9000,
    )

    result = is_state_fresh(
        raw_state,
        now_ms=10000,
        max_ticker_age_ms=1000,
        max_depth_age_ms=1000,
        max_flow_age_ms=500,
    )

    assert result is False


def test_missing_timestamp():
    raw_state = build_raw_state(
        ticker_received_ms=None,
    )

    result = is_state_fresh(
        raw_state,
        now_ms=10000,
        max_ticker_age_ms=1000,
        max_depth_age_ms=1000,
        max_flow_age_ms=500,
    )

    assert result is False


def main():
    test_all_fresh()
    print("PASS - all fresh")

    test_stale_ticker()
    print("PASS - stale ticker")

    test_stale_depth()
    print("PASS - stale depth")

    test_stale_flow()
    print("PASS - stale flow")

    test_missing_timestamp()
    print("PASS - missing timestamp")

    print("\nAll freshness tests passed.")


if __name__ == "__main__":
    main()

def test_fresh_volatility_cannot_mask_a_stale_ticker():
    from market_data.market_files.mexc_client import create_raw_state, update_volatility_sample
    raw = create_raw_state()
    raw.update(best_bid=99, best_ask=101, ticker_received_ms=1000,
               depth_received_ms=61000, flow_updated_ms=61000)
    for index in range(61):
        update_volatility_sample(raw, 1000 + index * 1000)
    assert raw["volatility_bps"] == 0.0
    assert raw["volatility_updated_ms"] == 61000
    assert not is_state_fresh(raw, 61000, 1000, 1000, 500)
    # Receiving the same book again is still a fresh ticker, without a price change.
    raw["ticker_received_ms"] = 61000
    assert is_state_fresh(raw, 61000, 1000, 1000, 500)


def test_future_ticker_timestamp_is_not_fresh():
    raw = build_raw_state(ticker_received_ms=10001)
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is False
    raw["ticker_received_ms"] = 10000
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is True


def test_future_depth_timestamp_is_not_fresh():
    raw = build_raw_state(depth_received_ms=10001)
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is False
    raw["depth_received_ms"] = 10000
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is True


def test_future_flow_timestamp_is_not_fresh():
    raw = build_raw_state(flow_updated_ms=10001)
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is False
    raw["flow_updated_ms"] = 10000
    assert is_state_fresh(raw, 10000, 1000, 1000, 500) is True
