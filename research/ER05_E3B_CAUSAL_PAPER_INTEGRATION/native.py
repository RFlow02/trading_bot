"""Verified native archive adapter: owned L2, independent venue index and agent prefix."""
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import sqlite3

from market_data.market_files.market_state import MarketState
from market_data.market_files.mexc_d1_decoder import exact_float
from market_data.market_files.validated_mexc import ValidatedMexc
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.books import AuditIndex, OwnedL2, load_seeds
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import AvailablePrefix, observation, visibility
from .driver import AgentView, NS, QualificationError, VenueObservation, encode, event_kind, require


def owned(dataset, universe, path):
    exchange = ValidatedMexc()
    exchange.set_markets(list(universe.markets.values()))
    seeds = load_seeds(dataset, exchange, universe)
    audit = AuditIndex(path, universe)
    return OwnedL2(seeds, audit, exchange=exchange), audit


def native_observation(frame, event, index, *, provenance, version=None):
    return VenueObservation(event, frame.envelope.send_time_ms * NS, frame.receipt.sequence, index,
        frame.lineage_key, provenance, frame.receipt.clock.monotonic_after_ns,
        frame.envelope.raw_sha256, frame.prefix_sha256, version)


def build_catalog(source, output, *, end_exchange_ms, end_receive_ns, max_events):
    """Disk sort of venue-only observations; full raw stream checked for late prints.

    Depth's execution time is unknown: publication is an explicit proxy. First
    ACTIVE state initializes Paper from the finite owned snapshot, not a diff of
    snapshots. Subsequent updates are only original native delta levels.
    """
    output = Path(output)
    path = output / 'venue.sqlite'
    if path.exists():
        raise ValueError('new venue index required')
    db = sqlite3.connect(path)
    db.execute('PRAGMA cache_size=-2048')
    db.execute('PRAGMA temp_store=FILE')
    db.execute('CREATE TABLE events(symbol TEXT, t INT, priority INT, seq INT, item INT, payload TEXT)')
    books, audit = owned(source.dataset, source.universe, output / 'venue_audit.sqlite')
    counts, emitted, last_publication = Counter(), set(), {}
    lineages, first_receive, last_receive = {}, None, None
    def insert(item):
        counts['catalog_events'] += 1
        if counts['catalog_events'] > max_events:
            raise QualificationError('NOT_EVALUABLE', 'native catalog resource cap')
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)', (item.event.symbol, item.event.exchange_timestamp_ms,
            event_kind(item.event)[0], item.receipt_sequence, item.item_index,
            json.dumps(encode(item), sort_keys=True, separators=(',', ':'))))
    try:
        for frame in source:
            counts['archive_frames_checked'] += 1
            first_receive = first_receive or frame.receipt.clock.monotonic_after_ns
            last_receive = frame.receipt.clock.monotonic_after_ns
            previous = lineages.setdefault(frame.symbol, frame.lineage_key)
            if previous != frame.lineage_key:
                raise QualificationError('FAIL', 'native lineage changes within index')
            envelope, symbol = frame.envelope, frame.symbol
            within_book = last_receive <= end_receive_ns
            before = books.view(symbol)
            if within_book:
                books.push_frame(frame)
                after = books.view(symbol)
                if after['failure']:
                    raise QualificationError('FAIL', 'native owned rejection: ' + after['failure'])
            else:
                after = before
            for i, native in enumerate(envelope.trades):
                counts['archive_trade_ids_checked'] += 1
                if audit.trade(symbol, native) != 'NEW':
                    raise QualificationError('FAIL', 'duplicate/conflicting native trade ID')
                if native.exchange_timestamp_ms <= end_exchange_ms:
                    event = AggressiveTradeEvent(symbol, native.side, exact_float(native.price),
                        exact_float(native.quantity), native.exchange_timestamp_ms, native.trade_id)
                    insert(native_observation(frame, event, i, provenance='NATIVE_TRADE_EXECUTION_TIME'))
                    counts['window_captured_trades'] += 1
            if envelope.send_time_ms > end_exchange_ms:
                continue
            if envelope.book_ticker:
                ticker = envelope.book_ticker
                event = TopOfBookUpdate(symbol, exact_float(ticker.bid.price), exact_float(ticker.ask.price),
                                        envelope.send_time_ms)
                insert(native_observation(frame, event, 0, provenance='NATIVE_TICKER_PUBLICATION_PROXY', version=ticker.version))
            if not within_book or not envelope.depth or not after['usable']:
                if envelope.depth and within_book:
                    counts['bootstrap_depth_not_emitted'] += 1
                continue
            if envelope.send_time_ms < last_publication.get(symbol, -1):
                raise QualificationError('NOT_EVALUABLE', 'depth publication proxy cannot order native chain')
            last_publication[symbol] = envelope.send_time_ms
            book = books.exchange.orderbooks[symbol]
            levels = []
            if symbol not in emitted:
                for side, key in (('BID', 'bids'), ('ASK', 'asks')):
                    levels.extend((side, float(p), float(q)) for p, q in book[key])
                emitted.add(symbol)
                provenance = 'FIRST_ACTIVE_OWNED_SNAPSHOT_PUBLICATION_PROXY_FINITE_SEED'
                counts['initial_active_snapshots'] += 1
            elif after['nonce'] != before['nonce']:
                for side, values in (('BID', envelope.depth.bids), ('ASK', envelope.depth.asks)):
                    levels.extend((side, exact_float(x.price), exact_float(x.quantity)) for x in values)
                provenance = 'ORIGINAL_NATIVE_DEPTH_LEVEL_PUBLICATION_PROXY'
            else:
                continue
            for i, (side, price, quantity) in enumerate(levels):
                insert(native_observation(frame, BookLevelUpdate(symbol, side, price, quantity, envelope.send_time_ms),
                                          i, provenance=provenance, version=after['nonce']))
            insert(native_observation(frame, TopOfBookUpdate(symbol, float(book['bids'][0][0]),
                float(book['asks'][0][0]), envelope.send_time_ms), len(levels),
                provenance='OWNED_TOP_PUBLICATION_PROXY', version=after['nonce']))
        db.execute('CREATE INDEX venue_order ON events(symbol,t,priority,seq,item)')
        db.commit()
        return dict(counts=dict(counts), lineages={s: list(v) for s, v in lineages.items()},
            first_receive_ns=first_receive, last_receive_ns=last_receive, owned=books.result(),
            seeds={s: {k: v for k, v in seed.items() if k != 'snapshot'} for s, seed in books.seeds.items()},
            limitations=dict(trade_completeness='NOT_EVALUABLE', individual_depth_execution='NOT_EVALUABLE',
                FIFO='NOT_EVALUABLE', physical_clock_and_latency='NOT_EVALUABLE',
                right_censorship='archive EOF does not attest a trade watermark'))
    finally:
        audit.close()
        db.close()


