"""Passive, instance-local MEXC book telemetry. Installed CCXT is never patched."""

import time
import ccxt.pro


def range_relation(start, tail, previous_tail):
    if start is None or tail is None:
        return 'MISSING_VERSION_FIELDS', None
    if start > tail:
        return 'INVALID_RANGE', None
    if previous_tail is None:
        return 'FIRST_OBSERVATION', None
    if start == previous_tail + 1:
        return 'CONTIGUOUS', 0
    if start > previous_tail + 1:
        return 'GAP', start-previous_tail-1
    return ('OVERLAP' if tail > previous_tail else 'BACKWARDS_OR_STALE'), 0


def snapshot_relation(start, tail, nonce):
    if None in (start, tail, nonce):
        return 'UNKNOWN'
    if tail <= nonce:
        return 'ENDS_AT_OR_BEFORE_SNAPSHOT'
    if start <= nonce < tail:
        return 'STRADDLES_SNAPSHOT'
    return 'STARTS_AFTER_SNAPSHOT'


def freeze_snapshot(book):
    return dict(bids=[list(level[:2]) for level in book['bids']],
                asks=[list(level[:2]) for level in book['asks']],
                nonce=book.get('nonce'), timestamp=book.get('timestamp'))


class StockInstrumentedMexc(ccxt.pro.mexc):
    arm = 'stock'

    def __init__(self, config=None):
        super().__init__(config or {})
        self.version_frames = []
        self.bootstrap_attempts = []
        self._received_tails = {}
        self._frame_by_delta_id = {}
        self._loading_symbols = set()
        self._pending_bootstrap = None

    def _observe(self, data, symbol, exchange_timestamp_ms=None, receive_ns=None, phase='LIVE'):
        start = self.safe_integer(data, 'fromVersion')
        tail = self.safe_integer(data, 'toVersion')
        previous = self._received_tails.get(symbol)
        relation, gap = range_relation(start, tail, previous)
        # Losing a version field invalidates the next continuity claim too.
        self._received_tails[symbol] = tail
        row = dict(index=len(self.version_frames), symbol=symbol, from_version=start,
                   to_version=tail, previous_raw_tail=previous,
                   expected_next_from=previous+1 if previous is not None else None,
                   received_monotonic_ns=receive_ns, exchange_timestamp_ms=exchange_timestamp_ms,
                   phase=phase, continuity=relation, gap_size=gap, applications=[])
        self.version_frames.append(row)
        self._frame_by_delta_id[id(data)] = row
        return row

    def handle_order_book(self, client, message):
        data = self.safe_dict_n(message, ['d', 'data', 'publicAggreDepths'])
        market_id = self.safe_string_2(message, 's', 'symbol')
        symbol = self.safe_symbol(market_id)
        stored = self.orderbooks.get(symbol)
        phase = 'BUFFERED' if stored is None or stored.get('nonce') is None else 'LIVE'
        self._observe(data, symbol, self.safe_integer_n(message, ['t', 'ts', 'sendTime']),
                      time.monotonic_ns(), phase)
        return super().handle_order_book(client, message)

    def _cache_index_impl(self, orderbook, cache):
        return super().get_cache_index(orderbook, cache)

    def _frozen_delta(self, delta):
        result = {key: delta[key] for key in ('fromVersion', 'toVersion', 'version', 'r') if key in delta}
        for side in ('bids', 'asks'):
            # Copy only update arrays, not messages/clients/native book history.
            result[side] = [dict(level) if isinstance(level, dict) else list(level) for level in delta.get(side, [])]
        return result

    def get_cache_index(self, orderbook, cache):
        index = self._cache_index_impl(orderbook, cache)
        stock_index = ccxt.pro.mexc.get_cache_index(self, orderbook, cache)
        nonce = self.safe_integer(orderbook, 'nonce')
        ranges = [dict(from_version=self.safe_integer(delta, 'fromVersion'),
                       to_version=self.safe_integer(delta, 'toVersion'),
                       snapshot_relation=snapshot_relation(self.safe_integer(delta, 'fromVersion'),
                                                           self.safe_integer(delta, 'toVersion'), nonce))
                  for delta in cache]
        attempt = dict(attempt_index=len(self.bootstrap_attempts), snapshot=freeze_snapshot(orderbook),
                       buffered_push_count=len(cache), buffered_ranges=ranges,
                       buffered_deltas=[self._frozen_delta(delta) for delta in cache],
                       stock_selected_index=stock_index, selected_index=index,
                       patched_selected_index=index if self.arm == 'patched' else None,
                       first_applied_push=None, actual_post_splice=None,
                       selected_monotonic_ns=time.monotonic_ns())
        self.bootstrap_attempts.append(attempt)
        if index >= 0:
            self._pending_bootstrap = attempt
        return index

    def _apply_delta_impl(self, orderbook, delta):
        previous = self.safe_integer(orderbook, 'nonce')
        head = self.safe_integer_n(delta, ['r', 'version', 'fromVersion'])
        ignored = head is not None and previous is not None and head < previous
        super().handle_delta(orderbook, delta)  # stock maintenance, unchanged
        return not ignored

    def handle_delta(self, orderbook, delta):
        row = self._frame_by_delta_id.get(id(delta))
        if row is None:
            # Offline tests/manual replay lack a raw receive timestamp.
            row = self._observe(delta, orderbook.get('symbol', 'OFFLINE'), phase='OFFLINE')
        previous = self.safe_integer(orderbook, 'nonce')
        applied = self._apply_delta_impl(orderbook, delta)
        stamp = time.monotonic_ns()
        bid = orderbook['bids'][0][0] if orderbook['bids'] else None
        ask = orderbook['asks'][0][0] if orderbook['asks'] else None
        application = dict(previous_local_version=previous, resulting_local_version=orderbook.get('nonce'),
                           applied=applied, applied_monotonic_ns=stamp, best_bid=bid, best_ask=ask,
                           crossed=bid >= ask if bid is not None and ask is not None else None)
        row['applications'].append(application)
        if applied and self._pending_bootstrap is not None and self._pending_bootstrap['first_applied_push'] is None:
            attempt = self._pending_bootstrap
            attempt['first_applied_push'] = dict(from_version=row['from_version'], to_version=row['to_version'],
                received_monotonic_ns=row['received_monotonic_ns'], applied_monotonic_ns=stamp,
                snapshot_relation=snapshot_relation(row['from_version'], row['to_version'], attempt['snapshot']['nonce']))

    async def load_order_book(self, client, messageHash, symbol, limit=None, params=None):
        self._loading_symbols.add(symbol)
        try:
            return await super().load_order_book(client, messageHash, symbol, limit, {} if params is None else params)
        finally:
            # Same synchronous post-splice state, before another message callback.
            if self._pending_bootstrap is not None and self.orderbooks.get(symbol, {}).get('nonce') is not None:
                self._pending_bootstrap['actual_post_splice'] = freeze_snapshot(self.orderbooks[symbol])
                self._pending_bootstrap['actual_post_splice_monotonic_ns'] = time.monotonic_ns()
            self._loading_symbols.discard(symbol)
