"""Persist returned Paper feedback before its first OMS/Accounting application."""

from oms.oms_files.execution_response import ExecutionResponse
from paper_execution.paper_files.event_queue import EVENT_PRIORITY
from paper_execution.paper_files.paper_exchange import AdvanceResult
from paper_execution.paper_files.paper_models import ScheduledEvent
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalValidationError, _validate_text,
)
from recovery.recovery_files.prepared_batch_journal import _number


def _response(response):
    return dict(
        response_type=response.response_type.value, client_order_id=response.client_order_id,
        exchange_order_id=response.exchange_order_id, processed_at_ms=response.processed_at_ms,
        exchange_timestamp_ms=response.exchange_timestamp_ms, reason=response.reason,
        fill_id=response.fill_id,
        fill_quantity=None if response.fill_quantity is None else _number(response.fill_quantity),
        fill_price=None if response.fill_price is None else _number(response.fill_price),
    )


def _event_metadata(event):
    market = event.trade or event.book_update or event.top_of_book
    return dict(
        scheduled_at_ms=event.scheduled_at_ms, sequence_id=event.sequence_id,
        event_type=event.event_type.value, priority=EVENT_PRIORITY[event.event_type],
        client_order_id=event.client_order_id,
        market_symbol=None if market is None else market.symbol,
        market_exchange_timestamp_ms=None if market is None else market.exchange_timestamp_ms,
        trade_id=None if event.trade is None else event.trade.trade_id,
    )


def make_journal_before_apply_feedback(
    journal: DurableJournal, *, session_id: str, feedback_batch_id: str,
    observing_cycle_id: str, feedback_processed_at_ms: int | None = None, feedback_clock=None,
):
    """Return a synchronous callback accepting (AdvanceResult, local time).

    Commit one PAPER_FEEDBACK_OBSERVED record, even with no responses/events.
    Cycle identity describes observation, never the responses' originating OMS
    decision. IDs are explicit caller metadata; they do not attest ownership.
    Raw Paper response times are preserved alongside the local feedback time.
    Event metadata describes order/causality, not complete market payloads or
    Paper state. No dedup, application acknowledgment, replay, retry or Gate
    authorization is introduced. Normal return follows journal COMMIT only.
    Exactly one of feedback_processed_at_ms (v1: declared before the cycle) or
    feedback_clock (v2: the cycle's CycleClock; the callback journals the local
    feedback time it OBSERVED plus the original Clock observations) is required.
    """
    if not isinstance(journal, DurableJournal):
        raise JournalValidationError("journal must be DurableJournal")
    for value, name in ((session_id, "session_id"), (feedback_batch_id, "feedback_batch_id"),
                        (observing_cycle_id, "observing_cycle_id")):
        _validate_text(value, name)
    if (feedback_processed_at_ms is None) == (feedback_clock is None):
        raise JournalValidationError("exactly one of declared feedback time or CycleClock is required")
    if feedback_clock is None and (type(feedback_processed_at_ms) is not int or feedback_processed_at_ms < 0):
        raise JournalValidationError("feedback_processed_at_ms must be a non-negative integer")

    def before_apply_feedback(advance_result, local_processed_at_ms):
        observed = None if feedback_clock is None else feedback_clock.feedback_evidence()
        bound = feedback_processed_at_ms if observed is None else observed["feedback_processed_at_ms"]
        if type(local_processed_at_ms) is not int or local_processed_at_ms != bound:
            raise JournalValidationError("feedback local time does not match bound metadata")
        if not isinstance(advance_result, AdvanceResult):
            raise JournalValidationError("feedback must be AdvanceResult")
        if type(advance_result.final_time_ms) is not int or advance_result.final_time_ms < 0:
            raise JournalValidationError("final_time_ms must be a non-negative integer")
        if type(advance_result.execution_responses) is not tuple or any(
            not isinstance(response, ExecutionResponse) for response in advance_result.execution_responses
        ):
            raise JournalValidationError("execution_responses must be a tuple of ExecutionResponse")
        if type(advance_result.processed_events) is not tuple or any(
            not isinstance(event, ScheduledEvent) for event in advance_result.processed_events
        ):
            raise JournalValidationError("processed_events must be a tuple of ScheduledEvent")
        epoch = observed is not None and "epoch_id" in observed  # multi-epoch Clock: FEEDBACK v3
        payload = dict(
            version=1 if observed is None else 3 if epoch else 2, session_id=session_id, feedback_batch_id=feedback_batch_id,
            observing_cycle_id=observing_cycle_id, feedback_processed_at_ms=bound,
            final_time_ms=advance_result.final_time_ms,
            execution_responses=[_response(response) for response in advance_result.execution_responses],
            processed_event_metadata=[_event_metadata(event) for event in advance_result.processed_events],
        )
        if observed is not None:
            payload["clock"] = observed["clock"]
        if epoch:
            payload.update(epoch_index=observed["epoch_index"], epoch_id=observed["epoch_id"])
        return journal.append(
            session_id=session_id, record_id=feedback_batch_id, event_type="PAPER_FEEDBACK_OBSERVED",
            correlation_id=observing_cycle_id, payload=payload,
        )

    return before_apply_feedback
