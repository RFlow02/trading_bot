"""Last public trade reference at a decision cutoff; no second deduplication.

Fed only with trades the pinned driver already accepted (MarketEventAdapter).
Exchange time decides "last"; availability at D bounds what may be seen.
"""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal

from market_data.market_files.mexc_feed_evidence import ReceiveClock


@dataclass(frozen=True)
class LastTradeReference:
    """Latest public trade(s) by exchange time among those available at D.

    prices keeps every distinct price at that millisecond: aggregated deals do
    not order same-millisecond trades, so the ambiguity is kept, not resolved.
    """
    prices: tuple
    exchange_timestamp_ms: int
    trade_ids: tuple
    latest_available: ReceiveClock
    candidates: int


class LastTradeTracker:
    """Bounded window of driver-accepted trades; no second deduplication.

    Fed by MarketEventAdapter with trades the driver already accepted, including
    pre-session ones. A query at D only sees trades whose original availability
    precedes D: arrival order never decides "last", exchange time does.
    """

    def __init__(self, capacity=256):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("positive trade window required")
        self._trades = deque(maxlen=capacity)
        self.observed = 0

    def observe(self, *, trade_id, price, exchange_timestamp_ms, available):
        if type(price) is not Decimal or not price.is_finite() or price <= 0:
            raise ValueError("original positive decimal trade price required")
        if type(exchange_timestamp_ms) is not int or type(available) is not ReceiveClock:
            raise ValueError("original trade time and availability required")
        self._trades.append((exchange_timestamp_ms, price, trade_id, available))
        self.observed += 1

    def reference(self, decision):
        if type(decision) is not ReceiveClock:
            raise ValueError("original decision observation required")
        usable = [item for item in self._trades if item[3].monotonic_after_ns <= decision.monotonic_before_ns]
        if not usable:
            return None
        latest = max(item[0] for item in usable)
        tied = [item for item in usable if item[0] == latest]
        return LastTradeReference(tuple(sorted({item[1] for item in tied})), latest, tuple(item[2] for item in tied),
            max((item[3] for item in tied), key=lambda clock: clock.monotonic_after_ns), len(usable))
