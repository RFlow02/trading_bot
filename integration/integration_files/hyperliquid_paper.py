"""Hyperliquid Spot Paper pipeline (offline): Market Data -> Quote -> Risk -> OMS -> Paper -> Accounting -> Journal.

No signing, key, wallet or venue order exists here; the venue wire is built unsigned only to be verified.

- Market data: Hyperliquid L2 snapshots replace the whole book (hyperliquid_spot.L2SnapshotBook); BBO, sizes and
  quote-notional depth for MarketState come from one snapshot. Paper receives the same snapshot as top of book plus
  level updates, with an explicit zero for every level that disappeared (no ghost depth). Public trades (identity
  (time, coin, tid)) feed Paper and the 5 s flow. An invalid snapshot invalidates the book: no decision is taken
  until a valid snapshot arrives, while pending Paper feedback is still processed.
- Decision: the existing run_paper_decision_cycle (capital snapshot, Quote Engine, normalizer, Risk, OMS, routing).
  The quote tick is the Hyperliquid price quantum just above the ask, so every quoted price is on the venue grid;
  sizes are on the szDecimals lot and orders below 10 quote are dropped by the normalizer.
- Venue terms: before routing, every prepared PLACE must already be a canonical Hyperliquid order (identity, never a
  correction) and the unsigned ALO order action built from it must verify against the approved terms; otherwise the
  cycle fail-stops before Paper sees the order. Paper runs maker-only (MAKER_ONLY_REJECT_CROSSED).
- Feedback: every Paper response goes through the execution event ledger (audit O02/O03): cancel attempts are
  registered when prepared, duplicates and stale cancel rejections never reach the OMS, conflicts fail-stop.
- Accounting: the Paper accounting (maker fee in quote) and the Hyperliquid token fill ledger (fee in the received
  token, as on the venue) are both applied, and every fill's fee is reconciled exactly in quote value.
- Journal: append-only JSON lines with a SHA-256 chain; the event ledger is rebuilt from it after a restart.
"""
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path

from accounting.accounting_files.accounting_engine import apply_execution_result
from accounting.accounting_files.accounting_models import FeeSchedule
from accounting.accounting_files.hyperliquid_fills import SpotFillLedger, parse_spot_fill
from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle, run_policy_paper_decision_cycle
from market_data.market_files.hyperliquid_spot import HyperliquidDataError, L2SnapshotBook
from market_data.market_files.market_state import build_market_state
from market_data.market_files.mexc_client import calculate_sampled_volatility_bps, create_raw_state
from oms.oms_files.action_planner import CommandType
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_event_ledger import (
    Admission, ExecutionEvent, ExecutionEventLedger, apply_execution_event,
)
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.hyperliquid_order_terms import (
    CanonicalOrder, canonicalize, cloid_for, maker_only_order_action, price_quantum, verify_order_action,
)
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, create_paper_exchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent, BookLevelUpdate, PaperEventType, PlaceArrivalPolicy, TopOfBookUpdate,
)
from quote_engine.quote_files.quote_engine import InstrumentConstraints

PAPER_ACCOUNT = '0x' + '0'*40          # namespace only: no account exists in Paper
FLOW_WINDOW_MS = 5000
VOLATILITY_WINDOW = 5                  # snapshot-mid log returns, the MEXC path's sampled sigma (no new model)
TICK_HEADROOM = Decimal('1.10')        # quantum of a price 10% above the ask: valid at every lower magnitude


class VenueTermsError(ValueError):
    pass


class HyperliquidPaperJournal:
    """Append-only JSON lines, each carrying the SHA-256 of the previous line (tamper-evident)."""

    def __init__(self, path):
        self.path = Path(path)
        self.previous = '0'*64
        self.records = []
        if self.path.exists():
            for row in self.verify(self.path):
                self.records.append(row['record'])
                self.previous = row['hash']

    def append(self, kind, **payload):
        record = dict(kind=kind, **payload)
        body = json.dumps(dict(prev=self.previous, record=record), sort_keys=True, separators=(',', ':'), default=str)
        digest = hashlib.sha256(body.encode()).hexdigest()
        with self.path.open('a', encoding='utf-8') as out:
            out.write(json.dumps(dict(prev=self.previous, record=record, hash=digest), sort_keys=True,
                                 separators=(',', ':'), default=str) + '\n')
            out.flush()
            os.fsync(out.fileno())
        self.previous = digest
        self.records.append(json.loads(json.dumps(record, default=str)))

    @staticmethod
    def verify(path):
        previous, rows = '0'*64, []
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            body = json.dumps(dict(prev=row['prev'], record=row['record']), sort_keys=True, separators=(',', ':'))
            if row['prev'] != previous or hashlib.sha256(body.encode()).hexdigest() != row['hash']:
                raise ValueError('journal chain broken')
            previous = row['hash']
            rows.append(row)
        return rows


