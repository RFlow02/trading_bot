import contextlib
from collections import deque
import io
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import ccxt
from market_data.market_files import market_observer as observer
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_client import create_raw_state, is_state_ready
from research.research_files.research_readiness import CapabilityObservation, capabilities
from research.run_pair_selection import parser, observation_parameters, validate_arguments


def raw_quotes():
    raw = create_raw_state()
    raw.update(best_bid=99.9, best_ask=100.1, bid_quantity=2, ask_quantity=3,
               bid_depth=500, ask_depth=700, ticker_timestamp_ms=1000, depth_timestamp_ms=1000,
               ticker_received_ms=1000, depth_received_ms=1000,
               buy_volume_5s=0., sell_volume_5s=0., flow_updated_ms=1000)
    raw['_book_status'] = SimpleNamespace(state=BookValidity.ACTIVE, book_lineage_id=1, transport_generation=1)
    return raw


class CapabilityTests(unittest.TestCase):
    def test_quotes_can_be_ready_without_a_trade_but_v1_and_markouts_cannot(self):
        raw = raw_quotes()
        self.assertEqual(capabilities(raw, 1000), dict(BOOK_READY=True, TICKER_READY=True,
                                                       TRADE_READY=False, MARKOUT_READY=False))
        self.assertFalse(is_state_ready(raw))

    def test_active_is_not_fresh_and_future_missing_or_nonfinite_clocks_fail(self):
        raw = raw_quotes()
        self.assertFalse(capabilities(raw, 3001)['BOOK_READY'])
        self.assertTrue(capabilities(raw, 3000)['BOOK_READY'])
        for value in (None, float('nan'), float('inf'), 1001):
            raw['depth_received_ms'] = value
            self.assertFalse(capabilities(raw, 1000)['BOOK_READY'])

    def test_no_status_no_lineage_or_disconnect_cannot_grant_book_ready(self):
        for change in ('unknown', 'lineage', 'disconnect'):
            raw = raw_quotes()
            if change == 'unknown': raw.pop('_book_status')
            if change == 'lineage': raw['_book_status'].book_lineage_id = 0
            if change == 'disconnect': raw['_book_status'].state = BookValidity.FAIL_STOP
            self.assertFalse(capabilities(raw, 1000)['BOOK_READY'])

    def test_checkpoint_is_copied_and_capacity_failure_is_explicit(self):
        raw = raw_quotes()
        stream = dict(raw_state=raw, trade_events=deque())
        evidence = CapabilityObservation(row_limit=1)
        evidence.capture('X/USDT', stream, 1000, 'OBSERVATION')
        raw['best_bid'] = 1
        self.assertEqual(evidence.rows[0]['raw']['best_bid'], 99.9)
        evidence.capture('X/USDT', stream, 1000, 'OBSERVATION')
        self.assertEqual(evidence.summary()['status'], 'UNAVAILABLE')
        self.assertEqual(len(evidence.rows), 1)

    def test_flag_cannot_be_enabled_in_default_discovery(self):
        args = parser().parse_args(['--selector-config', 'unused', '--research-capabilities'])
        with self.assertRaises(ValueError): validate_arguments(args)


class ObserverTests(unittest.IsolatedAsyncioTestCase):
    async def run_observer(self, research):
        raw = raw_quotes()
        stream = dict(raw_state=raw, trade_events=deque(), trade_window=deque(), tasks=[])
        e = SimpleNamespace(load_markets=AsyncMock(), precisionMode=ccxt.TICK_SIZE,
                            market=lambda s: dict(precision=dict(price=.01)))
        args = parser().parse_args(['--selector-config', 'unused'])
        parameters = observation_parameters(args, 3)
        parameters['max_warmup_attempts'] = 2
        result = CapabilityObservation() if research else None
        evidence = {}
        with patch.object(observer, 'start_market_streams', AsyncMock(return_value={'X/USDT': stream})), \
                patch.object(observer, 'stop_market_streams', AsyncMock()), \
                patch.object(observer.asyncio, 'sleep', AsyncMock()), \
                patch.object(observer.time, 'time', return_value=1.), contextlib.redirect_stdout(io.StringIO()):
            try:
                profiles = await observer.observe_pair_profiles(e, ['X/USDT'], sample_evidence=evidence,
                                      research_observation=result, **parameters)
            except (TimeoutError, ValueError):
                profiles = []
        return profiles, evidence, result

    async def test_no_trade_research_collects_quotes_without_native_profile_or_proxy(self):
        profiles, evidence, result = await self.run_observer(True)
        self.assertEqual(profiles, [])
        self.assertEqual(len([r for r in result.rows if r['phase'] == 'OBSERVATION']), 3)
        self.assertTrue(all(r['capabilities']['BOOK_READY'] for r in result.rows))
        self.assertEqual(evidence['X/USDT']['observation_buffer']['fill_proxy_samples'], [])
        self.assertEqual(evidence['X/USDT']['observation_buffer']['mid_samples'], [])

    async def test_off_retains_the_original_warmup_failure(self):
        profiles, evidence, result = await self.run_observer(False)
        self.assertEqual(profiles, [])
        self.assertIsNone(result)
        self.assertEqual(evidence['X/USDT']['observation_buffer']['mid_samples'], [])
