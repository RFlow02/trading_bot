"""Offline public-only exchange fixtures; every unsupported/auth API fails loudly."""

import asyncio
import threading

from replay.replay_files.raw_market_models import RawRecordType
from replay.replay_files.raw_market_recorder import RawMarketRecorder

SYMBOL = "TEST/USDT"


def ticker():
    return dict(symbol=SYMBOL, timestamp=900, bid=99, ask=101, bidVolume=2, askVolume=3, id="ticker-1")


def book():
    return dict(symbol=SYMBOL, timestamp=900, bids=[[99, 2], [98, 3], [97, 4]],
                asks=[[101, 3], [102, 4], [103, 5]], nonce=12345)


def trades():
    return [dict(symbol=SYMBOL, timestamp=900, side="buy", price=101, amount=0.2, id="trade-1"),
            dict(symbol=SYMBOL, timestamp=901, side="sell", price=99, amount=0.3, id=None)]


class FakePublicExchange:
    newUpdates = True

    def __init__(self, *, fail_trade=False, boundary_clock=None):
        self.calls = []
        self.closed = False
        self.fail_trade = fail_trade
        self.boundary_clock = boundary_clock
        self.delivered = set()
        self.batches = {"ticker": ticker(), "book": book(), "trade": trades()}

    async def load_markets(self):
        self.calls.append("load_markets")
        return {SYMBOL: {"symbol": SYMBOL, "spot": True}}

    def market(self, symbol):
        self.calls.append("market")
        assert symbol == SYMBOL
        return {"symbol": symbol, "spot": True}

    async def _watch(self, family, symbol):
        assert symbol == SYMBOL
        self.calls.append("watch_" + family)
        if family not in self.delivered:
            self.delivered.add(family)
            if self.boundary_clock is not None:
                self.boundary_clock[0] = {"ticker": 1000, "book": 2000, "trade": 3000}[family]
            return self.batches[family]
        if family == "trade" and self.fail_trade:
            raise RuntimeError("offline public trade stream failed")
        await asyncio.Event().wait()

    async def watch_ticker(self, symbol):
        return await self._watch("ticker", symbol)

    async def watch_order_book(self, symbol):
        return await self._watch("book", symbol)

    async def watch_trades(self, symbol):
        return await self._watch("trade", symbol)

    async def fetch_time(self):
        self.calls.append("fetch_time")
        return 1000

    async def close(self):
        self.calls.append("close")
        self.closed = True

    def __getattr__(self, name):
        raise AssertionError(f"unexpected API, including auth/order calls: {name}")


class SlowRecorder(RawMarketRecorder):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.entered, self.release = threading.Event(), threading.Event()

    def _write_record(self, output, record):
        if record.record_type is RawRecordType.MARKET_TICKER:
            self.entered.set()
            if not self.release.wait(3):
                raise TimeoutError("test did not release slow writer")
        super()._write_record(output, record)


class FailedRecorder(RawMarketRecorder):
    def _write_record(self, output, record):
        if record.record_type is RawRecordType.MARKET_TICKER:
            raise OSError("offline disk failure")
        super()._write_record(output, record)


async def settle_streams(streams):
    for _ in range(10):
        if all(stream["raw_state"]["trade_received_ms"] is not None for stream in streams.values()):
            return
        await asyncio.sleep(0)
    raise AssertionError("fake exchanges did not deliver their first batch")