def catalog_events(path, symbol, *, end_exchange_ms):
    """Only this iterator is exchange-sorted; the agent uses the original reader."""
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND t<=? ORDER BY t,priority,seq,item',
                                      (symbol, end_exchange_ms)):
            row = json.loads(payload)
            event = row.pop('event')
            kind = AggressiveTradeEvent if 'taker_side' in event else BookLevelUpdate if 'side' in event else TopOfBookUpdate
            row['lineage'] = tuple(row['lineage'])
            yield VenueObservation(kind(**event), **row)
    finally:
        db.close()


class NativeAgent:
    """Original receive order → AvailablePrefix → existing owned L2 → MarketState."""
    def __init__(self, source, symbol, scenario, output):
        source.universe.require(symbol)
        self.source, self.symbol, self.scenario = source, symbol, scenario
        self.books, self.audit = owned(source.dataset, source.universe, Path(output) / 'agent_audit.sqlite')
        self.reader = iter(source)
        self.prefix = AvailablePrefix(self.reader, processing_ns=scenario.processing_ns, processing_ref=scenario.ref)
        self.last_ticker = self.last_depth = self.last_trade = None
        self.last_available = 0
        self.censorship, self.admitted = [], 0

    def at(self, cutoff):
        for frame in self.prefix.advance(cutoff):
            item = observation(frame, processing_ns=self.scenario.processing_ns, processing_ref=self.scenario.ref)
            require(visibility(item, cutoff, clock=self.scenario.clock))
            self.books.push_frame(frame)
            self.last_available = item.available_local_ns
            self.admitted += 1
            if frame.symbol != self.symbol:
                continue
            if frame.envelope.book_ticker:
                self.last_ticker = frame
            if frame.envelope.depth and self.books.view(self.symbol)['usable']:
                self.last_depth = frame
            if frame.envelope.trades:
                self.last_trade = frame
        state = self.books.view(self.symbol)
        if state['failure']:
            raise QualificationError('FAIL', 'agent owned book failure: ' + state['failure'])
        if not state['usable'] or self.last_ticker is None or self.last_depth is None:
            self.censorship.append(dict(cutoff_local_ns=cutoff, status='NOT_EVALUABLE', owned=state,
                                       reason='agent has no complete ACTIVE market view yet'))
            return None
        book = self.books.exchange.orderbooks[self.symbol]
        ticker, depth, trade = self.last_ticker, self.last_depth, self.last_trade
        market = MarketState(self.symbol, cutoff // NS, ticker.envelope.send_time_ms,
            ticker.receipt.clock.monotonic_after_ns // NS, depth.envelope.send_time_ms,
            depth.receipt.clock.monotonic_after_ns // NS,
            None if trade is None else trade.envelope.trades[-1].exchange_timestamp_ms,
            None if trade is None else trade.receipt.clock.monotonic_after_ns // NS,
            float(book['bids'][0][0]), float(book['asks'][0][0]),
            float(book['bids'][0][1]), float(book['asks'][0][1]), None, None, None, None)
        # Ticker receipt never refreshes depth. Risk's historical semantics remain intact.
        return AgentView(market, cutoff, self.last_available,
                         self.audit.lineages[self.symbol], self.prefix.visible_digest)

    def close(self):
        self.audit.close()
        self.reader.rows.close()
