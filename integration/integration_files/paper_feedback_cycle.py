from dataclasses import dataclass

from accounting.accounting_files.accounting_engine import apply_execution_result
from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.causal_clock import CycleClock
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.execution_response import ExecutionResponse
from oms.oms_files.execution_response_handler import (
    ExecutionApplyResult,
    apply_execution_response_with_audit,
)
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard
from paper_execution.paper_files.paper_exchange import AdvanceResult, PaperExchange


@dataclass(frozen=True)
class PaperFeedbackCycleResult:
    advance_result: AdvanceResult
    remapped_responses: tuple[ExecutionResponse, ...]
    apply_results: tuple[ExecutionApplyResult, ...]
    accounting_state: AccountingState
    processed_fill_ids: frozenset[str]


def run_paper_feedback_cycle(
    paper_exchange: PaperExchange,
    target_exchange_ms: int,
    local_processed_at_ms: int | None,
    local_time_guard: LocalTimeGuard,
    order_store: OrderStore,
    processed_fill_ids: frozenset[str],
    audit_trail: AuditTrail,
    accounting_state: AccountingState,
    fee_schedule: FeeSchedule,
    before_apply_feedback=None,
    *,
    feedback_clock: CycleClock | None = None,
) -> PaperFeedbackCycleResult:
    """Advance Paper, then process responses sequentially in returned order.

    Local time is validated before advance_to(); Paper advances before response
    processing. Each response resolves its originating decision from AuditTrail
    before OMS application. Processing is not transactional: any post-advance
    error invalidates PaperExchange and re-raises the original exception.
    Partial mutations are not rolled back; discard the whole runtime context
    after such a failure.
    A synchronous before_apply_feedback(advance_result, local_processed_at_ms)
    runs once, including empty batches, before any response processing. Its
    failure uses the same post-advance fail-stop boundary.
    Optional owned Clock context: PRE_ADVANCE follows routing; actual local
    feedback is observed after advance, before guard/journal/remap. Integers
    without this context retain the legacy pre-advance guard behavior.
    """
    if feedback_clock is None:
        if local_processed_at_ms is None:
            raise ValueError("None feedback time requires the owned Clock context")
        local_time_guard.accept(local_processed_at_ms)
    else:
        if type(feedback_clock) is not CycleClock or local_processed_at_ms is not None:
            raise ValueError("Clock observation requires CycleClock and None feedback time")
        try:
            feedback_clock.pre_advance(paper_exchange.current_time_ms, target_exchange_ms)
        except BaseException:
            paper_exchange.invalidate_run()
            raise

    advance_result = paper_exchange.advance_to(
        target_exchange_ms,
    )

    current_accounting_state = accounting_state
    current_processed_fill_ids = processed_fill_ids

    remapped_responses = []
    apply_results = []

    try:
        if feedback_clock is not None:
            local_processed_at_ms = feedback_clock.observe_feedback()
            local_time_guard.accept(local_processed_at_ms)
        if before_apply_feedback is not None:
            before_apply_feedback(advance_result, local_processed_at_ms)
        for response in advance_result.execution_responses:
            remapped_response = local_time_guard.remap(
                response,
                local_processed_at_ms,
            )

            response_decision_id = (
                audit_trail.resolve_response_decision_id(
                    remapped_response,
                )
            )

            apply_result = apply_execution_response_with_audit(
                response=remapped_response,
                store=order_store,
                processed_fill_ids=current_processed_fill_ids,
                audit_trail=audit_trail,
                decision_id=response_decision_id,
            )

            current_processed_fill_ids = apply_result.processed_fill_ids

            current_accounting_state = apply_execution_result(
                current_accounting_state,
                apply_result,
                fee_schedule,
            )

            remapped_responses.append(remapped_response)
            apply_results.append(apply_result)

    except BaseException:
        paper_exchange.invalidate_run()
        raise

    return PaperFeedbackCycleResult(
        advance_result=advance_result,
        remapped_responses=tuple(remapped_responses),
        apply_results=tuple(apply_results),
        accounting_state=current_accounting_state,
        processed_fill_ids=current_processed_fill_ids,
    )
