"""Missing multiband integration cases. A real invariant failure stays red."""
from decimal import Decimal
from fractions import Fraction
import pytest

from accounting.accounting_files.accounting_engine import apply_execution_result
from oms.oms_files.action_planner import CommandType
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.order_models import OrderStatus
from quote_engine.quote_files.quote_engine import generate_quotes
from .scenario import SYMBOL, capital, cancel_race, encode, market, multiple_levels, recycled, runtime, seed, step

D=Decimal

def commands(result,kind=None,side=None):
    return [p for p in result.decision_result.oms_result.prepared_commands
            if (kind is None or p.command.command_type is kind) and (side is None or p.order.side==side)]

def applied(result):
    return [a for a in result.feedback_result.apply_results if a.applied_fill is not None]

def assert_accounting(state,base,quote,cost,pnl,fees):
    assert (state.base_quantity,state.quote_quantity,state.average_cost,state.realized_pnl,state.fees_paid_quote)==(
        D(base),D(quote),None if cost is None else D(cost),D(pnl),D(fees))

def test_t01_usdt_only_three_financed_bids_and_no_uncovered_ask():
    rt=runtime();snapshot=capital(rt)
    quotes=generate_quotes(market(1000),rt['quotes'],rt['constraints'],inventory=snapshot.total_inventory,
                           inventory_config=rt['inventory'],executable_capacity=snapshot.executable_capacity)
    assert [q.price for q in quotes.bids]==[99.,98.,97.]
    assert len(quotes.asks)==0 and rt['quotes'].ask_target_notional>0
    seed(rt)
    first=step(rt,'pending',1005)
    assert len(commands(first,CommandType.PLACE,'BID'))==3
    assert not commands(first,side='ASK')
    assert all(o.status is OrderStatus.PENDING_NEW for o in rt['store'].active_orders(SYMBOL))
    assert capital(rt).pre_trade_capital_budget.quote_quantity==D('705.706')
    next_step=step(rt,'ack',1020)
    assert not commands(next_step) and len(rt['store'].active_orders(SYMBOL))==3
    assert all(o.status is OrderStatus.OPEN for o in rt['store'].active_orders(SYMBOL))
    assert_accounting(rt['accounting'],'0','1000',None,'0','0')

def test_t02_pooled_partial_buy_sell_buy_exact_cash_fees_ids_and_feedback():
    rt=recycled();results=rt['results']
    expected={
        'buy_partial':('0.9','910.8109','99.099','0','.0891'),
        'sell_partial':('.8','920.9008','99.099','.18','.0992'),
        'first_bid_complete':('.9','910.9909','99.099','.18','.1091'),
        'recycled_buy':('1.1','891.1711','99.099','.18','.1289'),
    }
    for label,values in expected.items(): assert_accounting(results[label].feedback_result.accounting_state,*values)
    assert len(results['ask_capacity'].decision_result.quote_decision.asks)==3
    assert [p.order.original_quantity for p in commands(results['ask_capacity'],CommandType.PLACE,'ASK')]==[.2,.2,.2]
    assert applied(results['buy_partial'])[0].order.status is OrderStatus.PARTIAL
    assert applied(results['sell_partial'])[0].order.status is OrderStatus.PARTIAL
    original=next(p.order for p in commands(results['initial'],CommandType.PLACE,'BID') if p.order.price==99.)
    new=commands(results['new_bid'],CommandType.PLACE,'BID')
    assert len(new)==1 and new[0].order.price==99. and new[0].order.client_order_id!=original.client_order_id
    assert rt['store'].get_by_client_id(original.client_order_id).status is OrderStatus.FILLED
    # No artificial restart/recredit: each Paper-produced fill has one exact ID.
    fills=[a.applied_fill for result in results.values() for a in applied(result)]
    assert [(f.price,f.quantity) for f in fills]==[(99.,.9),(101.,.1),(99.,.1),(99.,.2)]
    assert len({f.fill_id for f in fills})==4 and rt['fill_ids']==frozenset(f.fill_id for f in fills)
    sale=next(row for row in rt['trace'] if row['label']=='sell_partial')
    assert sale['before_feedback']['accounting']==sale['before']['accounting']
    before=D(sale['before_feedback']['capital']['pre_trade_capital_budget']['quote_quantity'])
    after=D(sale['after']['capital']['pre_trade_capital_budget']['quote_quantity'])
    assert after-before==D('10.0899')
    assert D(sale['before_feedback']['accounting']['quote_quantity'])==D('910.8109')
    # Independent rational oracle for finite cash and realized P&L.
    assert Fraction(rt['accounting'].quote_quantity)==Fraction(1000)-Fraction('1.2')*99*Fraction('1.001')+Fraction('.1')*101*Fraction('.999')
    assert Fraction(rt['accounting'].realized_pnl)==Fraction('.1')*(101-99*Fraction('1.001'))-Fraction('.1')*101*Fraction('.001')
    response=results['recycled_buy'].feedback_result.remapped_responses[0]
    duplicate=apply_execution_response_with_audit(response,rt['store'],rt['fill_ids'],rt['audit'],rt['audit'].resolve_response_decision_id(response))
    assert duplicate.applied_fill is None and duplicate.processed_fill_ids==rt['fill_ids']
    assert apply_execution_result(rt['accounting'],duplicate,rt['fees']) is rt['accounting']
    again=recycled()
    assert rt['trace']==again['trace'], 'Full public result/state traces differ for identical new runtimes'

