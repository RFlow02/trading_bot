import unittest
from market_data.market_tests.test_market_tick_size import FakeExchange
from collections import deque
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from market_data.market_files.market_observer import observe_pair_profiles


class ObserverPartialProfilesTests(unittest.IsolatedAsyncioTestCase):

    async def test_bad_pair_does_not_kill_valid_profiles(self):
        symbols = [
            "GOOD_A/USDT",
            "BAD/USDT",
            "GOOD_C/USDT",
        ]

        streams = {
            symbol: {
                "raw_state": {},
                "trade_window": deque(),
                "trade_events": deque(),
                "tasks": [],
            }
            for symbol in symbols
        }

        sample_number = {
            "GOOD_A/USDT": 0,
            "BAD/USDT": 0,
            "GOOD_C/USDT": 0,
        }

        def fake_record_market_state(buffer, state):
            symbol = buffer["symbol"]

            # BAD non produce mai campioni utilizzabili.
            if symbol == "BAD/USDT":
                return

            sample_number[symbol] += 1
            timestamp = float(sample_number[symbol])

            buffer["window_start"] = (
                buffer["window_start"]
                if buffer["window_start"] is not None
                else timestamp
            )

            buffer["window_end"] = timestamp

            buffer["spread_samples"].append(
                (timestamp, 2.0)
            )

            buffer["bid_depth_samples"].append(
                (timestamp, 10_000.0)
            )

            buffer["ask_depth_samples"].append(
                (timestamp, 10_000.0)
            )

            buffer["mid_samples"].append(
                (timestamp, 100.0 + timestamp)
            )

        def fake_build_market_state(
            symbol,
            raw_state,
            local_timestamp_ms,
        ):
            return SimpleNamespace(
                symbol=symbol,
            )

        def fake_build_pair_profile(
            symbol,
            **kwargs,
        ):
            return SimpleNamespace(
                symbol=symbol,
            )

        stop_mock = AsyncMock()

        with (
            patch(
                "market_data.market_files.market_observer.start_market_streams",
                new=AsyncMock(return_value=streams),
            ),
            patch(
                "market_data.market_files.market_observer.stop_market_streams",
                stop_mock,
            ),
            patch(
                "market_data.market_files.market_observer.asyncio.sleep",
                new=AsyncMock(),
            ),
            patch(
                "market_data.market_files.market_observer.is_state_ready",
                return_value=True,
            ),
            patch(
                "market_data.market_files.market_observer.is_state_fresh",
                return_value=True,
            ),
            patch(
                "market_data.market_files.market_observer.build_market_state",
                side_effect=fake_build_market_state,
            ),
            patch(
                "market_data.market_files.market_observer.record_market_state",
                side_effect=fake_record_market_state,
            ),
            patch(
                "market_data.market_files.market_observer.fixed_horizon_returns",
                return_value=[1.0, -1.0],
            ),
            patch(
                "market_data.market_files.market_observer.rolling_volatility",
                return_value=[1.0],
            ),
            patch(
                "market_data.market_files.market_observer.build_pair_profile",
                side_effect=fake_build_pair_profile,
            ),
        ):
            profiles = await observe_pair_profiles(
                exchange=FakeExchange(),
                symbols=symbols,
                sample_interval_seconds=0.01,
                sample_attempts=3,
                max_warmup_attempts=1,
                max_ticker_age_ms=2_000,
                max_depth_age_ms=2_000,
                max_flow_age_ms=2_000,
                volatility_horizon_seconds=1.0,
                volatility_window_size=2,
                max_return_lag_seconds=0.25,
                spread_threshold_bps=1.0,
                order_notional=10.0,
                max_depth_participation_ratio=0.01,
                volatility_thresholds_bps=[
                    0.5,
                    1.0,
                    2.0,
                ],
                max_gap_seconds=1.0,
                markout_horizons=[
                    1.0,
                    5.0,
                ],
                markout_max_lag_seconds=0.25,
            )

        returned_symbols = [
            profile.symbol
            for profile in profiles
        ]

        self.assertEqual(
            returned_symbols,
            [
                "GOOD_A/USDT",
                "GOOD_C/USDT",
            ],
        )

        self.assertNotIn(
            "BAD/USDT",
            returned_symbols,
        )

        stop_mock.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()