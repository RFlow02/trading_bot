from dataclasses import dataclass

from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from oms.oms_files.order_models import (
    FillEvent,
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_state_machine import (
    accept_order,
    reject_order,
    confirm_cancel,
    reject_cancel,
    apply_fill_event,
)

from oms.oms_files.audit_trail import (
    AuditEntry,
    AuditEventType,
    AuditTrail,
)

from oms.oms_files.order_store import OrderStore


@dataclass(frozen=True)
class ExecutionApplyResult:
    order: OrderState
    processed_fill_ids: frozenset[str]
    applied_fill: FillEvent | None = None


def apply_execution_response(
    response: ExecutionResponse,
    store: OrderStore,
    processed_fill_ids: frozenset[str],
) -> ExecutionApplyResult:

    if not isinstance(response, ExecutionResponse):
        raise ValueError("response must be an ExecutionResponse")

    if not isinstance(store, OrderStore):
        raise ValueError("store must be an OrderStore")

    if not isinstance(processed_fill_ids, frozenset):
        raise ValueError("processed_fill_ids must be a frozenset")

    for fill_id in processed_fill_ids:
        if type(fill_id) is not str or not fill_id or fill_id != fill_id.strip():
            raise ValueError(
                "processed_fill_ids must contain non-empty strings without surrounding whitespace"
            )

    current_order = store.get_by_client_id(response.client_order_id)

    if current_order is None:
        raise ValueError("client_order_id does not exist in store")

    updated_fill_ids = processed_fill_ids
    applied_fill = None

    if response.response_type is ExecutionResponseType.ORDER_ACCEPTED:
        updated_order = accept_order(
            current_order,
            response.exchange_order_id,
            response.processed_at_ms,
            response.exchange_timestamp_ms,
        )

    elif response.response_type is ExecutionResponseType.ORDER_REJECTED:
        updated_order = reject_order(
            current_order,
            response.processed_at_ms,
            response.exchange_timestamp_ms,
        )

    elif response.response_type is ExecutionResponseType.CANCEL_CONFIRMED:
        if current_order.exchange_order_id != response.exchange_order_id:
            raise ValueError("exchange_order_id does not match order")

        updated_order = confirm_cancel(
            current_order,
            response.processed_at_ms,
            response.exchange_timestamp_ms,
        )

    elif response.response_type is ExecutionResponseType.CANCEL_REJECTED:
        if current_order.exchange_order_id != response.exchange_order_id:
            raise ValueError("exchange_order_id does not match order")

        updated_order = reject_cancel(
            current_order,
            response.processed_at_ms,
            response.exchange_timestamp_ms,
        )

    elif response.response_type is ExecutionResponseType.FILL_RECEIVED:
        if current_order.status is OrderStatus.PENDING_NEW:
            if response.fill_id in processed_fill_ids:
                raise ValueError(
                    "a processed fill cannot belong to a PENDING_NEW order"
                )
            # A fill proves the exchange accepted the order: the WebSocket
            # fill can arrive before the REST ack. Accept with the fill's
            # exchange id; the late ack is then a no-op (accept_order).
            current_order = accept_order(
                current_order,
                response.exchange_order_id,
                response.processed_at_ms,
                response.exchange_timestamp_ms,
            )

        fill_event = FillEvent(
            fill_id=response.fill_id,
            exchange_order_id=response.exchange_order_id,
            quantity=response.fill_quantity,
            price=response.fill_price,
            exchange_timestamp_ms=response.exchange_timestamp_ms,
        )

        is_new_fill = fill_event.fill_id not in processed_fill_ids

        updated_order, updated_fill_ids = apply_fill_event(
            current_order,
            fill_event,
            processed_fill_ids,
            response.processed_at_ms,
        )

        if is_new_fill:
            applied_fill = fill_event

    else:
        raise ValueError("unsupported execution response type")

    store.update(updated_order)

    return ExecutionApplyResult(
        order=updated_order,
        processed_fill_ids=updated_fill_ids,
        applied_fill=applied_fill,
    )


def apply_execution_response_with_audit(
    response: ExecutionResponse,
    store: OrderStore,
    processed_fill_ids: frozenset[str],
    audit_trail: AuditTrail,
    decision_id: str,
) -> ExecutionApplyResult:

    if not isinstance(response, ExecutionResponse):
        raise ValueError("response must be an ExecutionResponse")

    if not isinstance(audit_trail, AuditTrail):
        raise ValueError("audit_trail must be an AuditTrail")

    if not isinstance(decision_id, str):
        raise ValueError("decision_id must be a string")

    if not decision_id.strip():
        raise ValueError("decision_id cannot be empty")

    audit_trail.append(
        AuditEntry(
            decision_id=decision_id,
            event_type=AuditEventType.EXECUTION_RESPONSE_RECEIVED,
            recorded_at_ms=response.processed_at_ms,
            execution_response=response,
        )
    )

    result = apply_execution_response(
        response=response,
        store=store,
        processed_fill_ids=processed_fill_ids,
    )

    audit_trail.append(
        AuditEntry(
            decision_id=decision_id,
            event_type=AuditEventType.ORDER_STATE_UPDATED,
            recorded_at_ms=response.processed_at_ms,
            order_state=result.order,
        )
    )

    return result
