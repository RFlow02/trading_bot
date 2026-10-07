"""F03: exact public constraint provenance, before execution-state mutation."""

from dataclasses import replace
from decimal import Decimal
from enum import Enum
import math
from unittest.mock import patch

import pytest

from integration.integration_files import paper_decision_cycle as cycle
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from integration.integration_files.paper_simulation_runner import PaperSimulationStep, run_paper_simulation
from integration.integration_tests import test_paper_decision_cycle as fixtures
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from quote_engine.quote_files.quote_engine import InstrumentConstraints

SYMBOL = fixtures.SYMBOL
OTHER_SYMBOL = "ETH/USDT"


def _context(amount_step=0.1, paper_step=None, paper_symbol=SYMBOL, minimum_amount=0.1):
    instrument = InstrumentConstraints(0.01, 0.0)
    execution = ExecutionConstraints(instrument, amount_step, minimum_amount)
    paper_constraints = execution if paper_step is None else replace(execution, amount_step=paper_step)
    paper = create_paper_exchange(SimulatedClock(1000), EventQueue(),
                                  {paper_symbol: paper_constraints}, "provenance")
    return dict(
        market_state=fixtures.make_market_state(), accounting_state=fixtures.make_accounting_state(),
        order_store=OrderStore(), fee_schedule=fixtures.make_fee_schedule(), quote_config=fixtures.make_quote_config(),
        instrument_constraints=instrument, execution_constraints=execution, inventory_config=fixtures.make_inventory_config(),
        id_generator=ClientOrderIdGenerator("provenance"), audit_trail=AuditTrail(), paper_exchange=paper,
        latency_config=PaperLatencyConfig(40, 70, 30, 60), decision_id="provenance-1", processed_at_ms=1000,
    )


