import asyncio
import time

import ccxt.pro

from market_data.market_files.mexc_client import (
    start_market_streams,
    stop_market_streams,
    is_state_ready,
    is_state_fresh,
)

from market_data.market_files.market_state import (
    build_market_state,
)

from market_data.market_files.market_observer import (
    create_observation_buffer,
    record_market_state,
)

from pair_selection.selector_files.pair_metrics_updated import (
    fixed_horizon_returns,
    rolling_volatility,
)

from pair_selection.selector_files.pair_selector import (
    build_pair_profile,
)


async def main():
    exchange = ccxt.pro.mexc({
        "newUpdates": True,
    })

    symbol = "BTC/USDT"

    streams = {}

    try:
        print("1 - avvio")

        await exchange.load_markets()
        print("2 - mercati caricati")

        # -------------------------
        # START MARKET STREAM
        # -------------------------

        streams = await start_market_streams(
            exchange,
            symbol,
        )

        stream = streams[symbol]
        raw_state = stream["raw_state"]

        buffer = create_observation_buffer(
            symbol
        )

        print("3 - stream avviato")
        print("4 - attendo warm-up...")

        # -------------------------
        # WARM-UP
        # -------------------------

        while True:
            await asyncio.sleep(0.5)

            now_ms = int(time.time() * 1000)

            ready = is_state_ready(
                raw_state
            )

            fresh = is_state_fresh(
                raw_state,
                now_ms,
                max_ticker_age_ms=1000,
                max_depth_age_ms=1000,
                max_flow_age_ms=500,
            )

            print(
                "Ready:",
                ready,
                "| Fresh:",
                fresh,
            )

            if ready and fresh:
                break

        print("\n5 - warm-up completato")
        print("6 - inizio osservazione live\n")

        # -------------------------
        # OBSERVATION WINDOW
        # -------------------------

        for sample_number in range(20):
            await asyncio.sleep(0.5)

            now_ms = int(time.time() * 1000)

            ready = is_state_ready(
                raw_state
            )

            fresh = is_state_fresh(
                raw_state,
                now_ms,
                max_ticker_age_ms=1000,
                max_depth_age_ms=1000,
                max_flow_age_ms=500,
            )

            if not (ready and fresh):
                print(
                    f"Sample {sample_number + 1}: skipped"
                )
                continue

            state = build_market_state(
                symbol=symbol,
                raw_state=raw_state,
                local_timestamp_ms=now_ms,
            )

            record_market_state(
                buffer,
                state,
            )

            print(
                f"Sample {sample_number + 1}: recorded"
            )

        # -------------------------
        # OBSERVATION RESULTS
        # -------------------------

        print("\n=== OBSERVATION RESULT ===")

        print(
            "Symbol:",
            buffer["symbol"],
        )

        print(
            "Window start:",
            buffer["window_start"],
        )

        print(
            "Window end:",
            buffer["window_end"],
        )

        print(
            "Spread samples:",
            len(buffer["spread_samples"]),
        )

        print(
            "BID depth samples:",
            len(buffer["bid_depth_samples"]),
        )

        print(
            "ASK depth samples:",
            len(buffer["ask_depth_samples"]),
        )

        print(
            "Mid samples:",
            len(buffer["mid_samples"]),
        )

        print(
            "\nFirst spread sample:",
            buffer["spread_samples"][0]
            if buffer["spread_samples"]
            else None,
        )

        print(
            "Last spread sample:",
            buffer["spread_samples"][-1]
            if buffer["spread_samples"]
            else None,
        )

        print(
            "\nFirst mid sample:",
            buffer["mid_samples"][0]
            if buffer["mid_samples"]
            else None,
        )

        print(
            "Last mid sample:",
            buffer["mid_samples"][-1]
            if buffer["mid_samples"]
            else None,
        )

        # -------------------------
        # FIXED-HORIZON RETURNS
        # -------------------------

        volatility_horizon_seconds = 1.0
        volatility_window_size = 5

        returns = fixed_horizon_returns(
            buffer["mid_samples"],
            horizon_seconds=volatility_horizon_seconds,
            max_lag_seconds=0.25,
        )

        print("\n=== RETURNS ===")

        print(
            "Return count:",
            len(returns),
        )

        print(
            "First returns:",
            returns[:5],
        )

        # -------------------------
        # ROLLING VOLATILITY
        # -------------------------

        volatilities = rolling_volatility(
            returns,
            window_size=volatility_window_size,
        )

        print("\n=== VOLATILITY ===")

        print(
            "Volatility count:",
            len(volatilities),
        )

        print(
            "First volatilities:",
            volatilities[:5],
        )

        # -------------------------
        # PAIR PROFILE PARAMETERS
        # -------------------------

        # Parametri temporanei per il test.
        # Non sono ancora parametri strategici definitivi.

        spread_threshold_bps = 1.0

        order_notional = 10.0

        max_depth_participation_ratio = 0.01

        volatility_thresholds_bps = [
            0.5,
            1.0,
            2.0,
        ]

        max_gap_seconds = 1.0

        # -------------------------
        # BUILD PAIR PROFILE
        # -------------------------

        profile = build_pair_profile(
            symbol=symbol,

            window_start=buffer["window_start"],
            window_end=buffer["window_end"],

            spread_samples=buffer["spread_samples"],
            bid_depth_samples=buffer["bid_depth_samples"],
            ask_depth_samples=buffer["ask_depth_samples"],

            returns=returns,
            volatilities=volatilities,

            spread_threshold_bps=spread_threshold_bps,

            order_notional=order_notional,
            max_depth_participation_ratio=max_depth_participation_ratio,

            volatility_thresholds_bps=volatility_thresholds_bps,
            volatility_horizon_seconds=volatility_horizon_seconds,
            volatility_window_size=volatility_window_size,

            max_gap_seconds=max_gap_seconds,
        )

        # -------------------------
        # PAIR PROFILE RESULTS
        # -------------------------

        print("\n=== PAIR PROFILE ===")

        print(
            "Symbol:",
            profile.symbol,
        )

        print(
            "Window duration:",
            profile.window_duration,
        )

        print(
            "Valid observation time:",
            profile.valid_observation_time,
        )

        print(
            "Coverage ratio:",
            profile.coverage_ratio,
        )

        print(
            "Sample count:",
            profile.sample_count,
        )

        print(
            "\nSpread mean bps:",
            profile.spread_mean_bps,
        )

        print(
            "Spread p25 bps:",
            profile.spread_p25_bps,
        )

        print(
            "Spread p50 bps:",
            profile.spread_p50_bps,
        )

        print(
            "Spread p75 bps:",
            profile.spread_p75_bps,
        )

        print(
            "Spread p90 bps:",
            profile.spread_p90_bps,
        )

        print(
            "Spread persistence:",
            profile.spread_persistence_ratio,
        )

        print(
            "\nRequired depth:",
            profile.required_depth,
        )

        print(
            "BID depth p25:",
            profile.bid_depth_p25,
        )

        print(
            "BID depth p50:",
            profile.bid_depth_p50,
        )

        print(
            "ASK depth p25:",
            profile.ask_depth_p25,
        )

        print(
            "ASK depth p50:",
            profile.ask_depth_p50,
        )

        print(
            "Two-sided depth persistence:",
            profile.two_sided_depth_persistence,
        )

        print(
            "\nReturn count:",
            profile.return_count,
        )

        print(
            "Volatility count:",
            profile.volatility_count,
        )

        print(
            "Sigma q50 bps:",
            profile.sigma_q50_bps,
        )

        print(
            "Sigma q90 bps:",
            profile.sigma_q90_bps,
        )

        print(
            "Sigma q99 bps:",
            profile.sigma_q99_bps,
        )

        print(
            "Heteroskedasticity ratio:",
            profile.heteroskedasticity_ratio,
        )

        print(
            "Volatility / spread:",
            profile.volatility_to_spread_ratio,
        )

        # -------------------------
        # BASIC VALIDATION
        # -------------------------

        sample_count = len(
            buffer["spread_samples"]
        )

        assert sample_count > 0

        assert len(
            buffer["bid_depth_samples"]
        ) == sample_count

        assert len(
            buffer["ask_depth_samples"]
        ) == sample_count

        assert len(
            buffer["mid_samples"]
        ) == sample_count

        assert len(returns) > 0
        assert len(volatilities) > 0

        assert profile.symbol == symbol
        assert profile.sample_count > 0
        assert profile.window_duration > 0
        assert profile.coverage_ratio >= 0

        print(
            "\nPASS - live observation collected correctly"
        )

        print(
            "PASS - fixed-horizon returns calculated"
        )

        print(
            "PASS - rolling volatility calculated"
        )

        print(
            "PASS - PairProfile built from live MEXC data"
        )

    finally:
        if streams:
            await stop_market_streams(
                streams
            )

        await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())