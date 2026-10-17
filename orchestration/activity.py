"""Market activity versus the native freshness gates, measured before any session.

A quiet market is not an invalid feed, but the native gates (Health feed age, Risk stale
depth/ticker, venue lastTrade age) were calibrated on ETH/USDT and are frozen. This module
never changes them: it measures, on the observation that fed the Pair Selector, how often a
candidate would satisfy exactly those limits, and makes the candidate INELIGIBLE when it would
not. The limits come from the runner plan; only the minimum quotable fraction and sample count
are orchestrator policy, declared explicitly in the campaign configuration (no default).

Observable proxy (declared in every report): ages are measured on the receive clock of the
research observer (ticker/depth/trade received_ms), and samples the observer skipped as not
ready or not fresh count as not quotable. The session's own gates remain authoritative.
"""
from dataclasses import dataclass

from orchestration.contracts import ContractError, finite_number, positive_int

PROXY = "RESEARCH_OBSERVER_RECEIVE_AGES_SKIPPED_SAMPLES_NOT_QUOTABLE"


@dataclass(frozen=True)
class ActivityLimits:
    """The frozen native limits a session would apply, read from its plan."""
    max_trade_age_ms: int
    max_book_age_ms: int

    @classmethod
    def from_plan(cls, plan):
        risk = plan["risk_config"]
        book = [plan["health_policy"]["max_feed_age_ms"]]
        for name in ("stale_depth", "stale_ticker"):
            rule = risk[name]
            if rule["enabled"] and rule["veto_after_ms"] is not None:
                book.append(rule["veto_after_ms"])
        # Openings need the venue gate's fresh lastTrade at every cycle (readiness is stricter, once).
        return cls(max_trade_age_ms=plan["venue_last_trade_max_age_ms"], max_book_age_ms=min(book))

    def payload(self):
        return dict(max_trade_age_ms=self.max_trade_age_ms, max_book_age_ms=self.max_book_age_ms)


@dataclass(frozen=True)
class ActivityPolicy:
    min_samples: int
    min_quotable_fraction: float

    def __post_init__(self):
        positive_int(self.min_samples, "activity.min_samples")
        finite_number(self.min_quotable_fraction, "activity.min_quotable_fraction", low=0, high=1)
        if self.min_quotable_fraction == 0:
            raise ContractError("a zero quotable fraction would admit a market the native gates always veto")


class ActivityRecorder:
    """Bounded counters per symbol: O(symbols), never per-sample lists."""

    def __init__(self, limits):
        if type(limits) is not ActivityLimits:
            raise ContractError("explicit ActivityLimits required")
        self.limits, self.rows = limits, {}

    def _row(self, symbol):
        return self.rows.setdefault(symbol, dict(samples=0, quotable=0, trade_fresh=0, book_fresh=0,
                                                 skipped=0, run=0, longest_unquotable_run=0, mark=None))

    def observe(self, state):
        """on_market_state hook of observe_pair_profiles (and of offline fixtures)."""
        row = self._row(state.symbol)
        now = state.local_timestamp_ms
        row["mark"] = dict(bid=state.best_bid, ask=state.best_ask, observed_at_ms=now)  # last observed top only
        trade_age = None if state.trade_received_ms is None else now - state.trade_received_ms
        book_ages = [now - value for value in (state.depth_received_ms, state.ticker_received_ms) if value is not None]
        trade_ok = trade_age is not None and 0 <= trade_age <= self.limits.max_trade_age_ms
        book_ok = len(book_ages) == 2 and all(0 <= age <= self.limits.max_book_age_ms for age in book_ages)
        self._count(row, trade_ok, book_ok)

    def skipped(self, symbol, count):
        """Observer samples not taken (not ready / not fresh): each is an unquotable sample."""
        row = self._row(symbol)
        for _ in range(positive_int(count, "skipped", zero=True)):
            self._count(row, False, False, skipped=True)

    @staticmethod
    def _count(row, trade_ok, book_ok, skipped=False):
        row["samples"] += 1
        row["skipped"] += skipped
        row["trade_fresh"] += trade_ok
        row["book_fresh"] += book_ok
        if trade_ok and book_ok:
            row["quotable"] += 1
            row["run"] = 0
        else:
            row["run"] += 1
            row["longest_unquotable_run"] = max(row["longest_unquotable_run"], row["run"])

    def marks(self):
        """{symbol: {bid, ask, observed_at_ms}}: the last observed top per symbol (for prudent valuation)."""
        return {symbol: row["mark"] for symbol, row in self.rows.items() if row["mark"] is not None}

    def summary(self, symbol):
        row = self.rows.get(symbol)
        if row is None or row["samples"] == 0:
            return dict(symbol=symbol, samples=0, quotable_fraction=None, trade_fresh_fraction=None,
                        book_fresh_fraction=None, skipped=0, longest_unquotable_run=0, limits=self.limits.payload(),
                        proxy=PROXY)
        n = row["samples"]
        return dict(symbol=symbol, samples=n, quotable_fraction=row["quotable"] / n,
                    trade_fresh_fraction=row["trade_fresh"] / n, book_fresh_fraction=row["book_fresh"] / n,
                    skipped=row["skipped"], longest_unquotable_run=row["longest_unquotable_run"],
                    limits=self.limits.payload(), proxy=PROXY)


def activity_gate(summary, policy, limits):
    """PASS only on enough samples, measured against the plan's limits, at or above the declared fraction."""
    if type(policy) is not ActivityPolicy:
        raise ContractError("explicit ActivityPolicy required")
    if summary is None or summary["samples"] < policy.min_samples or summary["quotable_fraction"] is None:
        return dict(status="UNKNOWN", reasons=["ACTIVITY_SAMPLES_INSUFFICIENT"], evidence=summary)
    if summary["limits"] != limits.payload():
        return dict(status="UNKNOWN", reasons=["ACTIVITY_MEASURED_AGAINST_OTHER_LIMITS"], evidence=summary)
    if summary["quotable_fraction"] < policy.min_quotable_fraction:
        reasons = ["MARKET_INACTIVE_FOR_FROZEN_FRESHNESS_LIMITS"]
        if summary["trade_fresh_fraction"] < policy.min_quotable_fraction:
            reasons.append("LAST_TRADE_TOO_OLD_TOO_OFTEN")
        if summary["book_fresh_fraction"] < policy.min_quotable_fraction:
            reasons.append("BOOK_UPDATES_TOO_RARE")
        return dict(status="FAIL", reasons=reasons, evidence=summary)
    return dict(status="PASS", reasons=[], evidence=summary)
