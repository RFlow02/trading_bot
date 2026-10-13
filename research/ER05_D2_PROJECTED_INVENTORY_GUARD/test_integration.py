"""Independent grid/subset oracles and actual decision/lifecycle integration."""
from dataclasses import replace
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from itertools import product
import inspect
import unittest
from unittest.mock import patch

from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.oms_engine import build_oms_plan, run_oms_cycle
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet, ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from oms.oms_files.place_gate import PlaceGate
from oms.oms_files.pre_trade_capital import (
    PreTradeCapitalBudget, ProjectedCapitalBudget, ProjectedInventoryContext, constrain_projected_bid,
    projected_inventory_state, projected_inventory_status,
)
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from research.ER05_B_MULTIBAND_QUALIFICATION import scenario as b
from research.ER05_D1_ZERO_FEE_PROJECTED_RISK import projected_risk as d1
from risk.risk_files.risk_models import ControlInputs

S = b.SYMBOL
VENUE = ExecutionConstraints(InstrumentConstraints(.01, 1.), .01, .01)


def bid(price=99., quantity=1.):
    return DesiredOrder(S, 'BID', price, quantity)


def resident(identity='old', quantity=1., filled=0., pending=False, cancelling=False, side='BID', price=99.):
    return OrderState(identity, None if pending else 'ex-'+identity, S, side, price, quantity, filled,
                      OrderStatus.PENDING_NEW if pending else OrderStatus.PARTIAL if filled else OrderStatus.OPEN,
                      cancelling, 0, 0)


def context(base='0', quote='1000', fee='.001', ratio='.9', notional=None, orders=(), venue=VENUE, mark='100'):
    return ProjectedInventoryContext(S, D(base), D(quote), D(fee), None if mark is None else D(mark),
        None if ratio is None else D(ratio), None if notional is None else D(notional), venue, orders)


def funding(c):
    # Independent reservation arithmetic; exact finite quantities in fixtures.
    reserved_quote = sum((D(str(o.remaining_quantity))*D(str(o.price))*(1+c.maker_fee_rate)
                          for o in c.active_orders if o.side == 'BID'), D(0))
    reserved_base = sum((D(str(o.remaining_quantity)) for o in c.active_orders if o.side == 'ASK'), D(0))
    return ProjectedCapitalBudget(S, c.base_quantity-reserved_base, c.quote_quantity-reserved_quote, c.maker_fee_rate, c)


def plan(c, desired, store=None, gate=None):
    if store is None:
        store = OrderStore()
        for order in c.active_orders:
            store.add(order)
    return build_oms_plan(DesiredOrderSet(S, tuple(desired)), store, capital_budget=funding(c),
                          place_gate=gate)


def admitted(plans):
    return [command.desired_order for p in plans for command in p.plan.commands
            if command.command_type.value == 'PLACE' and command.desired_order.side == 'BID']


def oracle(base, quote, mark, fee, buys):
    # No closed-form bound here: directly spend cash and add base for fills.
    base, quote, mark, fee = map(F, (base, quote, mark, fee))
    for price, quantity in buys:
        base += quantity
        quote -= price*quantity*(1+fee)
    value = base*mark
    return quote, value, None if value+quote == 0 else value/(value+quote)


