import asyncio

import ccxt.pro

from market_data.market_files.mexc_client import (
    start_market_stream,
    stop_market_streams,
    entry_mid_alignment_snapshot,
    get_stream_failure,
)


SYMBOL = "XRP/USDT"
RUN_SECONDS = 60
REPORT_INTERVAL_SECONDS = 10

async def main():
    exchange = ccxt.pro.mexc()
    streams = {}

    try:
        await exchange.load_markets()

        raw_state, trade_window, trade_events, tasks = start_market_stream(
            exchange,
            SYMBOL,
        )

        streams[SYMBOL] = {
            "raw_state": raw_state,
            "trade_window": trade_window,
            "trade_events": trade_events,
            "tasks": tasks,
        }

        elapsed = 0

        while elapsed < RUN_SECONDS:
            await asyncio.sleep(REPORT_INTERVAL_SECONDS)
            elapsed += REPORT_INTERVAL_SECONDS

            failure = get_stream_failure(streams[SYMBOL])

            if failure is not None:
                raise RuntimeError(failure)

            snapshot = entry_mid_alignment_snapshot(raw_state)

            recovered = raw_state["post_trade_entry_mid_recovered"]
            unresolved = raw_state["post_trade_entry_mid_unresolved"]

            post_trade_total = recovered + unresolved

            if post_trade_total > 0:
                recovery_rate = recovered / post_trade_total
            else:
                recovery_rate = 0.0

            print(f"\n--- {SYMBOL} | {elapsed}s ---")
            print(f"total trades: {snapshot['total']}")

            for status, count in snapshot["counts"].items():
                ratio = snapshot["ratios"][status]

                print(
                    f"{status}: "
                    f"{count} "
                    f"({ratio * 100:.2f}%)"
                )

            print(f"post-trade recovered: {recovered}")
            print(f"post-trade unresolved: {unresolved}")
            print(f"recovery rate: {recovery_rate * 100:.2f}%")

            print(
                "last:",
                snapshot["last_status"],
                snapshot["last_delta_ms"],
                "ms",
            )

    finally:
        if streams:
            await stop_market_streams(streams)

        await exchange.close()

if __name__ == "__main__":
    asyncio.run(main())