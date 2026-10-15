"""Read-only comparisons with a surviving Paper instance; never adoption."""

from dataclasses import dataclass
from enum import Enum
import json

from common.quantities import add_quantities, to_decimal
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType as ResponseType
from oms.oms_files.order_models import OrderState, OrderStatus
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PaperEventType, PaperOrder, PaperOrderStatus, PlaceArrivalPolicy
from paper_execution.paper_files.paper_exchange import POST_ONLY_REJECT_REASON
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
class PaperResponseComparison:
    """Generation is authoritative; absence of a durable observation is not a delivery receipt."""

    response: ExecutionResponse
    durable_observations: tuple[ExecutionResponse, ...]
    checks: tuple[EvidenceCheck, ...]
    status: ComparisonStatus


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Immutable comparison results, never permission to adopt or resume."""

    session_id: str | None  # historical journal identity, compared separately with Paper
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
    paper_execution_session_id: str | None
    paper_execution_evidence_complete: bool
    last_confirmed_final_time_ms: int | None
    orphan_order_ids: tuple[str, ...]
    paper_responses: tuple[PaperResponseComparison, ...]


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


def _lifecycle(order, paper, maker_rejected=False):
    if order.status is OrderStatus.PENDING_NEW:
        consistent = paper.status is PaperOrderStatus.PENDING_ARRIVAL or (
            paper.status is PaperOrderStatus.RESTING and paper.acknowledged_at_ms is None) or (
            maker_rejected and paper.status is PaperOrderStatus.REJECTED and paper.acknowledged_at_ms is None)
        return _check("lifecycle", "PENDING_NEW_ASYNC", True, consistent, unresolved=not consistent)
    if order.status in (OrderStatus.OPEN, OrderStatus.PARTIAL):
        if paper.status is PaperOrderStatus.PENDING_ARRIVAL:
            return _check("lifecycle", "ACCEPTED_ORDER_NOT_ARRIVED", True, False)
        consistent = paper.status is PaperOrderStatus.RESTING or (
            order.cancel_pending and paper.status is PaperOrderStatus.CANCEL_PENDING)
        return _check("lifecycle", "ACTIVE_LIFECYCLE", True, consistent, unresolved=not consistent)
    expected = {OrderStatus.FILLED: PaperOrderStatus.FILLED,
                OrderStatus.CANCELLED: PaperOrderStatus.REMOVED}.get(order.status)
    if maker_rejected and order.status is OrderStatus.REJECTED:
        expected=PaperOrderStatus.REJECTED
    return _check("lifecycle", "TERMINAL_LIFECYCLE", expected, paper.status)


def _scheduled_cancel(order, paper, events, now):
    """Paper still owns one future CANCEL outcome for this pending request.

    Additive evidence only: PREPARED_CANCEL_OUTCOME_UNKNOWN stays UNRESOLVED,
    so order and global status are unchanged. Never a confirmation.
    """
    arrivals = [event.scheduled_at_ms for event in events if event.event_type is PaperEventType.CANCEL_ARRIVAL]
    effective = [event.scheduled_at_ms for event in events if event.event_type is PaperEventType.CANCEL_EFFECTIVE]
    submitted, arrived = paper.cancel_submitted_at_ms, paper.cancel_arrival_at_ms
    consistent = (order.status in (OrderStatus.OPEN, OrderStatus.PARTIAL) and paper.status is PaperOrderStatus.CANCEL_PENDING
        and submitted is not None and submitted <= now and paper.cancel_effective_at_ms is None
        and len(effective) == 1 and effective[0] > now
        and ((arrived is None and len(arrivals) == 1 and now < arrivals[0] <= effective[0])
             or (arrived is not None and not arrivals and submitted <= arrived <= now)))
    return _check("cancel", "CANCEL_CONFIRMATION_SCHEDULED", True, consistent, unresolved=not consistent)


def _compare_order(client_id, historical, prepared, confirmed_fills, tail, prefix_responses, paper, now,
                   ledger, paper_fills, evidence_complete, scheduled_cancel=(), maker_rejected=False):
    checks = []
    terms = ([historical] if historical is not None else []) + [value.order for value in prepared]
    known = to_decimal(0)
    for response in ledger:
        known = add_quantities(known, to_decimal(response.fill_quantity))
    generated = to_decimal(0)
    for response in paper_fills:
        generated = add_quantities(generated, to_decimal(response.fill_quantity))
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
            checks.append(_lifecycle(historical, paper, maker_rejected))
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
                checks.append(_scheduled_cancel(historical, paper, scheduled_cancel, now))
        if any(command.command.command_type.value == "CANCEL" for command in prepared):
            checks.append(_check("cancel", "TAIL_CANCEL_NOT_CONFIRMATION", None,
                                 paper.cancel_effective_at_ms, unresolved=True))
        actual = to_decimal(paper.filled_quantity)
        if actual < known:
            checks.append(_check("quantity", "DURABLE_FILLS_EXCEED_PAPER", known, actual))
        elif actual > known:
            unexplained = str(add_quantities(actual, known.copy_negate()))
            checks.append(_check("quantity", "PAPER_FILL_NOT_OBSERVED_DURABLY" if generated == actual
                                 else "FILL_PAYLOAD_MISSING", known, actual, unresolved=True))
        else:
            unexplained = "0"
            checks.append(_check("quantity", "DURABLE_CUMULATIVE", known, actual))
        checks.append(_check("quantity", "PAPER_GENERATED_CUMULATIVE", generated, actual,
                             unresolved=actual > generated and not evidence_complete))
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
        observations += [(value, True) for value in paper_fills]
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
                if maker_rejected and response.reason==POST_ONLY_REJECT_REASON:
                    checks.append(_check('lifecycle','MAKER_ONLY_REJECT_OBSERVED',PaperOrderStatus.REJECTED,paper.status))
                else:
                    checks.append(_check("lifecycle", "REJECTED_HISTORY_WITH_PAPER_ORDER", None, paper.status))
    return OrderComparison(client_id, historical, tuple(prepared), paper, tuple(confirmed_fills), tuple(tail),
                           str(known), unexplained, tuple(checks), _status(checks))


def _response_key(response):
    # Reuse canonical DTO encoding. Audit times are LOCAL and fill observation
    # times are excluded from identity by the existing R1-F registry contract.
    payload = _response(response)
    payload.pop("processed_at_ms")
    return _canonical_payload(payload)


def _compare_responses(paper_responses, observations, complete, checks):
    observed = {}
    for response, raw_time in observations:
        observed.setdefault(_response_key(response), []).append((response, raw_time))
    generated_keys, comparisons, consumed = set(), [], {}
    for response in paper_responses:
        key = _response_key(response)
        generated_keys.add(key)
        matching = observed.get(key, ())
        if response.response_type is not ResponseType.FILL_RECEIVED:
            # A prior ACK/CANCEL observation cannot cover two generated
            # responses. Compatible fill redeliveries retain the existing
            # global fill-ID semantics instead of consuming another fill.
            offset = consumed.get(key, 0)
            matching = matching[offset:offset + 1]
            consumed[key] = offset + 1
        local = [_check("response", "RESPONSE_DURABLY_OBSERVED" if matching
                        else "PAPER_GENERATED_NOT_DURABLY_OBSERVED", True, bool(matching), unresolved=not matching)]
        for value, raw_time in matching:
            if raw_time and value.processed_at_ms != response.processed_at_ms:
                local.append(_check("clock", "RESPONSE_OBSERVATION_TIME_DIFFERS", response.processed_at_ms,
                                    value.processed_at_ms, unresolved=response.response_type is ResponseType.FILL_RECEIVED))
        comparisons.append(PaperResponseComparison(response, tuple(value for value, _ in matching),
                                                   tuple(local), _status(local)))
    for key, values in observed.items():
        if key not in generated_keys:
            response = values[0][0]
            checks.append(_check("response", "DURABLE_RESPONSE_NOT_IN_PAPER", response.client_order_id,
                                 None, unresolved=not complete))
    return tuple(comparisons)


def reconcile_paper_state(inspection: RecoveryInspection, paper_exchange: PaperExchange) -> ReconciliationReport:
    """Compare only publicly observable Paper evidence under caller-owned serial access.

    Input must be the verified inspection from A.0.1. There is no process lock,
    journal scan, ownership flag, Paper advancement, tail application or adoption.
    Global MATCH requires consistent session IDs, complete retained order and
    generated-response evidence, and confirmed feedback coverage. It describes
    these comparisons, never full simulator restoration or restart authority.
    PaperOrder/OrderState/response DTOs are frozen; no mutable owner is exported.
    """
    _require(isinstance(inspection, RecoveryInspection) and isinstance(paper_exchange, PaperExchange),
             "reconciliation requires a RecoveryInspection and a surviving PaperExchange")
    candidate = inspection.candidate
    _require(candidate is None or isinstance(candidate, HistoricalCandidate), "invalid historical candidate")
    _require(candidate is None or (candidate.checkpoint_id == inspection.checkpoint_id
             and candidate.covered_sequence == inspection.covered_sequence), "inspection coverage differs from candidate")
    snapshot = None if candidate is None else candidate.read_snapshot()
    cutoff = None if snapshot is None else snapshot.get("last_confirmed_final_time_ms")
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
    paper_orders = paper_exchange.orders_snapshot()
    inventory = {order.client_order_id: order for order in paper_orders}
    _require(len(inventory) == len(paper_orders), "repeated Paper inventory identity")
    paper_responses = paper_exchange.execution_responses_snapshot()
    complete = paper_exchange.execution_evidence_complete
    paper_session = paper_exchange.execution_session_id
    generated_fills = _fill_registry(((None, None,
        {"execution_responses": [_response(value) for value in paper_responses]}),), session_id)
    # Same R1-F checker validates ownership/payload across both authoritative
    # Paper evidence and durable observations, without another OMS dedup.
    _fill_registry(((None, None, {"execution_responses": [_response(value) for value in ledger]}),
        (None, None, {"execution_responses": [_response(value) for value in generated_fills]})), session_id)
    generated_by_order = {}
    for response in generated_fills:
        generated_by_order.setdefault(response.client_order_id, []).append(response)
    now, failed = paper_exchange.current_time_ms, paper_exchange.failed
    next_event = paper_exchange.event_queue.peek_next()
    scheduled_cancels = {}
    for event in paper_exchange.event_queue.pending_events():
        if event.event_type in (PaperEventType.CANCEL_ARRIVAL, PaperEventType.CANCEL_EFFECTIVE):
            scheduled_cancels.setdefault(event.client_order_id, []).append(event)
    checks = [_check("session", "SESSION_ID_MATCH" if session_id is not None and session_id == paper_session
                     else "SESSION_BINDING_NOT_ATTESTED", session_id, paper_session,
                     unresolved=session_id is None or session_id != paper_session),
              _check("coverage", "PAPER_ORDER_INVENTORY_COMPLETE", True, True),
              _check("coverage", "PAPER_RESPONSE_RECORDING_COMPLETE", True, complete, unresolved=not complete)]
    declared_policy=PlaceArrivalPolicy.HISTORICAL_REST if snapshot is None else PlaceArrivalPolicy(
        snapshot.get('place_arrival_policy',PlaceArrivalPolicy.HISTORICAL_REST.value))
    maker_rejected_ids=set()
    if declared_policy is not PlaceArrivalPolicy.HISTORICAL_REST or paper_exchange.place_arrival_policy is not PlaceArrivalPolicy.HISTORICAL_REST:
        checks.append(_check('configuration','PLACE_ARRIVAL_POLICY',declared_policy,paper_exchange.place_arrival_policy))
        if declared_policy is paper_exchange.place_arrival_policy is PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED:
            maker_rejected_ids={a.client_order_id for a in paper_exchange.maker_arrival_assessments() if a.rejected}
    if cutoff is not None:
        exchange_times.append(cutoff)
        checks.append(_check("clock", "CONFIRMED_FEEDBACK_CUTOFF", cutoff, cutoff))
    else:
        checks.append(EvidenceCheck("clock", ComparisonStatus.UNRESOLVED,
                                    "CONFIRMED_FEEDBACK_FINAL_TIME_NOT_IN_CANDIDATE"))
    checks.append(_check("failure", "PAPER_INVALIDATED" if failed else "PAPER_NOT_FAILED", False, failed, unresolved=failed))
    lower_bound = max(exchange_times) if exchange_times else None
    if lower_bound is not None:
        checks.append(_check("clock", "EXCHANGE_CLOCK_LOWER_BOUND", True, now >= lower_bound))
    else:
        checks.append(EvidenceCheck("clock", ComparisonStatus.UNRESOLVED, "EXCHANGE_CLOCK_BOUND_MISSING"))
    final_feedback = tail_final if tail_final is not None else cutoff
    if final_feedback is not None and now > final_feedback:
        checks.append(_check("clock", "EXCHANGE_ADVANCED_AFTER_FEEDBACK", final_feedback, now, unresolved=True))
    if next_event is not None and next_event.scheduled_at_ms < now:
        checks.append(_check("clock", "PENDING_EVENT_BEFORE_CLOCK", now, next_event.scheduled_at_ms))
    if candidate is None:
        checks.append(EvidenceCheck("history", ComparisonStatus.UNRESOLVED, "NO_HISTORICAL_CHECKPOINT"))
    if inspection.tail_records:
        checks.append(EvidenceCheck("tail", ComparisonStatus.UNRESOLVED, "TAIL_APPLICATION_NOT_ATTESTED"))
    observations = [(value, False) for group in prefix_responses.values() for value in group
                    if value.response_type is not ResponseType.FILL_RECEIVED]
    observations += [(codec.response(value), True) for value in prefix_fills]
    observations += [(value, True) for group in tail_responses.values() for value in group]
    response_comparisons = _compare_responses(paper_responses, observations, complete, checks)
    known_ids = set(historical) | set(prepared) | set(tail_responses) | event_order_ids
    orphan_ids = tuple(sorted(set(inventory) - known_ids))
    for client_id in orphan_ids:
        checks.append(_check("ownership", "PAPER_ORPHAN", None, client_id, unresolved=True))
    for response in paper_responses:
        checks.append(_check("ownership", "GENERATED_RESPONSE_OWNER_PRESENT", True,
                             response.client_order_id in inventory))
        checks.append(_check("clock", "GENERATED_RESPONSE_NOT_AFTER_CLOCK", True, response.processed_at_ms <= now))
    comparisons = tuple(_compare_order(client_id, historical.get(client_id), prepared.get(client_id, ()),
        confirmed_by_order.get(client_id, ()), tail_responses.get(client_id, ()), prefix_responses.get(client_id, ()),
        inventory.get(client_id), now, fills_by_order.get(client_id, ()), generated_by_order.get(client_id, ()), complete,
        scheduled_cancels.get(client_id, ()),client_id in maker_rejected_ids)
        for client_id in sorted(known_ids | set(inventory)))
    aggregate = (tuple(checks) + tuple(check for order in comparisons for check in order.checks)
                 + tuple(check for value in response_comparisons for check in value.checks))
    return ReconciliationReport(session_id, inspection.checkpoint_id, inspection.covered_sequence,
        None if candidate is None else candidate.snapshot_sha256, inspection.tail_status, inspection.tail_records,
        None if snapshot is None else snapshot["owners"]["last_local_ms"], now, failed, lower_bound,
        None if next_event is None else _canonical_payload(_event_metadata(next_event)), comparisons,
        tuple(checks), _status(aggregate), paper_session, complete, cutoff, orphan_ids, response_comparisons)


def verified_pending_cancels(report: ReconciliationReport) -> tuple[str, ...]:
    """Client IDs whose only open evidence is a Paper-scheduled CANCEL outcome.

    Empty unless global UNRESOLVED stems solely from PREPARED_CANCEL_OUTCOME_UNKNOWN
    (routed request) on orders otherwise matched and carrying a matched
    CANCEL_CONFIRMATION_SCHEDULED. Classifies an expected pending request; the
    report stays UNRESOLVED and nothing here is a confirmation or a MATCH.
    """
    if report.global_status is not ComparisonStatus.UNRESOLVED or any(
            check.status is not ComparisonStatus.MATCH for check in report.checks
            + tuple(check for value in report.paper_responses for check in value.checks)):
        return ()
    pending = []
    for order in report.orders:
        open_checks = [check for check in order.checks if check.status is not ComparisonStatus.MATCH]
        if not open_checks:
            continue
        if ([(check.code, check.observed) for check in open_checks] != [("PREPARED_CANCEL_OUTCOME_UNKNOWN", "True")]
                or not any(check.code == "CANCEL_CONFIRMATION_SCHEDULED" for check in order.checks)):
            return ()
        pending.append(order.client_order_id)
    return tuple(pending)
