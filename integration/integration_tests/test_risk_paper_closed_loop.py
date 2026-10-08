"""Real deterministic Paper/OMS/Accounting cycles with caller-owned Risk state."""

import copy
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import pytest

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files import paper_decision_cycle as decision_module, risk_gate
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from integration.integration_files.paper_simulation_runner import PaperSimulationStep
from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_tests.test_paper_closed_loop import (
    make_fee_schedule, make_inventory_config, make_latency_config, make_market_state, make_quote_config,
)
from oms.oms_files.action_planner import CommandType, PlanStatus
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrderSet, ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, create_paper_exchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, PaperEventType
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteDecision
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import (
    ControlInputs, HealthSignal, HealthState, LatchPhase, Reading, RiskAction, RiskLatch, SignalStatus,
)
from risk.risk_tests.helpers import config as risk_fixture

D = Decimal
SYMBOL = "BTC/USDT"


def session_config():
    cfg = risk_fixture()
    return replace(cfg,
        max_inventory=replace(cfg.max_inventory, max_base_notional=D("600"), hard_max_base_ratio=D(".9")),
        min_inventory=replace(cfg.min_inventory, limit=D("0")),
        max_order_notional=replace(cfg.max_order_notional, limit=D("150")),
        capital_limit=replace(cfg.capital_limit, limit=D("500")),
    )


def runtime(base="0", quote="1000", cost=None, pnl="0"):
    market = replace(make_market_state(), volatility_bps=0.0, volatility_updated_ms=1000)
    accounting = AccountingState(SYMBOL, D(base), D(quote), D(cost) if cost else None, D(pnl), D("0"))
    constraints = InstrumentConstraints(0.01, 0.0)
    execution = ExecutionConstraints(constraints, 0.1, 0.1)
    queue = EventQueue()
    paper = create_paper_exchange(SimulatedClock(1000), queue, {SYMBOL: execution}, "r36")
    session = start_risk_session(accounting, market, session_config(), RiskLatch(LatchPhase.NORMAL, None, (), None))
    return dict(
        market_state=market, accounting_state=accounting, processed_fill_ids=frozenset(),
        order_store=OrderStore(), fee_schedule=make_fee_schedule(), quote_config=make_quote_config(),
        instrument_constraints=constraints, execution_constraints=execution,
        inventory_config=make_inventory_config(), id_generator=ClientOrderIdGenerator("r36"),
        audit_trail=AuditTrail(), paper_exchange=paper, latency_config=make_latency_config(),
        local_time_guard=LocalTimeGuard(), risk_session=session, risk_control=ControlInputs(False),
    )


def step(values, index=0, target=1070, kill=False, **changes):
    arguments = dict(values, decision_id=f"decision-{index}", decision_processed_at_ms=5000 + 2 * index,
                     feedback_processed_at_ms=5001 + 2 * index, target_exchange_ms=target)
    if values.get("risk_session") is not None:
        arguments["risk_control"] = ControlInputs(kill)
    arguments.update(changes)
    return run_paper_closed_loop_step(**arguments)


def carry(values, result):
    return dict(values, accounting_state=result.feedback_result.accounting_state,
                processed_fill_ids=result.feedback_result.processed_fill_ids,
                risk_session=result.next_risk_session)


def decision(values, processed=5000, **changes):
    arguments = {key: value for key, value in values.items()
                 if key not in ("processed_fill_ids", "local_time_guard")}
    arguments.update(decision_id=f"decision-{processed}", processed_at_ms=processed)
    arguments.update(changes)
    return run_paper_decision_cycle(**arguments)


def fill_events(side="BID", quantity=0.4, at=1050):
    price = 99.95 if side == "BID" else 100.05
    return (
        BookLevelUpdate(SYMBOL, side, price, 0.0, at - 40),
        AggressiveTradeEvent(SYMBOL, "SELL" if side == "BID" else "BUY",
                             99.0 if side == "BID" else 101.0, quantity, at, f"trade-{at}"),
    )


def schedule(values, events):
    for event in events:
        is_trade = isinstance(event, AggressiveTradeEvent)
        values["paper_exchange"].event_queue.schedule(
            scheduled_at_ms=event.exchange_timestamp_ms,
            event_type=PaperEventType.MARKET_TRADE if is_trade else PaperEventType.BOOK_UPDATE,
            client_order_id=None, current_time_ms=values["paper_exchange"].current_time_ms,
            **({"trade": event} if is_trade else {"book_update": event}),
        )


def owners(values):
    return (copy.deepcopy(values["order_store"].orders_by_client_id), values["audit_trail"].entries(),
            values["id_generator"].next_sequence, values["paper_exchange"].current_time_ms,
            values["local_time_guard"].last_local_ms)


