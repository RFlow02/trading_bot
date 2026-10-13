"""Exact read-only measurements of ACTUALLY accepted batches; no shadow guard."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path

from research.ER05_C_ETH_STATEFUL_REPLAY import replay
from research.ER05_C_ETH_STATEFUL_REPLAY.render import render
from research.ER05_C_ETH_STATEFUL_REPLAY.summarize import summarize
from research.ER05_D1_ZERO_FEE_PROJECTED_RISK.compare_fees import compare, first_divergence
from research.ER05_D1_ZERO_FEE_PROJECTED_RISK.projected_risk import Bid, fr, project

HERE=Path(__file__).resolve().parent


def projected_trace(trace):
    fee=fr(trace['header']['params']['fees']['maker_rate'])
    base=fr(trace['header']['params']['capital']['base'])
    quote=fr(trace['header']['params']['capital']['quote'])
    active=[]; rows=[]; counts=Counter(); quantities=Counter()
    for cycle in trace['cycles']:
        if 'accounting' not in cycle:continue
        mark=(fr(cycle['market']['best_bid'])+fr(cycle['market']['best_ask']))/2
        cancel_ids={x[1] for x in cycle['commands'] if x[0]=='CANCEL'}
        resting=[Bid(fr(o[2]),fr(o[3])-fr(o[4]),o[6],o[0] in cancel_ids) for o in active if o[1]=='BID']
        new=[Bid(fr(x[3]),fr(x[4])) for x in cycle['commands'] if x[0]=='PLACE' and x[2]=='BID']
        current,resident,batch=(project(base,quote,mark,fee,bids) for bids in ([],resting,resting+new))
        preventable=resident['ratio'] is not None and resident['ratio']<=F('.9') and resident['notional']<=900
        within=batch['ratio'] is not None and batch['ratio']<=F('.9') and batch['notional']<=900
        report=cycle.get('projected_inventory')
        if report is not None:
            for key in ('base','quote','notional','ratio'):
                assert F(report['resident'][key])==resident[key],(cycle['cycle'],'resident',key)
                assert F(report['admitted'][key])==batch[key],(cycle['cycle'],'batch',key)
        desired={x[1]:fr(x[2]) for x in cycle['desired'] if x[0]=='BID'}
        accepted={x[3]:fr(x[4]) for x in cycle['commands'] if x[0]=='PLACE' and x[2]=='BID'}
        admissions=[]
        reasons={a['price']:a['reason'] for a in (report or {}).get('bids',[])}
        for action,side,price,_ in cycle['planned']:
            if action!='PLACE' or side!='BID':continue
            proposed=desired[price]; actual=accepted.get(price,F(0))
            kind='DROP' if not actual else 'ACCEPT' if actual==proposed else 'TRIM'
            reason=reasons.get(price)
            admissions.append(dict(price=price,proposed=str(proposed),accepted=str(actual),action=kind,reason=reason))
            counts[kind]+=1
            quantities['proposed']+=proposed; quantities['accepted']+=actual
            quantities['removed']+=proposed-actual
        after=cycle['accounting']
        reserved_base=sum((fr(o[3])-fr(o[4]) for o in active if o[1]=='ASK'),F(0))
        rows.append(dict(cycle=cycle['cycle'],mark=str(mark),
            current={k:None if v is None else str(v) for k,v in current.items()},
            resident={k:None if v is None else str(v) for k,v in resident.items()},
            accepted_batch={k:None if v is None else str(v) for k,v in batch.items()},
            preventable=preventable,accepted_within_limits=within,
            flag=(report or {}).get('status','OK'),new_bid_quantity=str(sum((x.quantity for x in new),F(0))),
            resident_bid_quantity=str(sum((x.quantity for x in resting),F(0))),
            cancel_pending=sum(x.cancel_pending for x in resting),cancelling_now=sum(x.cancelling_now for x in resting),
            cash_before=str(quote),available_quote_before=str(resident['quote']),reserved_base_before=str(reserved_base),
            actual_available_quote_after=cycle['capital']['available_quote'],
            actual_available_base_after=cycle['capital']['available_base'],
            active_orders_after=len(cycle['active_orders']),cancel_pending_after=sum(o[6] for o in cycle['active_orders']),
            admissions=admissions,guard_report=report,
            balances_after=after,fills=[r for r in cycle['responses'] if r.get('fill_id')]))
        assert batch['quote']>=0
        if trace['header'].get('projected_inventory_guard'):
            assert (within if preventable else not new),(cycle['cycle'],resident,batch)
        base,quote=fr(after['base']),fr(after['quote']); active=cycle['active_orders']
    return dict(rows=rows,bid_counts=dict(counts),bid_quantities={k:str(v) for k,v in quantities.items()},
        interventions=[r['cycle'] for r in rows if any(a['action']!='ACCEPT' and a['reason'] and
            (a['reason'].startswith('projected_') or a['reason']=='NON_PREVENTABLE_RESTING_EXPOSURE') for a in r['admissions'])],
        non_preventable_cycles=[r['cycle'] for r in rows if not r['preventable']],
        preventable_batch_violations=[r['cycle'] for r in rows if r['preventable'] and not r['accepted_within_limits']],
        new_bids_on_non_preventable_cycles=[r['cycle'] for r in rows if not r['preventable'] and F(r['new_bid_quantity'])],
        maximum_R0=float(max(F(r['current']['ratio']) for r in rows)),
        maximum_R1=float(max(F(r['resident']['ratio']) for r in rows)),
        maximum_R2=float(max(F(r['accepted_batch']['ratio']) for r in rows)),
        maximum_N2=float(max(F(r['accepted_batch']['notional']) for r in rows)),
        maximum_active_orders=max(r['active_orders_after'] for r in rows),
        maximum_cancel_pending=max(r['cancel_pending_after'] for r in rows))


def qualify(baseline,guarded):
    # Reuse money/sequence measurements; relabel inherited fee-comparison keys.
    money=compare(baseline,guarded)
    original=projected_trace(baseline); actual=projected_trace(guarded)
    return dict(maker_fee=guarded['header']['params']['fees']['maker_rate'],
        baseline=money['maker_fee_0_001'],guarded=money['maker_fee_0'],
        first_divergence={key:dict(cycle=value['cycle'],t_session_s=value['t_session_s'],
            baseline=value['fee'],guarded=value['zero_fee']) if value else None
            for key,value in money['first_divergence'].items()},
        first_accounting_divergence=next((a['cycle'] for a,b in zip(baseline['cycles'],guarded['cycles'])
                                          if a.get('accounting')!=b.get('accounting')),None),
        projection_baseline={k:v for k,v in original.items() if k!='rows'},
        projection_guarded={k:v for k,v in actual.items() if k!='rows'},
        oracle=guarded['final']['oracle'],unique_fill_ids=guarded['final']['fill_ids_unique'],
        stop=guarded['stop'],cycles=len(guarded['cycles']),
        summaries=dict(baseline=summarize(baseline),guarded=summarize(guarded))),actual


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    parser.add_argument('--maker-fee',required=True,choices=['0.001','0'])
    args=parser.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    historical=HERE.parent/('ER05_C_ETH_STATEFUL_REPLAY/results/TRACE.json' if args.maker_fee=='0.001'
                           else 'ER05_D1_ZERO_FEE_PROJECTED_RISK/results/TRACE_ZERO_FEE.json')
    archived=json.loads(historical.read_text(encoding='utf-8'))
    baseline=replay.run(fees=dict(maker_rate=args.maker_fee,taker_rate='0.002'),projected_inventory_guard=False)
    baseline_exact=replay.canonical(baseline)==replay.canonical(archived)
    assert baseline_exact,'Historical unguarded baseline changed'
    guarded=replay.run(fees=dict(maker_rate=args.maker_fee,taker_rate='0.002'),projected_inventory_guard=True)
    assert guarded['stop'] is None and guarded['final'] is not None
    result,projection=qualify(baseline,guarded)
    result['baseline_reproduced']=baseline_exact
    result['baseline_canonical_sha256']=hashlib.sha256(replay.canonical(baseline).encode()).hexdigest()
    result['guarded_canonical_sha256']=hashlib.sha256(replay.canonical(guarded).encode()).hexdigest()
    for name,value in (('TRACE.json',replay.canonical(guarded)),('TRACE.md',render(guarded)),
                       ('COMPARISON.json',json.dumps(result,sort_keys=True,indent=1)+'\n'),
                       ('PROJECTED_TRACE.json',json.dumps(projection,sort_keys=True,indent=1)+'\n')):
        (out/name).write_text(value,encoding='utf-8',newline='\n')
    print(json.dumps({k:result[k] for k in ('cycles','stop','baseline_reproduced','guarded_canonical_sha256','first_divergence','projection_guarded')}))


if __name__=='__main__':main()
