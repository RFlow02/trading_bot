from dataclasses import replace
from decimal import Decimal as D
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from paper_execution.paper_files.paper_models import BookLevelUpdate, TopOfBookUpdate
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from risk.risk_files.risk_models import ControlInputs
from .driver import NS, QualificationError, encode
from .fixtures import (
    LINEAGE, SYMBOL, initial_events, make_driver, observation, recycling_fixture, scenario, trade, view,
)


def responses(driver, kind='FILL_RECEIVED'):
    return [r for r in driver.trace if r['kind'] == 'FEEDBACK' and r['response']['response_type'] == kind]


def test_initial_three_funded_bids_no_unfunded_asks_and_pending_keep():
    driver = make_driver(initial_events())
    first = driver.decide(10 * NS, view(10))
    assert len(first.routed_orders) == 3
    assert {o.side for o in first.routed_orders} == {'BID'}
    second = driver.decide(15 * NS, view(15))
    assert all(p.action.action_type.value == 'KEEP' for p in second.oms_result.planned_actions)
    assert second.routed_orders == ()
    assert all(o.status.value == 'PENDING_NEW' for o in driver.store.active_orders(SYMBOL))
    driver.advance(60 * NS)
    assert all(o.status.value == 'OPEN' for o in driver.store.active_orders(SYMBOL))


def test_pooled_buy_sell_buy_partial_fees_cash_cost_and_native_identity():
    driver = recycling_fixture()
    fills = responses(driver)
    assert [f['cause']['event']['trade_id'] for f in fills] == [
        'buy-partial-1', 'buy-partial-2', 'sell-partial', 'buy-again']
    # The final print at 92 first reaches our better-priced resident BID at 96.
    assert [f['response']['fill_quantity'] for f in fills] == [.02, .1, .01, .1]
    assert D(fills[0]['accounting_after']['quote_quantity']) == D('998.07808')
    assert D(fills[1]['accounting_after']['base_quantity']) == D('0.12')
    assert D(fills[1]['accounting_after']['average_cost']) == D('96.096')
    assert D(fills[2]['accounting_after']['quote_quantity']) == D('989.50744')
    assert D(fills[2]['accounting_after']['realized_pnl']) == D('0.07800')
    decisions = [r for r in driver.trace if r['kind'] == 'DECISION']
    assert decisions[1]['accounting']['base_quantity'] == '0'
    assert not decisions[1]['decision']['quote_decision']['asks']
    assert decisions[2]['decision']['quote_decision']['asks']
    assert len(driver.fill_ids) == 4
    driver.check_accounting()


def test_feedback_barrier_not_rounded_to_next_decision_or_public_feed_frontier():
    driver = make_driver(initial_events() + [trade(31, 'fill', .1)])
    driver.decide(10 * NS, view(10))
    driver.advance(70 * NS)
    assert driver.accounting.base_quantity == 0
    driver.advance(71 * NS)
    fill = responses(driver)[0]
    assert fill['available_local_ns'] == fill['applied_local_ns'] == 71 * NS
    assert fill['added_feedback_lag_ns'] == 0
    assert driver.accounting.base_quantity == D('.05')


def test_long_cadence_keeps_declared_feedback_time_without_added_lag():
    driver = make_driver(initial_events() + [trade(31, 'fill', .1)])
    driver.decide(10 * NS, view(10))
    driver.decide(1000 * NS, view(1000))
    fill = responses(driver)[0]
    assert fill['applied_local_ns'] == 71 * NS
    assert driver.trace[-1]['accounting']['base_quantity'] == '0.05'


def test_shared_trade_volume_hits_multiple_levels_in_owner_priority():
    driver = make_driver(initial_events() + [trade(30, 'multi', 1.4, price=88.)])
    driver.decide(10 * NS, view(10))
    driver.advance(70 * NS)
    fills = responses(driver)
    assert [f['response']['fill_price'] for f in fills] == [96., 92.]
    assert [f['response']['fill_quantity'] for f in fills] == [1.04, .36]
    assert sum(D(str(f['response']['fill_quantity'])) for f in fills) == D('1.4')
    assert all(f['cause']['event']['trade_id'] == 'multi' for f in fills)


def test_unknown_queue_at_price_does_not_invent_fill():
    driver = make_driver(initial_events(levels=False) + [trade(30, 'unknown', .5)])
    driver.decide(10 * NS, view(10))
    driver.advance(80 * NS)
    assert responses(driver) == [] and driver.accounting.base_quantity == 0
    assert driver.paper.unmodeled_fill_opportunities()[0].reason == 'unknown_queue'