@dataclass(frozen=True)
class HyperliquidPaperConfig:
    instrument: object
    session_id: str
    quote_config: object
    inventory_config: object
    latency: object
    maker_fee_rate: Decimal = Decimal('0.0004')
    depth_distance_percentage: float = 0.5
    max_book_age_ms: int = 1000


class HyperliquidPaperSession:
    def __init__(self, config, accounting_state, risk_session, journal_path, *, start_exchange_ms, journal_factory=None):
        self.config, self.instrument = config, config.instrument
        self.symbol = self.instrument.coin
        if accounting_state.symbol != self.symbol:
            raise ValueError('accounting symbol must be the instrument coin')
        self.book = L2SnapshotBook(self.instrument, config.depth_distance_percentage)
        self.amount_step = float(Decimal(1).scaleb(-self.instrument.sz_decimals))
        self.fee_schedule = FeeSchedule(config.maker_fee_rate, config.maker_fee_rate)
        self.paper = create_paper_exchange(SimulatedClock(start_exchange_ms), EventQueue(),
                                           {self.symbol: self._constraints(1.)}, config.session_id,
                                           config.max_book_age_ms,
                                           place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        self.accounting, self.risk_session = accounting_state, risk_session
        self.fills, self.store, self.audit = frozenset(), OrderStore(), AuditTrail()
        self.ids, self.guard = ClientOrderIdGenerator(config.session_id), LocalTimeGuard()
        self.journal = (journal_factory or HyperliquidPaperJournal)(journal_path)
        self.desired_order_policy = None
        self.health_inputs = None
        self.ledger = ExecutionEventLedger.from_records(
            [r['ledger'] for r in self.journal.records if r['kind'] == 'ledger'])
        self.fill_ledger = SpotFillLedger(self.instrument, PAPER_ACCOUNT)
        self._cancel_attempts = defaultdict(deque)
        self._paper_levels = {'BID': set(), 'ASK': set()}
        self._trades = deque()
        self._mids = deque(maxlen=64)
        self.last_trade_ms = self.last_trade_received_ms = None
        self.namespace = f'{self.instrument.network}|{PAPER_ACCOUNT}|paper|{self.symbol}|{config.session_id}'
        self.wire_actions = []

    # ---------------------------------------------------------------- market data
    def _constraints(self, tick):
        return ExecutionConstraints(InstrumentConstraints(tick, 10.0), self.amount_step, self.amount_step)

    def _schedule(self, at, **event):
        kind = (PaperEventType.MARKET_TRADE if 'trade' in event else PaperEventType.TOP_OF_BOOK_UPDATE
                if 'top_of_book' in event else PaperEventType.BOOK_UPDATE)
        self.paper.event_queue.schedule(scheduled_at_ms=at, event_type=kind, client_order_id=None,
                                        current_time_ms=self.paper.current_time_ms, **event)

    def on_l2(self, payload, received_ms):
        try:
            accepted = self.book.apply(payload, received_ms)
        except (HyperliquidDataError, ArithmeticError) as error:
            self.book.invalidate()
            self._mids.clear()                         # sigma restarts after a gap instead of spanning it
            self.journal.append('snapshot_invalid', reason=str(error), received_ms=received_ms)
            return False
        if not accepted:
            self.journal.append('snapshot_duplicate', received_ms=received_ms)
            return False
        s = self.book.snapshot
        at = s.exchange_time_ms
        self._mids.append((at, float((s.bids[0].price + s.asks[0].price)/2)))
        self._schedule(at, top_of_book=TopOfBookUpdate(self.symbol, float(s.bids[0].price), float(s.asks[0].price), at))
        for side, levels in (('BID', s.bids), ('ASK', s.asks)):
            current = {float(level.price): float(level.size) for level in levels}
            for price in sorted(self._paper_levels[side] - set(current)):     # vanished level: explicit zero
                self._schedule(at, book_update=BookLevelUpdate(self.symbol, side, price, 0.0, at))
            for price, size in current.items():
                self._schedule(at, book_update=BookLevelUpdate(self.symbol, side, price, size, at))
            self._paper_levels[side] = set(current)
        self.journal.append('snapshot', exchange_ms=at, received_ms=received_ms,
                            bbo=[str(s.bids[0].price), str(s.asks[0].price)])
        return True

    def on_trade(self, raw, received_ms):
        if raw.get('coin') != self.symbol or raw.get('side') not in ('B', 'A'):
            raise HyperliquidDataError('trade for another coin or with an unknown side')
        price, size = Decimal(raw['px']), Decimal(raw['sz'])
        if not (price > 0 and size > 0) or type(raw.get('time')) is not int or type(raw.get('tid')) is not int:
            raise HyperliquidDataError('trade price, size, time and tid required')
        trade_id = f"{raw['time']}:{self.symbol}:{raw['tid']}"          # globally unique per the official docs
        taker = 'BUY' if raw['side'] == 'B' else 'SELL'
        self._schedule(raw['time'], trade=AggressiveTradeEvent(self.symbol, taker, float(price), float(size),
                                                               raw['time'], trade_id))
        self._trades.append((raw['time'], taker, float(price*size)))
        self.last_trade_ms, self.last_trade_received_ms = raw['time'], received_ms
        self.journal.append('trade', trade_id=trade_id, px=raw['px'], sz=raw['sz'], side=taker)

    def market_state(self, now_ms):
        fields = self.book.raw_state_fields()
        if fields['best_bid'] is None:
            return None
        while self._trades and self._trades[0][0] < now_ms - FLOW_WINDOW_MS:
            self._trades.popleft()
        raw = create_raw_state()
        raw.update(fields)
        sigma = calculate_sampled_volatility_bps(list(self._mids), VOLATILITY_WINDOW)
        raw.update(volatility_bps=sigma, volatility_updated_ms=fields['depth_received_ms'] if sigma is not None else None)
        raw.update(trade_timestamp_ms=self.last_trade_ms or fields['depth_timestamp_ms'],
                   trade_received_ms=self.last_trade_received_ms or fields['depth_received_ms'],
                   buy_volume_5s=sum(n for _, side, n in self._trades if side == 'BUY'),
                   sell_volume_5s=sum(n for _, side, n in self._trades if side == 'SELL'))
        return build_market_state(self.symbol, raw, now_ms)

    # ---------------------------------------------------------------- venue terms at the route boundary
    def _before_route(self, market):
        def check(prepared_commands, risk_result):
            approved = []
            for prepared in prepared_commands:
                order = prepared.order
                if prepared.command.command_type is CommandType.CANCEL:
                    attempt = self.ledger.register_cancel_attempt(order.client_order_id)
                    self._cancel_attempts[order.client_order_id].append(attempt)
                    self.journal.append('ledger', ledger=self.ledger.records[-1])
                    continue
                canonical = canonicalize(asset_id=self.instrument.asset_id, sz_decimals=self.instrument.sz_decimals,
                                         side=order.side, intent_price=order.price,
                                         intent_quantity=order.original_quantity, best_bid=market.best_bid,
                                         best_ask=market.best_ask,
                                         cloid=cloid_for(self.namespace, order.client_order_id))
                if (not isinstance(canonical, CanonicalOrder) or canonical.price != Decimal(repr(order.price))
                        or canonical.size != Decimal(repr(order.original_quantity))):
                    raise VenueTermsError(f'prepared order is not exactly on the Hyperliquid grid: {order.client_order_id}'
                                          f' -> {canonical}')
                approved.append(canonical)
            if approved:
                action = maker_only_order_action(approved)
                verify_order_action(action, approved)
                self.wire_actions.append(action)
                self.journal.append('wire_action_unsigned', action=action)
        return check

    # ---------------------------------------------------------------- one decision + feedback cycle
    def step(self, *, decision_ms, feedback_ms, target_exchange_ms, risk_control):
        """Feedback up to the observed book time, decide and route there, then advance to the target.

        Orders are routed at the exchange time of the snapshot the decision used, so an order never arrives at Paper
        before the book it was decided on."""
        outcomes = []
        observed = self.book.snapshot.exchange_time_ms if self.book.snapshot is not None else None
        if observed is not None and observed > self.paper.current_time_ms:
            outcomes += self._feedback(observed, decision_ms)
        market = self.market_state(decision_ms)
        decision = None
        if market is None:
            self.journal.append('decision_skipped', reason='MARKET_STATE_UNAVAILABLE', at=decision_ms)
            self.guard.accept(decision_ms)
        else:
            tick = float(price_quantum(Decimal(repr(market.best_ask))*TICK_HEADROOM, self.instrument.sz_decimals))
            constraints = self._constraints(tick)
            runner = run_paper_decision_cycle if self.desired_order_policy is None else run_policy_paper_decision_cycle
            decision = runner(
                market_state=market, accounting_state=self.accounting, order_store=self.store,
                fee_schedule=self.fee_schedule, quote_config=self.config.quote_config,
                instrument_constraints=constraints.quote_constraints, execution_constraints=constraints,
                inventory_config=self.config.inventory_config, id_generator=self.ids, audit_trail=self.audit,
                paper_exchange=self.paper, latency_config=self.config.latency, decision_id=f'd-{decision_ms}',
                processed_at_ms=decision_ms, risk_session=self.risk_session, risk_control=risk_control,
                before_route=self._before_route(market),
                **({'desired_order_policy': self.desired_order_policy} if self.desired_order_policy is not None else {}),
                **({'health_inputs': self.health_inputs} if self.health_inputs is not None else {}))
            self.guard.accept(decision_ms)
            self.risk_session = replace(self.risk_session, latch=decision.risk_result.risk_decision.next_latch)
            self.journal.append('decision', at=decision_ms, routed=len(decision.routed_orders),
                                action=decision.risk_result.risk_decision.action.value)
        outcomes += self._feedback(target_exchange_ms, feedback_ms)
        self.journal.append('cycle', at=feedback_ms, base=str(self.accounting.base_quantity),
                            quote=str(self.accounting.quote_quantity), fees=str(self.accounting.fees_paid_quote),
                            ledger_counts=dict(self.ledger.counts))
        return decision, outcomes

    def _advance(self, target_exchange_ms):
        return self.paper.advance_to(target_exchange_ms).execution_responses

    def _feedback(self, target_exchange_ms, local_ms):
        self.guard.accept(local_ms)
        responses = self._advance(target_exchange_ms)
        outcomes = []
        try:
            for response in responses:
                remapped = self.guard.remap(response, local_ms)
                attempt = None
                if remapped.response_type in (ExecutionResponseType.CANCEL_CONFIRMED,
                                              ExecutionResponseType.CANCEL_REJECTED):
                    queue = self._cancel_attempts[remapped.client_order_id]
                    attempt = queue.popleft() if queue else self.ledger.current_attempt(remapped.client_order_id)
                event = ExecutionEvent(remapped, attempt)
                decision_id = (self.audit.resolve_response_decision_id(remapped)
                               if self.ledger.classify(event) is Admission.APPLY else None)
                admission, result = apply_execution_event(event, self.ledger, self.store, self.fills, self.audit,
                                                          decision_id)
                self.journal.append('ledger', ledger=self.ledger.records[-1])
                if result is not None:
                    before = self.accounting
                    self.fills = result.processed_fill_ids
                    self.accounting = apply_execution_result(self.accounting, result, self.fee_schedule)
                    if result.applied_fill is not None:
                        self._reconcile_fill(result, before)
                outcomes.append((admission, remapped))
        except BaseException:
            self.paper.invalidate_run()
            raise
        return outcomes

    def _reconcile_fill(self, result, before):
        fill, order = result.applied_fill, result.order
        price, size = Decimal(repr(fill.price)), Decimal(repr(fill.quantity))
        rate = self.fee_schedule.maker_rate
        buy = order.side == 'BID'
        fee = size*rate if buy else price*size*rate           # the venue charges the received token
        raw = dict(coin=self.symbol, px=str(price), sz=str(size), side='B' if buy else 'A', time=fill.exchange_timestamp_ms,
                   oid=int(hashlib.sha256(fill.exchange_order_id.encode()).hexdigest()[:12], 16),
                   tid=int(hashlib.sha256(fill.fill_id.encode()).hexdigest()[:12], 16), hash='0x' + '0'*64,
                   crossed=False, fee=str(fee), feeToken=self.instrument.base if buy else self.instrument.quote)
        self.fill_ledger.apply(parse_spot_fill(raw, account=PAPER_ACCOUNT, instrument=self.instrument))
        paper_fee = self.accounting.fees_paid_quote - before.fees_paid_quote
        venue_fee_value = fee*price if buy else fee
        if paper_fee != venue_fee_value:
            raise ValueError(f'fee reconciliation failed: Paper {paper_fee} vs venue {venue_fee_value}')
        self.journal.append('fill', fill_id=fill.fill_id, side=order.side, px=str(price), sz=str(size),
                            fee=str(fee), fee_token=raw['feeToken'], fee_quote_value=str(venue_fee_value))
