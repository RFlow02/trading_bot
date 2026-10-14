"""ER05-EXE-01 open-loop instrument: the unmodified PaperExchange re-driven by the
recorded venue catalog and the recorded PLACE/CANCEL times of one completed run.

No agent, OMS, Risk or Accounting: the commands are those the closed loop already
issued. The instrument is usable only if fills, unmodelled opportunities and maker
assessments reproduce the original run exactly; it then reports what the model
knew about our queue (at arrival and at every print at our price). Observation only.

    python -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.reexecute \
        --evidence E --dataset D --run PRIMARY --market APR --output OUT
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import create_paper_exchange
from paper_execution.paper_files.paper_models import PaperEventType, PaperOrderStatus, PlaceArrivalPolicy, same_price
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import owner_constraints
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.driver import event_kind
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import catalog_events
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import canonical, save

HERE = Path(__file__).parent
NS = 1_000_000


def plain(value):
    return json.loads(canonical(value))


def recorded_commands(orders, cancel_effective_ms):
    """(time_ms, kind_rank, client, kwargs) for every recorded PLACE and CANCEL, submission order."""
    commands = []
    for o in orders:
        commands.append((o['submitted_at_ms'], 0, o['client_order_id'], dict(
            kind='PLACE', symbol=o['symbol'], side=o['side'], price=o['price'], quantity=o['quantity'],
            arrival_latency_ms=o['arrival_at_ms'] - o['submitted_at_ms'],
            ack_latency_ms=o['acknowledged_at_ms'] - o['submitted_at_ms'])))
        if o['cancel_submitted_at_ms'] is not None:
            effective = (o['cancel_effective_at_ms'] - o['cancel_submitted_at_ms'] if o['cancel_effective_at_ms'] is not None
                         else cancel_effective_ms)
            commands.append((o['cancel_submitted_at_ms'], 1, o['client_order_id'], dict(
                kind='CANCEL', arrival_latency_ms=o['cancel_arrival_at_ms'] - o['cancel_submitted_at_ms'],
                effective_latency_ms=effective)))
    commands.sort(key=lambda c: (c[0], c[1], c[2]))
    return commands


class Observer:
    """Records queue knowledge at arrival and at each print at our price (read-only)."""
    def __init__(self, paper):
        self.paper = paper
        self.active = {}
        self.arrival = {}
        self.at_price = []

    def __call__(self, event, responses):
        kind = event.event_type
        if kind is PaperEventType.PLACE_ARRIVAL:
            order = self.paper.get_order(event.client_order_id)
            if order.status is PaperOrderStatus.RESTING:
                self.active[order.client_order_id] = order
                self.arrival[order.client_order_id] = dict(initialized=order.queue_initialized, queue_ahead=order.queue_ahead_quantity)
        elif kind is PaperEventType.MARKET_TRADE:
            trade = event.trade
            hit = 'BID' if trade.taker_side == 'SELL' else 'ASK'
            filled = {r.client_order_id: r.fill_quantity for r in responses if r.fill_id is not None}
            for client, before in list(self.active.items()):
                if before.side != hit or not same_price(before.price, trade.price):
                    continue
                after = self.paper.get_order(client)
                self.at_price.append(dict(trade_id=trade.trade_id, time_ms=trade.exchange_timestamp_ms, client_order_id=client,
                                          print_quantity=trade.quantity, initialized_before=before.queue_initialized,
                                          queue_ahead_before=before.queue_ahead_quantity, initialized_after=after.queue_initialized,
                                          queue_ahead_after=after.queue_ahead_quantity, fill_quantity=filled.get(client)))
            for client in filled:
                order = self.paper.get_order(client)
                if order.status is PaperOrderStatus.FILLED:
                    self.active.pop(client, None)
        elif kind is PaperEventType.CANCEL_EFFECTIVE:
            self.active.pop(event.client_order_id, None)
        if kind in (PaperEventType.BOOK_UPDATE, PaperEventType.TOP_OF_BOOK_UPDATE, PaperEventType.MARKET_TRADE):
            # keep the pre-event view of active orders current for the next print
            for client in self.active:
                self.active[client] = self.paper.get_order(client)


def reexecute(run_dir, catalog_dir, dataset, parent):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    original = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    symbol, scenario = summary['symbol'], summary['scenario']
    metadata = json.loads((Path(dataset) / 'market_metadata.json').read_text(encoding='utf-8'))
    rows = metadata if isinstance(metadata, list) else metadata.get('markets', metadata)
    rows = rows.values() if isinstance(rows, dict) else rows
    _, constraints = owner_constraints(next(r for r in rows if isinstance(r, dict) and r.get('symbol') == symbol))
    timing = parent['timing_scenarios'][summary['run']['timing']]
    session_id = 'E3B4-' + hashlib.sha256(f'{scenario}:{symbol}'.encode()).hexdigest()[:12]
    paper = create_paper_exchange(SimulatedClock(0), EventQueue(), {symbol: constraints}, session_id,
                                  place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
    observer = Observer(paper)
    end_ms = summary['end_exchange_ms']
    venue = catalog_events(Path(catalog_dir) / 'venue.sqlite', symbol, end_exchange_ms=end_ms)
    pending = None

    def schedule_until(target):
        nonlocal pending
        while True:
            if pending is None:
                pending = next(venue, None)
            if pending is None or pending.event.exchange_timestamp_ms > target:
                return
            _, kind, field = event_kind(pending.event)
            paper.event_queue.schedule(pending.event.exchange_timestamp_ms, kind, None, paper.current_time_ms, **{field: pending.event})
            pending = None

    cancel_effective_ms = (timing['outbound_ns'] + timing['cancel_effective_delay_ns']) // NS
    try:
        for when, _, client, c in recorded_commands(original['orders'], cancel_effective_ms):
            schedule_until(when)
            paper.advance_to(when, on_event=observer)
            if c['kind'] == 'PLACE':
                paper.submit_place(client, c['symbol'], c['side'], c['price'], c['quantity'], c['arrival_latency_ms'], c['ack_latency_ms'])
            else:
                paper.submit_cancel(client, c['arrival_latency_ms'], c['effective_latency_ms'])
        schedule_until(end_ms)
        paper.advance_to(end_ms, on_event=observer)
    finally:
        venue.close()
    replayed_fills = [plain(r) for r in paper.execution_responses_snapshot() if r.fill_id is not None]
    original_fills = [r for r in original['paper_responses'] if r['fill_id'] is not None]
    checks = dict(
        fills_identical=replayed_fills == original_fills,
        unmodeled_identical=plain(paper.unmodeled_fill_opportunities()) == original['unmodeled_opportunities'],
        maker_arrivals_identical=plain(paper.maker_arrival_assessments()) == original['maker_arrivals'],
        final_orders_identical=plain(paper.orders_snapshot()) == original['orders'])
    return checks, observer


def summarise(checks, observer):
    arrival = Counter('KNOWN' if a['initialized'] else 'UNKNOWN' for a in observer.arrival.values())
    known_zero = sum(1 for a in observer.arrival.values() if a['initialized'] and a['queue_ahead'] == 0)
    at_price = Counter()
    queue_ratio = []
    for e in observer.at_price:
        state = 'FILLED' if e['fill_quantity'] else 'UNKNOWN_QUEUE' if not e['initialized_before'] else 'QUEUE_AHEAD'
        at_price[state] += 1
        if state == 'QUEUE_AHEAD' and e['print_quantity']:
            queue_ratio.append(e['queue_ahead_before'] / e['print_quantity'])
    queue_ratio.sort()
    return dict(instrument='PASS' if all(checks.values()) else 'FAIL', checks=checks,
                queue_at_arrival=dict(arrival), queue_known_empty_at_arrival=known_zero,
                at_price_prints=dict(at_price),
                queue_ahead_over_print_median=queue_ratio[len(queue_ratio) // 2] if queue_ratio else None,
                at_price_rows=observer.at_price)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--evidence', '--dataset', '--run', '--market', '--output'):
        parser.add_argument(name, required=True)
    args = parser.parse_args(argv)
    protocol = json.loads((HERE / 'PROTOCOL.json').read_text(encoding='utf-8'))
    parent = json.loads((HERE.parent.parent / protocol['parent_protocol']['path']).read_text(encoding='utf-8'))
    run_dir = Path(args.evidence) / 'runs_seed0' / args.run / args.market
    started = time.time()
    checks, observer = reexecute(run_dir, Path(args.evidence) / 'catalog', args.dataset, parent)
    result = summarise(checks, observer)
    out = Path(args.output) / 'reexecution' / args.run
    out.mkdir(parents=True, exist_ok=True)
    save(out / f'{args.market}.json', result)
    print(json.dumps(dict({k: v for k, v in result.items() if k != 'at_price_rows'}, seconds=round(time.time() - started, 1)), sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
