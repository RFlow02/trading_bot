from dataclasses import dataclass, replace
from functools import partial

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.causal_clock import CycleClock
from integration.integration_files.paper_decision_cycle import (
    PaperDecisionCycleResult,
    _run_paper_decision_cycle,
    run_paper_decision_cycle,
)
from integration.integration_files.paper_feedback_cycle import (
    PaperFeedbackCycleResult,
    _run_paper_feedback_cycle,
    run_paper_feedback_cycle,
)
from integration.integration_files.risk_inputs_builder import build_health_inputs, require_timed_health_config
from integration.integration_files.risk_session_state import RiskSessionState, validate_risk_mode
from risk.risk_files.risk_models import ControlInputs, HealthInputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
)
from paper_execution.paper_files.paper_exchange import PaperExchange
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
)
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig


@dataclass(frozen=True)
class PaperClosedLoopStepResult:
    decision_result: PaperDecisionCycleResult
    feedback_result: PaperFeedbackCycleResult
    next_risk_session: RiskSessionState | None = None


def run_paper_closed_loop_step(
    market_state: MarketState,
    accounting_state: AccountingState,
    processed_fill_ids: frozenset[str],
    order_store: OrderStore,
    fee_schedule: FeeSchedule,
    quote_config: QuoteConfig,
    instrument_constraints: InstrumentConstraints,
    execution_constraints: ExecutionConstraints,
    inventory_config: InventoryConfig,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    paper_exchange: PaperExchange,
    latency_config: PaperLatencyConfig,
    local_time_guard: LocalTimeGuard,
    decision_id: str,
    decision_processed_at_ms: int,
    feedback_processed_at_ms: int | None,
    target_exchange_ms: int,
    volatility_config: VolatilityConfig | None = None,
    sizing_config: SizingConfig | None = None,
    risk_session: RiskSessionState | None = None,
    risk_control: ControlInputs | None = None,
    before_route=None,
    before_apply_feedback=None,
    *,
    feedback_clock: CycleClock | None = None,
    health_inputs: HealthInputs | None = None,
) -> PaperClosedLoopStepResult:
    """Run one execution/accounting closed-loop step using shared runtime state.

    Decision and feedback timestamps share the local clock domain; Paper time
    is separate. Feed returned accounting state and fill IDs into the next step.
    Any feedback failure invalidates Paper without rollback: discard the runtime.
    With an explicit Risk session/control, return a new session changing only
    the RiskDecision.next_latch. Baselines/config remain identical; feedback
    never reevaluates Risk. Market book/trade events remain caller-supplied.
    before_route is forwarded only when supplied; its failure invalidates Paper
    after OMS preparation and prevents routing/feedback without rolling back OMS.
    before_apply_feedback is forwarded only when supplied; it runs after Paper
    advance and before OMS/Accounting feedback application.
    With a private CycleClock, None means feedback is not observed yet; the
    same existing route/feedback paths enforce its timing gates. This option
    is not live authorization and supplies neither Health nor Recovery.
    The ER05-D2 projected inventory guard is always active here.
    """
    return _run_paper_closed_loop_step(
        market_state, accounting_state, processed_fill_ids, order_store, fee_schedule,
        quote_config, instrument_constraints, execution_constraints, inventory_config,
        id_generator, audit_trail, paper_exchange, latency_config, local_time_guard,
        decision_id, decision_processed_at_ms, feedback_processed_at_ms, target_exchange_ms,
        volatility_config, sizing_config, risk_session, risk_control, before_route,
        before_apply_feedback, feedback_clock=feedback_clock, health_inputs=health_inputs,
        projected_inventory_guard=True,
    )


def run_historical_unguarded_paper_closed_loop_step(**arguments) -> PaperClosedLoopStepResult:
    """Research-only reproduction of pre-ER05-D2 programs (ER05-C/ER05-D1 baselines).

    Same keyword arguments as run_paper_closed_loop_step, without the projected
    inventory guard. Simulation, Recovery and supervised paths never call it;
    it exists only so archived unguarded replays stay reproducible explicitly.
    """
    return _run_paper_closed_loop_step(**arguments, projected_inventory_guard=False)