def test_maker_crossing_arrival_rejected_without_fill():
    events = initial_events() + [observation(TopOfBookUpdate(SYMBOL, 94., 95., 15), sequence=10),
        trade(30, 'cannot-fill-rejected', .5)]
    driver = make_driver(events)
    driver.decide(10 * NS, view(10))
    driver.advance(80 * NS)
    rejected = [a for a in driver.paper.maker_arrival_assessments() if a.rejected]
    assert len(rejected) == 1 and rejected[0].price == 96.
    assert all(f['response']['client_order_id'] != rejected[0].client_order_id for f in responses(driver))
    assert responses(driver, 'ORDER_REJECTED')


@pytest.mark.parametrize('time_ms,filled', [(85, True), (90, True), (91, False)])
def test_cancel_race_before_at_after_effective_time(time_ms, filled):
    driver = make_driver(initial_events() + [trade(time_ms, 'cancel-race', .1)])
    driver.decide(10 * NS, view(10))
    driver.decide(60 * NS, view(60), control=ControlInputs(True))
    driver.advance(150 * NS)
    assert bool(responses(driver)) is filled
    assert all(o.cancel_arrival_at_ms == 70 for o in driver.paper.orders_snapshot())
    assert all(o.cancel_effective_at_ms == 90 for o in driver.paper.orders_snapshot())
    assert all(f['applied_local_ns'] >= time_ms * NS + 40 * NS for f in responses(driver))


def test_full_fill_wins_cancel_race_and_late_cancel_rejection_preserves_accounting():
    driver = make_driver(initial_events() + [trade(65, 'fill-wins', 1.09)])
    driver.decide(10*NS, view(10))
    driver.decide(60*NS, view(60), control=ControlInputs(True))
    driver.advance(140*NS)
    assert responses(driver)[0]['response']['fill_quantity'] == 1.04
    assert len(responses(driver, 'CANCEL_REJECTED')) == 1
    assert driver.accounting.base_quantity == D('1.04')
    assert driver.accounting.quote_quantity == D('900.06016')
    assert driver.store.get_by_client_id(responses(driver)[0]['response']['client_order_id']).status.value == 'FILLED'
    driver.check_accounting()


def test_sub_ms_feedback_processing_gate_has_no_early_application_or_hidden_lag():
    protocol = replace(scenario(), latency=replace(scenario().latency, feedback_processing_local_ns=123))
    driver = make_driver(initial_events() + [trade(30, 'fractional-barrier', .1)], protocol=protocol)
    driver.decide(10*NS, view(10))
    driver.advance(70*NS+122)
    assert driver.accounting.base_quantity == 0
    driver.advance(70*NS+123)
    fill = responses(driver)[0]
    assert fill['available_local_ns'] == fill['applied_local_ns'] == 70*NS+123


def test_cancel_reserves_until_actual_feedback_and_replace_only_after_confirmation():
    driver = make_driver(initial_events())
    driver.decide(10 * NS, view(10))
    before, _ = driver.check_accounting()
    changed = driver.decide(60 * NS, view(60, bid=100., ask=104.))
    assert all(p.action.action_type.value == 'REPLACE' for p in changed.oms_result.planned_actions)
    waiting = driver.decide(100 * NS, view(100, bid=100., ask=104.))
    assert waiting.routed_orders == ()
    during, _ = driver.check_accounting()
    assert before.available_inventory == during.available_inventory
    renewed = driver.decide(140 * NS, view(140, bid=100., ask=104.))
    assert len(renewed.routed_orders) == 3
    assert all(o.cancel_pending is False for o in driver.store.active_orders(SYMBOL))


def test_partial_keep_preserves_queue_and_does_not_duplicate_reservations():
    driver = make_driver(initial_events() + [trade(30, 'partial', .1)])
    driver.decide(10 * NS, view(10))
    result = driver.decide(80 * NS, view(80))
    assert sum(p.action.action_type.value == 'KEEP' for p in result.oms_result.planned_actions) == 3
    assert len(driver.paper.orders_snapshot()) == 6  # three funded pooled ASK levels now
    driver.check_accounting()


def test_projected_inventory_guard_caps_resident_and_new_buy_exposure():
    driver = make_driver(initial_events(), inventory=InventoryConfig(.05, 0., 0., .1))
    decision = driver.decide(10 * NS, view(10))
    assert decision.oms_result.projected_inventory is not None
    projection = sum(D(str(o.quantity)) * D(100) for o in decision.routed_orders)
    assert projection <= D(100)
    driver.check_accounting()


def test_risk_staleness_veto_keeps_original_depth_semantics():
    driver = make_driver(initial_events())
    decision = driver.decide(1501 * NS, view(1501, received_ms=0))
    assert decision.risk_result.risk_decision.blocked_sides == frozenset(('BID', 'ASK'))
    assert 'STALE_DEPTH' in decision.risk_result.risk_decision.reason_codes
    assert not decision.routed_orders


