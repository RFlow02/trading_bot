"""Opt-in PUBLIC spot WS/REST measurement. No strategy, credentials or orders."""

import argparse
import asyncio
from dataclasses import dataclass
import json
import importlib.metadata
import math
import time

from market_data.market_files.mexc_client import calculate_depth
from research.run_mexc_market_capture import create_public_exchange


@dataclass(frozen=True)
class BookObservation:
    bids: tuple
    asks: tuple
    received_monotonic_ns: int
    exchange_timestamp_ms: int | None
    nonce: int | None


def copy_book(book, received_monotonic_ns):
    """Detach ladders from CCXT's mutable maintained book before any await."""
    return BookObservation(tuple(tuple(level[:2]) for level in book['bids']),
                           tuple(tuple(level[:2]) for level in book['asks']),
                           received_monotonic_ns, book.get('timestamp'), book.get('nonce'))


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _positive(value, name, allow_zero=False):
    if not _finite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f'{name} must be finite and {"nonnegative" if allow_zero else "positive"}')


def _shape(book):
    invalid = sum(len(level) != 2 or not _finite(level[0]) or level[0] <= 0
                  or not _finite(level[1]) or level[1] < 0
                  for level in book.bids + book.asks)
    sorted_ok = not invalid and (all(a[0] >= b[0] for a, b in zip(book.bids, book.bids[1:]))
                                and all(a[0] <= b[0] for a, b in zip(book.asks, book.asks[1:])))
    bid = book.bids[0][0] if book.bids and book.bids[0] and _finite(book.bids[0][0]) else None
    ask = book.asks[0][0] if book.asks and book.asks[0] and _finite(book.asks[0][0]) else None
    return dict(total_bid_levels=len(book.bids), total_ask_levels=len(book.asks),
                best_bid=bid, best_ask=ask, invalid_level_count=invalid,
                sorted_ladders=bool(sorted_ok), crossed=bid >= ask if bid is not None and ask is not None else None,
                received_monotonic_ns=book.received_monotonic_ns,
                exchange_timestamp_ms=book.exchange_timestamp_ms, nonce=book.nonce)


def _depth(book, shape, lower, upper, band_percent):
    if shape['invalid_level_count'] or not shape['sorted_ladders']:
        return dict(common_band=None, existing_calculate_depth=None, diagnostic_error='INVALID_OR_UNSORTED_LEVELS')
    bids = [level for level in book.bids if lower is not None and lower <= level[0] <= upper]
    asks = [level for level in book.asks if lower is not None and lower <= level[0] <= upper]
    common = dict(bid_level_count=len(bids), ask_level_count=len(asks),
                  bid_quote_notional=sum(p*q for p, q in bids), ask_quote_notional=sum(p*q for p, q in asks)) if lower is not None else None
    runtime = calculate_depth(dict(bids=book.bids, asks=book.asks), distance_percentage=band_percent)
    if (common and not all(_finite(common[key]) for key in ('bid_quote_notional', 'ask_quote_notional'))
            or runtime and not all(_finite(value) for value in runtime)):
        return dict(common_band=None, existing_calculate_depth=None, diagnostic_error='NONFINITE_DEPTH')
    return dict(common_band=common, existing_calculate_depth=runtime, diagnostic_error=None)


