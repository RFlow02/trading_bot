"""L1/L2 verification and journal-based economic diagnostics, research only.

Money uses the existing Accounting codec and exact Fraction helpers. Missing
reference prices or scenario replays are explicitly NOT_EVALUABLE. No market
timestamp is inferred from a local observation, and no sensitivity is fabricated.
"""
import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from fractions import Fraction

from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import DurableJournal, JournalRecord, read_only_journal_uri
from recovery.recovery_files.state_bridge import _history, _restore_state, _state, _compact_mode
from recovery.recovery_files.trial_evidence import read_evidence, verify_trial_evidence
from recovery.recovery_files.execution_evidence import captured_events,native_replay
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS import economics as econ
from research.run_mexc_recovery_shadow import risk_config
from .evidence import verify_manifest, save
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import verify_bundle,sha256_file
from .offline import offline_only

MISMATCH_CLASSES = {'TIMING_SCENARIO','BOOK_BUILDER','FEATURE_AVAILABILITY','MATCHING','UNEXPLAINED'}


def metric(value=None, *, kind='SCENARIO_DEPENDENT', reason=None):
    return dict(classification='NOT_EVALUABLE' if reason else kind,value=value,reason=reason)


def classify_mismatches(items):
    for item in items:
        if set(item) != {'classification','explanation','witness'} or item['classification'] not in MISMATCH_CLASSES:
            raise ValueError('explicit reproduction mismatch classification and witness required')
        if not item['explanation'] or not item['witness']:
            raise ValueError('unsubstantiated mismatch classification')
    return not any(item['classification']=='UNEXPLAINED' for item in items)