def test_risk_terminal_latch_does_not_resume_after_kill():
    driver = make_driver(initial_events())
    driver.decide(10 * NS, view(10))
    driver.decide(60 * NS, view(60), control=ControlInputs(True))
    result = driver.decide(140 * NS, view(140))
    assert result.quote_decision is None
    assert result.risk_result.risk_decision.action.name == 'HARD_STOP'


def test_route_failure_preserves_partial_state_and_is_terminal():
    driver = make_driver(initial_events())
    def fail(*args):
        raise RuntimeError('synthetic route failure')
    with pytest.raises(RuntimeError, match='synthetic route failure'):
        driver.decide(10 * NS, view(10), before_route=fail)
    assert driver.paper.failed and driver.store.active_orders(SYMBOL)
    with pytest.raises(RuntimeError, match='terminal'):
        driver.advance(60 * NS)


def test_duplicate_trade_id_fails_owner_and_cannot_resume():
    driver = make_driver(initial_events() + [trade(30, 'duplicate', .1), trade(31, 'duplicate', .1)])
    driver.decide(10 * NS, view(10))
    with pytest.raises(ValueError, match='duplicate trade_id'):
        driver.advance(80 * NS)
    assert driver.paper.failed
    assert driver.accounting.base_quantity == 0  # failed venue batch not delivered
    evidence = driver.failure_evidence()
    assert evidence['paper_failed'] and evidence['paper_execution_evidence_complete']
    assert any(r['fill_id'] for r in evidence['paper_responses'])
    assert any(r['response']['fill_id'] for r in evidence['pending_feedback'])
    assert evidence['processed_fill_ids'] == [] and evidence['oms_orders']


@pytest.mark.parametrize('mutation', ['available', 'cutoff', 'symbol', 'lineage', 'receipt'])
def test_lookahead_and_lineage_mismatch_fail_closed(mutation):
    driver = make_driver(initial_events())
    item = view(10)
    if mutation == 'available': item = replace(item, last_available_local_ns=11 * NS)
    if mutation == 'cutoff': item = replace(item, cutoff_local_ns=11 * NS)
    if mutation == 'symbol': item = replace(item, market=replace(item.market, symbol='PEER/DAI'))
    if mutation == 'lineage': item = replace(item, lineage=(SYMBOL, 'other', 8))
    if mutation == 'receipt': item = replace(item, market=replace(item.market, depth_received_ms=11))
    with pytest.raises(QualificationError, match='FAIL'):
        driver.decide(10 * NS, item)
    assert not driver.paper.orders_snapshot()


def test_clock_expiration_has_no_fallback_or_route():
    driver = make_driver(initial_events(), protocol=scenario(expires_ms=5))
    with pytest.raises(QualificationError, match='NOT_EVALUABLE'):
        driver.decide(10 * NS, view(10))
    assert not driver.paper.orders_snapshot()


def test_venue_lineage_mismatch_does_not_share_trade_namespace():
    wrong = replace(initial_events()[0], lineage=(SYMBOL, 'foreign', 7))
    driver = make_driver([wrong])
    with pytest.raises(QualificationError, match='lineage mismatch'):
        driver.advance(10 * NS)


def test_feedback_before_associated_publication_falsifies_scenario():
    driver = make_driver(initial_events() + [trade(30, 'delayed-publication', .1, publication_ms=80)])
    driver.decide(10 * NS, view(10))
    with pytest.raises(QualificationError, match='precede associated publication'):
        driver.advance(70 * NS)
    assert driver.accounting.base_quantity == 0 and driver.paper.failed


def test_trade_before_arrival_and_same_ms_arrival_never_matches():
    driver = make_driver(initial_events() + [trade(19, 'early', 5.), trade(20, 'tie', 5.), trade(21, 'eligible', .1)])
    driver.decide(10 * NS, view(10))
    driver.advance(80 * NS)
    assert [f['cause']['event']['trade_id'] for f in responses(driver)] == ['eligible']


def test_conservative_bilateral_clock_and_sub_ms_arrival_rounding():
    protocol = scenario(anchor_upper_ns=500_001, outbound_ms=10)
    driver = make_driver(initial_events(), protocol=protocol)
    driver.decide(10 * NS, view(10))
    assert driver.trace[-1]['scheduled_arrival_ns'] == 21 * NS
    assert driver.trace[-1]['scheduled_arrival_ns'] >= 20 * NS + 500_001


def test_future_venue_changes_do_not_change_earlier_quote_or_reservations():
    original = make_driver(initial_events())
    changed = make_driver(initial_events() + [observation(TopOfBookUpdate(SYMBOL, 1., 2., 100), sequence=100)])
    a = original.decide(10 * NS, view(10))
    b = changed.decide(10 * NS, view(10))
    assert encode(a) == encode(b)


