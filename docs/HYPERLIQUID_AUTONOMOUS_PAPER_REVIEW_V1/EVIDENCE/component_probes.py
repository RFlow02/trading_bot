import sys,tempfile,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path.cwd()))
from orchestration.orchestration_tests.hyperliquid_fixture import header,frames
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from accounting.accounting_files.accounting_models import AccountingState
from accounting.accounting_files.hyperliquid_accounting import apply_received_token_fill
from common.quantities import add_quantities as add
from orchestration.portfolio import reconcile
from dataclasses import asdict
out={}
with tempfile.TemporaryDirectory() as d:
    h=header();h['config']['policy']='H1';cap=HyperliquidRecording(Path(d)/'cap',header=h)
    c=HyperliquidCampaign(Path(d)/'run',h,cap)
    try:
        for f in frames(16):c.process(f)
        s=c.sessions['@107'];order=next(o for o in s.store.orders_by_client_id.values() if o.side=='BID' and o.exchange_order_id)
        level=s.h1_order_owners[order.client_order_id][0];prior=s._h1_exact.get(level,(D(0),D(0)))[0]
        s.h1_levels[(order.side,order.price)]=(999,)
        fill=NS(price=order.price,quantity=.01,exchange_timestamp_ms=f['data']['time'],
                exchange_order_id=order.exchange_order_id,fill_id='component-test-late-fill')
        s._reconcile_fill(NS(order=order,applied_fill=fill),s.accounting)
        assert s._h1_exact[level][0]==add(prior,D('.009996')) and 999 not in s._h1_exact
        out['h1_immutable_ownership']='PASS; direct feedback-hook component injection, not a full OMS execution'
    finally:c.close_resources();cap.close(False,'COMPONENT_DIAGNOSTIC_NOT_PUBLIC_DATA')
i=s.instrument;state=AccountingState(i.coin,D(0),D(100000),None,D(0),D(0));initial=asdict(state);basis=D(0)
for tick in range(500):
    for side,px,sz,fee,token in [('BUY','99','.3','.00012',i.base),('SELL','101','.1','.00404',i.quote)]:
        fill=NS(coin=i.coin,side=side,price=D(px),size=D(sz),fee=D(fee),fee_token=token)
        state,basis=apply_received_token_fill(state,fill,i,cost_basis=basis)
        residual=add(add(add(state.quote_quantity,-D(100000)),basis),state.realized_pnl.copy_negate())
        assert residual==0,(tick,residual)
with localcontext() as ctx:
    ctx.prec=128;proof=reconcile(initial,asdict(state))
assert proof['status']=='RECONCILED',proof
out['1000_partial_token_fills']=dict(status='PASS',exact_cost_pool_residual='0',native_invariant=proof['status'])
print(json.dumps(out,indent=2))
