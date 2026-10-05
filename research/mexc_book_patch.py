"""Research-only translation of PR #30638 at pinned head 9533a29.

Only tail-based cache selection/stale filtering/nonce change. No resync,
reconnect, live discontinuity guard, snapshot delay or installed-code patch.
"""

from research.mexc_book_instrumentation import StockInstrumentedMexc


from common.mexc_book_protocol import patched_cache_index, apply_tail_delta


class PatchedInstrumentedMexc(StockInstrumentedMexc):
    arm = 'patched'

    def _cache_index_impl(self, orderbook, cache):
        return patched_cache_index(self, orderbook, cache)

    def _apply_delta_impl(self, orderbook, delta):
        return apply_tail_delta(self, orderbook, delta)
