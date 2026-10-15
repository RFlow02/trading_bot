"""ER05-SIM-02 closed-loop replay with the corrected venue stream (ADDENDUM-01).

Same composition as the E3B-4 runner (cmd_run): same protocol, catalog, agent, scenario,
policy, fees, Risk, OMS and Paper. The ONLY difference is the venue stream: consecutive-X0
prints are excluded (book alignment delta 0). Outputs SUMMARY/ORDERS/TRACE like E3B-4.

    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.closed_loop --protocol P --input D --catalog C \
        --scenario PRIMARY --symbol ETH/USDT --output RUN_DIR
"""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from risk.risk_files.risk_models import ControlInputs, RiskAction
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import owner_constraints, risk_config
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.driver import CausalPaperDriver, NS, encode
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import NativeAgent
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.qualify import offline_only
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import StreamingTrace, load_protocol, save, scenario_of, session_bounds
from research.ER05_SIM02_BOOK_ALIGNMENT.align import aligned_catalog_events

VENUE_STREAM = 'EXCLUDE_CONSECUTIVE_X0 (ER05-SIM02 ADDENDUM-01), book alignment delta 0'


def closed_run(protocol_path, dataset, catalog_dir, scenario_name, symbol, output):
    data, protocol_sha = load_protocol(protocol_path)
    run = data['runs'][scenario_name]
    if symbol not in data['cohort']:
        raise ValueError('symbol outside the frozen cohort')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    catalog_dir = Path(catalog_dir).resolve()
    catalog = json.loads((catalog_dir / 'CATALOG.json').read_text(encoding='utf-8'))
    if catalog['protocol_sha256'] != protocol_sha:
        raise ValueError('catalog built under a different protocol')
    scenario = scenario_of(data, scenario_name)
    first, last, drain = session_bounds(data, run['timing'])
    with offline_only():
        source = NativeSource(Path(dataset).resolve())
        if source.provenance['manifest_sha256'] != data['input_manifest_sha256']:
            raise ValueError('protocol/input manifest binding mismatch')
        _, constraints = owner_constraints(source.universe.markets[symbol])
        lineage = tuple(catalog['lineages'][symbol])
        end_exchange_ms = scenario.clock.at(drain, decision_local_ns=drain)[0] // NS
        events = aligned_catalog_events(catalog_dir / 'venue.sqlite', symbol, end_exchange_ms=end_exchange_ms,
                                        delta_ms=0, exclude_consecutive_x0=True)
        agent = NativeAgent(source, symbol, scenario, output)
        fees = FeeSchedule(Decimal(data['fee_scenarios'][run['fees']]['maker_rate']),
                           Decimal(data['fee_scenarios'][run['fees']]['taker_rate']))
        policy = data['policy']
        initial = AccountingState(symbol, Decimal(policy['capital']['base']), Decimal(policy['capital']['quote']),
                                  None, Decimal(0), Decimal(0))
        session_id = 'SIM02X0-' + hashlib.sha256(f'{scenario_name}:{symbol}'.encode()).hexdigest()[:12]
        driver = CausalPaperDriver(source.universe, symbol, lineage, scenario, events,
            execution_constraints=constraints, quote_config=QuoteConfig(**policy['quote']),
            inventory_config=InventoryConfig(**policy['inventory']), fee_schedule=fees,
            initial_accounting=initial, risk_config=risk_config(), execution_session_id=session_id)
        trace = driver.trace = StreamingTrace(output / 'TRACE.jsonl.gz')
        risk = Counter()
        status, failure = 'PASS', None
        try:
            cutoff = first
            while cutoff < last:
                view = agent.at(cutoff)
                if view is None:
                    driver.advance(cutoff)
                else:
                    decision = driver.decide(cutoff, view)
                    risk[RiskAction(decision.risk_result.risk_decision.action).name] += 1
                cutoff += data['session']['cadence_ms'] * NS
            view = agent.at(last)
            if view is not None:
                decision = driver.decide(last, view, control=ControlInputs(True))
                risk[RiskAction(decision.risk_result.risk_decision.action).name] += 1
            else:
                driver.advance(last)
            driver.advance(drain)
        except BaseException as error:
            status, failure = getattr(error, 'status', 'FAIL'), str(error)
            save(output / 'PARTIAL_FAILURE.json', dict(status=status, error=failure,
                 evidence={k: v for k, v in driver.failure_evidence().items() if k != 'trace'}))
            raise
        finally:
            trace_sha = trace.close()
            agent.close()
            events.close()
        _, oracle = driver.check_accounting()
        result = dict(status=status, failure=failure, protocol_sha256=protocol_sha, scenario=scenario_name, venue_stream=VENUE_STREAM,
            run=run, symbol=symbol, lineage=list(lineage), counts=driver.counts, trace_counts=dict(trace.counts),
            trace_sha256=trace_sha, accounting=encode(driver.accounting), oracle=encode(oracle),
            initial_accounting=encode(initial), fee_schedule=encode(fees),
            fill_ids=sorted(driver.fill_ids), pending_feedback=len(driver.pending_feedback),
            pending_order_events=len(driver.paper.event_queue.pending_events()),
            max_added_feedback_lag_ns=trace.max_added_feedback_lag_ns, risk_action_counts=dict(risk),
            agent_frames_admitted=agent.admitted, agent_prefix_sha256=agent.prefix.visible_digest,
            agent_censored_cutoffs=len(agent.censorship),
            first_decision_local_ns=first, last_decision_local_ns=last, drain_local_ns=drain,
            end_exchange_ms=end_exchange_ms,
            maker_arrival_counts=dict(Counter(a.status.value for a in driver.paper.maker_arrival_assessments())),
            unknown_queue_opportunities=len(driver.paper.unmodeled_fill_opportunities()))
        save(output / 'SUMMARY.json', result)
        save(output / 'ORDERS.json', dict(orders=driver.paper.orders_snapshot(),
            maker_arrivals=driver.paper.maker_arrival_assessments(),
            unmodeled_opportunities=driver.paper.unmodeled_fill_opportunities(),
            paper_responses=driver.paper.execution_responses_snapshot(),
            agent_censorship=agent.censorship))
    print(json.dumps(dict(scenario=scenario_name, symbol=symbol, status=status, fills=len(result['fill_ids']),
                          decisions=driver.counts['decisions']), sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--protocol', '--input', '--catalog', '--scenario', '--symbol', '--output'):
        parser.add_argument(name, required=True)
    args = parser.parse_args(argv)
    closed_run(args.protocol, args.input, args.catalog, args.scenario, args.symbol, args.output)


if __name__ == '__main__':
    main()
