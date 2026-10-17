"""One immutable MEXC spot USDT instrument, injected once into the causal path.

The causal path (decoder, driver, adapter, Health, venue, evidence, replay) used to
name ETH/USDT literally. Each component now receives an Instrument and keeps ETH_USDT
as its default, so legacy behavior and bytes are unchanged. Accepting a symbol here is
not support: what may run, and in which mode, is the qualification registry's decision
(orchestration/instrument_registry.py); the runner's legacy plan schema stays ETH-only.
"""
from dataclasses import dataclass
import re

_ASSET = re.compile(r"[A-Z0-9]{1,20}\Z", re.ASCII)
_CHANNEL_KINDS = (("publicAggreDeals", "deals"), ("publicAggreDepths", "depth"),
                  ("publicAggreBookTicker", "bookTicker"))


class InstrumentError(ValueError):
    pass


@dataclass(frozen=True)
class Instrument:
    """Exact identity from venue metadata: never derived from spelling, only checked against it."""
    symbol: str
    market_id: str
    base: str
    quote: str

    def __post_init__(self):
        for value in (self.symbol, self.market_id, self.base, self.quote):
            if type(value) is not str:
                raise InstrumentError("instrument fields must be text")
        if not (_ASSET.fullmatch(self.base) and _ASSET.fullmatch(self.quote)):
            raise InstrumentError("instrument assets must be upper-case alphanumeric")
        if self.quote != "USDT":
            raise InstrumentError("only USDT spot instruments are supported")
        # MEXC spot convention, checked (a metadata row that differs is refused, not repaired).
        if self.symbol != f"{self.base}/{self.quote}" or self.market_id != self.base + self.quote:
            raise InstrumentError("instrument symbol, market id and assets disagree")

    @classmethod
    def from_market(cls, market):
        """Strictly from a CCXT market row: active MEXC spot, the four identity fields as published."""
        if type(market) is not dict:
            raise InstrumentError("market metadata row required")
        if market.get("spot") is not True or market.get("type", "spot") != "spot":
            raise InstrumentError("spot market required")
        try:
            return cls(market["symbol"], market["id"], market["base"], market["quote"])
        except KeyError as error:
            raise InstrumentError("market identity field missing: " + str(error)) from error

    def channels(self):
        """The three public 100 ms aggregate protobuf channels of this market, exactly."""
        return {body: f"spot@public.aggre.{kind}.v3.api.pb@100ms@{self.market_id}" for body, kind in _CHANNEL_KINDS}

    def payload(self):
        return dict(symbol=self.symbol, market_id=self.market_id, base=self.base, quote=self.quote)

    @classmethod
    def from_payload(cls, value):
        if type(value) is not dict or set(value) != {"symbol", "market_id", "base", "quote"}:
            raise InstrumentError("instrument payload must have exactly symbol, market_id, base, quote")
        return cls(value["symbol"], value["market_id"], value["base"], value["quote"])


ETH_USDT = Instrument("ETH/USDT", "ETHUSDT", "ETH", "USDT")


def venue_instrument(market):
    """The instrument of a verified venue market row; legacy ETH rows without identity fields stay ETH."""
    if type(market) is dict and market.get("symbol") == ETH_USDT.symbol and "id" not in market:
        return ETH_USDT
    return Instrument.from_market(market)
