"""Explicit offline CLI; new output, synthetic gate first, fixed short then longer windows."""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from risk.risk_files.risk_models import ControlInputs, RiskAction
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import owner_constraints, risk_config
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import ClockScenario, LatencyScenario
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.qualify import offline_only
from .driver import CausalPaperDriver, NS, ReplayScenario, encode
from .fixtures import recycling_fixture
from .native import NativeAgent, build_catalog, catalog_events

PACKAGE = Path(__file__).parent
REPO = PACKAGE.parents[1]


def canonical(value):
    return (json.dumps(encode(value), sort_keys=True, ensure_ascii=False, indent=1, allow_nan=False) + '\n').encode('utf-8')


def save(path, value, *, compressed=False):
    data = canonical(value)
    if compressed:
        path.write_bytes(gzip.compress(data, mtime=0))
    else:
        path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def load_protocol(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    scenario = ReplayScenario(ClockScenario(**data['clock']), LatencyScenario(**data['latency']),
        data['cancel_effective_delay_ns'], data['processing_ns'], data['protocol_id'],
        data['max_events'], data['max_pending_events'], data['max_responses'], data['max_decisions'])
    for name in ('first_decision_offset_ms', 'cadence_ms', 'drain_ms', 'max_catalog_events'):
        if type(data[name]) is not int or data[name] <= 0:
            raise ValueError('positive explicit protocol integer required: ' + name)
    if (type(data['windows_ms']) is not list or len(data['windows_ms']) != 2
            or any(type(x) is not int for x in data['windows_ms'])
            or not data['first_decision_offset_ms'] < data['windows_ms'][0] < data['windows_ms'][1]):
        raise ValueError('explicit short then longer windows required')
    end = scenario.clock.anchor_local_ns + (max(data['windows_ms']) + data['drain_ms']) * NS
    if end > scenario.clock.expires_local_ns:
        raise ValueError('protocol window exceeds clock horizon')
    return data, scenario


def synthetic_gate(output):
    command = [sys.executable, '-X', 'utf8', '-B', '-s', '-m', 'pytest', '-p', 'no:cacheprovider', '-q',
               str(PACKAGE / 'test_driver.py'), str(PACKAGE / 'test_callback.py'), str(PACKAGE / 'test_native.py')]
    with (output / 'STAGE_A.log').open('wb') as log:
        result = subprocess.run(command, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError('Stage A critical gate failed: inspect STAGE_A.log; Stage B not started')
    trace = recycling_fixture().result()
    save(output / 'SYNTHETIC_TRACE.json', trace)
    return dict(status='PASS', command=command, trace_sha256=hashlib.sha256(canonical(trace)).hexdigest())


def run_window(source, config, scenario, catalog, symbol, duration_ms, output):
    output.mkdir(exist_ok=False)
    _, constraints = owner_constraints(source.universe.markets[symbol])
    lineage = tuple(catalog['lineages'][symbol])
    end_local = scenario.clock.anchor_local_ns + duration_ms * NS
    drain_local = end_local + config['drain_ms'] * NS
    end_exchange_ms = scenario.clock.at(drain_local, decision_local_ns=drain_local)[0] // NS
    events = catalog_events(output.parent.parent / 'venue.sqlite', symbol, end_exchange_ms=end_exchange_ms)
    agent = NativeAgent(source, symbol, scenario, output)
    fees = FeeSchedule(**{k: Decimal(v) for k, v in config['fees'].items()})
    initial = AccountingState(symbol, Decimal(config['capital']['base']), Decimal(config['capital']['quote']),
                              None, Decimal(0), Decimal(0))
    session_id = 'E3B3-' + hashlib.sha256((symbol + ':' + str(duration_ms)).encode()).hexdigest()[:12]
    driver = CausalPaperDriver(source.universe, symbol, lineage, scenario, events,
        execution_constraints=constraints, quote_config=QuoteConfig(**config['quote']),
        inventory_config=InventoryConfig(**config['inventory']), fee_schedule=fees,
        initial_accounting=initial, risk_config=risk_config(), execution_session_id=session_id)
    try:
        for offset in range(config['first_decision_offset_ms'], duration_ms, config['cadence_ms']):
            cutoff = scenario.clock.anchor_local_ns + offset * NS
            view = agent.at(cutoff)
            if view is None:
                driver.advance(cutoff)
            else:
                driver.decide(cutoff, view)
        view = agent.at(end_local)
        if view is not None:
            driver.decide(end_local, view, control=ControlInputs(True))
        else:
            driver.advance(end_local)
        driver.advance(drain_local)
        result = driver.result()
        result.update(agent_censorship=agent.censorship, agent_frames_admitted=agent.admitted,
                      agent_prefix_sha256=agent.prefix.visible_digest, duration_ms=duration_ms,
                      venue_owned_proxy='conditional publication; finite initial seed and original deltas',
                      physical_execution_qualification='NOT_EVALUABLE',
                      trade_feed_completeness='NOT_EVALUABLE',
                      declared_input_provenance=source.provenance)
        digest = save(output / 'TRACE.json.gz', result, compressed=True)
        risk = Counter(RiskAction(r['decision']['risk_result']['risk_decision']['action']).name
                       for r in result['trace'] if r['kind'] == 'DECISION')
        summary = {k: v for k, v in result.items() if k not in ('trace', 'declared_input_provenance', 'ending_orders',
                    'maker_arrivals', 'unmodeled_opportunities', 'oracle')}
        summary.update(trace_sha256=digest, maker_arrival_counts=dict(Counter(a['status'] for a in result['maker_arrivals'])),
                       risk_action_counts=dict(risk), oracle_status='PASS',
                       max_added_feedback_lag_ns=max((r['added_feedback_lag_ns'] for r in result['trace']
                                                      if r['kind'] == 'FEEDBACK'), default=0),
                       unknown_queue_opportunities=len(result['unmodeled_opportunities']))
        save(output / 'SUMMARY.json', summary)
        return summary
    except BaseException as error:
        driver.paper.invalidate_run()
        save(output / 'PARTIAL_FAILURE.json', dict(status=getattr(error, 'status', 'FAIL'),
            error=str(error), evidence=driver.failure_evidence(), agent_censorship=agent.censorship))
        raise
    finally:
        agent.close()
        events.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--protocol', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--symbols', nargs='+', help='Explicit subset of the verified universe; default all metadata symbols')
    args = parser.parse_args(argv)
    dataset, output = args.input.resolve(), args.output.resolve()
    if output.is_relative_to(dataset) or dataset.is_relative_to(output):
        parser.error('output must be new and separate from input')
    config, scenario = load_protocol(args.protocol)
    output.mkdir(parents=True, exist_ok=False)
    save(output / 'PROTOCOL_FROZEN.json', config)  # before any outcome
    protocol_sha = hashlib.sha256(args.protocol.read_bytes()).hexdigest()
    stages = []
    try:
        with offline_only():
            stage_a = synthetic_gate(output)
            source = NativeSource(dataset)
            if source.provenance['manifest_sha256'] != config['input_manifest_sha256']:
                raise ValueError('scenario/input manifest binding mismatch')
            symbols = tuple(args.symbols) if args.symbols else source.universe.symbols
            if not symbols or len(set(symbols)) != len(symbols):
                raise ValueError('distinct selected markets required')
            for symbol in symbols:
                source.universe.require(symbol)
            last_local = scenario.clock.anchor_local_ns + (max(config['windows_ms']) + config['drain_ms']) * NS
            last_exchange = scenario.clock.at(last_local, decision_local_ns=last_local)[0] // NS
            catalog = build_catalog(source, output, end_exchange_ms=last_exchange,
                end_receive_ns=last_local, max_events=config['max_catalog_events'])
            save(output / 'CATALOG.json', catalog)
            for duration in config['windows_ms']:
                group = output / ('window_' + str(duration))
                group.mkdir()
                for i, symbol in enumerate(symbols):
                    summary = run_window(source, config, scenario, catalog, symbol, duration, group / ('market_' + str(i)))
                    stages.append(summary)
                    print(json.dumps(dict(symbol=symbol, duration_ms=duration, status=summary['status'],
                                          fills=len(summary['fill_ids'])), sort_keys=True), flush=True)
            result = dict(stage_a=stage_a, stage_b='PASS', protocol_sha256=protocol_sha,
                provenance=source.provenance, catalog=catalog, windows=stages,
                readiness='READY_FOR_E3B4_CONDITIONAL_DIAGNOSTIC',
                physical_execution_qualification='NOT_EVALUABLE')
            save(output / 'VALIDATION.json', result)
    except BaseException as error:
        save(output / 'FAILURE.json', dict(status=getattr(error, 'status', 'FAIL'), error=str(error), windows=stages))
        raise


if __name__ == '__main__':
    main()
