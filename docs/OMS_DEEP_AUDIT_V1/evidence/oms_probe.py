"""Offline fake venue counterexamples and native lifecycle checks.
Usage: python -B oms_probe.py REPO OUTPUT.json. No network/credentials.
The harness deliberately exercises core APIs outside RecoveryCoordinator: it
does NOT assert that unsupported live continuation is an approved native path.
"""
import sys,json
from pathlib import Path
from dataclasses import asdict
from decimal import Decimal as D
REPO=Path(sys.argv[1]).resolve();sys.path.insert(0,str(REPO))
def deny(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):raise RuntimeError('DIAGNOSTIC_NETWORK_DENIED')
sys.addaudithook(deny)
from oms.oms_files.order_normalizer import DesiredOrder,DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.oms_engine import run_oms_cycle,build_oms_plan
from oms.oms_files.execution_response import ExecutionResponse as R,ExecutionResponseType as RT
from oms.oms_files.execution_response_handler import apply_execution_response
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget
from accounting.accounting_files.balance_engine import calculate_total_reservations
from accounting.accounting_files.accounting_models import FeeSchedule

S='TEST/USDC';want=DesiredOrderSet(S,(DesiredOrder(S,'BID',100.,1.),))
empty=DesiredOrderSet(S,()); fee=FeeSchedule(D('0'),D('0'))
class FakeVenue:
    """Exact dictionary authoritative state; duplicate same-ID same-terms retry
    is idempotent, conflicting reuse rejected. Outbound calls never leave RAM.
    Each new instance is a distinct simulated account, not a real venue model.
    """
    def __init__(self):self.orders={};self.next_oid=1;self.trace=[]
    def place(self,prepared,mode='ack'):
        order=prepared.order;key=order.client_order_id
        if mode=='before_send':self.trace.append('disconnect_before_send');raise TimeoutError(mode)
        terms=(order.side,order.price,order.original_quantity)
        if key in self.orders:
            assert self.orders[key]['terms']==terms,'conflicting client ID reuse'
        else:
            self.orders[key]=dict(oid=str(self.next_oid),terms=terms,status='OPEN',filled=0.)
            self.next_oid+=1
        self.trace.append(dict(remote_accepted=key,mode=mode))
        if mode=='lost_ack':raise TimeoutError(mode)
        return self.orders[key]['oid']
    def cancel(self,key,mode='ack'):
        self.orders[key]['status']='CANCELLED';self.trace.append(dict(remote_cancelled=key,mode=mode))
        if mode=='lost_ack':raise TimeoutError(mode)
    def snapshot(self):return {k:dict(v) for k,v in self.orders.items()}
class Native:
    def __init__(self,prefix='audit'):
        self.store=OrderStore();self.ids=ClientOrderIdGenerator(prefix);self.audit=AuditTrail();self.fills=frozenset();self.t=0
    def cycle(self,d=want):
        self.t+=10
        return run_oms_cycle(d,self.store,self.ids,self.audit,'d'+str(self.t),self.t,
            PreTradeCapitalBudget(S,D('10'),D('1000'),D('0')))
    def response(self,kind,cid,oid=None,**kw):
        self.t+=1
        r=R(response_type=kind,client_order_id=cid,exchange_order_id=oid,
            processed_at_ms=self.t,exchange_timestamp_ms=1,**kw)
        result=apply_execution_response(r,self.store,self.fills);self.fills=result.processed_fill_ids;return result
    def states(self):return [asdict(o) for o in self.store.orders_by_client_id.values()]
    def reserved(self):return [str(x) for x in calculate_total_reservations(self.store.active_orders(S),fee)]
def outcome(fn):
    try:return dict(outcome='RETURN',value=fn())
    except Exception as e:return dict(outcome='RAISE',type=type(e).__name__,message=str(e))
result={}
for mode in ('before_send','lost_ack'):
    n=Native();v=FakeVenue();p=n.cycle().prepared_commands[0];err=outcome(lambda:v.place(p,mode))
    same=n.cycle();cancel=n.cycle(empty)
    result[mode]=dict(send=err,remote=v.snapshot(),states=n.states(),reservation=n.reserved(),
      repeat_prepared=len(same.prepared_commands),cancel_prepared=len(cancel.prepared_commands),
      cancel_reasons=[a.plan.reason for a in cancel.planned_actions],trace=v.trace)

n=Native();v=FakeVenue();p=n.cycle().prepared_commands[0];oid=v.place(p)
n.response(RT.ORDER_ACCEPTED,p.order.client_order_id,oid)
c=n.cycle(empty).prepared_commands[0]
outcome(lambda:v.cancel(c.order.client_order_id,'lost_ack'))
polls=[len(n.cycle(empty).prepared_commands) for _ in range(10)]
result['cancel_ack_lost']=dict(remote=v.snapshot(),states=n.states(),reservation=n.reserved(),poll_commands=polls)

