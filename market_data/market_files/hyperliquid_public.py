"""Public-only Hyperliquid REST/WS transport, shared by observation and Paper.
No credentials, account queries, exchange endpoint, wallet or signing dependency.
"""
import asyncio
import time
import hashlib
from concurrent.futures import ThreadPoolExecutor
from common.async_stream import drain_producer

from research.research_files.hyperliquid_public_data import PublicInfoClient, HttpTransport, Pacer

WS_URL = 'wss://api.hyperliquid.xyz/ws'
CHANNELS = ('l2Book', 'bbo', 'trades')


class PublicMarketClient:
    def __init__(self, network='mainnet', *, transport=None):
        if network != 'mainnet':
            raise ValueError('public transport is explicitly mainnet market data only; no testnet fallback')
        self.client = PublicInfoClient(transport or HttpTransport(), Pacer(), [])

    def metadata(self):
        return self.client.query(dict(type='spotMetaAndAssetCtxs'))

    def closed_candles(self, coin, known_at_wall_ms, bars=100, interval='15m'):
        steps={'5m':300000,'15m':900000}
        if type(coin) is not str or type(bars) is not int or not 76 <= bars <= 1500 or interval not in steps:
            raise ValueError('bounded closed-candle warmup required')
        step=steps[interval]
        values=self.client.query(dict(type='candleSnapshot',req=dict(coin=coin,interval=interval,
            startTime=known_at_wall_ms-(bars+1)*step,endTime=known_at_wall_ms)),bars+1)
        return [x for x in values if x['T'] < known_at_wall_ms]

    def l2_book(self, coin):
        """One public l2Book snapshot (REST): {'coin', 'time', 'levels': [bids, asks]}."""
        if type(coin) is not str:
            raise ValueError('coin required')
        return self.client.query(dict(type='l2Book', coin=coin))

    def exchange_time(self):
        """Server time (ms) of the public exchangeStatus query: the Hyperliquid Clock source.

        Measured 2026-10-23 against NTP: it trails the true request instant by about 160-310 ms
        (a block-time stamp, not "now"); the Clock profile declares the skew explicitly.
        """
        value = self.client.query(dict(type='exchangeStatus'))
        if type(value) is not dict or type(value.get('time')) is not int or value['time'] <= 0:
            raise ValueError('exchangeStatus time required')
        return value['time']

    def minute_candles(self, coin, start_ms, end_ms):
        """Closed and forming 1m candles whose minute overlaps [start_ms, end_ms]; at most 120 minutes."""
        if type(coin) is not str or type(start_ms) is not int or type(end_ms) is not int or not 0 < start_ms <= end_ms:
            raise ValueError('explicit candle interval required')
        first, last = start_ms // 60000 * 60000, end_ms // 60000 * 60000
        if (last - first) // 60000 >= 120:
            raise ValueError('minute candle interval too long')
        values = self.client.query(dict(type='candleSnapshot', req=dict(coin=coin, interval='1m',
            startTime=first, endTime=last + 59999)), (last - first) // 60000 + 1)
        return [x for x in values if first <= x['t'] <= last]


def prepare_public_frames():
    """Local dependency bootstrap only: no socket, session or subscription."""
    import aiohttp
    return aiohttp


async def public_frames(coins, seconds, *, queue_size=256, max_reconnects=3,l2_fast=False,stop_event=None):
    """One bounded reader queue / connection for all instruments and consumers.

    Gaps are emitted explicitly; observers invalidate and Paper may halt. A
    reconnect is not a trade backfill. Queue overflow is terminal, never eviction.
    """
    aiohttp=prepare_public_frames()
    if type(l2_fast) is not bool:raise ValueError('explicit boolean L2 feed mode required')
    if not coins or len(set(coins))!=len(coins) or len(coins)>100:
        raise ValueError('1..100 distinct metadata coins required')
    if not 0 < seconds <= 7*86400 or type(queue_size) is not int or not 1 <= queue_size <= 4096:
        raise ValueError('bounded duration and queue required')
    end=time.monotonic()+seconds;queue=asyncio.Queue(queue_size)

    async def reader():
        reconnects=0
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None,connect=20)) as client:
                while time.monotonic()<end and not (stop_event and stop_event.is_set()):
                    try:
                        async with client.ws_connect(WS_URL,heartbeat=15,max_msg_size=2*1024*1024) as ws:
                            for coin in coins:
                                for channel in CHANNELS:
                                    subscription=dict(type=channel,coin=coin)
                                    if channel=='l2Book' and l2_fast:subscription['fast']=True
                                    await ws.send_json(dict(method='subscribe',subscription=subscription))
                            while time.monotonic()<end and not (stop_event and stop_event.is_set()):
                                timeout=min(20,max(.01,end-time.monotonic()))
                                try:message=await ws.receive(timeout=timeout)
                                except asyncio.TimeoutError:
                                    if time.monotonic()>=end:break
                                    await ws.send_json(dict(method='ping'));continue
                                if message.type!=aiohttp.WSMsgType.TEXT:
                                    if message.type in (aiohttp.WSMsgType.CLOSE,aiohttp.WSMsgType.CLOSED,aiohttp.WSMsgType.ERROR):
                                        raise ConnectionError('public WebSocket closed')
                                    continue
                                raw=message.json();channel=raw.get('channel')
                                if channel not in CHANNELS:continue
                                queue.put_nowait(dict(channel=channel,data=raw['data'],
                                    received_ms=time.monotonic_ns()//1000000,received_wall_ms=time.time_ns()//1000000,
                                    wire_sha256=hashlib.sha256(message.data.encode()).hexdigest(),wire_text=message.data))
                        break
                    except asyncio.QueueFull:
                        raise RuntimeError('PUBLIC_FEED_QUEUE_OVERFLOW')
                    except (aiohttp.ClientError,ConnectionError,OSError) as error:
                        reconnects+=1
                        queue.put_nowait(dict(channel='gap',data=dict(reason=type(error).__name__,generation=reconnects),
                            received_ms=time.monotonic_ns()//1000000,received_wall_ms=time.time_ns()//1000000))
                        if reconnects>max_reconnects:raise RuntimeError('PUBLIC_FEED_RECONNECT_BUDGET_EXHAUSTED') from error
                        await asyncio.sleep(min(2**(reconnects-1),8))
        finally:
            # Do not block forever putting a sentinel into a full queue after failure.
            pass

    task=asyncio.create_task(reader())
    try:
        async for frame in drain_producer(queue,task):yield frame
    finally:
        if not task.done():task.cancel()
        await asyncio.gather(task,return_exceptions=True)


# Optional preparation hook: a different stream can supply its own local bootstrap.
public_frames.prepare=prepare_public_frames
public_frames.supports_stop_event=True


class SerialWorker:
    """One owner thread for SQLite and the serial simulation; network remains responsive."""
    def __init__(self):self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='stark-paper')
    async def call(self,function,*args):
        return await asyncio.get_running_loop().run_in_executor(self.executor,function,*args)
    def close(self):self.executor.shutdown(wait=True)