def test_normal_cycle_prepares_routes_acks_and_carries_exact_next_latch():
    values = runtime()
    initial = values["risk_session"]
    with patch.object(risk_gate, "evaluate_risk", wraps=evaluate_risk) as risk, \
            patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms, \
            patch.object(decision_module, "run_oms_cycle") as bypass:
        result = step(values)
    risk.assert_called_once()
    oms.assert_called_once()
    bypass.assert_not_called()
    gated = result.decision_result.risk_result
    assert gated.risk_decision.action is RiskAction.ALLOW
    assert gated.risk_error is None
    assert len(gated.risk_decision.evaluation) == 22
    assert [p.command.command_type for p in gated.oms_result.prepared_commands] == [CommandType.PLACE]
    assert len(result.decision_result.routed_orders) == 1
    assert values["order_store"].active_orders(SYMBOL)[0].status is OrderStatus.OPEN
    assert result.feedback_result.accounting_state is values["accounting_state"]
    assert result.next_risk_session.latch is gated.risk_decision.next_latch
    assert result.next_risk_session.risk_config is initial.risk_config
    assert result.next_risk_session.baseline_equity_quote is initial.baseline_equity_quote
    assert result.next_risk_session.baseline_realized_pnl is initial.baseline_realized_pnl
    next_result = step(carry(values, result), 1, 1140)
    assert next_result.decision_result.risk_result.risk_inputs.latch is result.next_risk_session.latch


def test_partial_fill_updates_next_risk_position_without_resetting_baselines():
    values = runtime()
    schedule(values, fill_events())
    first = step(values)
    accounting = first.feedback_result.accounting_state
    assert accounting.base_quantity == D("0.4")
    assert accounting.quote_quantity == D("959.976016")
    assert accounting.average_cost == D("100.05996")
    assert accounting.fees_paid_quote == D("0.039984")
    assert accounting.realized_pnl == D("0")
    assert len(first.feedback_result.processed_fill_ids) == 1
    assert values["order_store"].active_orders(SYMBOL)[0].status is OrderStatus.PARTIAL
    second = step(carry(values, first), 1, 1130)
    inputs = second.decision_result.risk_result.risk_inputs
    assert inputs.position.base_quantity.value == D("0.4")
    assert inputs.position.quote_quantity.value == D("959.976016")
    assert inputs.session.baseline_equity_quote is values["risk_session"].baseline_equity_quote
    assert inputs.session.baseline_realized_pnl == D("0")
    assert second.feedback_result.accounting_state == accounting


def test_manual_kill_then_false_control_cannot_restart_and_drains_without_health_ok():
    values = runtime("4", "600", "100")
    first = step(values)
    assert len(first.decision_result.routed_orders) == 2
    with patch.object(decision_module, "generate_quotes", side_effect=AssertionError("quotes must be skipped")) as quotes:
        killed = step(carry(values, first), 1, 1100, kill=True)
        still = step(carry(values, killed), 2, 1130)
        drained = step(carry(values, still), 3, 1200)
        stayed = step(carry(values, drained), 4, 1270)
    quotes.assert_not_called()
    for result in (killed, still, drained, stayed):
        gate = result.decision_result.risk_result
        assert gate.risk_decision.action is RiskAction.HARD_STOP
        assert gate.effective_desired_orders == DesiredOrderSet(SYMBOL, ())
        assert result.decision_result.quote_decision is None
        assert result.decision_result.desired_orders is None
        assert gate.risk_inputs.orders.max_proposed_order_notional_by_side == Reading.unavailable("QUOTE_UNAVAILABLE")
        assert all(p.command.command_type is CommandType.CANCEL for p in gate.oms_result.prepared_commands)
        assert result.next_risk_session.baseline_equity_quote is values["risk_session"].baseline_equity_quote
    assert killed.next_risk_session.latch.phase is LatchPhase.HARD_STOP_CANCELLING
    assert len(killed.decision_result.routed_orders) == 2
    assert still.decision_result.routed_orders == ()
    assert all(p.plan.reason == "cancel_already_pending" for p in still.decision_result.oms_result.planned_actions)
    assert values["order_store"].active_orders(SYMBOL) == ()
    assert drained.next_risk_session.latch.phase is LatchPhase.HARD_STOP_DRAINED
    assert stayed.next_risk_session.latch.phase is LatchPhase.HARD_STOP_DRAINED
    assert "RECONCILIATION_UNAVAILABLE" in stayed.decision_result.risk_result.risk_decision.reason_codes
    assert stayed.decision_result.risk_result.risk_inputs.health.reconciliation == HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED")