@pytest.mark.parametrize('ahead,last_fill,base,quote,fees',[
    (0.,.5,'2.5','754.2545','.2455'),
    (.2,.3,'2.3','773.6739','.2261'),
])
def test_t03_ladder_shared_trade_volume_priority_and_accounting(ahead,last_fill,base,quote,fees):
    rt=multiple_levels(ahead);result=rt['results']['multi_level_fill'];fills=applied(result)
    assert [(a.order.price,a.applied_fill.quantity) for a in fills]==[(99.,1.),(98.,1.),(97.,last_fill)]
    own=sum((D(str(a.applied_fill.quantity)) for a in fills),D('0'))
    assert own+D(str(ahead))==D('2.5')
    assert fills[0].order.status is OrderStatus.FILLED and fills[1].order.status is OrderStatus.FILLED
    assert fills[2].order.status is OrderStatus.PARTIAL
    assert rt['accounting'].base_quantity==D(base) and rt['accounting'].quote_quantity==D(quote)
    assert rt['accounting'].fees_paid_quote==D(fees) and rt['accounting'].realized_pnl==D('0')
    assert rt['accounting'].average_cost==((D('1000')-D(quote))/D(base))
    assert len(rt['fill_ids'])==3
    assert rt['paper'].get_order(fills[2].order.client_order_id).queue_ahead_quantity==0.

def test_t06_t08_multiband_keep_cancel_race_and_release_only_after_feedback():
    rt=cancel_race();results=rt['results']
    original=commands(results['initial'],CommandType.PLACE,'BID')
    old={p.order.price:p.order.client_order_id for p in original}
    kept=results['keep_and_asks']
    bid_actions=[p.action for p in kept.decision_result.oms_result.planned_actions if p.action.actual_order is not None and p.action.actual_order.side=='BID']
    assert len(bid_actions)==3 and all(a.action_type is ActionType.KEEP for a in bid_actions)
    assert not commands(kept,side='BID')
    row=next(row for row in rt['trace'] if row['label']=='keep_and_asks')
    by_id={o['client_order_id']:o for o in row['after']['paper_orders']}
    assert all(by_id[identity]['arrival_at_ms']==1010 for identity in old.values())
    requested=results['replace_requested']
    assert [p.order.client_order_id for p in commands(requested,CommandType.CANCEL,'BID')]==[old[97.]]
    assert not commands(requested,CommandType.PLACE,'BID')
    flight=results['cancel_in_flight_fill']
    assert not commands(flight,CommandType.CANCEL)
    assert [(a.order.price,a.applied_fill.quantity) for a in applied(flight)]==[(99.,.6),(98.,1.),(97.,.2)]
    raced=applied(flight)[-1].order
    assert raced.client_order_id==old[97.] and raced.cancel_pending and raced.remaining_quantity==.8
    assert_accounting(flight.feedback_result.accounting_state,'2.2','783.3836',str(D('216.6164')/D('2.2')),'0','.2164')
    rows={row['label']:row for row in rt['trace']}
    before=rows['cancel_confirmed']['before_feedback']
    after=rows['cancel_confirmed']['after']
    assert before['accounting']==after['accounting']
    assert D(after['capital']['pre_trade_capital_budget']['quote_quantity'])-D(before['capital']['pre_trade_capital_budget']['quote_quantity'])==D('77.6776')
    assert any(o['client_order_id']==old[97.] and o['cancel_pending'] for o in before['orders'])
    assert not any(o['client_order_id']==old[97.] for o in after['orders'])
    terminated=rt['store'].get_by_client_id(old[97.])
    assert terminated.status is OrderStatus.CANCELLED and terminated.filled_quantity==.2
    placed=commands(results['replacement_placed'],CommandType.PLACE,'BID')
    # Diff sorts unmatched desired ascending by price and pairs by side, without
    # a fixed band identity. After higher-priced orders fill, 98 is the waiting
    # replacement; 99/100 are independently funded from truly free quote.
    assert len(placed)==1 and placed[0].order.price==98. and placed[0].order.client_order_id not in old.values()
    assert len(rt['fill_ids'])==4 and not rt['paper'].failed
