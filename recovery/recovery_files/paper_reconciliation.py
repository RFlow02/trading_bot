"""Read-only comparisons with a surviving Paper instance; never adoption."""

from dataclasses import dataclass
from enum import Enum
import json

from common.quantities import add_quantities, to_decimal
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType as ResponseType
from oms.oms_files.order_models import OrderState, OrderStatus
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PaperOrder, PaperOrderStatus
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import JournalRecord, _canonical_payload
from recovery.recovery_files.feedback_batch_journal import _event_metadata, _response
from recovery.recovery_files.history_inspection import HistoricalCandidate, RecoveryInspection, TailStatus
from recovery.recovery_files.state_bridge import _fill_registry, _require


class ComparisonStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True, slots=True)
class EvidenceCheck:
    aspect: str
    status: ComparisonStatus
    code: str
    expected: str | None = None
    observed: str | None = None


@dataclass(frozen=True, slots=True)
class OrderComparison:
    client_order_id: str
    historical_order: OrderState | None
    prepared_commands: tuple[PreparedCommand, ...]
    paper_order: PaperOrder | None
    confirmed_fill_responses: tuple[ExecutionResponse, ...]
    tail_responses: tuple[ExecutionResponse, ...]
    durable_fill_quantity: str
    unexplained_paper_fill_quantity: str | None
    checks: tuple[EvidenceCheck, ...]
    status: ComparisonStatus


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Immutable evidence with local results and explicitly incomplete coverage."""

    session_id: str | None  # historical journal session; Paper cannot expose its own
    checkpoint_id: str | None
    covered_sequence: int | None
    candidate_snapshot_sha256: str | None
    tail_status: TailStatus
    tail_records: tuple[JournalRecord, ...]
    historical_local_time_ms: int | None
    paper_time_ms: int
    paper_failed: bool
    known_exchange_lower_bound_ms: int | None
    next_event_metadata_json: str | None
    orders: tuple[OrderComparison, ...]
    checks: tuple[EvidenceCheck, ...]
    global_status: ComparisonStatus


def _status(checks):
    values = {check.status for check in checks}
    if ComparisonStatus.MISMATCH in values:
        return ComparisonStatus.MISMATCH
    if ComparisonStatus.UNRESOLVED in values:
        return ComparisonStatus.UNRESOLVED
    return ComparisonStatus.MATCH


def _check(aspect, code, expected, observed, *, unresolved=False):
    status = ComparisonStatus.UNRESOLVED if unresolved else (
        ComparisonStatus.MATCH if expected == observed else ComparisonStatus.MISMATCH)
    return EvidenceCheck(aspect, status, code, None if expected is None else str(expected),
                         None if observed is None else str(observed))


def _lifecycle(order, paper):
    if order.status is OrderStatus.PENDING_NEW:
        consistent = paper.status is PaperOrderStatus.PENDING_ARRIVAL or (
            paper.status is PaperOrderStatus.RESTING and paper.acknowledged_at_ms is None)
        return _check("lifecycle", "PENDING_NEW_ASYNC", True, consistent, unresolved=not consistent)
    if order.status in (OrderStatus.OPEN, OrderStatus.PARTIAL):
        if paper.status is PaperOrderStatus.PENDING_ARRIVAL:
            return _check("lifecycle", "ACCEPTED_ORDER_NOT_ARRIVED", True, False)
        consistent = paper.status is PaperOrderStatus.RESTING or (
            order.cancel_pending and paper.status is PaperOrderStatus.CANCEL_PENDING)
        return _check("lifecycle", "ACTIVE_LIFECYCLE", True, consistent, unresolved=not consistent)
    expected = {OrderStatus.FILLED: PaperOrderStatus.FILLED,
                OrderStatus.CANCELLED: PaperOrderStatus.REMOVED}.get(order.status)
    return _check("lifecycle", "TERMINAL_LIFECYCLE", expected, paper.status)


def _compare_order(client_id, historical, prepared, confirmed_fills, tail, prefix_responses, paper, now, ledger):
    checks = []
    terms = ([historical] if historical is not None else []) + [value.order for value in prepared]
    known = to_decimal(0)
    for response in ledger:
        known = add_quantities(known, to_decimal(response.fill_quantity))
    unexplained = None
    if paper is None:
        accepted = historical is not None and historical.status in (
            OrderStatus.OPEN, OrderStatus.PARTIAL, OrderStatus.FILLED, OrderStatus.CANCELLED)
        attested = any(response.response_type in (ResponseType.ORDER_ACCEPTED, ResponseType.FILL_RECEIVED,
                                                  ResponseType.CANCEL_CONFIRMED) for response in tail)
        rejected = historical is not None and historical.status is OrderStatus.REJECTED
        checks.append(_check("presence", "KNOWN_ORDER_MISSING" if accepted or attested else "ORDER_NOT_OBSERVABLE",
                             True if accepted or attested else None, False,
                             unresolved=not (accepted or attested or rejected)))
        if rejected and not attested:
            checks[-1] = _check("presence", "REJECTED_ORDER_NOT_OBSERVABLE", False, False)
    else:
        checks.append(_check("identity", "CLIENT_ORDER_ID", client_id, paper.client_order_id))
        if not terms:
            checks.append(_check("terms", "ORDER_CONTEXT_MISSING", None, None, unresolved=True))
        for order in terms:
            for name, expected, observed in (("symbol", order.symbol, paper.symbol),
                ("side", order.side, paper.side), ("price", to_decimal(order.price), to_decimal(paper.price)),
                ("quantity", to_decimal(order.original_quantity), to_decimal(paper.quantity))):
                checks.append(_check("terms", name.upper(), expected, observed))
            if order.exchange_order_id is not None:
                checks.append(_check("identity", "EXCHANGE_ORDER_ID", order.exchange_order_id, paper.exchange_order_id))
        if historical is not None:
            checks.append(_lifecycle(historical, paper))
            baseline = to_decimal(historical.filled_quantity)
            actual = to_decimal(paper.filled_quantity)
            if actual < baseline:
                checks.append(_check("quantity", "PAPER_CUMULATIVE_REGRESSED", baseline, actual))
            elif actual > baseline:
                checks.append(_check("quantity", "POST_CHECKPOINT_EXECUTION", baseline, actual, unresolved=True))
            else:
                checks.append(_check("quantity", "HISTORICAL_CUMULATIVE", baseline, actual))
            if historical.cancel_pending:
                checks.append(_check("cancel", "PREPARED_CANCEL_OUTCOME_UNKNOWN", True,
                                     paper.cancel_submitted_at_ms is not None, unresolved=True))
        if any(command.command.command_type.value == "CANCEL" for command in prepared):
            checks.append(_check("cancel", "TAIL_CANCEL_NOT_CONFIRMATION", None,
                                 paper.cancel_effective_at_ms, unresolved=True))
        actual = to_decimal(paper.filled_quantity)
        if actual < known:
            checks.append(_check("quantity", "DURABLE_FILLS_EXCEED_PAPER", known, actual))
        elif actual > known:
            unexplained = str(add_quantities(actual, known.copy_negate()))
            checks.append(_check("quantity", "FILL_PAYLOAD_MISSING", known, actual, unresolved=True))
        else:
            unexplained = "0"
            checks.append(_check("quantity", "DURABLE_CUMULATIVE", known, actual))
        if known > to_decimal(paper.quantity):
            checks.append(_check("quantity", "DURABLE_FILLS_EXCEED_ORDER", paper.quantity, known))
        for timestamp in (paper.submitted_at_ms, paper.arrival_at_ms, paper.acknowledged_at_ms,
                          paper.cancel_submitted_at_ms, paper.cancel_arrival_at_ms, paper.cancel_effective_at_ms):
            if timestamp is not None and timestamp > now:
                checks.append(_check("clock", "PAPER_ORDER_TIME_AFTER_CLOCK", now, timestamp))
        # Audit response times are remapped to LOCAL time. The confirmed fill
        # registry and R1-E tail retain raw EXCHANGE processing times.
        observations = [(value, False) for value in prefix_responses
                        if value.response_type is not ResponseType.FILL_RECEIVED]
        observations += [(value, True) for value in confirmed_fills] + [(value, True) for value in tail]
        for response, raw_time in observations:
            if response.exchange_order_id is not None:
                checks.append(_check("identity", "RESPONSE_EXCHANGE_ORDER_ID", response.exchange_order_id, paper.exchange_order_id))
            if response.response_type is ResponseType.ORDER_ACCEPTED:
                checks.append(_check("ack", "ACK_OBSERVABLE", True, paper.acknowledged_at_ms is not None))
                if raw_time:
                    checks.append(_check("ack", "ACK_EXCHANGE_TIME", response.processed_at_ms, paper.acknowledged_at_ms))
            elif response.response_type is ResponseType.CANCEL_CONFIRMED:
                checks.append(_check("cancel", "CANCEL_CONFIRMED_OBSERVABLE", PaperOrderStatus.REMOVED, paper.status))
                if raw_time:
                    checks.append(_check("cancel", "CANCEL_EFFECTIVE_EXCHANGE_TIME", response.processed_at_ms, paper.cancel_effective_at_ms))
            elif response.response_type is ResponseType.CANCEL_REJECTED:
                checks.append(_check("cancel", "FILLED_CANCEL_RACE", PaperOrderStatus.FILLED, paper.status))
            elif response.response_type is ResponseType.FILL_RECEIVED:
                checks.append(_check("fill", "FILL_PRICE", to_decimal(response.fill_price), to_decimal(paper.price)))
                if raw_time and response.exchange_timestamp_ms > response.processed_at_ms:
                    checks.append(_check("clock", "FILL_TIMESTAMP_AFTER_PROCESSING", response.processed_at_ms,
                                         response.exchange_timestamp_ms))
                if paper.arrival_at_ms is None or response.exchange_timestamp_ms < paper.arrival_at_ms:
                    checks.append(_check("fill", "FILL_BEFORE_ARRIVAL", paper.arrival_at_ms, response.exchange_timestamp_ms))
                if paper.cancel_effective_at_ms is not None and response.exchange_timestamp_ms > paper.cancel_effective_at_ms:
                    checks.append(_check("fill", "FILL_AFTER_CANCEL", paper.cancel_effective_at_ms, response.exchange_timestamp_ms))
            elif response.response_type is ResponseType.ORDER_REJECTED:
                checks.append(_check("lifecycle", "REJECTED_HISTORY_WITH_PAPER_ORDER", None, paper.status))
    return OrderComparison(client_id, historical, tuple(prepared), paper, tuple(confirmed_fills), tuple(tail),
                           str(known), unexplained, tuple(checks), _status(checks))


def reconcile_paper_state(inspection: RecoveryInspection, paper_exchange: PaperExchange) -> ReconciliationReport:
    """Compare only publicly observable Paper evidence under caller-owned serial access.

    Input must be the verified inspection from A.0.1. There is no process lock,
    journal scan, ownership flag, Paper advancement, tail application or adoption.
    MATCH describes one comparison, never global fill/order/session completeness.
    PaperOrder/OrderState/response DTOs are frozen; no mutable owner is exported.
    """
    _require(isinstance(inspection, RecoveryInspection) and isinstance(paper_exchange, PaperExchange),
             "reconciliation requires a RecoveryInspection and a surviving PaperExchange")
    candidate = inspection.candidate
    _require(candidate is None or isinstance(candidate, HistoricalCandidate), "invalid historical candidate")
    _require(candidate is None or (candidate.checkpoint_id == inspection.checkpoint_id
             and candidate.covered_sequence == inspection.covered_sequence), "inspection coverage differs from candidate")
    snapshot = None if candidate is None else candidate.read_snapshot()
    historical = {} if snapshot is None else {value["client_order_id"]: codec.order(value)
                                             for value in snapshot["owners"]["orders"]}
    prefix_fills = [] if snapshot is None else snapshot["fill_responses"]
    session_id = candidate.session_id if candidate else (
        inspection.tail_records[0].session_id if inspection.tail_records else None)
    prepared, tail_responses, event_order_ids = {}, {}, set()
    exchange_times, tail_final = [], None
    for evidence in inspection.unresolved_evidence:
        for value in evidence.prepared_commands:
            prepared.setdefault(value.order.client_order_id, []).append(value)
        for response in evidence.observed_responses:
            tail_responses.setdefault(response.client_order_id, []).append(response)
            exchange_times.append(response.processed_at_ms)  # raw R1-E Paper exchange clock
        if evidence.final_time_ms is not None:
            tail_final = evidence.final_time_ms
            exchange_times.append(tail_final)
    for record in inspection.tail_records:
        _require(record.session_id == session_id, "foreign tail session")
        if record.event_type == "PAPER_FEEDBACK_OBSERVED":
            for event in json.loads(record.payload_json)["processed_event_metadata"]:
                exchange_times.append(event["scheduled_at_ms"])
                if event["client_order_id"] is not None:
                    event_order_ids.add(event["client_order_id"])
    prefix_responses = {}
    if snapshot is not None:
        for entry in snapshot["owners"]["audit"]:
            if entry["execution_response"] is not None:
                response = codec.response(entry["execution_response"])
                prefix_responses.setdefault(response.client_order_id, []).append(response)
        exchange_times.extend(order.last_exchange_event_ms for order in historical.values()
                              if order.last_exchange_event_ms is not None)
    responses = [codec.response(value) for value in prefix_fills] + [value for group in tail_responses.values() for value in group]
    exchange_times.extend(codec.response(value).processed_at_ms for value in prefix_fills)
    exchange_times.extend(value.exchange_timestamp_ms for value in responses if value.exchange_timestamp_ms is not None)
    # Reuse R1-F's identity validation, never a parallel OMS dedup implementation.
    ledger = _fill_registry(((None, None, {"execution_responses": prefix_fills}),
        (None, None, {"execution_responses": [_response(value) for group in tail_responses.values() for value in group]})), session_id)
    fills_by_order, confirmed_by_order = {}, {}
    for response in ledger:
        fills_by_order.setdefault(response.client_order_id, []).append(response)
    for value in prefix_fills:
        response = codec.response(value)
        confirmed_by_order.setdefault(response.client_order_id, []).append(response)
    now, failed = paper_exchange.current_time_ms, paper_exchange.failed
    next_event = paper_exchange.event_queue.peek_next()
    checks = [EvidenceCheck("coverage", ComparisonStatus.UNRESOLVED, code) for code in (
        "PAPER_SESSION_NOT_PUBLIC", "PAPER_ORDER_ENUMERATION_NOT_PUBLIC", "PAPER_FILL_HISTORY_NOT_PUBLIC",
        "CONFIRMED_FEEDBACK_FINAL_TIME_NOT_IN_CANDIDATE")]
    checks.append(_check("failure", "PAPER_INVALIDATED" if failed else "PAPER_NOT_FAILED", False, failed, unresolved=failed))
    lower_bound = max(exchange_times) if exchange_times else None
    if lower_bound is not None:
        checks.append(_check("clock", "EXCHANGE_CLOCK_LOWER_BOUND", True, now >= lower_bound))
    else:
        checks.append(EvidenceCheck("clock", ComparisonStatus.UNRESOLVED, "EXCHANGE_CLOCK_BOUND_MISSING"))
    if tail_final is not None and now > tail_final:
        checks.append(_check("clock", "EXCHANGE_ADVANCED_AFTER_FEEDBACK", tail_final, now, unresolved=True))
    if next_event is not None and next_event.scheduled_at_ms < now:
        checks.append(_check("clock", "PENDING_EVENT_BEFORE_CLOCK", now, next_event.scheduled_at_ms))
    if candidate is None:
        checks.append(EvidenceCheck("history", ComparisonStatus.UNRESOLVED, "NO_HISTORICAL_CHECKPOINT"))
    if inspection.tail_records:
        checks.append(EvidenceCheck("tail", ComparisonStatus.UNRESOLVED, "TAIL_APPLICATION_NOT_ATTESTED"))
    comparisons = tuple(_compare_order(client_id, historical.get(client_id), prepared.get(client_id, ()),
        confirmed_by_order.get(client_id, ()), tail_responses.get(client_id, ()), prefix_responses.get(client_id, ()),
        paper_exchange.get_order(client_id), now, fills_by_order.get(client_id, ()))
        for client_id in sorted(set(historical) | set(prepared) | set(tail_responses) | event_order_ids))
    aggregate = tuple(checks) + tuple(check for order in comparisons for check in order.checks)
    return ReconciliationReport(session_id, inspection.checkpoint_id, inspection.covered_sequence,
        None if candidate is None else candidate.snapshot_sha256, inspection.tail_status, inspection.tail_records,
        None if snapshot is None else snapshot["owners"]["last_local_ms"], now, failed, lower_bound,
        None if next_event is None else _canonical_payload(_event_metadata(next_event)), comparisons,
        tuple(checks), _status(aggregate))
