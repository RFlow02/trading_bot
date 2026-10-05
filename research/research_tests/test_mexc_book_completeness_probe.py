import asyncio
import math
from unittest.mock import patch

from research.run_mexc_book_completeness_probe import copy_book, compare_observations, probe_book_completeness
from market_data.market_files.mexc_client import calculate_depth


def book(bids=None, asks=None):
    return dict(bids=bids if bids is not None else [[99.9, 2], [99.6, 3]],
                asks=asks if asks is not None else [[100.1, 4], [100.4, 5]], timestamp=1000, nonce=1)


def compare(before=None, rest=None, after=None):
    return compare_observations(copy_book(before or book(), 10_000_000),
                                copy_book(rest or book(), 30_000_000),
                                copy_book(after or before or book(), 25_000_000),
                                request_started_ns=12_000_000, request_completed_ns=30_000_000,
                                before_snapshot_ns=11_000_000, after_snapshot_ns=31_000_000,
                                rest_limit=5000, depth_band_percent=0.5)


def test_identical_books():
    result = compare()
    assert result['classification'] == 'CONSISTENT'
    assert all(row['ws_to_rest_depth_ratio'] == dict(bid=1, ask=1) for row in result['comparisons'])


def test_ws_missing_deep_levels():
    shallow = book([[99.9, 2]], [[100.1, 4]])
    result = compare(before=shallow)
    assert result['classification'] == 'WS_DEPTH_LOWER'
    assert result['ws_before']['common_band']['bid_level_count'] == 1
    assert result['rest']['common_band']['bid_level_count'] == 2
    assert math.isclose(result['comparisons'][0]['ws_to_rest_depth_ratio']['bid'], 199.8/(199.8+298.8))


def test_rest_missing_levels():
    result = compare(rest=book([[99.9, 2]], [[100.1, 4]]))
    assert result['classification'] == 'REST_DEPTH_LOWER'
    assert result['comparisons'][0]['ws_to_rest_depth_ratio']['ask'] > 1


def test_top_moves_retains_both_comparisons():
    result = compare(after=book([[99.8, 2]], [[100.2, 4]]))
    assert result['classification'] == 'TEMPORAL_MISMATCH'
    assert result['comparisons'][0]['ws_minus_rest_best_bid'] == 0
    assert math.isclose(result['comparisons'][1]['ws_minus_rest_best_bid'], -0.1)
    assert result['rest_request_elapsed_ms'] == 18
    assert result['comparisons'][0]['ws_receive_minus_rest_completion_ms'] == -20
    assert result['comparisons'][1]['ws_receive_minus_rest_completion_ms'] == -5


def test_common_band_both_sides_and_boundaries():
    result = compare(rest=book([[99.9, 2], [99.5, 3], [99.49, 999]], [[100.1, 4], [100.5, 5], [100.51, 999]]))
    assert result['common_reference_price'] == 100
    assert result['common_lower_price'] == 99.5
    assert math.isclose(result['common_upper_price'], 100.5)
    common = result['rest']['common_band']
    assert common['bid_level_count'] == 2 and common['ask_level_count'] == 2
    assert math.isclose(common['bid_quote_notional'], 498.3)
    assert math.isclose(common['ask_quote_notional'], 902.9)


def test_ask_ratio_and_absolute_depth_difference():
    result = compare(before=book(asks=[[100.1, 4]]))
    row = result['comparisons'][0]
    assert math.isclose(row['ws_to_rest_depth_ratio']['ask'], 400.4/902.4)
    assert math.isclose(row['ws_minus_rest_depth']['ask'], -502)
    assert row['ws_to_rest_depth_ratio']['bid'] == 1


def test_zero_rest_denominator_is_unavailable():
    result = compare(rest=book([[99.9, 0]], [[100.1, 0]]))
    assert result['comparisons'][0]['ws_to_rest_depth_ratio'] == dict(bid=None, ask=None)
    assert result['comparisons'][0]['ws_minus_rest_depth']['bid'] > 0


def test_crossed_ws_retained_as_diagnostic():
    result = compare(before=book([[100.2, 2]], [[100.1, 4]]))
    assert result['classification'] == 'CROSSED_BOOK'
    assert result['ws_before']['crossed'] is True
    assert result['ws_before']['existing_calculate_depth'] == (200.4, 400.4)


def test_crossed_rest_has_no_common_reference():
    result = compare(rest=book([[100.2, 2]], [[100.1, 4]]))
    assert result['common_reference_price'] is None
    assert result['rest']['crossed'] is True
    assert result['rest']['common_band'] is None


