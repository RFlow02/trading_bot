import math

import pytest

from market_data.market_files.mexc_client import (
    calculate_sampled_volatility_bps,
    create_raw_state, 
    update_volatility_sample,
)


def test_sampled_volatility_is_zero_for_stationary_market():
    history = [
        (0, 100.0),
        (1000, 100.0),
        (2000, 100.0),
        (3000, 100.0),
        (4000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    assert volatility == pytest.approx(0.0)


def test_sampled_volatility_detects_price_variation():
    history = [
        (0, 100.0),
        (1000, 101.0),
        (2000, 100.0),
        (3000, 101.0),
        (4000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    expected = 10000 * math.log(1.01)

    assert volatility == pytest.approx(expected)


def test_sampled_volatility_requires_full_window():
    history = [
        (0, 100.0),
        (1000, 101.0),
        (2000, 100.0),
    ]

    volatility = calculate_sampled_volatility_bps(
        history,
        window_size=4,
    )

    assert volatility is None


def test_update_volatility_sample_records_stationary_market():
    raw_state = create_raw_state()

    raw_state["best_bid"] = 99.0
    raw_state["best_ask"] = 101.0

    for timestamp_ms in (0, 1000, 2000, 3000, 4000):
        update_volatility_sample(
            raw_state,
            timestamp_ms,
            window_size=4,
        )

    assert raw_state["volatility_bps"] == pytest.approx(0.0)
    assert raw_state["volatility_updated_ms"] == 4000


def test_update_volatility_sample_detects_market_movement():
    raw_state = create_raw_state()

    mids = [
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
    ]

    for index, mid in enumerate(mids):
        raw_state["best_bid"] = mid - 0.5
        raw_state["best_ask"] = mid + 0.5

        update_volatility_sample(
            raw_state,
            index * 1000,
            window_size=4,
        )

    assert raw_state["volatility_bps"] > 0
    assert raw_state["volatility_updated_ms"] == 4000


def test_update_volatility_sample_skips_invalid_top_of_book():
    raw_state = create_raw_state()

    raw_state["best_bid"] = None
    raw_state["best_ask"] = None

    volatility = update_volatility_sample(
        raw_state,
        sample_timestamp_ms=1000,
        window_size=4,
    )

    assert volatility is None
    assert len(raw_state["volatility_mid_history"]) == 0
    assert raw_state["volatility_bps"] is None
    assert raw_state["volatility_updated_ms"] is None

def test_sampled_volatility_validates_inputs_even_during_warmup():
    for size in (0, -1, True, 1.5, None):
        with pytest.raises(ValueError, match="window_size"):
            calculate_sampled_volatility_bps([], size)
    for history in (None, 1, [(0,)], [None], [(0, 100, 200)]):
        with pytest.raises(ValueError):
            calculate_sampled_volatility_bps(history, 2)
    for value in (None, True, "100", 0, -1, float("nan"), float("inf"), 10**1000):
        with pytest.raises(ValueError, match="mid"):
            calculate_sampled_volatility_bps([(0, value)], 2)
    for timestamp in (None, True, "1000", -1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="timestamp"):
            calculate_sampled_volatility_bps([(timestamp, 100)], 2)
    for timestamps in ((0, 0), (1000, 0)):
        with pytest.raises(ValueError, match="increasing"):
            calculate_sampled_volatility_bps([(t, 100) for t in timestamps], 1)
    for mids in ((1e-300, 1e300), (1e300, 1e-300)):
        with pytest.raises(ValueError, match="representable"):
            calculate_sampled_volatility_bps(list(enumerate(mids)), 1)


def test_sampled_volatility_uses_latest_consecutive_returns_and_population_sigma():
    from statistics import pstdev
    history = [(0, 1), (1000, 100), (2000, 102), (3000, 101)]
    expected = pstdev([10000 * math.log(102 / 100), 10000 * math.log(101 / 102)])
    assert calculate_sampled_volatility_bps(history, 2) == pytest.approx(expected)
    assert calculate_sampled_volatility_bps(history, 1) == 0.0


def test_invalid_book_preserves_published_volatility_and_skips_sample():
    raw = create_raw_state()
    raw.update(best_bid=99, best_ask=101)
    update_volatility_sample(raw, 0, 1)
    update_volatility_sample(raw, 1000, 1)
    previous = list(raw["volatility_mid_history"])
    for bid, ask in ((None, 101), (True, 101), (99, "101"), (99, float("nan")),
                     (99, float("inf")), (-1, 101), (102, 101)):
        raw.update(best_bid=bid, best_ask=ask)
        assert update_volatility_sample(raw, 2000, 1) is None
        assert list(raw["volatility_mid_history"]) == previous
        assert raw["volatility_bps"] == 0.0
        assert raw["volatility_updated_ms"] == 1000
    raw.update(best_bid=100, best_ask=102)
    update_volatility_sample(raw, 3000, 1)
    assert raw["volatility_mid_history"][-1] == (3000, 101.0)


def test_update_rejects_invalid_configuration_without_mutating_history():
    raw = create_raw_state()
    raw.update(best_bid=99, best_ask=101)
    for timestamp in (None, True, -1, 1.5):
        with pytest.raises(ValueError, match="sample_timestamp"):
            update_volatility_sample(raw, timestamp, 1)
    for size in (0, True, raw["volatility_mid_history"].maxlen):
        with pytest.raises(ValueError):
            update_volatility_sample(raw, 0, size)
    assert not raw["volatility_mid_history"]
    update_volatility_sample(raw, 1000, 1)
    assert list(raw["volatility_mid_history"]) == [(1000, 100.0)]


def test_volatility_history_is_bounded_and_independent_of_ticker_history():
    from market_data.market_files.mexc_client import VOLATILITY_WINDOW_SIZE
    raw = create_raw_state()
    raw.update(best_bid=99, best_ask=101)
    assert raw["volatility_mid_history"] is not raw["ticker_history"]
    raw["ticker_history"].append((0, 999))
    for index in range(VOLATILITY_WINDOW_SIZE + 5):
        update_volatility_sample(raw, index * 1000)
    assert len(raw["volatility_mid_history"]) == VOLATILITY_WINDOW_SIZE + 1
    assert list(raw["ticker_history"]) == [(0, 999)]
    assert raw["volatility_bps"] == 0.0


def test_volatility_loop_sleeps_samples_unchanged_book_and_propagates_cancellation():
    import asyncio
    from unittest.mock import patch
    from market_data.market_files import mexc_client as client

    async def run():
        raw = create_raw_state()
        raw.update(best_bid=99, best_ask=101)
        sleeps = []
        async def sleep(delay):
            sleeps.append(delay)
            if len(sleeps) == 3:
                raise asyncio.CancelledError
        with patch.object(client.asyncio, "sleep", side_effect=sleep), patch.object(
            client.time, "time", side_effect=[1.0, 2.0]
        ), patch.object(client, "update_volatility_sample", wraps=client.update_volatility_sample) as sample:
            with pytest.raises(asyncio.CancelledError):
                await client.volatility_loop(raw)
            assert sample.call_count == 2
        assert sleeps == [client.VOLATILITY_SAMPLE_INTERVAL_SECONDS] * 3
        assert list(raw["volatility_mid_history"]) == [(1000, 100.0), (2000, 100.0)]
    asyncio.run(run())


def _assert_clock_glitch_preserves_volatility(timestamp):
    # Exercise both warm-up (None) and a populated, nonzero volatility estimate.
    for complete_window in (False, True):
        raw = create_raw_state()
        raw.update(best_bid=99, best_ask=101)
        if complete_window:
            update_volatility_sample(raw, 3000, 2)
            raw.update(best_bid=100, best_ask=102)
            update_volatility_sample(raw, 4000, 2)
            raw.update(best_bid=99, best_ask=101)
        update_volatility_sample(raw, 5000, 2)
        history = raw["volatility_mid_history"]
        previous_history = list(history)
        previous_value = raw["volatility_bps"]
        previous_updated = raw["volatility_updated_ms"]
        if complete_window:
            assert previous_value > 0
        else:
            assert previous_value is None
        raw.update(best_bid=109, best_ask=111)
        assert update_volatility_sample(raw, timestamp, 2) == previous_value
        assert raw["volatility_mid_history"] is history
        assert list(history) == previous_history
        assert raw["volatility_bps"] == previous_value
        assert raw["volatility_updated_ms"] == previous_updated
        # Sampling resumes once wall-clock time passes the last accepted sample.
        update_volatility_sample(raw, 6000, 2)
        assert history[-1] == (6000, 110.0)


def test_update_ignores_backward_timestamp_without_mutation():
    _assert_clock_glitch_preserves_volatility(4000)


def test_update_ignores_duplicate_timestamp_without_mutation():
    _assert_clock_glitch_preserves_volatility(5000)


def test_volatility_task_survives_clock_rollback_and_duplicate_then_resumes():
    import asyncio
    from unittest.mock import patch
    from market_data.market_files import mexc_client as client

    async def run():
        raw = create_raw_state()
        raw.update(best_bid=99, best_ask=101)
        processed = asyncio.Event()
        real_sleep = asyncio.sleep
        sleeps = []

        async def sample_sleep(delay):
            sleeps.append(delay)
            if len(sleeps) == 5:
                processed.set()
                await asyncio.Event().wait()
            await real_sleep(0)

        with patch.object(client.asyncio, "sleep", side_effect=sample_sleep), patch.object(
            client.time, "time", side_effect=[5.0, 4.0, 5.0, 6.0]
        ):
            task = asyncio.create_task(client.volatility_loop(raw), name="TEST:volatility")
            try:
                await asyncio.wait_for(processed.wait(), timeout=1)
                assert not task.done()
                assert client.get_stream_failure({"tasks": [task]}) is None
                assert list(raw["volatility_mid_history"]) == [(5000, 100.0), (6000, 100.0)]
                assert sleeps == [client.VOLATILITY_SAMPLE_INTERVAL_SECONDS] * 5
            finally:
                await client.stop_market_streams({"TEST": {"tasks": [task]}})
            assert task.cancelled()
    asyncio.run(run())


def test_volatility_loop_still_propagates_corrupt_history_errors():
    import asyncio
    from unittest.mock import patch
    from market_data.market_files import mexc_client as client

    async def run():
        raw = create_raw_state()
        raw.update(best_bid=99, best_ask=101)
        raw["volatility_mid_history"].extend([(5000, 100.0), (4000, 100.0)])
        async def no_delay(delay):
            pass
        with patch.object(client.asyncio, "sleep", side_effect=no_delay), patch.object(
            client.time, "time", return_value=6.0
        ):
            with pytest.raises(ValueError, match="strictly increasing"):
                await client.volatility_loop(raw)
        assert list(raw["volatility_mid_history"]) == [(5000, 100.0), (4000, 100.0)]
    asyncio.run(run())
