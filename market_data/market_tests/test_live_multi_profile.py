import asyncio
import ccxt.pro as ccxtpro

from market_data.market_files.mexc_client import fetch_mexc_api_symbols
from market_data.market_files.market_observer import observe_pair_profiles

from pair_selection.selector_files.market_universe_updated import (
    build_candidate_shortlist,
)

from pair_selection.selector_files.pair_selector import (
    SelectorConfig,
    select_pairs,
)


def print_markout_profiles(profiles):
    print("\n========================================")
    print("MARKOUT PROFILES")
    print("========================================")

    for profile in profiles:
        print(f"\n{profile.symbol}")

        markouts = profile.markout_profile

        if markouts is None:
            print("  No markout profile.")
            continue

        for side in ("BID", "ASK"):
            print(f"  {side}")

            side_profile = markouts.get(side, {})

            for horizon, stats in side_profile.items():
                if stats is None:
                    print(f"    {horizon}s: no valid samples")
                    continue

                print(f"    {horizon}s:")
                print(f"      count: {stats['count']}")
                print(
                    f"      median_markout_bps: "
                    f"{stats['median_markout_bps']}"
                )
                print(
                    f"      negative_ratio: "
                    f"{stats['negative_ratio']}"
                )


def print_selector_results(results):
    print("\n========================================")
    print("PAIR SELECTOR")
    print("========================================")

    for result in results:
        print(f"\n{result.symbol}")

        print(f"  eligible: {result.eligible}")
        print(f"  rankable: {result.rankable}")
        print(f"  rank: {result.rank}")
        print(f"  score: {result.score}")
        print(f"  category_scores: {result.category_scores}")

        print("  gate_results:")

        for gate_name, gate in result.gate_results.items():
            if gate.rule == "min":
                rule_symbol = ">="
            elif gate.rule == "max":
                rule_symbol = "<="
            else:
                rule_symbol = gate.rule

            print(
                f"    - {gate_name}: {gate.status} "
                f"(observed={gate.observed}, "
                f"required {rule_symbol} {gate.threshold}, "
                f"margin={gate.margin})"
            )

        if result.missing_ranking_features:
            print("  missing_ranking_features:")

            for feature_name in result.missing_ranking_features:
                print(f"    - {feature_name}")


async def main():
    exchange = ccxtpro.mexc({
        "newUpdates": True,
    })

    try:
        # ============================================================
        # 1. LOAD MEXC DATA
        # ============================================================

        print("\nLoading MEXC markets...")

        markets = await exchange.load_markets()

        print(f"Loaded markets: {len(markets)}")

        print("\nLoading MEXC API-enabled symbols...")

        api_symbols = await fetch_mexc_api_symbols(exchange)

        print(f"API-enabled symbols: {len(api_symbols)}")

        print("\nLoading tickers...")

        tickers = await exchange.fetch_tickers()

        print(f"Loaded tickers: {len(tickers)}")

        # ============================================================
        # 2. BUILD CANDIDATE SHORTLIST
        # ============================================================

        print("\nBuilding candidate shortlist...")

        symbols = build_candidate_shortlist(
            markets=markets,
            api_symbols=api_symbols,
            tickers=tickers,
            budget=10.0,
            min_quote_volume=20_000.0,
            min_spread_bps=3.0,
            max_spread_bps=100.0,
            count=10,
        )

        if not symbols:
            raise RuntimeError("Candidate shortlist is empty.")

        symbols = symbols[:5]

        print("\nSelected candidates:")

        for symbol in symbols:
            print(f"  - {symbol}")

        # ============================================================
        # 3. LIVE OBSERVATION
        # ============================================================

        print("\nStarting live observation...")

        profiles = await observe_pair_profiles(
            exchange=exchange,
            symbols=symbols,

            sample_interval_seconds=0.5,
            sample_attempts=7200,
            max_warmup_attempts=60,

            max_ticker_age_ms=2_000,
            max_depth_age_ms=2_000,
            max_flow_age_ms=2_000,

            volatility_horizon_seconds=1.0,
            volatility_window_size=5,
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

        if not profiles:
            raise RuntimeError(
                "No profiles were produced after live observation."
            )

        print(f"\nProfiles produced: {len(profiles)}")

        # ============================================================
        # 4. MARKOUT REPORT
        # ============================================================

        print_markout_profiles(profiles)

        # ============================================================
        # 5. SELECTOR CONFIG
        # ============================================================

        selector_config = SelectorConfig(
            min_window_duration=5.0,
            min_coverage_ratio=0.80,
            min_spread_mean_bps=0.0,
            min_spread_persistence_ratio=0.0,
            min_two_sided_depth_persistence=0.0,
            max_volatility_to_spread_ratio=1_000_000.0,

            markout_horizon_seconds=1.0,
            min_markout_samples_per_side=3,
        )

        # ============================================================
        # 6. RUN SELECTOR
        # ============================================================

        results = select_pairs(
            profiles,
            selector_config,
        )

        # ============================================================
        # 7. SELECTOR REPORT
        # ============================================================

        print_selector_results(results)

        print("\n========================================")
        print("LIVE MULTI-PROFILE TEST COMPLETED")
        print("========================================")

    finally:
        await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())