def test_duplicate_fill_is_idempotent_in_public_oms_and_accounting():
    from accounting.accounting_files.accounting_engine import apply_execution_result
    from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
    driver = recycling_fixture()
    original = next(r for r in driver.paper.execution_responses_snapshot() if r.fill_id)
    duplicate = driver.guard.remap(original, 300)
    prior = driver.accounting
    result = apply_execution_response_with_audit(duplicate, driver.store, driver.fill_ids, driver.audit,
                                                driver.audit.resolve_response_decision_id(duplicate))
    assert result.applied_fill is None and result.processed_fill_ids == driver.fill_ids
    assert apply_execution_result(prior, result, driver.fees) == prior
    driver.check_accounting()


def test_forged_fill_before_arrival_is_rejected_by_integration_boundary():
    from paper_execution.paper_files.paper_models import ScheduledEvent, PaperEventType
    driver = make_driver(initial_events() + [trade(30, 'valid', .1)])
    driver.decide(10*NS, view(10))
    driver.advance(70*NS)
    response = next(r for r in driver.paper.execution_responses_snapshot() if r.fill_id)
    event = ScheduledEvent(19, 999, PaperEventType.MARKET_TRADE, None, trade=trade(19,'forged',.1).event)
    with pytest.raises(QualificationError, match='before conservative arrival'):
        driver._observe(event, (replace(response, processed_at_ms=19, exchange_timestamp_ms=19),))


def test_forged_cancel_effective_before_request_is_rejected():
    from paper_execution.paper_files.paper_models import ScheduledEvent, PaperEventType
    driver = make_driver(initial_events())
    driver.decide(10*NS, view(10))
    driver.decide(60*NS, view(60), control=ControlInputs(True))
    driver.advance(140*NS)
    response = next(r for r in driver.paper.execution_responses_snapshot() if r.response_type.value == 'CANCEL_CONFIRMED')
    event = ScheduledEvent(59, 999, PaperEventType.CANCEL_EFFECTIVE, response.client_order_id)
    with pytest.raises(QualificationError, match='before conservative arrival'):
        driver._observe(event, (replace(response, processed_at_ms=59),))


def test_scenario_replacement_cannot_rebind_old_order_feedback():
    driver = make_driver(initial_events())
    driver.decide(10*NS, view(10))
    driver.scenario = replace(driver.scenario, latency=replace(driver.scenario.latency, ref='OTHER_SCENARIO'))
    with pytest.raises(QualificationError, match='binding differs'):
        driver.advance(60*NS)
    assert driver.paper.failed


def test_low_capital_and_fee_reservations_cannot_overspend_on_multilevel_print():
    driver = make_driver(initial_events() + [trade(30,'sweep',100.,price=80.)], capital='250')
    result = driver.decide(10*NS, view(10))
    cost = sum(D(str(o.quantity))*D(str(o.price))*D('1.001') for o in result.routed_orders)
    assert cost <= D(250)
    driver.advance(69*NS)
    assert driver.accounting.base_quantity == 0
    driver.advance(70*NS)
    assert driver.accounting.base_quantity > 0 and driver.accounting.quote_quantity >= 0
    driver.check_accounting()


def test_execution_after_publication_is_rejected_without_time_repair():
    with pytest.raises(QualificationError, match='execution after publication'):
        trade(30, 'impossible', .1, publication_ms=29)


def test_venue_history_before_clock_anchor_is_processed_before_first_order():
    protocol = scenario(anchor_exchange_ns=1000*NS)
    historical = observation(TopOfBookUpdate(SYMBOL, 98., 102., 500))
    driver = make_driver([historical], protocol=protocol)
    driver.decide(10*NS, view(10))
    driver.advance(60*NS)
    assert all(o.arrival_at_ms == 1020 for o in driver.paper.orders_snapshot())
    assert all(a.status.value == 'PASSIVE' for a in driver.paper.maker_arrival_assessments())


@pytest.mark.parametrize('limit', ['max_events', 'max_pending_events', 'max_responses', 'max_decisions'])
def test_bounded_resources_stop_without_silent_eviction(limit):
    protocol = replace(scenario(), **{limit: 1})
    driver = make_driver(initial_events(), protocol=protocol)
    with pytest.raises(QualificationError, match='resource cap'):
        driver.decide(10 * NS, view(10))
        driver.decide(80 * NS, view(80))
    assert driver.paper.failed


def test_cross_process_determinism_and_different_hash_seeds():
    code = 'import json; from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.fixtures import recycling_fixture; print(json.dumps(recycling_fixture().result(), sort_keys=True))'
    outputs = [subprocess.check_output([sys.executable, '-X', 'utf8', '-B', '-s', '-c', code],
        env=dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE='1')) for seed in ('0', '12345')]
    assert outputs[0] == outputs[1]
