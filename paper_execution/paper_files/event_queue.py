from paper_execution.paper_files.paper_models import (
    ScheduledEvent,
    PaperEventType,
    AggressiveTradeEvent,
    BookLevelUpdate,
    TopOfBookUpdate,
)
from bisect import insort_right


# Order of events scheduled at the same millisecond (lower first); sequence_id
# only breaks ties inside the same priority. Market data comes before our own
# order events, so an order arriving at t does not take trades printed at t,
# a trade at t fills before a cancel effective at t (pessimistic cancel race),
# and a book update at t is visible to a place arrival at t. Trades come before
# book updates so a same-ms book update can only confirm, not pre-empt, a trade.
EVENT_PRIORITY = {
    PaperEventType.MARKET_TRADE: 0,
    PaperEventType.BOOK_UPDATE: 1,
    PaperEventType.TOP_OF_BOOK_UPDATE: 1,
    PaperEventType.PLACE_ARRIVAL: 2,
    PaperEventType.ORDER_ACK: 3,
    PaperEventType.CANCEL_ARRIVAL: 4,
    PaperEventType.CANCEL_EFFECTIVE: 5,
}


def _event_key(event):
    return event.scheduled_at_ms, EVENT_PRIORITY[event.event_type], event.sequence_id


class EventQueue:
    def __init__(self) -> None:
        self._events: list[ScheduledEvent] = []
        self._next_sequence_id = 1
    
    def schedule(self, scheduled_at_ms: int, event_type: PaperEventType, client_order_id: str | None, current_time_ms: int, trade: AggressiveTradeEvent | None = None, book_update: BookLevelUpdate | None = None, top_of_book: TopOfBookUpdate | None = None) -> ScheduledEvent:
        if scheduled_at_ms < current_time_ms:
            raise ValueError("scheduled_at_ms must be greater than or equal to current_time_ms")

        event = ScheduledEvent(scheduled_at_ms=scheduled_at_ms, sequence_id=self._next_sequence_id, event_type=event_type, client_order_id=client_order_id, trade=trade, book_update=book_update, top_of_book=top_of_book)

        insort_right(self._events, event, key=_event_key)
        self._next_sequence_id += 1

        return event

    def peek_next(self) -> ScheduledEvent | None:
        if not self._events:
            return None

        return self._events[0]

    def pending_events(self) -> tuple[ScheduledEvent, ...]:
        """Read-only snapshot in processing order; scheduling stays with the owner."""
        return tuple(self._events)

    def pop_next(self) -> ScheduledEvent | None:
        if not self._events:
            return None

        return self._events.pop(0)
