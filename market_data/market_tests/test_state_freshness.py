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