def _state(value):
    """White-box snapshot of every runtime field; never used by production code."""
    if isinstance(value, (str, int, float, Decimal, Enum, type(None))):
        return value
    if isinstance(value, dict):
        return {key: _state(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return type(value), tuple(_state(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return type(value), frozenset(_state(item) for item in value)
    return type(value), _state(vars(value))


def _snapshot(context):
    # Includes both OMS indexes, every audit entry, generator prefix/sequence,
    # and all Paper fields: orders, queue/sequence, book, IDs, clocks and failed.
    return tuple(_state(context[name]) for name in ("order_store", "audit_trail", "id_generator", "paper_exchange"))


def _reject(context, field, **changes):
    before = _snapshot(context)
    with pytest.raises(ValueError, match=field):
        cycle.run_paper_decision_cycle(**{**context, **changes})
    assert _snapshot(context) == before
    assert context["paper_exchange"].failed is False


def _assert_routed(result, context):
    assert result.quote_decision.should_quote
    assert result.quote_decision.symbol == result.desired_orders.symbol == SYMBOL
    assert len(result.oms_result.prepared_commands) == len(result.routed_orders) == 1
    prepared, routed = result.oms_result.prepared_commands[0], result.routed_orders[0]
    assert (routed.client_order_id, routed.symbol, routed.side, routed.price, routed.quantity) == (
        prepared.order.client_order_id, SYMBOL, "BID", prepared.order.price, prepared.order.original_quantity)
    assert context["id_generator"].next_sequence == 2
    assert not context["paper_exchange"].failed


def test_quote_execution_tick_mismatch_rejects_without_mutation_and_recovers():
    context = _context()
    _reject(context, "tick_size", instrument_constraints=replace(context["instrument_constraints"], tick_size=0.02))
    _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_quote_execution_notional_mismatch_rejects_without_mutation_and_recovers():
    context = _context()
    _reject(context, "minimum_order_notional",
            instrument_constraints=replace(context["instrument_constraints"], minimum_order_notional=1.0))
    _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_paper_oms_amount_step_mismatch_rejects_without_mutation_and_recovers():
    context = _context(amount_step=0.1, paper_step=0.01)
    _reject(context, "amount_step")
    context["execution_constraints"] = replace(context["execution_constraints"], amount_step=0.01)
    _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_missing_current_symbol_grid_rejects_without_mutation_and_recovers():
    context = _context(paper_symbol=OTHER_SYMBOL)
    _reject(context, "amount_step.*BTC/USDT")
    context["market_state"] = replace(context["market_state"], symbol=OTHER_SYMBOL)
    context["accounting_state"] = replace(context["accounting_state"], symbol=OTHER_SYMBOL)
    result = cycle.run_paper_decision_cycle(**context)
    assert result.quote_decision.symbol == result.desired_orders.symbol == OTHER_SYMBOL
    assert len(result.routed_orders) == 1 and not context["paper_exchange"].failed


def test_provenance_preflight_runs_before_capital_snapshot_and_quote_generation():
    context = _context()
    with patch.object(cycle, "build_capital_cycle_snapshot") as capital, patch.object(cycle, "generate_quotes") as quotes:
        _reject(context, "tick_size", instrument_constraints=replace(context["instrument_constraints"], tick_size=0.02))
        _reject(context, "amount_step", execution_constraints=replace(context["execution_constraints"], amount_step=0.01))
    capital.assert_not_called()
    quotes.assert_not_called()


def test_provenance_rejection_preserves_nonempty_runtime_and_existing_events():
    context = _context()
    first = cycle.run_paper_decision_cycle(**context)
    assert first.routed_orders and context["audit_trail"].entries()
    assert context["paper_exchange"].event_queue.peek_next() is not None
    _reject(context, "amount_step", execution_constraints=replace(context["execution_constraints"], amount_step=0.01))
    # Original pending placement is still usable, with its original ACK events.
    feedback = context["paper_exchange"].advance_to(1070)
    assert feedback.execution_responses and not context["paper_exchange"].failed


def test_canonical_fractional_grids_and_explicit_zero_minima_pass_unchanged():
    for step in (0.1, 0.01, 0.001):
        context = _context(amount_step=step, minimum_amount=0.0)
        assert context["instrument_constraints"].minimum_order_notional == 0.0
        assert context["execution_constraints"].minimum_amount == 0.0
        _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_missing_constraint_inputs_are_not_converted_to_valid_zeros():
    for name in ("market_state", "instrument_constraints", "execution_constraints", "paper_exchange"):
        context = _context(minimum_amount=0.0)
        _reject(context, name, **{name: None})
        _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_public_amount_step_validation_is_read_only_exact_and_rejects_missing_values():
    context = _context()
    paper = context["paper_exchange"]
    before = _snapshot(context)
    assert paper.validate_amount_step(SYMBOL, 0.1) is None
    for step in (None, 0.0, True, float("nan"), float("inf"), "0.1", Decimal("0.1"), math.nextafter(0.1, math.inf)):
        with pytest.raises(ValueError, match="amount_step"):
            paper.validate_amount_step(SYMBOL, step)
        assert _snapshot(context) == before
    for symbol in (OTHER_SYMBOL, None, "", " BTC/USDT "):
        with pytest.raises(ValueError, match="symbol|amount_step"):
            paper.validate_amount_step(symbol, 0.1)
        assert _snapshot(context) == before


def test_foreign_quote_decision_symbol_rejects_before_oms_mutation():
    context = _context()
    original = cycle.generate_quotes
    with patch.object(cycle, "generate_quotes", side_effect=lambda **kw: replace(original(**kw), symbol=OTHER_SYMBOL)):
        _reject(context, "quote_decision.symbol")
    _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_foreign_desired_order_set_symbol_rejects_before_oms_mutation():
    context = _context()
    original = cycle.normalize_quote_decision

    def foreign_orders(*args):
        desired = original(*args)
        return replace(desired, symbol=OTHER_SYMBOL,
                       orders=tuple(replace(order, symbol=OTHER_SYMBOL) for order in desired.orders))

    with patch.object(cycle, "normalize_quote_decision", side_effect=foreign_orders):
        _reject(context, "desired_orders.symbol")
    _assert_routed(cycle.run_paper_decision_cycle(**context), context)


def test_closed_loop_and_simulation_public_entry_points_use_provenance_validation():
    context = _context()
    paper = context["paper_exchange"]
    arguments = {key: value for key, value in context.items() if key != "processed_at_ms"}
    with patch.object(paper, "validate_amount_step", wraps=paper.validate_amount_step) as validate:
        result = run_paper_closed_loop_step(**arguments, processed_fill_ids=frozenset(), local_time_guard=LocalTimeGuard(),
                                           decision_processed_at_ms=1000, feedback_processed_at_ms=1100, target_exchange_ms=1070)
    validate.assert_called_once_with(SYMBOL, 0.1)
    assert result.decision_result.routed_orders and not paper.failed

    context = _context()
    paper = context["paper_exchange"]
    arguments = {key: value for key, value in context.items()
                 if key not in ("market_state", "accounting_state", "decision_id", "processed_at_ms")}
    steps = tuple(PaperSimulationStep(context["market_state"], (), f"step-{i}", 1000 + i * 100,
                                     1100 + i * 100, 1070 + i * 70) for i in range(2))
    with patch.object(paper, "validate_amount_step", wraps=paper.validate_amount_step) as validate:
        result = run_paper_simulation(**arguments, steps=steps, initial_accounting_state=context["accounting_state"],
                                      initial_processed_fill_ids=frozenset(), initial_exchange_ms=1000,
                                      event_queue=paper.event_queue, local_time_guard=LocalTimeGuard())
    assert validate.call_count == 2
    assert all(call.args == (SYMBOL, 0.1) for call in validate.call_args_list)
    assert len(result.step_results) == 2 and not paper.failed