def report(run, expected_manifest, *, l3_mismatches=None, reference_dir=None):
    run = Path(run).resolve()
    verify_manifest(run, expected_manifest)
    summary = json.loads((run/'summary.json').read_bytes())
    plan = json.loads((run/'plan.json').read_bytes())
    journals = list(expected_manifest['genesis_records'])
    if len(journals)!=1:
        raise ValueError('one externally manifest-bound journal required')
    path = run/journals[0]
    reference = JournalRecord(**expected_manifest['genesis_records'][journals[0]])
    integrity = verify_trial_evidence(run/'trial_evidence.ndjson',path,frames_path=run/'frames.ndjson',
                                    expected_final_sha256=summary['evidence_final_sha256'])
    result = dict(schema='STARK_FWD_JOURNAL_REPORT_V1',L1=integrity,L2='NOT_EXECUTED',
        L3=dict(status='NOT_EXECUTED' if l3_mismatches is None else 'CLASSIFICATIONS_ONLY',
                mismatches=l3_mismatches, independently_verified_replay=False),
        L4=dict(default='ALL_PRINTS',diagnostic='EXCLUDE_CONSECUTIVE_X0',status='NOT_EXECUTED'),
        valid_for_economics=False,A_operational=summary,
        B_data=dict(frame_manifest='VERIFIED',trade_completeness=metric(reason='public best-effort feed')),
        C_economics={},D_model_uncertainty={})
    if integrity['status']!='QUALIFIED_EVIDENCE':
        result['invalid_reason']='L1_NOT_QUALIFIED'
        return result
    config = risk_config(json.loads(reference.payload_json)['configuration']['risk_config'])
    with closing(sqlite3.connect(read_only_journal_uri(path),uri=True)) as connection:
        records = DurableJournal._read_checked(connection)
    cycles = {row['payload']['cycle_id']:row['payload'] for row in read_evidence(run/'trial_evidence.ndjson') if row['kind']=='CYCLE'}
    starts, raw_fills, seen, verified_cycles = [], [], set(), []
    for index, record in enumerate(records):
        if record.event_type!='RECOVERY_STATE_CHECKPOINT':
            continue
        genesis, history, checkpoints, stage = _history(records[:index+1],reference,config)
        payload = checkpoints[-1][1]
        restored = _restore_state(payload['state'],genesis,history,config,reference.session_id,record.record_id,
                                  payload['covered_sequence'],compact=_compact_mode(payload['version']))
        state = _state(restored.order_store,restored.audit_trail,restored.accounting_state,
                       restored.processed_fill_ids,restored.risk_session,restored.id_generator,restored.local_time_guard)
        cycle = cycles.get(record.correlation_id)
        if cycle is None:
            # Completion can fail AFTER the checkpoint COMMIT. The journal is
            # independently reconstructible, but no completed CYCLE diagnostics
            # exist for it. Keep that distinction explicit, never invent a row
            # or claim exact accounting-evidence coverage of the whole run.
            result['L2']=dict(status='INCOMPLETE_CYCLE_EVIDENCE',checkpoints_with_cycle_evidence=len(verified_cycles),
                checkpoint_without_completed_cycle=record.record_id,replayed_state_sha256=codec.digest(state))
            result['invalid_reason']='CHECKPOINT_WITHOUT_COMPLETED_CYCLE_EVIDENCE'
            return result
        account = state['accounting']
        for name in ('base_quantity','quote_quantity','realized_pnl','fees_paid_quote'):
            if Decimal(cycle['accounting'][name])!=Decimal(account[name]):
                raise ValueError('recorded cycle accounting differs from independently reconstructed checkpoint')
        starts.append(cycle['decision_local_ms'])
        verified_cycles.append((cycle,account))
        for value in history[-1][2]['execution_responses']:
            response = codec.response(value)
            if response.fill_id is None or response.fill_id in seen:
                continue
            seen.add(response.fill_id)
            order = restored.order_store.get_by_client_id(response.client_order_id)
            raw_fills.append((response,order.side))
    result['L2']=dict(status='EXACT',checkpoints=len(verified_cycles))
    if not verified_cycles:
        result['invalid_reason']='NO_COMPLETE_CHECKPOINTS'
        return result
    classified = l3_mismatches is not None and classify_mismatches(l3_mismatches)
    closure_ok = summary.get('closure',{}).get('status')=='CONSISTENT_OBSERVATION'
    duration_ok = (starts[-1]-starts[0]+plan['trial']['cadence_ms']) >= .8*plan['trial']['opening_cycles']*plan['trial']['cadence_ms']
    if not closure_ok or not classified or not duration_ok:
        result['invalid_reason']='DURATION_CLOSURE_OR_L3_NOT_QUALIFIED'
        return result
    # A supplied list (including []) is a review annotation, never proof that
    # the independent L3 replay or the L4 bracket actually ran. Keep numerical
    # diagnostics explicitly unqualified until those artifacts are integrated.
    result['invalid_reason']='L3_REPLAY_AND_L4_NOT_INDEPENDENTLY_QUALIFIED'
    result['numerical_diagnostics']='UNQUALIFIED_JOURNAL_SCENARIO_ONLY'
    initial = genesis['initial_state']['accounting']
    base0,quote0 = econ.F(initial['base_quantity']),econ.F(initial['quote_quantity'])
    if base0:
        result['invalid_reason']='FIFO_INITIAL_LOT_NOT_RECORDED'
        result['valid_for_economics']=False
        return result
    # Unqualified numerical diagnostics begin only after integrity, exact
    # reconstruction, duration, closure and supplied classifications pass.
    # Independent L3/L4 evidence is still required for economic interpretation.
    fills=[]
    rate=econ.F(genesis['configuration']['fee_schedule']['maker_rate'])
    for response,side in raw_fills:
        q,p=econ.F(response.fill_quantity),econ.F(response.fill_price)
        fills.append(dict(fill_id=response.fill_id,side=side,quantity=q,price=p,fee=q*p*rate,
                          time_ms=response.exchange_timestamp_ms,client_order_id=response.client_order_id))
    marks,exposures,ratios=[],[],[]
    before=initial
    for cycle,after in verified_cycles:
        mid=(econ.F(cycle['market_top']['best_bid'])+econ.F(cycle['market_top']['best_ask']))/2
        # The D mark uses the state known BEFORE this cycle's feedback. Using
        # `after` would mark newly observed fills at an earlier decision price.
        exposure=econ.F(before['base_quantity'])*mid
        equity=econ.F(before['quote_quantity'])+exposure
        exposures.append(exposure)
        marks.append(equity)
        ratios.append(exposure/equity if equity else None)
        before=after
    ledger = econ.ledger(base0,quote0,fills)
    if (ledger['base'],ledger['quote']) != (econ.F(account['base_quantity']),econ.F(account['quote_quantity'])):
        raise ValueError('exact fill ledger and native Accounting disagree')
    final_equity=econ.F(account['quote_quantity'])+econ.F(account['base_quantity'])*mid
    pnl = final_equity-quote0
    turnover = sum((f['quantity']*f['price'] for f in fills),econ.F(0))
    trips,lots = econ.fifo_round_trips(fills)
    realized = econ.F(account['realized_pnl'])-econ.F(initial['realized_pnl'])
    c = result['C_economics']
    c.update(pnl=metric(str(pnl)),equity_change=metric(str(pnl)),final_equity=metric(str(final_equity)),realized=metric(str(realized)),
        unrealized=metric(str(pnl-realized)),turnover=metric(str(turnover)),
        pnl_per_turnover_bps=metric(str(pnl/turnover*10000)) if turnover else metric(reason='zero turnover'),
        effective_capital_exposure=metric(dict(max_quote=str(max(exposures)),mean_quote=str(sum(exposures)/len(exposures)))),
        fifo_recycling=metric(dict(trips=len(trips),remaining_lots=len(lots),cycles=econ.recycle_cycles([f['side'] for f in fills]),
                                  quantity=str(sum((t['quantity'] for t in trips),econ.F(0))),
                                  pnl=str(sum((t['pnl'] for t in trips),econ.F(0))),
                                  unfinished_quantity=str(sum((lot['quantity'] for lot in lots),econ.F(0))),
                                  holding_ms=econ.distribution([t['holding_ms'] for t in trips]))),
        bid_ask_notional=metric({s:str(sum((f['quantity']*f['price'] for f in fills if f['side']==s),econ.F(0))) for s in ('BID','ASK')}),
        inventory_distribution=metric(econ.distribution([float(v) for v in ratios if v is not None])),
        inventory_duration=metric(dict(domain='LOCAL_DECISION_CLOCK_MS',nonzero_ms=sum(
            starts[i+1]-starts[i] for i in range(len(starts)-1) if exposures[i]>0))),
        maximum_drawdown=metric(str(econ.max_drawdown([quote0,*marks,final_equity]))))
    # Only explicit, independently verified venue-owned reference series may
    # supply fill-time/future mids. The agent's local top is never relabelled E.
    for name in ('spread_capture','markout_1s','markout_5s','markout_30s'):
        c[name]=metric(reason='verified venue-owned publication series required')
    if reference_dir is not None:
        directory=Path(reference_dir)
        verify_bundle(directory)
        declaration=json.loads((directory/'REFERENCE.json').read_bytes())
        if declaration['original_causal_frames_sha256']!=sha256_file(run/'frames.ndjson'):
            raise ValueError('venue reference belongs to a different original capture')
        series=json.loads((directory/'OWNED_MID_SERIES.json').read_bytes())
        times,mids=series['times'],[Fraction(v) for v in series['mids']]
        if len(times)!=len(mids) or times!=sorted(times):
            raise ValueError('invalid reference series')
        enriched=[(f,econ.markouts(f,times,mids,series['end_ms'])) for f in fills]
        spread=[(float(m['spread_capture']/f['price']*10000),float(f['quantity']*f['price']))
                for f,m in enriched if m['spread_capture'] is not None]
        c['spread_capture']=metric(econ.distribution([v for v,w in spread],[w for v,w in spread]),
            reason=None if spread else 'no reference-covered fills')
        for h in (1,5,30):
            items=[(f['time_ms'],float(m['horizons'][h]['execution']/f['price']*10000),float(f['quantity']*f['price']))
                   for f,m in enriched if m['horizons'][h] is not None]
            c[f'markout_{h}s']=metric(dict(distribution=econ.distribution([v for t,v,w in items],[w for t,v,w in items]),
                block_bootstrap=econ.block_bootstrap_mean(items,300000,2000,20261015),
                covered_fills=len(items),total_fills=len(fills),reference=declaration['reference']),
                reason=None if items else 'no reference-covered fills at this horizon')
    for name in ('fee_stress','timing_sensitivity','matching_sensitivity','x0_sensitivity'):
        c[name]=metric(reason='separate stateful replay required; no static P&L correction')
    compensation=[json.loads(r.payload_json)['compensation_ms'] for r in records
                  if r.event_type=='RECOVERY_CYCLE_STARTED' and 'compensation_ms' in json.loads(r.payload_json)]
    if compensation:
        c['timing_sensitivity']=metric(dict(kind='RECORDED_SIMULATED_COMPENSATION_NOT_ALTERNATIVE_REPLAY',
            min_ms=min(compensation),max_ms=max(compensation),per_cycle_ms=compensation))
    arrivals={o['client_order_id']:o['arrival_at_ms'] for cycle,_ in verified_cycles
              for o in cycle.get('execution_diagnostics',{}).get('orders',[]) if o.get('arrival_at_ms') is not None}
    ages=[f['time_ms']-arrivals[f['client_order_id']] for f in fills if f['client_order_id'] in arrivals]
    if any(age<0 for age in ages):
        raise ValueError('fill precedes recorded simulated arrival')
    c['order_aging']=metric(dict(fill_age_ms=econ.distribution(ages),covered_fills=len(ages),total_fills=len(fills)),
                           reason=None if ages else 'no fills with a recorded arrival')
    c['cancel_replace_gaps']=metric(reason='EXE-01 lifecycle intervals and cause attribution required')
    result['D_model_uncertainty']={name:metric(reason=reason) for name,reason in dict(
        fifo_queue='real queue position is not observed',at_price='retained native diagnostics required',
        trade_through='native trade attribution required',passive_cross='EXE-01 venue reference required',
        impact='our orders never entered the real venue',real_exchange_latency='no real orders',
        fees='public maker fee hypothesis is not account verified').items()}
    result['D_model_uncertainty']['sample_limitations']='One simulated session; fills are dependent, not independent samples.'
    native=native_replay([(r.record_id,r.event_type,json.loads(r.payload_json)) for r in records],
        captured_events(path=run/'frames.ndjson'),plan['owner_inputs']['execution_constraints']['amount_step'],
        symbol=initial['symbol'],evidence_rows=read_evidence(run/'trial_evidence.ndjson'),
        expected_final_sha256=summary['evidence_final_sha256'])
    if native['status']=='FAITHFUL':
        queues=native['queue_at_arrival'] or {}
        result['D_model_uncertainty']['fifo_queue']=metric(dict(
            known=sum(q=='KNOWN' for q in queues.values()),unknown=sum(q=='UNKNOWN' for q in queues.values()),
            real_position='NOT_EVALUABLE'),kind='SIMULATED')
        result['D_model_uncertainty']['at_price']=metric(dict(unmodeled_opportunities=len(native['unmodeled'] or [])),kind='SIMULATED')
    result['D_model_uncertainty']['maker_only_rejects']=metric(sum(
        codec.response(v).reason=='post_only_would_cross' for r in records if r.event_type=='PAPER_FEEDBACK_OBSERVED'
        for v in json.loads(r.payload_json)['execution_responses']),kind='SIMULATED')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True)
    p.add_argument('--manifest',required=True)
    p.add_argument('--l3-classifications',help='Review annotations only; cannot qualify independent L3/L4 reproduction')
    p.add_argument('--reference')
    p.add_argument('--output',required=True)
    a=p.parse_args()
    if Path(a.output).resolve().is_relative_to(Path(a.run).resolve()):
        p.error('economic report must be outside the immutable archive')
    with offline_only():
        value=report(a.run,json.loads(Path(a.manifest).read_bytes()),
            l3_mismatches=None if a.l3_classifications is None else json.loads(Path(a.l3_classifications).read_bytes()),
            reference_dir=a.reference)
    save(a.output,value)


if __name__=='__main__':
    main()
