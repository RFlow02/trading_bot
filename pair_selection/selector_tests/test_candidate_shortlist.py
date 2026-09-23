from pair_selection.selector_files.market_universe_updated import (
    build_candidate_shortlist,
)


def build_market(
    symbol,
    market_id,
    amount_min=0.001,
    cost_min=1.0,
):
    return {
        "symbol": symbol,
        "id": market_id,
        "quote": "USDT",
        "spot": True,
        "active": True,

        "info": {
            "orderTypes": [
                "LIMIT",
                "LIMIT_MAKER",
            ]
        },

        "limits": {
            "amount": {
                "min": amount_min,
            },
            "cost": {
                "min": cost_min,
            },
        },
    }


def test_candidate_shortlist():
    markets = {
        "AAA/USDT": build_market(
            "AAA/USDT",
            "AAAUSDT",
        ),

        "BBB/USDT": build_market(
            "BBB/USDT",
            "BBBUSDT",
        ),

        "CCC/USDT": build_market(
            "CCC/USDT",
            "CCCUSDT",
        ),

        "DDD/USDT": build_market(
            "DDD/USDT",
            "DDDUSDT",
        ),
    }

    api_symbols = {
        "AAAUSDT",
        "BBBUSDT",
        "CCCUSDT",
        "DDDUSDT",
    }

    tickers = {
        # Spread circa 10 bps
        # Volume = 5M
        "AAA/USDT": {
            "bid": 99.95,
            "ask": 100.05,
            "quoteVolume": 5_000_000.0,
        },

        # Spread circa 20 bps
        # Volume = 2M
        "BBB/USDT": {
            "bid": 99.90,
            "ask": 100.10,
            "quoteVolume": 2_000_000.0,
        },

        # Spread valido, ma volume troppo basso
        "CCC/USDT": {
            "bid": 99.80,
            "ask": 100.20,
            "quoteVolume": 50_000.0,
        },

        # Volume enorme, ma spread troppo piccolo
        "DDD/USDT": {
            "bid": 99.999,
            "ask": 100.001,
            "quoteVolume": 10_000_000.0,
        },
    }

    symbols = build_candidate_shortlist(
        markets=markets,
        api_symbols=api_symbols,
        tickers=tickers,
        budget=10.0,
        min_quote_volume=100_000.0,
        min_spread_bps=0.5,
        max_spread_bps=50.0,
        count=2,
    )

    
    assert symbols == [
        "AAA/USDT",
        "BBB/USDT",
    ]


def main():
    test_candidate_shortlist()

    print(
        "PASS - candidate shortlist built correctly"
    )

    print(
        "\nAll candidate shortlist tests passed."
    )


if __name__ == "__main__":
    main()