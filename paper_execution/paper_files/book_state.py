from decimal import Decimal
from common.quantities import add_quantities
import math

from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate, same_price


class PaperBookState:
    def __init__(self) -> None:
        self._levels: dict[tuple[str, str, float], BookLevelUpdate] = {}
        self._received_at_ms: dict[tuple[str, str, float], int | None] = {}
        # Volume traded against each known level since its last update: a
        # snapshot taken before those trades overstates the queue.
        self._traded_since_update: dict[tuple[str, str, float], Decimal] = {}
        self._tops: dict[str, TopOfBookUpdate] = {}
        self._top_received_at_ms: dict[str, int | None] = {}

    def apply_update(self, update: BookLevelUpdate, received_at_ms: int | None = None) -> None:
        if not isinstance(update, BookLevelUpdate):
            raise ValueError("update must be a BookLevelUpdate")
        if received_at_ms is not None and (type(received_at_ms) is not int or received_at_ms < 0):
            raise ValueError("received_at_ms must be None or a non-negative integer")

        key = (update.symbol, update.side, update.price)
        previous = self._levels.get(key)

        if previous is not None and update.exchange_timestamp_ms < previous.exchange_timestamp_ms:
            raise ValueError("book updates cannot move backward in exchange time")

        self._levels[key] = update
        self._received_at_ms[key] = received_at_ms
        self._traded_since_update[key] = Decimal(0)

    def record_trade(self, trade: AggressiveTradeEvent, at_price_quantity: Decimal | None = None) -> None:
        """A trade at P consumes the hit level at P and exhausts every better level.

        at_price_quantity is the part of the trade that reached the real level
        at P: volume our simulated orders absorbed is not also taken from the
        book (each unit of volume is used once). Defaults to the whole trade.
        """
        if not isinstance(trade, AggressiveTradeEvent):
            raise ValueError("trade must be an AggressiveTradeEvent")

        consumed = Decimal(str(trade.quantity)) if at_price_quantity is None else at_price_quantity

        hit_side = "BID" if trade.taker_side == "SELL" else "ASK"

        for key, level in self._levels.items():
            symbol, side, price = key

            if symbol != trade.symbol or side != hit_side:
                continue

            if same_price(price, trade.price):
                if consumed > 0:
                    self._traded_since_update[key] = add_quantities(self._traded_since_update.get(key, Decimal(0)), consumed)
            elif (price > trade.price) if hit_side == "BID" else (price < trade.price):
                self._traded_since_update[key] = Decimal(str(level.displayed_quantity))

    def get_traded_since_update(self, symbol: str, side: str, price: float) -> Decimal:
        return self._traded_since_update.get((symbol, side, price), Decimal(0))

    def levels(self, symbol: str) -> tuple[BookLevelUpdate, ...]:
        return tuple(level for (level_symbol, _, _), level in self._levels.items() if level_symbol == symbol)

    def get_level(self, symbol: str, side: str, price: float) -> BookLevelUpdate | None:
        return self._levels.get((symbol, side, price))
    def get_received_at_ms(self, symbol: str, side: str, price: float) -> int | None:
        return self._received_at_ms.get((symbol, side, price))


    def apply_top_of_book(self, update: TopOfBookUpdate, received_at_ms: int | None = None) -> None:
        if not isinstance(update, TopOfBookUpdate):
            raise ValueError("update must be a TopOfBookUpdate")
        if received_at_ms is not None and (type(received_at_ms) is not int or received_at_ms < 0):
            raise ValueError("received_at_ms must be None or a non-negative integer")

        previous = self._tops.get(update.symbol)

        if previous is not None and update.exchange_timestamp_ms < previous.exchange_timestamp_ms:
            raise ValueError("top of book updates cannot move backward in exchange time")

        self._tops[update.symbol] = update
        self._top_received_at_ms[update.symbol] = received_at_ms

    def get_top_of_book(self, symbol: str) -> TopOfBookUpdate | None:
        return self._tops.get(symbol)

    def get_top_received_at_ms(self, symbol: str) -> int | None:
        return self._top_received_at_ms.get(symbol)
