"""Native finite E3B-4 owner workloads; constructed events are NOT market evidence.

Run each workload in a separate process. Wall time includes diagnostics and the
original risk, journal and reconciliation paths. No clock deadlines are claimed
for this untimed audit; measured budget exceedances are reported independently.
"""
import argparse
from collections import Counter
from dataclasses import replace
from decimal import Decimal
import gc
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

from accounting.accounting_files.accounting_models import FeeSchedule
from integration.integration_files.risk_session_state import start_risk_session
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, TopOfBookUpdate, PlaceArrivalPolicy
from quote_engine.quote_files.quote_engine import QuoteConfig
from quote_engine.quote_files.inventory import InventoryConfig
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.supervised_trial import SupervisedTrial
from recovery.recovery_files.state_bridge import _state, restore_owners
from recovery.recovery_tests.test_supervised_session import initialize, private_session, market_at
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import memory, quantiles
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from risk.risk_files.risk_models import ControlInputs

PROFILES = ('cancel_replace', 'maker_reject', 'partial_fills', 'full_fills',
            'fill_cancel_race', 'pending_orders', 'risk_rejection', 'combined', 'diagnostics')


def run(out, profile, cycles):
    out = Path(out).resolve()
    if out.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError('raw evidence must be outside repository')
    out.mkdir(parents=True, exist_ok=False)
    raw = (Path(__file__).parents[1]/'ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json').read_bytes()
    frozen = json.loads(raw)
    policy = frozen['policy']
    owner = RecoveryCoordinator()
    market = replace(market_at(1000), symbol='ETH/USDT')
    from integration.integration_tests.test_risk_paper_closed_loop import runtime
    account = replace(runtime()['accounting_state'], symbol='ETH/USDT', base_quantity=Decimal('0'),
                      quote_quantity=Decimal('1000'), average_cost=None)
    risk = start_risk_session(account, market, risk_config(), runtime()['risk_session'].latch)
    initial = initialize(owner, out/'domain', market_state=market, accounting_state=account,
        risk_session=risk, quote_config=QuoteConfig(**policy['quote']), inventory_config=InventoryConfig(**policy['inventory']),
        fee_schedule=FeeSchedule(Decimal('0'), Decimal('.002')), latency_config=PaperLatencyConfig(150,150,150,200),
        place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED,
        incremental_recovery=True, checkpoint_version=3)
    session = private_session(owner)
    diagnostic = SupervisedTrial.__new__(SupervisedTrial)
    diagnostic.owner, diagnostic.unmodeled_seen, diagnostic.capture_first_sequence = owner, 0, None
    diagnostic.order_status, diagnostic.latency = {}, PaperLatencyConfig(150,150,150,200)
    diagnostic.adapter = SimpleNamespace(constraints=SimpleNamespace(amount_step=.1))
    rows, counts, reasons, gc_rows = [], Counter(), Counter(), []
    gc_start = None
    def callback(phase, info):
        nonlocal gc_start
        if phase == 'start': gc_start = time.perf_counter_ns()
        elif gc_start is not None:
            gc_rows.append(dict(cycle=len(rows), generation=info['generation'], ms=(time.perf_counter_ns()-gc_start)/1e6))
    gc.callbacks.append(callback)
    wall, cpu = time.perf_counter(), time.process_time()
    error = None
    try:
        for index in range(cycles):
            if owner.state is not RecoveryState.RUNNING: break
            now = session.paper.current_time_ms
            shift = .20 if index%4 >= 2 and profile!='pending_orders' else 0.
            market = replace(market_at(now), symbol='ETH/USDT', best_bid=99.95+shift, best_ask=100.05+shift)
            events = []
            target = now + (50 if profile=='pending_orders' else 1000)
            if index:
                reject = profile=='maker_reject' or (profile=='combined' and index%11==0)
                events.append(TopOfBookUpdate('ETH/USDT', 98.95 if reject else market.best_bid,
                                             99. if reject else market.best_ask, now+1))
                if profile in ('partial_fills','full_fills','fill_cancel_race','combined'):
                    quantity = .1 if profile=='partial_fills' or (profile in ('combined','fill_cancel_race') and index%2) else 10.
                    events += [AggressiveTradeEvent('ETH/USDT','SELL',99.,quantity,now+175,f's-{index}'),
                               AggressiveTradeEvent('ETH/USDT','BUY',101.,quantity,now+180,f'b-{index}')]
            t, c = time.perf_counter_ns(), time.process_time()
            try:
                # Timed FWD performs this observation natively before each D.
                # Untimed owner.run_cycle does not; observing here also lets
                # bounded v3 settle/retire terminal orders legitimately.
                health=session._reconciliation_health()
                result = owner.run_cycle(market_state=market, risk_control=ControlInputs(profile=='risk_rejection' and index==10),
                    decision_processed_at_ms=now, feedback_processed_at_ms=target, target_exchange_ms=target,
                    market_events=tuple(events))
            except Exception as exc:
                error = dict(type=type(exc).__name__, message=str(exc), cycle=index)
                break
            owner_ms = (time.perf_counter_ns()-t)/1e6
            d = time.perf_counter_ns()
            SupervisedTrial._collect_diagnostics(diagnostic, (), SimpleNamespace(deferred_events=()))
            diag_ms = (time.perf_counter_ns()-d)/1e6
            risk_decision = result.decision_result.risk_result.risk_decision
            reasons.update(risk_decision.reason_codes)
            counts['RISK_'+risk_decision.action.name] += 1
            counts.update(p.command.command_type.value for p in result.decision_result.oms_result.prepared_commands)
            for response in result.feedback_result.remapped_responses:
                counts[response.response_type.value] += 1
                if response.reason: counts['reason:'+response.reason] += 1
                if response.fill_id:
                    order=session.store.get_by_client_id(response.client_order_id)
                    counts['partial' if order.filled_quantity<order.original_quantity else 'full'] += 1
            rss, peak = memory()
            rows.append(dict(cycle=index, owner_ms=owner_ms, diagnostic_ms=diag_ms,
                loop_ms=(time.perf_counter_ns()-t)/1e6, cpu_ms=(time.process_time()-c)*1000,
                rss_mib=rss/2**20, peak_rss_mib=peak/2**20, orders=len(session.store.orders_by_client_id),
                reconciliation=health.cause,working_set=len(session.journal._verified_prefix.state.working),
                fills=len(session.fills), rejects=len(session.store.rejected_since('ETH/USDT',0))))
        replay_start = time.perf_counter_ns()
        replay_equal = None
        if session.completed_cycles and error is None:
            restored = restore_owners(initial.journal_path, risk_config(), verified_genesis=session.genesis)
            replay_equal = _state(**dict(store=restored.order_store, audit=restored.audit_trail,
                accounting=restored.accounting_state, fills=restored.processed_fill_ids, risk_session=restored.risk_session,
                generator=restored.id_generator, guard=restored.local_time_guard)) == _state(session.store,session.audit,
                session.accounting,session.fills,session.risk,session.ids,session.guard)
        replay_ms = (time.perf_counter_ns()-replay_start)/1e6
    finally:
        h=time.perf_counter_ns()
        halt_error=None
        if owner.state is RecoveryState.RUNNING:
            try: owner.halt()
            except Exception as exc: halt_error=str(exc)
        halt_ms=(time.perf_counter_ns()-h)/1e6
        snapshot=owner.session_snapshot
        session._close()
        gc.callbacks.remove(callback)
    windows=[]
    for first in range(0,len(rows),100):
        part=rows[first:first+100]
        windows.append(dict(first=first,last=part[-1]['cycle'],loop_ms=quantiles([r['loop_ms'] for r in part]),
            diagnostic_ms=quantiles([r['diagnostic_ms'] for r in part]),rss_mib=part[-1]['rss_mib'],orders=part[-1]['orders']))
    result=dict(profile=profile, requested=cycles, completed=session.completed_cycles, error=error,
        frozen_policy_sha256=hashlib.sha256(raw).hexdigest(), workload='CONSTRUCTED_OFFLINE_E3B4_NOT_MARKET_EVIDENCE',
        counts=dict(counts), risk_reasons=dict(reasons), replay_equal=replay_equal, replay_ms=replay_ms,
        halt_ms=halt_ms, halt_error=halt_error, quarantine=snapshot.quarantine_reason,
        wall_s=time.perf_counter()-wall,cpu_s=time.process_time()-cpu,peak_rss_mib=memory()[1]/2**20,
        loop_ms=quantiles([r['loop_ms'] for r in rows]) if rows else None,
        budget_exceedances={str(b):[r['cycle'] for r in rows if r['loop_ms']>b] for b in (65,120,250)},
        rows=rows,windows=windows,gc=gc_rows, timed_deadlines='NOT_EVALUATED_UNTIMED',
        settings=dict(checkpoint_version=3, incremental_recovery=True, reconciliation_observed_each_cycle=True,
                      opening_cadence_ms=1000,
                      synthetic_trade_prices=[99.,101.],synthetic_reject_top=[98.95,99.],
                      pending_workload_step_ms=50 if profile=='pending_orders' else None))
    (out/'RESULT.json').write_text(json.dumps(result,indent=1,sort_keys=True)+'\n',encoding='utf-8')
    return {k:v for k,v in result.items() if k not in ('rows','windows','gc')}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True)
    p.add_argument('--profile',choices=PROFILES,required=True)
    p.add_argument('--cycles',type=int,required=True)
    a=p.parse_args()
    with offline_only(): print(json.dumps(run(a.output,a.profile,a.cycles)))


if __name__=='__main__': main()
