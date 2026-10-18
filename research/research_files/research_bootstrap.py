"""Research-only seed scheduling experiment; all seed/nonce checks remain native.

FIRST_DELTA_SEED schedules the original load after the first cached delta, rather
than changing CCXT snapshotDelay. It has no retry and no operational integration.
"""
import asyncio
import time

from market_data.market_files.validated_mexc import ValidatedMexc, native_version
from market_data.market_files.book_integrity import BookValidity
from research.research_files.research_trade_ids import PublicTradeIdRecovery


class ResearchMexc(ValidatedMexc):
    def __init__(self, config=None, *, policy="OBSERVE", trace_limit=2048):
        if policy not in ("OBSERVE", "FIRST_DELTA_SEED"):
            raise ValueError("unknown Research bootstrap policy")
        if type(trace_limit) is not int or not 1 <= trace_limit <= 8192:
            raise ValueError("bounded positive trace limit required")
        super().__init__(config)
        self.research_policy = policy
        self.trace_limit = trace_limit
        self.research_trace = []
        self.trace_lost = 0
        self._seed_inflight = set()
        self._early_requested = set()
        self._early_tasks = set()
        self.public_trade_ids = PublicTradeIdRecovery()
        self.book_supervisor.listeners.append(self._transition_trace)

    def decode_proto_msg(self, data):
        # CCXT's own decoding is unchanged; only the wire tradeId its bundled schema drops is reattached.
        normalized = super().decode_proto_msg(data)
        self.public_trade_ids.attach(data, normalized)
        return normalized

    def _trace(self, kind, **values):
        try:
            if len(self.research_trace) >= self.trace_limit:
                self.trace_lost += 1
                return
            self.research_trace.append(dict(kind=kind, monotonic_ns=time.monotonic_ns(), **values))
        except Exception:
            self.trace_lost += 1

    def _transition_trace(self, row):
        self._trace("TRANSITION", transition=dict(row))

    def handle_order_book(self, client, message):
        # Keep the original callback and compatibility logic as the sole mutator.
        if self._intentional_close or (self.book_supervisor.current_client is not None
                                      and client is not self.book_supervisor.current_client):
            return super().handle_order_book(client, message)
        symbol = self.safe_symbol(self.safe_string_2(message, 's', 'symbol'))
        before = self.book_supervisor.register(symbol).state
        data = self.safe_dict_n(message, ['d', 'data', 'publicAggreDepths'])
        if before in (BookValidity.BOOTSTRAPPING, BookValidity.VALIDATING):
            self._trace("DELTA_RECEIVED", symbol=symbol, state=before.value,
                        head=native_version(data, ['fromVersion', 'version', 'r']),
                        tail=native_version(data, ['toVersion', 'version', 'r']))
        result = super().handle_order_book(client, message)
        if (self.research_policy == "FIRST_DELTA_SEED" and before is BookValidity.BOOTSTRAPPING
                and symbol not in self._early_requested and symbol in self.orderbooks
                and self.orderbooks[symbol].cache):
            self._early_requested.add(symbol)
            task = asyncio.create_task(self.load_order_book(client, 'orderbook:' + symbol, symbol),
                                       name='research-first-delta:' + symbol)
            self._early_tasks.add(task)
            task.add_done_callback(self._early_tasks.discard)
        return result

    async def load_order_book(self, client, messageHash, symbol, limit=None, params=None):
        if symbol in self._seed_inflight:
            self._trace("DUPLICATE_SEED_SUPPRESSED", symbol=symbol)
            return
        self._seed_inflight.add(symbol)
        book = self.orderbooks.get(symbol)
        self._trace("REST_START", symbol=symbol, cached_deltas=len(book.cache) if book is not None else 0)
        try:
            return await super().load_order_book(client, messageHash, symbol, limit, params)
        finally:
            self._seed_inflight.discard(symbol)
            status = self.book_supervisor.register(symbol)
            self._trace("REST_END", symbol=symbol, state=status.state.value,
                        nonce=status.nonce, reason=status.invalidation_reason)

    def bootstrap_report(self):
        return dict(policy=self.research_policy,
                    status="COMPLETE" if not self.trace_lost else "UNAVAILABLE",
                    lost_rows=self.trace_lost, trace=list(self.research_trace),
                    snapshot_request_count=self.snapshot_request_count,
                    snapshot_errors=list(self.snapshot_errors), seeds=list(self.bootstrap_evidence),
                    native_counts=[dict(symbol=s, classification=k, count=v)
                                   for (s, k), v in sorted(self.book_supervisor.native_counts.items())],
                    public_trade_ids=self.public_trade_ids.report(),
                    qualification="OFFLINE_SCENARIOS_ONLY; LIVE_IMPROVEMENT_NOT_DEMONSTRATED")

    async def close(self):
        tasks = list(self._early_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await super().close()