def test_safe_restart_uses_health_ok_only_in_isolated_pure_risk_input():
    values = runtime()
    killed = step(values, kill=True)
    drained = step(carry(values, killed), 1, 1140)
    next_inputs = step(carry(values, drained), 2, 1210).decision_result.risk_result.risk_inputs
    isolated = replace(next_inputs, health=replace(next_inputs.health, reconciliation=HealthSignal(HealthState.OK, None)))
    advanced = evaluate_risk(isolated, values["risk_session"].risk_config)
    assert advanced.next_latch.phase is LatchPhase.REQUIRES_SAFE_RESTART
    assert advanced.action is RiskAction.HARD_STOP
    assert next_inputs.health.reconciliation.state is HealthState.UNAVAILABLE


def test_pending_new_waits_during_kill_then_cancels_only_after_paper_ack():
    values = runtime()
    first = step(values, target=1040)
    assert values["order_store"].active_orders(SYMBOL)[0].status is OrderStatus.PENDING_NEW
    killed = step(carry(values, first), 1, 1070, kill=True)
    assert killed.decision_result.routed_orders == ()
    assert killed.decision_result.oms_result.prepared_commands == ()
    assert killed.decision_result.oms_result.planned_actions[0].plan.reason == "pending_new_exchange_ack"
    assert values["order_store"].active_orders(SYMBOL)[0].status is OrderStatus.OPEN
    next_cycle = step(carry(values, killed), 2, 1130)
    assert [p.command.command_type for p in next_cycle.decision_result.oms_result.prepared_commands] == [CommandType.CANCEL]
    assert values["order_store"].active_orders(SYMBOL) == ()


def test_cancel_pending_retains_reserves_and_command_age_after_real_fill():
    values = runtime()
    first = step(values)
    current = carry(values, first)
    killed = step(current, 1, 1100, kill=True)
    events = fill_events(quantity=0.2, at=1110)
    schedule(values, (replace(events[0], exchange_timestamp_ms=1101), events[1]))
    filled = step(carry(values, killed), 2, 1110)
    active = values["order_store"].active_orders(SYMBOL)[0]
    assert active.cancel_pending and active.status is OrderStatus.PARTIAL
    assert active.updated_at_ms == 5005
    after_fill = step(carry(values, filled), 3, 1120)
    gate = after_fill.decision_result.risk_result
    assert gate.risk_inputs.orders.oldest_cancel_pending_age_ms.value == 4  # 5006 - COMMAND 5002
    assert gate.risk_inputs.orders.active_order_count.value == 1
    assert gate.oms_result.prepared_commands == ()
    snapshot = after_fill.decision_result.capital_snapshot
    assert snapshot.available_inventory.quote_quantity < snapshot.total_inventory.quote_quantity
    cancels = [e for e in values["audit_trail"].entries() if e.event_type is AuditEventType.COMMAND_PREPARED
               and e.prepared_command.command.command_type is CommandType.CANCEL]
    assert len(cancels) == 1 and cancels[0].recorded_at_ms == 5002


def test_real_accounting_loss_triggers_hard_stop_against_initial_realized_baseline():
    values = runtime("4", "600", "200", "7")
    schedule(values, fill_events("ASK", 0.1))
    first = step(values)
    assert first.decision_result.risk_result.risk_decision.action is RiskAction.ALLOW
    accounting = first.feedback_result.accounting_state
    assert accounting.base_quantity == D("3.9")
    assert accounting.realized_pnl < D("2")
    second = step(carry(values, first), 1, 1130)
    gate = second.decision_result.risk_result
    assert gate.risk_inputs.session.baseline_realized_pnl == D("7")
    assert gate.risk_inputs.session.realized_pnl.value == accounting.realized_pnl
    assert "SESSION_REALIZED_LOSS_LIMIT" in gate.risk_decision.reason_codes
    assert gate.risk_decision.action is RiskAction.HARD_STOP
    assert second.next_risk_session.baseline_realized_pnl == D("7")
    assert all(p.command.command_type is CommandType.CANCEL for p in gate.oms_result.prepared_commands)


def test_real_equity_drawdown_triggers_hard_stop_without_resetting_equity():
    values = runtime()
    schedule(values, fill_events(quantity=0.4))
    first = step(values)
    current = carry(values, first)
    current["market_state"] = replace(values["market_state"], best_bid=79.95, best_ask=80.05)
    second = step(current, 1, 1130)
    gate = second.decision_result.risk_result
    assert gate.risk_inputs.session.baseline_equity_quote.value == D("1000")
    assert gate.risk_inputs.session.equity_quote.value == D("991.976016")
    assert "SESSION_DRAWDOWN_LIMIT" in gate.risk_decision.reason_codes
    assert gate.risk_decision.action is RiskAction.HARD_STOP


