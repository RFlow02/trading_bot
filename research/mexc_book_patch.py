"""Research-only translation of PR #30638 at pinned head 9533a29.

Only tail-based cache selection/stale filtering/nonce change. No resync,
reconnect, live discontinuity guard, snapshot delay or installed-code patch.
"""

from research.mexc_book_instrumentation import StockInstrumentedMexc


def patched_cache_index(exchange, orderbook, cache):
    nonce = exchange.safe_integer(orderbook, 'nonce')
    first = exchange.safe_value(cache, 0)
    first_head = exchange.safe_integer_n(first, ['r', 'version', 'fromVersion'])
    # Original guard is deliberately unchanged, exactly as in upstream PR.
    if nonce is None or first_head is None or nonce < first_head - 1:
        return -1
    for index, delta in enumerate(cache):
        tail = exchange.safe_integer_n(delta, ['toVersion', 'version', 'r'])
        if tail is not None and tail > nonce:
            return index
    return len(cache)


class PatchedInstrumentedMexc(StockInstrumentedMexc):
    arm = 'patched'

    def _cache_index_impl(self, orderbook, cache):
        return patched_cache_index(self, orderbook, cache)

    def _apply_delta_impl(self, orderbook, delta):
        previous = self.safe_integer(orderbook, 'nonce')
        tail = self.safe_integer_n(delta, ['toVersion', 'version', 'r'])
        if tail is not None and previous is not None and tail <= previous:
            return False
        orderbook['nonce'] = tail
        self.handle_bookside_delta(orderbook['asks'], self.safe_list(delta, 'asks', []))
        self.handle_bookside_delta(orderbook['bids'], self.safe_list(delta, 'bids', []))
        return True
