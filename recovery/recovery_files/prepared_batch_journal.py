"""One durable record for a complete OMS batch, before any Paper routing."""

import math

from integration.integration_files.risk_gate import RiskOmsCycleResult
from oms.oms_files.command_preparer import PreparedCommand
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalValidationError, _validate_text,
)


def _number(value):
    """Lossless encoding of OMS built-in numbers; perform no economic arithmetic."""
    if type(value) is int:
        return {"type": "int", "value": str(value)}
    if type(value) is float and math.isfinite(value):
        return {"type": "float", "value": value.hex()}
    raise JournalValidationError("OMS terms must be finite built-in numbers")


def _order(order):
    return dict(
        client_order_id=order.client_order_id, exchange_order_id=order.exchange_order_id,
        symbol=order.symbol, side=order.side, price=_number(order.price),
        original_quantity=_number(order.original_quantity), filled_quantity=_number(order.filled_quantity),
        status=order.status.value, cancel_pending=order.cancel_pending,
        created_at_ms=order.created_at_ms, updated_at_ms=order.updated_at_ms,
        last_exchange_event_ms=order.last_exchange_event_ms,
    )


def _risk(decision):
    latch = decision.next_latch
    return dict(
        spec_version=decision.spec_version, symbol=decision.symbol,
        evaluated_at_ms=decision.evaluated_at_ms, action=decision.action.name,
        blocked_sides=sorted(decision.blocked_sides), cancel_resting=decision.cancel_resting,
        cancel_all=decision.cancel_all, reason_codes=list(decision.reason_codes),
        primary_reason=decision.primary_reason, unavailable_signals=list(decision.unavailable_signals),
        evaluation=[dict(
            rule_code=rule.rule_code, status=rule.status.value, action=rule.action.name,
            blocked_sides=sorted(rule.blocked_sides), cancel_resting=rule.cancel_resting,
            reason_code=rule.reason_code, unavailable_signal=rule.unavailable_signal,
            unavailable_causes=list(rule.unavailable_causes),
        ) for rule in decision.evaluation],
        next_latch=dict(phase=latch.phase.value, triggered_at_ms=latch.triggered_at_ms,
                        trigger_codes=list(latch.trigger_codes), last_evaluated_at_ms=latch.last_evaluated_at_ms),
    )


def make_journal_before_route(
    journal: DurableJournal, *, session_id: str, batch_id: str,
    decision_id: str, decision_processed_at_ms: int,
):
    """Bind explicit stable identities to a synchronous Integration callback.

    Returns one callback accepting (tuple[PreparedCommand, ...], RiskOmsCycleResult
    | None). It commits OMS_PREPARED_BATCH once and returns the JournalRecord.
    Integration ignores the return value; normal return follows durable COMMIT.
    No routing, ID generation, acknowledgment, retry or Gate access occurs here.
    IDs describe caller ownership; they do not prove it. Risk config/baseline and
    other runtime owners are outside this record, so this is not a restore format.
    """
    if not isinstance(journal, DurableJournal):
        raise JournalValidationError("journal must be DurableJournal")
    try:
        for name, value in (("session_id", session_id), ("batch_id", batch_id), ("decision_id", decision_id)):
            _validate_text(value, name)
    except UnicodeError as error:
        raise JournalValidationError("batch identifiers must be valid Unicode") from error
    if type(decision_processed_at_ms) is not int or decision_processed_at_ms < 0:
        raise JournalValidationError("decision_processed_at_ms must be a nonnegative integer")

    def before_route(prepared_commands, risk_result):
        if type(prepared_commands) is not tuple or any(not isinstance(item, PreparedCommand) for item in prepared_commands):
            raise JournalValidationError("batch must be a tuple of PreparedCommand")
        risk = None
        if risk_result is not None:
            if not isinstance(risk_result, RiskOmsCycleResult):
                raise JournalValidationError("risk_result must be RiskOmsCycleResult or None")
            if (risk_result.decision_id != decision_id
                    or risk_result.risk_decision.evaluated_at_ms != decision_processed_at_ms):
                raise JournalValidationError("batch metadata must match the Risk cycle")
            if prepared_commands is not risk_result.oms_result.prepared_commands:
                raise JournalValidationError("batch must be the complete Risk/OMS prepared tuple")
            risk = dict(decision=_risk(risk_result.risk_decision), error=risk_result.risk_error)
        commands = []
        for prepared in prepared_commands:
            if prepared.order.updated_at_ms != decision_processed_at_ms:
                raise JournalValidationError("prepared order timestamp must match the decision")
            command = prepared.command
            desired = command.desired_order
            commands.append(dict(
                command_type=command.command_type.value,
                desired_order=None if desired is None else dict(
                    symbol=desired.symbol, side=desired.side, price=_number(desired.price), quantity=_number(desired.quantity),
                ),
                actual_order=None if command.actual_order is None else _order(command.actual_order),
                order=_order(prepared.order),
            ))
        return journal.append(
            session_id=session_id, record_id=batch_id, event_type="OMS_PREPARED_BATCH",
            correlation_id=decision_id,
            payload=dict(payload_version=1, session_id=session_id, batch_id=batch_id,
                         decision_id=decision_id, decision_processed_at_ms=decision_processed_at_ms,
                         commands=commands, risk=risk),
        )

    return before_route
