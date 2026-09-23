import asyncio
import time

import ccxt.pro

from market_data.market_files.mexc_client import (
    start_market_streams,
    stop_market_streams,
    is_state_ready,
    is_state_fresh,
)

from market_data.market_files.market_state import build_market_state


async def main():
    exchange = ccxt.pro.mexc({
        "newUpdates": True,
    })

    symbols = [
        "BTC/USDT",
        "ETH/USDT",
    ]

    streams = {}

    try:
        print("1 - avvio")

        await exchange.load_markets()

        print("2 - mercati caricati")

        streams = await start_market_streams(exchange, symbols)

        print("Stream avviati:", list(streams.keys()))

        print("3 - stream avviati:", list(streams.keys()))

        for _ in range(20):
            await asyncio.sleep(1)

            now_ms = int(time.time() * 1000)

            for symbol, stream in streams.items():
                raw_state = stream["raw_state"]
                trade_window = stream["trade_window"]

                ready = is_state_ready(raw_state)

                fresh = is_state_fresh(
                    raw_state,
                    now_ms,
                    max_ticker_age_ms=1000,
                    max_depth_age_ms=1000,
                    max_flow_age_ms=500,
                )

                print(f"\n=== {symbol} ===")

                print("Best BID:", raw_state["best_bid"])
                print("Best ASK:", raw_state["best_ask"])

                print("BID quantity:", raw_state["bid_quantity"])
                print("ASK quantity:", raw_state["ask_quantity"])

                print("BID depth:", raw_state["bid_depth"])
                print("ASK depth:", raw_state["ask_depth"])

                print(
                    "Buy volume 5s:",
                    raw_state["buy_volume_5s"],
                )

                print(
                    "Sell volume 5s:",
                    raw_state["sell_volume_5s"],
                )

                print(
                    "Trades in window:",
                    len(trade_window),
                )

                print("State ready:", ready)
                print("State fresh:", fresh)

                if ready and fresh:
                    state = build_market_state(
                        symbol=symbol,
                        raw_state=raw_state,
                        local_timestamp_ms=now_ms,
                    )

                    print("\nMarketState:")
                    print(state)

    finally:
       await stop_market_streams(streams)
       await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())