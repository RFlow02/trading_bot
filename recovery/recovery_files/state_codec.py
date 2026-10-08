"""Explicit v1 codecs for Recovery logical owners; no arbitrary object dumps."""

from decimal import Context, Decimal, getcontext
import decimal
import hashlib

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.risk_session_state import RiskSessionState
from oms.oms_files.action_planner import CommandType, ExecutionCommand, PlanResult, PlanStatus
from oms.oms_files.audit_trail import AuditEntry, AuditEventType
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.diff_engine import ActionType, OrderAction
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.prepared_batch_journal import _number, _order, _risk
from risk.risk_files.risk_config import (
    RiskConfig, InventoryMaxConfig, LimitConfig, RejectBurstConfig, StaleConfig, _UNSET,
)
from risk.risk_files.risk_models import (
    LatchPhase, Reading, RiskAction, RiskDecision, RiskLatch, RuleResult, RuleStatus, SignalStatus,
)


def digest(payload):
    return hashlib.sha256(_canonical_payload(payload).encode("utf-8")).hexdigest()


def number(value):
    if type(value) is not dict or set(value) != {"type", "value"} or type(value["value"]) is not str:
        raise ValueError("invalid exact number")
    decoded = int(value["value"]) if value["type"] == "int" else float.fromhex(value["value"])
    if _number(decoded) != value:
        raise ValueError("noncanonical exact number")
    return decoded


def order(value):
    supplied = dict(value)
    for name in ("price", "original_quantity", "filled_quantity"):
        supplied[name] = number(supplied[name])
    supplied["status"] = OrderStatus(supplied["status"])
    return OrderState(**supplied)


def desired(value):
    return None if value is None else DesiredOrder(value["symbol"], value["side"], number(value["price"]), number(value["quantity"]))


def desired_payload(value):
    return None if value is None else dict(symbol=value.symbol, side=value.side,
                                          price=_number(value.price), quantity=_number(value.quantity))


def command_payload(value):
    return dict(command_type=value.command_type.value, desired_order=desired_payload(value.desired_order),
                actual_order=None if value.actual_order is None else _order(value.actual_order))


def command(value):
    return ExecutionCommand(CommandType(value["command_type"]), desired(value["desired_order"]),
                            None if value["actual_order"] is None else order(value["actual_order"]))


def prepared(value):
    return PreparedCommand(command({key: value[key] for key in ("command_type", "desired_order", "actual_order")}), order(value["order"]))


def prepared_payload(value):
    return dict(command_payload(value.command), order=_order(value.order))


def response(value):
    supplied = dict(value)
    supplied["response_type"] = ExecutionResponseType(supplied["response_type"])
    for name in ("fill_quantity", "fill_price"):
        if supplied[name] is not None:
            supplied[name] = number(supplied[name])
    return ExecutionResponse(**supplied)


def audit_payload(entry):
    action, plan = entry.action, entry.plan
    return dict(
        decision_id=entry.decision_id, event_type=entry.event_type.value, recorded_at_ms=entry.recorded_at_ms,
        action=None if action is None else dict(action_type=action.action_type.value,
            desired_order=desired_payload(action.desired_order), actual_order=None if action.actual_order is None else _order(action.actual_order)),
        plan=None if plan is None else dict(status=plan.status.value, reason=plan.reason,
            commands=[command_payload(item) for item in plan.commands]),
        prepared_command=None if entry.prepared_command is None else prepared_payload(entry.prepared_command),
        execution_response=None if entry.execution_response is None else _response(entry.execution_response),
        order_state=None if entry.order_state is None else _order(entry.order_state),
    )


def audit_entry(value):
    action, plan = value["action"], value["plan"]
    return AuditEntry(
        value["decision_id"], AuditEventType(value["event_type"]), value["recorded_at_ms"],
        None if action is None else OrderAction(ActionType(action["action_type"]), desired(action["desired_order"]),
            None if action["actual_order"] is None else order(action["actual_order"])),
        None if plan is None else PlanResult(PlanStatus(plan["status"]), tuple(command(item) for item in plan["commands"]), plan["reason"]),
        None if value["prepared_command"] is None else prepared(value["prepared_command"]),
        None if value["execution_response"] is None else response(value["execution_response"]),
        None if value["order_state"] is None else order(value["order_state"]),
    )


def accounting_payload(state):
    return dict(symbol=state.symbol, base_quantity=str(state.base_quantity), quote_quantity=str(state.quote_quantity),
                average_cost=None if state.average_cost is None else str(state.average_cost),
                realized_pnl=str(state.realized_pnl), fees_paid_quote=str(state.fees_paid_quote))


