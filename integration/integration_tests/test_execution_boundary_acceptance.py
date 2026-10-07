"""Whole-runtime replay and per-fill cash/base/fee acceptance gaps."""

from decimal import Decimal

from accounting.accounting_files.accounting_engine import apply_execution_result
from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_simulation_runner import run_paper_simulation
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, create_paper_exchange
from research.research_tests import campaign_fixtures as fixtures
from research.research_files.simulation_scenarios import generate_synthetic_scenario


def _replay():
    config, settings = fixtures.scenario(step_count=12), fixtures.runtime()
    steps = generate_synthetic_scenario(config)
    clock, queue = SimulatedClock(config.initial_exchange_ms), EventQueue()
    paper = create_paper_exchange(clock, queue, {config.symbol: settings.execution_constraints}, "acceptance-replay")
    store, audit, ids, guard = OrderStore(), AuditTrail(), ClientOrderIdGenerator("acceptance-replay"), LocalTimeGuard()
    result = run_paper_simulation(
        steps, settings.initial_accounting_state, frozenset(), config.initial_exchange_ms,
        store, settings.fee_schedule, settings.quote_config, settings.instrument_constraints,
        settings.execution_constraints, settings.inventory_config, ids, audit, paper, queue,
        settings.latency_config, guard, settings.volatility_config, settings.sizing_config)
    orders = tuple(store.orders_by_client_id[cid] for cid in sorted(store.orders_by_client_id))
    paper_orders = tuple(paper.get_order(o.client_order_id) for o in orders)
    return (steps, result, orders, store.client_id_by_exchange_id, audit.entries(),
            paper_orders, paper.unmodeled_fill_opportunities(), ids.next_sequence, guard.last_local_ms,
            paper.current_time_ms, paper.failed, tuple(queue._events), queue._next_sequence_id)


def test_full_runtime_replay_compares_events_responses_audit_and_final_store():
    first, second = _replay(), _replay()
    assert first == second
    assert first[1].final_processed_fill_ids
    assert first[4]  # Complete typed audit entries, including actions and prepared commands.
    assert first[10] is False
    for step in first[1].step_results:
        feedback = step.feedback_result
        assert len(feedback.remapped_responses) == len(feedback.apply_results)
        for response, applied in zip(feedback.remapped_responses, feedback.apply_results, strict=True):
            assert response.client_order_id == applied.order.client_order_id


def test_each_fill_conserves_accounting_and_duplicate_response_is_noop():
    symbol = "BTC/USDT"
    fees = FeeSchedule(Decimal("0.001"), Decimal("0.5"))
    state = AccountingState(symbol, Decimal("0"), Decimal("1000"), None, Decimal("0"), Decimal("0"))
    store, audit, ids, seen = OrderStore(), AuditTrail(), ClientOrderIdGenerator("conservation"), frozenset()
    expected = (
        ("0.1", "989.99000", "100.100", "0", "0.01000"),
        ("0.3", "969.97000", "100.100", "0", "0.03000"),
        ("0.2", "980.95900", "100.100", "0.97900", "0.04100"),
        ("0", "1002.93700", None, "2.93700", "0.06300"),
    )
    index, local_ms = 0, 1000
    for side, price in (("BID", 100.0), ("ASK", 110.0)):
        desired = DesiredOrderSet(symbol, (DesiredOrder(symbol, side, price, .3),))
        cycle = run_oms_cycle(desired, store, ids, audit, side, local_ms)
        cid = cycle.prepared_commands[0].order.client_order_id
        for quantity in (.1, .2):
            local_ms += 1
            response = ExecutionResponse(
                ExecutionResponseType.FILL_RECEIVED, cid, "exchange-" + side, local_ms,
                exchange_timestamp_ms=index, fill_id="fill-" + str(index), fill_quantity=quantity, fill_price=price)
            applied = apply_execution_response_with_audit(response, store, seen, audit, side)
            state = apply_execution_result(state, applied, fees)
            seen = applied.processed_fill_ids
            target = tuple(Decimal(v) if v is not None else None for v in expected[index])
            assert (state.base_quantity, state.quote_quantity, state.average_cost, state.realized_pnl, state.fees_paid_quote) == target
            duplicate = apply_execution_response_with_audit(response, store, seen, audit, side)
            assert duplicate.applied_fill is None
            assert apply_execution_result(state, duplicate, fees) is state
            assert duplicate.order == applied.order
            index += 1
        local_ms += 1
    assert state.quote_quantity - Decimal("1000") == state.realized_pnl
    assert state.fees_paid_quote == Decimal("0.063")
