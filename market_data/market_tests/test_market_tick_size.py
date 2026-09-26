"""Offline metadata, startup ordering and caller ownership regressions."""
import asyncio
import contextlib
import importlib
import io
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

import ccxt
from market_data.market_files import market_observer as observer


class FakeExchange:
    precisionMode = ccxt.TICK_SIZE

    def __init__(self):
        self.load_markets = AsyncMock(return_value={})
        self.market = Mock(return_value={"precision": {"price": 0.01}})
        self.close = AsyncMock()


def arguments(exchange):
    return dict(
        exchange=exchange, symbols=["A/USDT", "B/USDT"],
        sample_interval_seconds=0, sample_attempts=0, max_warmup_attempts=0,
        max_ticker_age_ms=1000, max_depth_age_ms=1000, max_flow_age_ms=1000,
        volatility_horizon_seconds=1, volatility_window_size=1,
        max_return_lag_seconds=0.25, spread_threshold_bps=1, order_notional=10,
        max_depth_participation_ratio=0.05, volatility_thresholds_bps=[1],
        max_gap_seconds=2, markout_horizons=[1], markout_max_lag_seconds=0.25,
    )


class TickMetadataTests(unittest.TestCase):
    def test_valid_ticks_are_price_increments(self):
        exchange = FakeExchange()
        for tick in (0.0001, 0.25, 1, 5):
            with self.subTest(tick=tick):
                exchange.market.return_value = {"precision": {"price": tick}}
                self.assertEqual(observer.get_market_tick_size(exchange, "A/USDT"), tick)
                exchange.market.assert_called_with("A/USDT")

    def test_invalid_ticks_are_rejected(self):
        exchange = FakeExchange()
        for tick in (None, True, False, "0.01", [], 0, -1, float('nan'), float('inf'), -float('inf'), 10**400):
            with self.subTest(tick=tick):
                exchange.market.return_value = {"precision": {"price": tick}}
                with self.assertRaisesRegex(ValueError, 'Invalid price tick size'):
                    observer.get_market_tick_size(exchange, "A/USDT")

    def test_missing_metadata_and_wrong_mode_are_rejected(self):
        exchange = FakeExchange()
        for metadata in ({}, {"precision": None}, {"precision": []}, {"precision": {}}):
            with self.subTest(metadata=metadata):
                exchange.market.return_value = metadata
                with self.assertRaises(ValueError):
                    observer.get_market_tick_size(exchange, "A/USDT")
        exchange.precisionMode = ccxt.SIGNIFICANT_DIGITS
        with self.assertRaisesRegex(ValueError, 'TICK_SIZE'):
            observer.get_market_tick_size(exchange, "A/USDT")

    def test_import_does_not_construct_exchange(self):
        with patch('ccxt.mexc', side_effect=AssertionError('global sync exchange')), patch('ccxt.pro.mexc', side_effect=AssertionError('global async exchange')):
            importlib.reload(observer)


class TickStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_loaded_and_validated_before_streams(self):
        exchange = FakeExchange()
        events = []

        async def load():
            await asyncio.sleep(0)
            events.append('loaded')

        def market(symbol):
            self.assertEqual(events[0], 'loaded')
            events.append(symbol)
            return {"precision": {"price": 0.01 if symbol == 'A/USDT' else 0.25}}

        async def start(received_exchange, symbols):
            self.assertIs(received_exchange, exchange)
            self.assertEqual(events, ['loaded', 'A/USDT', 'B/USDT'])
            raise RuntimeError('startup sentinel')

        exchange.load_markets.side_effect = load
        exchange.market.side_effect = market
        with patch.object(observer, 'start_market_streams', side_effect=start):
            with self.assertRaisesRegex(RuntimeError, 'startup sentinel'):
                await observer.observe_pair_profiles(**arguments(exchange))
        exchange.load_markets.assert_awaited_once_with()
        exchange.close.assert_not_awaited()

    async def test_invalid_second_symbol_prevents_all_stream_startup(self):
        exchange = FakeExchange()
        exchange.market.side_effect = [{"precision": {"price": 0.01}}, {"precision": {"price": float('nan')}}]
        with patch.object(observer, 'start_market_streams', new_callable=AsyncMock) as start:
            with self.assertRaisesRegex(ValueError, 'B/USDT'):
                await observer.observe_pair_profiles(**arguments(exchange))
            start.assert_not_awaited()
        exchange.close.assert_not_awaited()

    async def test_load_failure_prevents_metadata_and_streams(self):
        exchange = FakeExchange()
        exchange.load_markets.side_effect = RuntimeError('metadata unavailable')
        with patch.object(observer, 'start_market_streams', new_callable=AsyncMock) as start:
            with self.assertRaisesRegex(RuntimeError, 'metadata unavailable'):
                await observer.observe_pair_profiles(**arguments(exchange))
            start.assert_not_awaited()
        exchange.market.assert_not_called()
        exchange.close.assert_not_awaited()

    async def test_live_caller_passes_and_closes_pro_exchange(self):
        from market_data.market_tests import test_live_multi_profile as live
        exchange = FakeExchange()
        exchange.fetch_tickers = AsyncMock(return_value={})
        with (
            patch.object(live.ccxtpro, 'mexc', return_value=exchange) as constructor,
            patch.object(live, 'fetch_mexc_api_symbols', new=AsyncMock(return_value=[])),
            patch.object(live, 'build_candidate_shortlist', return_value=['A/USDT']),
            patch.object(live, 'observe_pair_profiles', new=AsyncMock(side_effect=RuntimeError('observer sentinel'))) as observe,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, 'observer sentinel'):
                await live.main()
        constructor.assert_called_once_with({'newUpdates': True})
        self.assertIs(observe.await_args.kwargs['exchange'], exchange)
        exchange.close.assert_awaited_once_with()
