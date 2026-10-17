"""Declared finite-trial contract: opening window and venue pre-trade reference.

Both are fixed before GENESIS, journalled inside its fingerprinted configuration
and immutable for the session. Neither changes Risk, Health, OMS, QuoteEngine or
Paper semantics: a closed window only feeds the frozen loop a zero-target quote
configuration (native QuoteEngine/OMS then plan CANCELs only) and forbids PLACE
before PREPARED. Venue checks inspect the effective PLACE commands only.
"""
from common.instrument import ETH_USDT, Instrument
from dataclasses import dataclass
from decimal import Decimal, localcontext
import json

from integration.integration_files.last_trade import LastTradeReference, LastTradeTracker  # noqa: F401 (re-export)


class TrialContractError(ValueError):
    """A declared trial contract is invalid or cannot be evaluated."""


def _positive_int(value, name, *, optional=False):
    if optional and value is None:
        return
    if type(value) is not int or value < 0:
        raise TrialContractError(f"explicit nonnegative integer {name} required")


@dataclass(frozen=True)
class OpeningWindow:
    """New exposure may be opened only while both bounds hold.

    max_opening_cycles counts completed cycles; close_at_local_ms, if given, is
    a decision-time cutoff in the owner's local Clock domain. Closure is sticky.
    """
    max_opening_cycles: int
    close_at_local_ms: int | None = None

    def __post_init__(self):
        _positive_int(self.max_opening_cycles, "max_opening_cycles")
        _positive_int(self.close_at_local_ms, "close_at_local_ms", optional=True)

    def payload(self):
        return dict(max_opening_cycles=self.max_opening_cycles, close_at_local_ms=self.close_at_local_ms)


def _decimal(value):
    result = Decimal(str(value))
    if not result.is_finite() or result <= 0:
        raise TrialContractError("positive finite venue number required")
    return result


@dataclass(frozen=True)
class VenueContract:
    """Public venue metadata observed before the trial plus last-trade freshness.

    market_json is the canonical CCXT market used by venue_preflight.check_candidate.
    The venue applies its percent band at order arrival with its own lastPrice;
    this contract can only use the last public trade available at D.
    """
    market_json: str
    max_last_trade_age_ms: int
    last_trades: LastTradeTracker
    instrument: Instrument = ETH_USDT  # not in payload(): the market row itself carries the identity

    def __post_init__(self):
        _positive_int(self.max_last_trade_age_ms, "max_last_trade_age_ms")
        if type(self.last_trades) is not LastTradeTracker or type(self.market_json) is not str:
            raise TrialContractError("canonical market and native last-trade tracker required")
        if type(self.instrument) is not Instrument:
            raise TrialContractError("explicit Instrument required")
        market = self.market
        if (market.get("symbol") != self.instrument.symbol
                or market.get("id", self.instrument.market_id) != self.instrument.market_id):
            raise TrialContractError("venue contract symbol differs")
        bands = [rule for rule in market["info"]["filters"] if rule.get("filterType") == "PERCENT_PRICE_BY_SIDE"]
        if len(bands) != 1:
            raise TrialContractError("exactly one PERCENT_PRICE_BY_SIDE filter required")

    @property
    def market(self):
        return json.loads(self.market_json)

    def payload(self):
        return dict(market=self.market, max_last_trade_age_ms=self.max_last_trade_age_ms)

    def band(self):
        rule = next(rule for rule in self.market["info"]["filters"] if rule["filterType"] == "PERCENT_PRICE_BY_SIDE")
        return _decimal(rule["bidMultiplierUp"]), _decimal(rule["askMultiplierDown"])

    def require_execution_constraints(self, constraints):
        market = self.market
        pairs = ((market["precision"]["price"], constraints.quote_constraints.tick_size, "tick"),
                 (market["precision"]["amount"], constraints.amount_step, "amount step"),
                 (market["limits"]["amount"]["min"], constraints.minimum_amount, "minimum amount"),
                 (market["limits"]["cost"]["min"], constraints.quote_constraints.minimum_order_notional, "minimum notional"))
        for venue, local, name in pairs:
            if Decimal(str(venue)) != Decimal(str(local)):
                raise TrialContractError(f"venue {name} differs from execution constraints")

    def opening_precondition(self, reference, *, exchange_upper_ms, best_bid, best_ask):
        """Openings need a fresh reference and a book inside the band for every tied price.

        A non-crossing BID is below best_ask and a non-crossing ASK above best_bid,
        so this makes any such PLACE pass the band; check_candidate still verifies
        each effective PLACE. Returns a reason code, or None when openings may proceed.
        """
        if reference is None:
            return "VENUE_LAST_TRADE_UNAVAILABLE"
        if exchange_upper_ms - reference.exchange_timestamp_ms > self.max_last_trade_age_ms:
            return "VENUE_LAST_TRADE_STALE"
        up, down = self.band()
        bid, ask = _decimal(best_bid), _decimal(best_ask)
        with localcontext() as context:
            context.prec = 40
            for last in reference.prices:
                if ask > last * (1 + up) or bid < last * (1 - down):
                    return "VENUE_BOOK_OUTSIDE_LAST_TRADE_BAND"
        return None


def trial_payload(opening_window, venue):
    if opening_window is None and venue is None:
        return None
    return dict(version=1, opening_window=None if opening_window is None else opening_window.payload(),
                venue=None if venue is None else venue.payload())