def compare_observations(ws_before, rest, ws_after, *, request_started_ns,
                         request_completed_ns, before_snapshot_ns, after_snapshot_ns,
                         rest_limit, depth_band_percent=0.5):
    """One REST-midpoint band, both WS comparisons, no simultaneity assumption."""
    _positive(depth_band_percent, 'depth_band_percent')
    if depth_band_percent >= 100:
        raise ValueError('depth_band_percent must be below 100')
    if request_completed_ns < request_started_ns:
        raise ValueError('REST completion precedes request')
    shapes = [_shape(book) for book in (ws_before, rest, ws_after)]
    reference_shape = shapes[1]
    reference = None
    if (reference_shape['best_bid'] is not None and reference_shape['best_ask'] is not None
            and reference_shape['best_bid'] > 0 and not reference_shape['crossed']
            and not reference_shape['invalid_level_count'] and reference_shape['sorted_ladders']):
        reference = reference_shape['best_bid'] + (reference_shape['best_ask'] - reference_shape['best_bid']) / 2
    # Evaluate ref +/- width to avoid rounding 100 * 1.005 below 100.5.
    width = reference * depth_band_percent / 100 if reference else None
    lower, upper = (reference-width, reference+width) if reference else (None, None)
    evidence = [dict(**shape, **_depth(book, shape, lower, upper, depth_band_percent))
                for book, shape in zip((ws_before, rest, ws_after), shapes)]
    comparisons = []
    for index in (0, 2):
        ws, rs = evidence[index], evidence[1]
        deltas = {side: ws[f'best_{side}'] - rs[f'best_{side}']
                  if ws[f'best_{side}'] is not None and rs[f'best_{side}'] is not None else None
                  for side in ('bid', 'ask')}
        common_ws, common_rest = ws['common_band'], rs['common_band']
        ratios, differences = {}, {}
        for side in ('bid', 'ask'):
            value_ws = common_ws[f'{side}_quote_notional'] if common_ws else None
            value_rest = common_rest[f'{side}_quote_notional'] if common_rest else None
            ratios[side] = value_ws/value_rest if value_ws is not None and value_rest is not None and value_rest > 0 else None
            differences[side] = value_ws-value_rest if value_ws is not None and value_rest is not None else None
        comparisons.append(dict(ws_observation='before' if index == 0 else 'after',
                                ws_minus_rest_best_bid=deltas['bid'], ws_minus_rest_best_ask=deltas['ask'],
                                ws_to_rest_depth_ratio=ratios, ws_minus_rest_depth=differences,
                                ws_receive_minus_rest_completion_ms=(ws['received_monotonic_ns']-request_completed_ns)/1e6,
                                exchange_timestamp_difference_ms=ws['exchange_timestamp_ms']-rs['exchange_timestamp_ms']
                                if ws['exchange_timestamp_ms'] is not None and rs['exchange_timestamp_ms'] is not None else None))
    if any(row['diagnostic_error'] for row in evidence) or reference is None:
        classification = 'INVALID_REFERENCE_OR_LEVELS'
    elif any(row['crossed'] for row in evidence):
        classification = 'CROSSED_BOOK'
    elif any(row['best_bid'] is None or row['best_ask'] is None for row in evidence):
        classification = 'EMPTY_BOOK_SIDE'
    elif any(row['ws_minus_rest_best_bid'] != 0 or row['ws_minus_rest_best_ask'] != 0 for row in comparisons):
        classification = 'TEMPORAL_MISMATCH'
    else:
        differences = [value for comparison in comparisons for value in comparison['ws_minus_rest_depth'].values()]
        classification = ('CONSISTENT' if all(value == 0 for value in differences)
                          else 'WS_DEPTH_LOWER' if all(value <= 0 for value in differences)
                          else 'REST_DEPTH_LOWER' if all(value >= 0 for value in differences)
                          else 'MIXED_DEPTH_DIFFERENCE')
    return dict(classification=classification, requested_rest_limit=rest_limit,
                common_band_reference='REST_MIDPOINT', common_reference_price=reference,
                depth_band_percent=depth_band_percent, common_lower_price=lower, common_upper_price=upper,
                before_snapshot_monotonic_ns=before_snapshot_ns, after_snapshot_monotonic_ns=after_snapshot_ns,
                request_started_monotonic_ns=request_started_ns, request_completed_monotonic_ns=request_completed_ns,
                rest_request_elapsed_ms=(request_completed_ns-request_started_ns)/1e6,
                before_receive_to_request_ms=(request_started_ns-ws_before.received_monotonic_ns)/1e6,
                ws_before=evidence[0], rest=evidence[1], ws_after=evidence[2], comparisons=comparisons)


