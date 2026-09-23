import asyncio
import time

import ccxt.pro

from market_data.market_files.mexc_client import (
    start_market_stream,
    is_state_ready,
    is_state_fresh,
)

from market_data.market_files.market_state import build_market_state


async def main():
    exchange = ccxt.pro.mexc({
        "newUpdates": True,
    })

    symbol = "ETH/USDT"
    tasks = []

    try:
        print("1 - avvio")

        await exchange.load_markets()
        print("2 - mercati caricati")

        raw_state, trade_window, trade_events, tasks = start_market_stream(
            exchange,
            symbol,
        )

        print(f"3 - market stream avviato per {symbol}")

        for _ in range(30):
            await asyncio.sleep(1)

            now_ms = int(time.time() * 1000)

            ticker_received_ms = raw_state["ticker_received_ms"]
            depth_received_ms = raw_state["depth_received_ms"]
            trade_received_ms = raw_state["trade_received_ms"]
            flow_updated_ms = raw_state["flow_updated_ms"]

            if ticker_received_ms is None:
                ticker_age_ms = None
            else:
                ticker_age_ms = now_ms - ticker_received_ms

            if depth_received_ms is None:
                depth_age_ms = None
            else:
                depth_age_ms = now_ms - depth_received_ms

            if trade_received_ms is None:
                trade_age_ms = None
            else:
                trade_age_ms = now_ms - trade_received_ms

            if flow_updated_ms is None:
                flow_age_ms = None
            else:
                flow_age_ms = now_ms - flow_updated_ms

            print("\n=== RAW STATE ===")

            print("Symbol:", symbol)

            print("Best BID:", raw_state["best_bid"])
            print("Best ASK:", raw_state["best_ask"])

            print("BID quantity:", raw_state["bid_quantity"])
            print("ASK quantity:", raw_state["ask_quantity"])

            print("BID depth:", raw_state["bid_depth"])
            print("ASK depth:", raw_state["ask_depth"])

            print("Buy volume 5s:", raw_state["buy_volume_5s"])
            print("Sell volume 5s:", raw_state["sell_volume_5s"])

            print("Trades in 5s window:", len(trade_window))

            print("Ticker age:", ticker_age_ms, "ms")
            print("Depth age:", depth_age_ms, "ms")
            print("Trade age:", trade_age_ms, "ms")
            print("Flow age:", flow_age_ms, "ms")

            ready = is_state_ready(raw_state)

            fresh = is_state_fresh(
                raw_state,
                now_ms,
                max_ticker_age_ms=1000,
                max_depth_age_ms=1000,
                max_flow_age_ms=500,
            )

            print("State ready:", ready)
            print("State fresh:", fresh)

            if ready and fresh:
                state = build_market_state(
                    symbol=symbol,
                    raw_state=raw_state,
                    local_timestamp_ms=now_ms,
                )

                print("\n=== MARKET STATE ===")
                print(state)

    finally:
        for task in tasks:
            task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True,
        )

        await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())