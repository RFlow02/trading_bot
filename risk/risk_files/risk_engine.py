"""Pure evaluation/aggregation and forward-only hard-stop protocol (§7–8)."""

from dataclasses import replace

from risk.risk_files.risk_config import RiskConfig
from risk.risk_files.risk_models import (
    HealthState, LatchPhase, RiskAction, RiskDecision, RiskInputs, RiskLatch, SIDES,
    SignalStatus, validate_int, validate_text,
)
from risk.risk_files.risk_rules import catalogue_index, evaluate_rules


def _ordered_reasons(evaluation):
    return tuple(r.reason_code for r in sorted(
        (r for r in evaluation if r.reason_code is not None),
        key=lambda r: (-r.action, catalogue_index(r.reason_code), r.reason_code)))


def _deduplicate(codes):
    # Preserve the explicit order; never iterate over the membership set.
    seen = set()
    result = []
    for code in codes:
        if code not in seen:
            seen.add(code)
            result.append(code)
    return tuple(result)


def _last_evaluated(prior, evaluated_at_ms):
    return evaluated_at_ms if prior.last_evaluated_at_ms is None else max(prior.last_evaluated_at_ms, evaluated_at_ms)


def _advance_latch(inputs, config, evaluation, action):
    prior = inputs.latch
    phase = prior.phase
    phase_codes = ()
    last = _last_evaluated(prior, inputs.evaluated_at_ms)
    if phase is LatchPhase.NORMAL:
        # Manual control is also an unconditional protocol trigger (§8), independent of ordinary rules.
        if action is RiskAction.HARD_STOP or inputs.control.manual_kill_switch:
            triggers = tuple(code for code in _ordered_reasons(evaluation) if any(
                r.reason_code == code and r.action is RiskAction.HARD_STOP for r in evaluation))
            if inputs.control.manual_kill_switch:
                triggers = _deduplicate(triggers + ("MANUAL_KILL_SWITCH",))
            return RiskLatch(LatchPhase.HARD_STOP_CANCELLING, inputs.evaluated_at_ms, triggers, last), ()
    elif phase is LatchPhase.HARD_STOP_CANCELLING:
        count = inputs.orders.active_order_count
        if count.status is SignalStatus.AVAILABLE and count.value == 0:
            phase = LatchPhase.HARD_STOP_DRAINED
        else:
            age = inputs.orders.oldest_pending_new_age_ms
            limit = config.hard_stop_unresolved_after_ms
            if limit is not None and age.status is SignalStatus.AVAILABLE and age.value is not None and age.value > limit:
                phase_codes = ("IN_FLIGHT_UNRESOLVED",)
    elif phase is LatchPhase.HARD_STOP_DRAINED:
        reconciliation = inputs.health.reconciliation
        if reconciliation.state is HealthState.OK:
            phase = LatchPhase.REQUIRES_SAFE_RESTART
        elif reconciliation.state is HealthState.BAD:
            phase_codes = ("RECONCILIATION_MISMATCH",)
        else:
            phase_codes = ("RECONCILIATION_UNAVAILABLE",)
    return replace(prior, phase=phase, last_evaluated_at_ms=last), phase_codes


def evaluate_risk(inputs: RiskInputs, config: RiskConfig) -> RiskDecision:
    """Evaluate every rule, then aggregate and advance the caller-owned latch."""
    if not isinstance(inputs, RiskInputs) or not isinstance(config, RiskConfig):
        raise ValueError("evaluate_risk requires RiskInputs and RiskConfig")
    evaluation = evaluate_rules(inputs, config)
    action = max(r.action for r in evaluation)
    blocked = frozenset(side for r in evaluation for side in r.blocked_sides)
    if action is RiskAction.DEGRADE and blocked == SIDES:
        action = RiskAction.VETO_NEW_ORDERS
    latch, phase_codes = _advance_latch(inputs, config, evaluation, action)
    reasons = _ordered_reasons(evaluation)
    if latch.phase is not LatchPhase.NORMAL:
        action = RiskAction.HARD_STOP
        # §7.6 supplies the explicit latch prefix; ordinary rule reasons retain §7.4 ordering.
        reasons = _deduplicate(("HARD_STOP_LATCHED",) + latch.trigger_codes + phase_codes + reasons)
    blocked = SIDES if action >= RiskAction.VETO_NEW_ORDERS else blocked
    unavailable = tuple(sorted({r.unavailable_signal for r in evaluation if r.unavailable_signal is not None},
                               key=lambda code: (catalogue_index(code), code)))
    return RiskDecision("RISK_ENGINE_V1", inputs.symbol, inputs.evaluated_at_ms, action, blocked,
                        any(r.cancel_resting for r in evaluation), action is RiskAction.HARD_STOP,
                        reasons, reasons[0] if reasons else None, unavailable, evaluation, latch)


def synthesize_error_decision(symbol: str, evaluated_at_ms: int, prior_latch: RiskLatch) -> RiskDecision:
    """Fail closed after an upstream unexpected Exception; never reset/regress a latch."""
    validate_text(symbol, "symbol")
    validate_int(evaluated_at_ms, "evaluated_at_ms")
    if not isinstance(prior_latch, RiskLatch):
        raise ValueError("prior_latch must be RiskLatch")
    last = _last_evaluated(prior_latch, evaluated_at_ms)
    if prior_latch.phase is LatchPhase.NORMAL:
        latch = RiskLatch(LatchPhase.HARD_STOP_CANCELLING, evaluated_at_ms, ("RISK_EVALUATION_ERROR",), last)
    else:
        latch = replace(prior_latch, trigger_codes=_deduplicate(prior_latch.trigger_codes + ("RISK_EVALUATION_ERROR",)),
                        last_evaluated_at_ms=last)
    # §6.4 fixes this helper's error-first prefix, including when the prior latch has advanced.
    reasons = _deduplicate(("RISK_EVALUATION_ERROR", "HARD_STOP_LATCHED") + latch.trigger_codes)
    return RiskDecision("RISK_ENGINE_V1", symbol, evaluated_at_ms, RiskAction.HARD_STOP, SIDES,
                        False, True, reasons, reasons[0], (), (), latch)