def _run_paper_closed_loop_step(
    market_state, accounting_state, processed_fill_ids, order_store, fee_schedule,
    quote_config, instrument_constraints, execution_constraints, inventory_config,
    id_generator, audit_trail, paper_exchange, latency_config, local_time_guard,
    decision_id, decision_processed_at_ms, feedback_processed_at_ms, target_exchange_ms,
    volatility_config=None, sizing_config=None, risk_session=None, risk_control=None,
    before_route=None, before_apply_feedback=None, *, feedback_clock=None,
    health_inputs=None, projected_inventory_guard: bool, rehydrate_owners=None, clock_type=CycleClock,
) -> PaperClosedLoopStepResult:
    """Shared body. rehydrate_owners (long-run v4, internal only) is never part of
    the public boundaries; see paper_feedback_cycle._run_paper_feedback_cycle.
    clock_type (internal only): the one exact Clock type the owning session admits;
    the public entry points keep the legacy CycleClock."""
    if type(projected_inventory_guard) is not bool:
        raise ValueError("projected_inventory_guard must be bool")
    if feedback_clock is not None:
        if health_inputs is None or not validate_risk_mode(risk_session, risk_control):
            raise ValueError("timed execution requires explicit Health and Risk")
        require_timed_health_config(risk_session.risk_config)
    if health_inputs is not None:
        build_health_inputs(health_inputs)
        if not validate_risk_mode(risk_session, risk_control):
            raise ValueError("health_inputs requires an explicit Risk session/control")
    if feedback_clock is None:
        if feedback_processed_at_ms is None:
            raise ValueError("None feedback time requires the owned Clock context")
        if feedback_processed_at_ms < decision_processed_at_ms:
            raise ValueError("feedback_processed_at_ms must be >= decision_processed_at_ms")
    else:
        if type(feedback_clock) is not clock_type or feedback_processed_at_ms is not None:
            raise ValueError("Clock observation requires CycleClock and None feedback time")
        feedback_clock.bind_cycle(decision_processed_at_ms, paper_exchange.current_time_ms,
                                  target_exchange_ms, latency_config)
    risk_enabled = validate_risk_mode(risk_session, risk_control)
    risk_kwargs = dict(risk_session=risk_session, risk_control=risk_control) if risk_enabled else {}
    hook_kwargs = {"before_route": before_route} if before_route is not None else {}
    if feedback_clock is not None:
        def before_timed_route(prepared_commands, risk_result):
            if before_route is not None:
                before_route(prepared_commands, risk_result)
            # Check after the existing PREPARED callback/COMMIT, before routing.
            feedback_clock.pre_route()
        hook_kwargs = {"before_route": before_timed_route}
    local_time_guard.accept(decision_processed_at_ms)
    # The guarded path keeps calling the public entry point by its module name.
    decision_cycle = (run_paper_decision_cycle if projected_inventory_guard
                      else partial(_run_paper_decision_cycle, projected_inventory_guard=False))
    decision_result = decision_cycle(
        market_state=market_state,
        accounting_state=accounting_state,
        order_store=order_store,
        fee_schedule=fee_schedule,
        quote_config=quote_config,
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=inventory_config,
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        latency_config=latency_config,
        decision_id=decision_id,
        processed_at_ms=decision_processed_at_ms,
        volatility_config=volatility_config,
        sizing_config=sizing_config,
        **risk_kwargs,
        **hook_kwargs,
        **({"health_inputs": health_inputs} if health_inputs is not None else {}),
    )

    try:
        next_risk_session = (
            replace(risk_session, latch=decision_result.risk_result.risk_decision.next_latch)
            if risk_enabled else None
        )
        feedback_result = (run_paper_feedback_cycle if rehydrate_owners is None and clock_type is CycleClock
                           else partial(_run_paper_feedback_cycle, rehydrate_owners=rehydrate_owners,
                                        clock_type=clock_type))(
            paper_exchange=paper_exchange,
            target_exchange_ms=target_exchange_ms,
            local_processed_at_ms=feedback_processed_at_ms,
            local_time_guard=local_time_guard,
            order_store=order_store,
            processed_fill_ids=processed_fill_ids,
            audit_trail=audit_trail,
            accounting_state=accounting_state,
            fee_schedule=fee_schedule,
            **({"before_apply_feedback": before_apply_feedback} if before_apply_feedback is not None else {}),
            **({"feedback_clock": feedback_clock} if feedback_clock is not None else {}),
        )
        return PaperClosedLoopStepResult(
            decision_result=decision_result, feedback_result=feedback_result,
            next_risk_session=next_risk_session,
        )
    except BaseException:
        # Interrupts and exits must also invalidate a runtime with decision effects.
        paper_exchange.invalidate_run()
        raise