n=Native();p=n.cycle().prepared_commands[0];cid=p.order.client_order_id
fill=dict(fill_id='f1',fill_quantity=.25,fill_price=100.)
a=n.response(RT.FILL_RECEIVED,cid,'1',**fill)
late=n.response(RT.ORDER_ACCEPTED,cid,'1')
dup=n.response(RT.FILL_RECEIVED,cid,'1',**fill)
changed=n.response(RT.FILL_RECEIVED,cid,'1',fill_id='f1',fill_quantity=.5,fill_price=90.)
result['fill_before_ack_and_duplicate']=dict(states=n.states(),new_fill=a.applied_fill is not None,
 late_ack_status=late.order.status,duplicate_applied=dup.applied_fill is not None,
 conflicting_same_id_applied=changed.applied_fill is not None,reservation=n.reserved(),
 scope='Core handler only; durable compatible-fill registry is separately tested by native suite')

n=Native();p=n.cycle().prepared_commands[0];cid=p.order.client_order_id
n.response(RT.ORDER_REJECTED,cid)
result['duplicate_reject']=outcome(lambda:asdict(n.response(RT.ORDER_REJECTED,cid)))

n=Native();p=n.cycle().prepared_commands[0];cid=p.order.client_order_id
n.response(RT.ORDER_ACCEPTED,cid,'1');n.cycle(empty)
n.response(RT.CANCEL_REJECTED,cid,'1');n.cycle(empty)
before=n.store.get_by_client_id(cid).cancel_pending
n.response(RT.CANCEL_REJECTED,cid,'1') # replay of first response, delivered at later local time
after=n.store.get_by_client_id(cid).cancel_pending
again=n.cycle(empty)
result['stale_cancel_rejection']=dict(second_attempt_before=before,after_old_duplicate=after,
 redundant_cancel_prepared=len(again.prepared_commands),states=n.states(),
 explanation='ExecutionResponse has no cancel-attempt identity; two identical payloads are indistinguishable')

for ordering in ('fill_then_cancel_ack','cancel_ack_then_fill'):
    n=Native();p=n.cycle().prepared_commands[0];cid=p.order.client_order_id
    n.response(RT.ORDER_ACCEPTED,cid,'1');n.cycle(empty)
    def fill():return n.response(RT.FILL_RECEIVED,cid,'1',fill_id='f1',fill_quantity=.4,fill_price=100.)
    if ordering=='fill_then_cancel_ack':fill();n.response(RT.CANCEL_CONFIRMED,cid,'1')
    else:n.response(RT.CANCEL_CONFIRMED,cid,'1');fill()
    result[ordering]=dict(states=n.states(),reservation=n.reserved(),processed_fills=sorted(n.fills))

n=Native('session1');v=FakeVenue();p=n.cycle().prepared_commands[0];outcome(lambda:v.place(p,'lost_ack'))
restart=Native('session2');p2=restart.cycle().prepared_commands[0];v.place(p2)
result['unsafe_empty_core_restart_counterexample']=dict(remote=v.snapshot(),count=len(v.orders),
 scope='Unsupported reconstructed empty store; native RecoveryCoordinator deliberately does NOT authorize this restart')
foreign=Native('foreign');p3=foreign.cycle().prepared_commands[0];v.place(p3)
result['external_activity_inconsistent_snapshot']=dict(local_known=list(restart.store.orders_by_client_id),
 authoritative=v.snapshot(),snapshot_omitting_foreign={p2.order.client_order_id:v.snapshot()[p2.order.client_order_id]},
 scope='Fake venue exposes completeness requirement; no STARK live reconciler exists to certify either snapshot')
result['unknown_remote_event']=outcome(lambda:restart.response(RT.ORDER_ACCEPTED,'foreign-00000001','3'))

# Partial preparation fault: native audit append raises after first store mutation.
class FailingAudit(AuditTrail):
    def append(self,entry):
        if entry.event_type.value=='COMMAND_PREPARED':raise OSError('injected audit write failure')
        return super().append(entry)
n=Native();n.audit=FailingAudit()
result['partial_prepare_failure']=dict(error=outcome(n.cycle),states=n.states(),next_sequence=n.ids.next_sequence,
 scope='Low-level OMS has no rollback; integrated Paper entry fail-stops on preparation exceptions')

assert all(result[k]['repeat_prepared']==result[k]['cancel_prepared']==0 for k in ('before_send','lost_ack'))
assert all(list(map(D,result[k]['reservation']))==[D('0'),D('100')] for k in ('before_send','lost_ack','cancel_ack_lost'))
assert result['cancel_ack_lost']['poll_commands']==[0]*10
assert result['fill_before_ack_and_duplicate']['duplicate_applied'] is False
assert result['duplicate_reject']['outcome']=='RAISE'
assert result['stale_cancel_rejection']['after_old_duplicate'] is False
assert result['stale_cancel_rejection']['redundant_cancel_prepared']==1
assert result['fill_then_cancel_ack']['states'][0]['filled_quantity']==.4
assert result['cancel_ack_then_fill']['states'][0]['status']=='CANCELLED'
assert result['unsafe_empty_core_restart_counterexample']['count']==2
assert result['unknown_remote_event']['outcome']=='RAISE'
assert len(result['partial_prepare_failure']['states'])==1
result['assertions']='PASSED: expected counterexamples and safety properties reproduced'

Path(sys.argv[2]).write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({k:(v.get('outcome',v.get('scope','RECORDED')) if isinstance(v,dict) else v) for k,v in result.items()},indent=2))