def test_invalid_levels_are_explicit_not_filtered_into_good_depth():
    result = compare(before=book([[99.9, 2], [99.6, float('nan')]]))
    assert result['classification'] == 'INVALID_REFERENCE_OR_LEVELS'
    assert result['ws_before']['invalid_level_count'] == 1
    assert result['ws_before']['common_band'] is None
    assert result['ws_before']['diagnostic_error'] == 'INVALID_OR_UNSORTED_LEVELS'


def test_empty_ws_side_is_retained():
    result = compare(before=book(bids=[]))
    assert result['classification'] == 'EMPTY_BOOK_SIDE'
    assert result['ws_before']['existing_calculate_depth'] is None


def test_snapshot_detaches_mutable_ccxt_ladders():
    mutable = book()
    snapshot = copy_book(mutable, 1)
    mutable['bids'][0][1] = 999
    mutable['asks'].append([101, 10])
    assert snapshot.bids[0][1] == 2 and len(snapshot.asks) == 2


def test_existing_calculate_depth_invoked_unchanged_and_secondary():
    # Touch-based runtime boundaries differ from the common REST-midpoint band.
    original = book([[99.9, 2], [99.45, 3]], [[100.1, 4], [100.55, 5]])
    with patch('research.run_mexc_book_completeness_probe.calculate_depth', wraps=calculate_depth) as call:
        result = compare(before=original, rest=original)
    assert call.call_count == 3
    assert result['rest']['common_band']['bid_level_count'] == 1
    assert result['rest']['existing_calculate_depth'] == calculate_depth(original)
    assert result['rest']['existing_calculate_depth'][0] > result['rest']['common_band']['bid_quote_notional']


class FakeExchange:
    def __init__(self, after=None, failure=None):
        self.queue = asyncio.Queue()
        self.queue.put_nowait(book())
        self.updated = asyncio.Event()
        self.after = after or book()
        self.failure = failure
        self.closed = False
        self.calls = []

    async def load_markets(self):
        self.calls.append('public_metadata')

    def market(self, symbol):
        return dict(spot=True)

    async def watch_order_book(self, symbol):
        result = await self.queue.get()
        self.updated.set()
        return result

    async def fetch_order_book(self, symbol, limit):
        self.calls.append(('public_book', symbol, limit))
        if self.failure:
            raise self.failure
        self.updated.clear()
        self.queue.put_nowait(self.after)
        await self.updated.wait()
        return book()

    async def close(self):
        self.closed = True

    def __getattr__(self, name):
        if name.startswith(('create_order', 'fetch_balance', 'load_credentials')):
            raise AssertionError('non-public action attempted')
        raise AttributeError(name)


def test_fake_exchange_samples_public_only_and_latest_after_update():
    async def exercise():
        exchange = FakeExchange(after=book([[99.8, 2]], [[100.2, 4]]))
        result = await probe_book_completeness(exchange, samples=3, interval_seconds=0)
        assert result['error'] is None and result['completed_samples'] == 3
        assert result['samples'][0]['ws_before']['best_bid'] == 99.9
        assert result['samples'][0]['ws_after']['best_bid'] == 99.8
        assert result['samples'][0]['classification'] == 'TEMPORAL_MISMATCH'
        assert exchange.closed
        assert exchange.calls == ['public_metadata'] + [('public_book', 'BTC/USDT', 5000)] * 3
    asyncio.run(exercise())


def test_unsupported_rest_limit_no_fallback_or_fake_success():
    async def exercise():
        exchange = FakeExchange(failure=ValueError('unsupported REST limit'))
        result = await probe_book_completeness(exchange, rest_limit=5000)
        assert result['completed_samples'] == 0
        assert result['error'] == 'ValueError: unsupported REST limit'
        assert exchange.closed and exchange.calls[-1][-1] == 5000
    asyncio.run(exercise())


def test_credentials_rejected_before_public_requests():
    async def exercise():
        exchange = FakeExchange()
        exchange.apiKey = 'fake-test-value'
        result = await probe_book_completeness(exchange)
        assert result['error'] == 'ValueError: probe requires an exchange without credentials'
        assert exchange.calls == [] and exchange.closed
    asyncio.run(exercise())


def test_watch_failure_propagates_and_cleans_up():
    async def exercise():
        exchange = FakeExchange()
        async def fail(_):
            raise RuntimeError('WS failed')
        exchange.watch_order_book = fail
        result = await probe_book_completeness(exchange)
        assert result['error'] == 'RuntimeError: WS failed'
        assert exchange.closed and result['completed_samples'] == 0
    asyncio.run(exercise())