def test_legacy_path_uses_legacy_oms_and_preserves_paper_accounting_values():
    legacy, enabled = runtime(), runtime()
    legacy.update(risk_session=None, risk_control=None)
    schedule(legacy, fill_events())
    schedule(enabled, fill_events())
    with patch.object(decision_module, "run_oms_cycle", wraps=run_oms_cycle) as old, \
            patch.object(decision_module, "run_risk_oms_cycle") as gate:
        left = step(legacy)
    old.assert_called_once()
    gate.assert_not_called()
    right = step(enabled)
    assert isinstance(left.decision_result.quote_decision, QuoteDecision)
    assert isinstance(left.decision_result.desired_orders, DesiredOrderSet)
    assert left.decision_result.risk_result is None and left.next_risk_session is None
    assert left.decision_result.oms_result == right.decision_result.oms_result
    assert left.decision_result.routed_orders == right.decision_result.routed_orders
    assert left.feedback_result == right.feedback_result


def test_risk_degrade_blocks_only_new_bid_and_leaves_ask_place():
    values = runtime("4", "600", "100")
    cfg = values["risk_session"].risk_config
    values["risk_session"] = replace(values["risk_session"], risk_config=replace(cfg,
        max_inventory=replace(cfg.max_inventory, max_base_notional=D("300"))))
    result = step(values)
    gate = result.decision_result.risk_result
    assert gate.risk_decision.action is RiskAction.DEGRADE
    assert gate.place_gate.blocked_sides == frozenset(("BID",))
    assert [p.order.side for p in gate.oms_result.prepared_commands] == ["ASK"]
    assert gate.effective_desired_orders is result.decision_result.desired_orders


def test_veto_without_pull_keeps_funded_orders_and_is_not_cancel_all():
    values = runtime("4", "600", "100")
    first = step(values)
    current = carry(values, first)
    current["market_state"] = replace(values["market_state"], ticker_received_ms=850)
    second = step(current, 1, 1140)
    gate = second.decision_result.risk_result
    assert gate.risk_decision.action is RiskAction.VETO_NEW_ORDERS
    assert not gate.risk_decision.cancel_all and not gate.risk_decision.cancel_resting
    assert gate.effective_desired_orders is second.decision_result.desired_orders
    assert gate.oms_result.prepared_commands == ()
    assert len(values["order_store"].active_orders(SYMBOL)) == 2


def test_reused_market_snapshot_keeps_internal_ages_and_leaves_g10_open():
    values = runtime()
    first = step(values)
    second = step(carry(values, first), 1000, 1140)
    inputs = second.decision_result.risk_result.risk_inputs
    assert inputs.evaluated_at_ms == 7000
    assert inputs.market.ticker_age_ms.value == 0  # no 7000 - 1000 cross-domain subtraction
    assert inputs.market.depth_age_ms.value == 0
    assert second.decision_result.risk_result.risk_decision.action is RiskAction.ALLOW


def test_partial_risk_configuration_rejects_before_local_clock_or_oms_changes():
    for session, control in ((None, ControlInputs(False)), (runtime()["risk_session"], None), (object(), ControlInputs(False))):
        values = runtime()
        before = owners(values)
        with pytest.raises(ValueError):
            step(values, risk_session=session, risk_control=control)
        assert owners(values) == before
        assert not values["paper_exchange"].failed


def test_constraint_provenance_still_precedes_risk_snapshot_and_quotes():
    values = runtime()
    before = owners(values)
    with patch.object(values["order_store"], "active_orders") as read, \
            patch.object(decision_module, "generate_quotes") as quote, \
            patch.object(decision_module, "run_risk_oms_cycle") as gate:
        with pytest.raises(ValueError, match="instrument_constraints differ"):
            decision(values, instrument_constraints=InstrumentConstraints(0.1, 0.0))
    read.assert_not_called()
    quote.assert_not_called()
    gate.assert_not_called()
    assert owners(values) == before
    assert not values["paper_exchange"].failed


def test_unavailable_startup_equity_baseline_is_not_remeasured_with_later_valid_mark():
    values = runtime()
    initial = values["risk_session"]
    values["risk_session"] = start_risk_session(values["accounting_state"],
        replace(values["market_state"], best_ask=0.0), initial.risk_config, initial.latch)
    baseline = values["risk_session"].baseline_equity_quote
    first = step(values)
    second = step(carry(values, first), 1, 1140)
    assert baseline == Reading.unavailable("NO_VALID_MARK")
    assert first.next_risk_session.baseline_equity_quote is baseline
    assert second.next_risk_session.baseline_equity_quote is baseline
    assert second.decision_result.risk_result.risk_inputs.session.equity_quote == Reading.available(D("1000"))
    assert second.decision_result.risk_result.risk_inputs.session.baseline_equity_quote is baseline