class ProjectedInventoryTests(unittest.TestCase):
    def test_three_bid_batch_is_trimmed_dropped_and_grid_maximal(self):
        for fee in ('0', '.001'):
            c = context(quote='1000', fee=fee, ratio='.5')
            proposals = [bid(99., 3.), bid(98., 3.), bid(97., 3.)]
            plans = plan(c, proposals)
            accepted = sorted(admitted(plans),key=lambda o:-o.price)
            self.assertEqual(len(accepted), 2)
            self.assertEqual(accepted[0], proposals[0])
            self.assertLess(accepted[1].quantity, 3.)
            self.assertEqual(next(p for p in plans if p.action.desired_order.price==97.).plan.commands, ())
            self.assertEqual(sorted((p.action.desired_order for p in plans),key=lambda o:-o.price), proposals)
            buys = [(F(str(o.price)), F(str(o.quantity))) for o in accepted]
            cash, value, ratio = oracle(c.base_quantity, c.quote_quantity, c.mark_price, c.maker_fee_rate, buys)
            self.assertGreaterEqual(cash, 0)
            self.assertLessEqual(ratio, F('.5'))
            buys[-1] = (buys[-1][0], buys[-1][1]+F('.01'))
            self.assertGreater(oracle(c.base_quantity,c.quote_quantity,c.mark_price,c.maker_fee_rate,buys)[2], F('.5'))

    def test_independent_exhaustive_grid_oracle_and_all_fill_subsets(self):
        for fee, price, limit in product(('0','.001'), ('90','110'), ('.2','.5','.9','1')):
            c = context(base='1', quote='400', fee=fee, ratio=limit)
            proposal = bid(float(price), 2.)
            state = projected_inventory_state(c)
            got, _ = constrain_projected_bid(c, state, proposal, D('400'))
            valid = []
            for steps in range(1,201):
                quantity = F(steps,100)
                cash, value, ratio = oracle(D('1'),D('400'),D('100'),D(fee),[(F(price),quantity)])
                if cash >= 0 and ratio <= F(limit) and quantity*F(price) >= 1:
                    valid.append(quantity)
            self.assertEqual(F(0) if got is None else F(str(got.quantity)), max(valid,default=F(0)))
        c = context(ratio='.5')
        orders = admitted(plan(c,[bid(99.,3.),bid(98.,3.),bid(97.,3.)]))
        for fractions in product((F(0),F(1,2),F(1)),repeat=len(orders)):
            for improvement in (F(0),F(1)):
                cash, value, ratio = oracle(c.base_quantity,c.quote_quantity,c.mark_price,c.maker_fee_rate,
                    [(F(str(o.price))-improvement,F(str(o.quantity))*fraction) for o,fraction in zip(orders,fractions)])
                self.assertGreaterEqual(cash,0)
                self.assertLessEqual(ratio,F('.5'))

    def test_notional_fee_minimum_grid_and_reference_agreement(self):
        c = context(base='5',quote='5000',fee='0',notional='900')
        got,_ = constrain_projected_bid(c,projected_inventory_state(c),bid(99.,5.),D('5000'))
        self.assertEqual(got.quantity,4.)
        c = context(base='8.94',quote='100',fee='0',venue=ExecutionConstraints(InstrumentConstraints(.01,5.),.00001,.0001))
        self.assertIsNone(constrain_projected_bid(c,projected_inventory_state(c),bid(),D('100'))[0])
        c = context()
        self.assertIsNone(constrain_projected_bid(c,projected_inventory_state(c),bid(99.005),D('1000'))[0])
        got,_ = constrain_projected_bid(c,projected_inventory_state(c),bid(100.,.015),D('1000'))
        self.assertEqual(got.quantity,.01)  # D1 leaves an off-grid proposal .015 unchanged.
        for fee in ('0','.001'):
            c = context(fee=fee)
            proposed = bid(99.,9.5)
            got,_ = constrain_projected_bid(c,projected_inventory_state(c),proposed,D('1000'))
            reference = d1.guard_new_bids(F(0),F(1000),F(100),F(fee),[],[d1.Bid(F(99),F('9.5'))],
                limit_ratio=F('.9'),amount_step=F('.01'),minimum_amount=F('.01'),minimum_notional=F(1))[0]
            self.assertEqual(F(str(got.quantity)),reference[0].quantity)

    def test_pending_partial_cancel_and_current_cancel_count_once(self):
        orders = (resident('pending',1.,pending=True), resident('partial',2.,.5,cancelling=True),resident('cancel',1.))
        c = context(base='4',quote='500',fee='0',orders=orders,ratio='.9')
        projection = projected_inventory_state(c)
        self.assertEqual(projection['base'],F('7.5'))
        self.assertEqual(projection['quote'],F('153.5'))
        plans = plan(c,[bid(98.,1.)])
        for p in plans:
            if p.action.actual_order is not None:
                self.assertNotIn('PLACE',[x.command_type.value for x in p.plan.commands])
        self.assertLessEqual(projected_inventory_state(c,admitted(plans))['ratio'],F('.9'))
        self.assertEqual(projected_inventory_state(c),projection)

    def test_replace_has_no_new_place_until_terminal_confirmation(self):
        old = resident(quantity=3.)
        store = OrderStore(); store.add(old)
        ids,audit = ClientOrderIdGenerator('d2'),AuditTrail()
        c = context(orders=(old,),ratio='.5')
        first = run_oms_cycle(DesiredOrderSet(S,(bid(98.,6.),)),store,ids,audit,'replace',100,
            capital_budget=funding(c))
        self.assertEqual([x.command.command_type.value for x in first.prepared_commands],['CANCEL'])
        pending = store.get_by_client_id('old')
        c = replace(c,active_orders=(pending,))
        second = run_oms_cycle(DesiredOrderSet(S,(bid(98.,6.),)),store,ids,audit,'flight',110,
            capital_budget=funding(c))
        self.assertEqual(second.prepared_commands,())
        self.assertEqual(ids.next_sequence,1)
        store.update(replace(pending,status=OrderStatus.CANCELLED,cancel_pending=False,updated_at_ms=120))
        c = replace(c,active_orders=())
        third = run_oms_cycle(DesiredOrderSet(S,(bid(98.,6.),)),store,ids,audit,'confirmed',130,
            capital_budget=funding(c))
        self.assertEqual(len(third.prepared_commands),1)
        self.assertLess(third.prepared_commands[0].order.original_quantity,6.)
        self.assertEqual(ids.next_sequence,2)

    def test_existing_breach_blocks_buy_preserves_ask_keep_cancel_ids(self):
        kept=resident('keep',.5,side='ASK',price=101.)
        cancelled=resident('cancel',.5,side='ASK',price=102.)
        oldbid=resident('resident',1.,cancelling=True)
        c=context(base='8',quote='150',fee='0',orders=(kept,cancelled,oldbid))
        store=OrderStore()
        for order in c.active_orders:store.add(order)
        ids,audit=ClientOrderIdGenerator('d2'),AuditTrail()
        desired=DesiredOrderSet(S,(DesiredOrder(S,'ASK',101.,.5),DesiredOrder(S,'ASK',103.,.5),bid(98.,.1)))
        result=run_oms_cycle(desired,store,ids,audit,'breach',100,capital_budget=funding(c))
        self.assertEqual(result.projected_inventory['status'],'NON_PREVENTABLE_RESTING_EXPOSURE')
        self.assertFalse(any(x.order.side=='BID' and x.command.command_type.value=='PLACE' for x in result.prepared_commands))
        self.assertEqual(store.get_by_client_id('keep'),kept)
        self.assertEqual(store.get_by_client_id('resident'),oldbid)
        self.assertTrue(store.get_by_client_id('cancel').cancel_pending)
        self.assertEqual(ids.next_sequence,1)  # ASK replace first cancels; rejected BUY consumes no ID.
        self.assertTrue(any(p.action.action_type.value=='KEEP' for p in result.planned_actions))

    def test_missing_mark_zero_equity_equality_limits_and_invalid_data(self):
        for c,status in ((context(mark=None),'PROJECTED_MARK_UNAVAILABLE'),
                         (context(quote='0'),'PROJECTED_NO_EQUITY'),
                         (context(base='9',quote='100',fee='0'),'OK')):
            state=projected_inventory_state(c)
            self.assertEqual(projected_inventory_status(c,state),status)
            self.assertIsNone(constrain_projected_bid(c,state,bid(),c.quote_quantity)[0])
        for kwargs in ({'mark':'0'},{'mark':'NaN'},{'ratio':'1.1'},{'fee':'-.001'},{'quote':'-1'}):
            with self.assertRaises(ValueError):context(**kwargs)
        with self.assertRaises(ValueError):context(orders=(resident(),resident()))
        c=context(orders=(resident(quantity=11.),))
        with self.assertRaises(ValueError):projected_inventory_state(c)
        c=context(ratio='0')
        self.assertIsNone(constrain_projected_bid(c,projected_inventory_state(c),bid(),D(1000))[0])
        c=context(notional='0')
        self.assertIsNone(constrain_projected_bid(c,projected_inventory_state(c),bid(),D(1000))[0])

    def test_capital_snapshot_mismatch_refused_before_id_or_audit(self):
        c=context();ids,audit=ClientOrderIdGenerator('d2'),AuditTrail();store=OrderStore()
        for bad in (replace(funding(c),quote_quantity=D('999')),replace(funding(c),maker_fee_rate=D(0))):
            with self.assertRaises(ValueError):
                run_oms_cycle(DesiredOrderSet(S,(bid(),)),store,ids,audit,'bad',100,
                              capital_budget=bad)
        self.assertEqual(ids.next_sequence,1)
        self.assertEqual(audit.entries(),())
        self.assertEqual(store.active_orders(S),())

    def test_funding_veto_and_cooldown_precede_projected_sizing(self):
        c=context(quote='100',ratio='.1')
        plans=plan(c,[bid(99.,2.)])
        self.assertEqual(plans[0].plan.reason,'insufficient_available_balance')
        c=context()
        plans=plan(c,[bid()],gate=PlaceGate(frozenset({'BID'}),'RISK_TEST'))
        self.assertEqual(plans[0].plan.reason,'risk_veto:RISK_TEST')
        store=OrderStore()
        store.add(OrderState('reject',None,S,'BID',99.,1.,0.,OrderStatus.REJECTED,False,0,100))
        plans=build_oms_plan(DesiredOrderSet(S,(bid(),)),store,now_ms=200,
                            capital_budget=funding(c))
        self.assertEqual(plans[0].plan.reason,'recent_reject_cooldown')

    def test_decimal_context_and_precision_contract(self):
        c=context(ratio='.5')
        reference=constrain_projected_bid(c,projected_inventory_state(c),bid(99.,9.),D('1000'))
        with localcontext() as ctx:
            ctx.prec=5
            self.assertEqual(reference,constrain_projected_bid(c,projected_inventory_state(c),bid(99.,9.),D('1000')))
        tiny=ExecutionConstraints(InstrumentConstraints(.01,0.),1e-16,1e-16)
        c=context(ratio='.5123456789012345',venue=tiny)
        with self.assertRaises(ValueError):
            constrain_projected_bid(c,projected_inventory_state(c),bid(99.,9.),D('1000'))

    def test_default_closed_loop_single_snapshot_strategy_and_risk_caps(self):
        for risk_enabled in (False,True):
            rt=b.runtime();b.seed(rt)
            rt['inventory']=replace(rt['inventory'],max_base_ratio=.2,target_base_ratio=.1)
            kwargs=dict(market_state=b.market(1000),accounting_state=rt['accounting'],processed_fill_ids=frozenset(),
                order_store=rt['store'],fee_schedule=rt['fees'],quote_config=rt['quotes'],
                instrument_constraints=rt['constraints'],execution_constraints=rt['execution'],inventory_config=rt['inventory'],
                id_generator=rt['generator'],audit_trail=rt['audit'],paper_exchange=rt['paper'],latency_config=rt['latency'],
                local_time_guard=rt['guard'],decision_id='default',decision_processed_at_ms=4000,
                feedback_processed_at_ms=4020,target_exchange_ms=1020)
            if risk_enabled:kwargs.update(risk_session=rt['session'],risk_control=ControlInputs(False))
            with patch.object(rt['store'],'active_orders',wraps=rt['store'].active_orders) as read:
                result=run_paper_closed_loop_step(**kwargs)
                # ER05-D3: the Risk path shares one read; the legacy path keeps the
                # frozen 3-argument snapshot call, so the guard tuple is its second
                # (formerly OMS diff) read, verified against the snapshot.
                self.assertEqual(read.call_count,1 if risk_enabled else 2)
            actual=[x.order for x in result.decision_result.oms_result.prepared_commands]
            self.assertTrue(actual)
            self.assertTrue(all(o.side=='BID' for o in actual))
            self.assertEqual(len(result.decision_result.desired_orders.orders),3)
            self.assertLess(sum(o.original_quantity for o in actual),3.)
            self.assertIsNotNone(result.decision_result.oms_result.projected_inventory)
            self.assertTrue(all(x.plan.commands == () or x.plan.commands[0].desired_order.side=='BID'
                                for x in result.decision_result.oms_result.planned_actions))
        # ER05-D3: the default is no longer a parameter; the public entry points have no opt-out.
        self.assertNotIn('projected_inventory_guard',inspect.signature(run_paper_decision_cycle).parameters)
        self.assertNotIn('projected_inventory_guard',inspect.signature(run_paper_closed_loop_step).parameters)

    def test_native_feedback_cancel_race_and_pooled_recycling_reused(self):
        for rt in (b.recycled(),b.cancel_race()):
            self.assertFalse(rt['paper'].failed)
            self.assertEqual(len(rt['fill_ids']),len(set(rt['fill_ids'])))
            self.assertGreaterEqual(rt['accounting'].base_quantity,0)
            self.assertGreaterEqual(rt['accounting'].quote_quantity,0)
            b.check_capital(rt)
        # Original B fixture itself proves causal fill-before-cancel feedback;
        # the new guard is on by default in every reused step.


if __name__=='__main__':
    unittest.main()
