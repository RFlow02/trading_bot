import asyncio

import ccxt.pro

from market_data.market_files.mexc_client import (
    fetch_mexc_api_symbols,
)

from pair_selection.selector_files.market_universe_updated import (
    filter_gate0,
    filter_budget_compatible,
    prescreen_market_making_candidates,
)


async def main():
    exchange = ccxt.pro.mexc()

    budget = 10.0

    try:
        print("1 - avvio")

        # -------------------------
        # CCXT MARKETS
        # -------------------------

        markets = await exchange.load_markets()

        print(
            "2 - mercati CCXT caricati:",
            len(markets),
        )

        # -------------------------
        # MEXC API-ENABLED SYMBOLS
        # -------------------------

        api_symbols = await fetch_mexc_api_symbols(
            exchange
        )

        print(
            "3 - simboli API MEXC:",
            len(api_symbols),
        )

        # -------------------------
        # GATE 0
        # -------------------------

        eligible_markets, stats = filter_gate0(
            markets,
            api_symbols,
        )

        print("\n=== GATE 0 ===")

        for name, value in stats.items():
            print(
                name,
                ":",
                value,
            )

        print(
            "\nEligible after gate 0:",
            len(eligible_markets),
        )

        # -------------------------
        # TICKERS
        # -------------------------

        print(
            "\n4 - recupero ticker..."
        )

        tickers = await exchange.fetch_tickers()

        print(
            "Ticker ricevuti:",
            len(tickers),
        )

        # -------------------------
        # BUDGET FILTER
        # -------------------------

        compatible_markets = (
            filter_budget_compatible(
                eligible_markets,
                tickers,
                budget=budget,
            )
        )

        # -------------------------
        # MARKET-MAKING PRE-SCREEN
        # -------------------------

        prescreen_candidates = prescreen_market_making_candidates(
    compatible_markets,
    tickers,
    min_quote_volume=20_000.0,
    min_spread_bps=3.0,
    max_spread_bps=100.0,
)

        print("\n=== MARKET-MAKING PRE-SCREEN ===")

        print(
    "Candidates after pre-screen:",
    len(prescreen_candidates),
)

        print("\nTop 20 candidates:")

        for candidate in prescreen_candidates[:20]:
            print(
        candidate["symbol"],
        "| spread:",
        round(candidate["spread_bps"], 4),
        "bps",
        "| quote volume:",
        round(candidate["quote_volume"], 2),
    )

        candidate_symbols = list(
            compatible_markets.keys()
        )

        print(
            "\n=== BUDGET FILTER ==="
        )

        print(
            "Budget:",
            budget,
            "USDT",
        )

        print(
            "Budget-compatible:",
            len(candidate_symbols),
        )

        print(
            "\nFirst candidate symbols:"
        )

        for symbol in candidate_symbols[:20]:
            print(
                " ",
                symbol,
            )

        # -------------------------
        # BASIC VALIDATION
        # -------------------------

        assert len(markets) > 0
        assert len(api_symbols) > 0
        assert len(eligible_markets) > 0
        assert len(candidate_symbols) > 0
        assert len(prescreen_candidates) > 0

        print(
            "\nPASS - live market universe built"
        )

        print(
            "PASS - no hardcoded symbols required"
        )

    finally:
        await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())