def accounting(value):
    return AccountingState(value["symbol"], Decimal(value["base_quantity"]), Decimal(value["quote_quantity"]),
        None if value["average_cost"] is None else Decimal(value["average_cost"]),
        Decimal(value["realized_pnl"]), Decimal(value["fees_paid_quote"]))


def latch_payload(latch):
    return dict(phase=latch.phase.value, triggered_at_ms=latch.triggered_at_ms,
                trigger_codes=list(latch.trigger_codes), last_evaluated_at_ms=latch.last_evaluated_at_ms)


def latch(value):
    return RiskLatch(LatchPhase(value["phase"]), value["triggered_at_ms"],
                     tuple(value["trigger_codes"]), value["last_evaluated_at_ms"])


def session_payload(session):
    reading = session.baseline_equity_quote
    return dict(latch=latch_payload(session.latch), baseline_realized_pnl=str(session.baseline_realized_pnl),
                baseline_equity_quote=dict(status=reading.status.value,
                    value=None if reading.value is None else str(reading.value), cause=reading.cause))


def session(value, config):
    reading = value["baseline_equity_quote"]
    return RiskSessionState(config, latch(value["latch"]), Decimal(value["baseline_realized_pnl"]),
        Reading(SignalStatus(reading["status"]), None if reading["value"] is None else Decimal(reading["value"]), reading["cause"]))


def risk_decision(value):
    rules = tuple(RuleResult(
        item["rule_code"], RuleStatus(item["status"]), RiskAction[item["action"]],
        frozenset(item["blocked_sides"]), item["cancel_resting"], item["reason_code"],
        item["unavailable_signal"], tuple(item["unavailable_causes"]),
    ) for item in value["evaluation"])
    decision = RiskDecision(value["spec_version"], value["symbol"], value["evaluated_at_ms"],
        RiskAction[value["action"]], frozenset(value["blocked_sides"]), value["cancel_resting"],
        value["cancel_all"], tuple(value["reason_codes"]), value["primary_reason"],
        tuple(value["unavailable_signals"]), rules, latch(value["next_latch"]))
    if _risk(decision) != value:
        raise ValueError("invalid complete RiskDecision encoding")
    return decision


def _config_scalar(value):
    if value is _UNSET:
        return {"unset": True}
    if value is None or type(value) in (int, bool):
        return value
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    return {"enum": type(value).__name__, "name": value.name}


def config_payload(config):
    if type(config) is not RiskConfig:
        raise ValueError("verified_config must be RiskConfig")
    config.__post_init__()
    result = {}
    for name in (
        "max_inventory", "min_inventory", "max_order_notional", "max_active_orders", "capital_limit",
        "reject_burst", "pending_new_timeout", "cancel_pending_timeout", "session_realized_loss", "session_drawdown",
        "manual_kill_switch", "invalid_book", "stale_ticker", "stale_depth", "stale_volatility", "stale_trades",
        "clock_regression", "stream_failure", "reconciliation_mismatch", "exchange_clock_anomaly", "abnormal_spread", "abnormal_volatility",
    ):
        rule = getattr(config, name)
        rule.__post_init__()
        names = ["enabled", "unavailable_policy", "fail_action"]
        if isinstance(rule, LimitConfig):
            names += ["limit"]
        elif isinstance(rule, InventoryMaxConfig):
            names += ["max_base_notional", "hard_max_base_ratio"]
        elif isinstance(rule, RejectBurstConfig):
            names += ["reject_window_ms", "reject_burst_count"]
        elif isinstance(rule, StaleConfig):
            names += ["veto_after_ms", "pull_after_ms"]
        result[name] = {field: _config_scalar(getattr(rule, field)) for field in names}
    result["hard_stop_unresolved_after_ms"] = config.hard_stop_unresolved_after_ms
    return result


_SIGNALS = (decimal.InvalidOperation, decimal.FloatOperation, decimal.DivisionByZero, decimal.Overflow,
            decimal.Underflow, decimal.Subnormal, decimal.Inexact, decimal.Rounded, decimal.Clamped)


def context_payload(context=None):
    context = getcontext() if context is None else context
    return dict(prec=context.prec, rounding=context.rounding, Emin=context.Emin, Emax=context.Emax,
                capitals=context.capitals, clamp=context.clamp,
                traps={signal.__name__: context.traps[signal] for signal in _SIGNALS})


def arithmetic_context(value):
    context = Context(**{name: value[name] for name in ("prec", "rounding", "Emin", "Emax", "capitals", "clamp")})
    for signal in _SIGNALS:
        context.traps[signal] = value["traps"][signal.__name__]
    if context_payload(context) != value:
        raise ValueError("invalid Decimal context")
    return context
