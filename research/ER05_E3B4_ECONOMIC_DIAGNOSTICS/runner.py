"""ER05-E3B-4 runner: full-session conditional replays through the qualified E3B-3 path.

Composition only. The venue catalog, agent prefix, driver, Quote/OMS/Risk/Paper and
Accounting are the E3B-3/owner implementations; this module adds a streaming trace,
explicit session bounds and a reproducible command line. No economic mutation here.

    python -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner catalog --protocol P --input D --output DIR
    python -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner run --protocol P --input D --catalog DIR \
        --scenario NAME --symbol SYMBOL --output RUN_DIR
"""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from risk.risk_files.risk_models import ControlInputs, RiskAction
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import owner_constraints, risk_config
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.driver import CausalPaperDriver, NS, ReplayScenario, encode
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import NativeAgent, build_catalog, catalog_events
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.qualify import offline_only
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import ClockScenario, LatencyScenario


def canonical(value):
    return json.dumps(encode(value), sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def save(path, value):
    data = (json.dumps(encode(value), sort_keys=True, ensure_ascii=False, indent=1, allow_nan=False) + '\n').encode('utf-8')
    Path(path).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class StreamingTrace:
    """List-compatible append-only sink: one canonical JSON line per record, gzip mtime 0."""
    def __init__(self, path):
        self.path = Path(path)
        self._raw = open(self.path, 'wb')
        self._gzip = gzip.GzipFile(fileobj=self._raw, mode='wb', mtime=0, filename='')
        self._digest = hashlib.sha256()
        self.counts = Counter()
        self.max_added_feedback_lag_ns = 0

    def append(self, record):
        line = (canonical(record) + '\n').encode('utf-8')
        self._gzip.write(line)
        self._digest.update(line)
        self.counts[record['kind']] += 1
        if record['kind'] == 'FEEDBACK':
            self.max_added_feedback_lag_ns = max(self.max_added_feedback_lag_ns, record['added_feedback_lag_ns'])

    def __iter__(self):
        raise TypeError('streamed trace is not retained in memory')

    def close(self):
        self._gzip.close()
        self._raw.close()
        return self._digest.hexdigest()


def read_trace(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            yield json.loads(line)


def load_protocol(path):
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    return data, hashlib.sha256(raw).hexdigest()


EXECUTION_SECTIONS = ('input_manifest_sha256', 'session', 'timing_scenarios', 'fee_scenarios', 'caps', 'policy')


def leaf_differences(a, b, prefix=''):
    """Dotted paths whose values differ between two JSON documents."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for key in sorted(set(a) | set(b)):
            out += leaf_differences(a.get(key), b.get(key), f'{prefix}.{key}' if prefix else key)
        return out
    return [] if a == b else [prefix]


def catalog_protocol_sha(data, protocol_sha, parent_path=None):
    """Protocol hash a venue catalog must carry. A derived protocol may reuse its
    parent's catalog only when it names the parent by SHA256, its cohort is a subset
    of the parent's, and every execution-relevant difference is declared exactly."""
    derived = data.get('derived_from')
    if derived is None:
        if parent_path is not None:
            raise ValueError('parent protocol given for a non-derived protocol')
        return protocol_sha
    if parent_path is None:
        raise ValueError('derived protocol requires --parent-protocol')
    raw = Path(parent_path).read_bytes()
    parent_sha = hashlib.sha256(raw).hexdigest()
    if parent_sha != derived['protocol_sha256']:
        raise ValueError('parent protocol hash mismatch')
    parent = json.loads(raw)
    if not set(data['cohort']) <= set(parent['cohort']):
        raise ValueError('derived cohort outside the parent cohort')
    actual = sorted(d for key in EXECUTION_SECTIONS for d in leaf_differences(parent.get(key), data.get(key), key))
    if actual != sorted(derived['declared_differences']):
        raise ValueError(f'undeclared execution differences: {actual}')
    if 'catalog_binding' in derived:
        if derived['catalog_binding'] != 'DERIVED_PROTOCOL_V1':
            raise ValueError('unknown derived catalog binding')
        return protocol_sha
    return parent_sha


def scenario_of(data, name):
    timing = data['timing_scenarios'][data['runs'][name]['timing']]
    common = data['session']
    clock = ClockScenario(anchor_local_ns=common['anchor_local_ns'],
        anchor_exchange_lower_ns=common['first_publication_exchange_ns'] + timing['anchor_offset_ns'],
        anchor_exchange_upper_ns=common['first_publication_exchange_ns'] + timing['anchor_offset_ns'],
        drift_ppm=0, expires_local_ns=common['clock_expires_local_ns'],
        declared_local_ns=common['anchor_local_ns'], ref=data['protocol_id'] + ':clock:' + data['runs'][name]['timing'])
    latency = LatencyScenario(outbound_lower_ns=timing['outbound_ns'], outbound_upper_ns=timing['outbound_ns'],
        feedback_delay_exchange_ns=timing['feedback_delay_exchange_ns'], feedback_processing_local_ns=0,
        declared_local_ns=common['anchor_local_ns'], ref=data['protocol_id'] + ':latency:' + data['runs'][name]['timing'])
    caps = data['caps']
    return ReplayScenario(clock, latency, timing['cancel_effective_delay_ns'], timing['processing_ns'],
        data['protocol_id'] + ':' + name, caps['max_events'], caps['max_pending_events'],
        caps['max_responses'], caps['max_decisions'])


def session_bounds(data, timing_name):
    common = data['session']
    anchor = common['anchor_local_ns']
    first = anchor + common['first_decision_offset_ms'] * NS
    last = anchor + common['last_decision_offset_ms'] * NS
    drain = last + common['drain_ms'] * NS
    return first, last, drain


def cmd_catalog(args):
    data, protocol_sha = load_protocol(args.protocol)
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    with offline_only():
        source = NativeSource(Path(args.input).resolve())
        if source.provenance['manifest_sha256'] != data['input_manifest_sha256']:
            raise ValueError('protocol/input manifest binding mismatch')
        common = data['session']
        catalog = build_catalog(source, output, end_exchange_ms=common['catalog_end_exchange_ms'],
                                end_receive_ns=common['catalog_end_receive_ns'], max_events=data['caps']['max_catalog_events'])
    catalog['protocol_sha256'] = protocol_sha
    save(output / 'CATALOG.json', catalog)
    print(json.dumps(catalog['counts'], sort_keys=True))


def cmd_run(args):
    data, protocol_sha = load_protocol(args.protocol)
    run = data['runs'][args.scenario]
    symbol = args.symbol
    if symbol not in data['cohort']:
        raise ValueError('symbol outside the frozen cohort')
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    catalog_dir = Path(args.catalog).resolve()
    catalog = json.loads((catalog_dir / 'CATALOG.json').read_text(encoding='utf-8'))
    if catalog['protocol_sha256'] != catalog_protocol_sha(data, protocol_sha, getattr(args, 'parent_protocol', None)):
        raise ValueError('catalog built under a different protocol')
    scenario = scenario_of(data, args.scenario)
    first, last, drain = session_bounds(data, run['timing'])
    with offline_only():
        source = NativeSource(Path(args.input).resolve())
        if source.provenance['manifest_sha256'] != data['input_manifest_sha256']:
            raise ValueError('protocol/input manifest binding mismatch')
        _, constraints = owner_constraints(source.universe.markets[symbol])
        lineage = tuple(catalog['lineages'][symbol])
        end_exchange_ms = scenario.clock.at(drain, decision_local_ns=drain)[0] // NS
        if end_exchange_ms > data['session']['catalog_end_exchange_ms']:
            raise ValueError('run exceeds the frozen venue catalog')
        events = catalog_events(catalog_dir / 'venue.sqlite', symbol, end_exchange_ms=end_exchange_ms)
        agent = NativeAgent(source, symbol, scenario, output)
        fees = FeeSchedule(Decimal(data['fee_scenarios'][run['fees']]['maker_rate']),
                           Decimal(data['fee_scenarios'][run['fees']]['taker_rate']))
        policy = data['policy']
        initial = AccountingState(symbol, Decimal(policy['capital']['base']), Decimal(policy['capital']['quote']),
                                  None, Decimal(0), Decimal(0))
        session_id = 'E3B4-' + hashlib.sha256(f'{args.scenario}:{symbol}'.encode()).hexdigest()[:12]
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
        result = dict(status=status, failure=failure, protocol_sha256=protocol_sha, scenario=args.scenario,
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
    print(json.dumps(dict(scenario=args.scenario, symbol=symbol, status=status, fills=len(result['fill_ids']),
                          decisions=driver.counts['decisions']), sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    c = sub.add_parser('catalog')
    c.add_argument('--protocol', required=True)
    c.add_argument('--input', required=True)
    c.add_argument('--output', required=True)
    r = sub.add_parser('run')
    for name in ('--protocol', '--input', '--catalog', '--scenario', '--symbol', '--output'):
        r.add_argument(name, required=True)
    r.add_argument('--parent-protocol', default=None, help='parent protocol of a derived protocol (reuses its catalog)')
    args = parser.parse_args(argv)
    (cmd_catalog if args.command == 'catalog' else cmd_run)(args)


if __name__ == '__main__':
    main()