async def probe_book_completeness(exchange, *, symbol='BTC/USDT', samples=3,
                                  interval_seconds=15, rest_limit=5000, depth_band_percent=0.5,
                                  startup_timeout_seconds=30):
    """Own supplied PUBLIC exchange, supervise WS task, close on every path."""
    latest = None
    ready = asyncio.Event()
    watcher = None
    observed, error = [], None

    async def watch():
        nonlocal latest
        while True:
            book = await exchange.watch_order_book(symbol)  # same normal call as depth_loop
            latest = copy_book(book, time.monotonic_ns())
            ready.set()

    try:
        if type(samples) is not int or samples < 1 or type(rest_limit) is not int or rest_limit < 1:
            raise ValueError('positive integer samples and rest_limit required')
        _positive(interval_seconds, 'interval_seconds', allow_zero=True)
        _positive(startup_timeout_seconds, 'startup_timeout_seconds')
        _positive(depth_band_percent, 'depth_band_percent')
        if depth_band_percent >= 100:
            raise ValueError('depth_band_percent must be below 100')
        if any(getattr(exchange, name, None) for name in ('apiKey', 'secret', 'password', 'uid')):
            raise ValueError('probe requires an exchange without credentials')
        await exchange.load_markets()
        if exchange.market(symbol).get('spot') is not True:
            raise ValueError('probe supports public spot symbols only')
        watcher = asyncio.create_task(watch(), name='research-public-book')
        ready_task = asyncio.create_task(ready.wait())
        try:
            done, _ = await asyncio.wait((watcher, ready_task), timeout=startup_timeout_seconds, return_when=asyncio.FIRST_COMPLETED)
            if watcher in done:
                await watcher
            if not ready.is_set():
                raise TimeoutError('no maintained WS book within startup timeout')
        finally:
            ready_task.cancel()
            await asyncio.gather(ready_task, return_exceptions=True)
        for index in range(samples):
            if index:
                await asyncio.sleep(interval_seconds)
            if watcher.done():
                await watcher
            before, before_copy_ns = latest, time.monotonic_ns()
            started = time.monotonic_ns()
            rest_book = await exchange.fetch_order_book(symbol, limit=rest_limit)
            completed = time.monotonic_ns()
            rest_observation = copy_book(rest_book, completed)
            after, after_copy_ns = latest, time.monotonic_ns()
            if watcher.done():
                await watcher
            observed.append(compare_observations(before, rest_observation, after,
                                                 request_started_ns=started, request_completed_ns=completed,
                                                 before_snapshot_ns=before_copy_ns, after_snapshot_ns=after_copy_ns,
                                                 rest_limit=rest_limit, depth_band_percent=depth_band_percent))
    except Exception as exception:
        error = f'{type(exception).__name__}: {exception}'
    finally:
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        await exchange.close()
    try:
        ccxt_version = importlib.metadata.version('ccxt')
    except importlib.metadata.PackageNotFoundError:
        ccxt_version = None
    return dict(format_id='PUBLIC_BOOK_COMPLETENESS_PROBE_V1', symbol=symbol,
                ccxt_version=ccxt_version, requested_samples=samples,
                completed_samples=len(observed), requested_rest_limit=rest_limit,
                interval_seconds=interval_seconds, error=error,
                interpretation='NON_SIMULTANEOUS_PUBLIC_BOOK_DIAGNOSTIC_NOT_TRADING_OR_PROOF_OF_NATIVE_CONTINUITY',
                classification_contract='EXACT_DEPTH_DIRECTION; ANY_BBO_DIFFERENCE_IS_TEMPORAL; NO_PRODUCTION_THRESHOLD',
                samples=observed)


def main():
    parser = argparse.ArgumentParser(description='Read-only public MEXC WS/REST book completeness diagnostic')
    parser.add_argument('--symbol', default='BTC/USDT')
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--interval-seconds', type=float, default=15)
    parser.add_argument('--rest-limit', type=int, default=5000)
    parser.add_argument('--depth-band-percent', type=float, default=0.5)
    args = parser.parse_args()
    result = asyncio.run(probe_book_completeness(create_public_exchange(), symbol=args.symbol,
                         samples=args.samples, interval_seconds=args.interval_seconds,
                         rest_limit=args.rest_limit, depth_band_percent=args.depth_band_percent))
    import ccxt
    result['ccxt_version'] = ccxt.__version__
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if result['error'] is None else 2


if __name__ == '__main__':
    raise SystemExit(main())
