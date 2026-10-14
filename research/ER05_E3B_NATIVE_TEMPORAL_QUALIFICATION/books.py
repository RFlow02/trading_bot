"""Research orchestration of the existing L2 owner, not another book reducer.

Bootstrap sequence follows E3A OwnedBooks and ValidatedMexc.load_order_book.
Only original REST seeds/native deltas enter the owned float book. SQLite stores
audit identities/tops on disk; it owns no inventory, execution or market state.
"""
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

from market_data.market_files.book_integrity import (
    BookSupervisor, BookIntegrityError, BookValidity, FaultKind, structure_reason,
)
from market_data.market_files.mexc_d1_decoder import WireNumber, exact_float
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from market_data.market_files.validated_mexc import ValidatedMexc
from .markets import MarketUniverse
from .source import SourceError, ndjson


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def decimal_identity(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


class AuditIndex:
    def __init__(self, path, universe):
        if type(universe) is not MarketUniverse:
            raise SourceError('verified market universe required for audit index')
        self.universe = universe
        self.lineages = {}
        self.scope_failures = {}
        if Path(path).exists():
            raise SourceError('audit index requires a new file')
        self.db = sqlite3.connect(path)
        self.db.execute(f'PRAGMA cache_size=-{universe.limits.sqlite_cache_kib}')
        self.db.execute('PRAGMA temp_store=FILE')
        self.db.execute('CREATE TABLE ids(symbol TEXT,id TEXT,content TEXT,n INT,PRIMARY KEY(symbol,id))')
        self.db.execute('CREATE TABLE fingerprints(symbol TEXT,content TEXT,n INT,PRIMARY KEY(symbol,content))')
        self.db.execute('CREATE TABLE tops(symbol TEXT,version TEXT,top TEXT,seq INT,available_ns INT,PRIMARY KEY(symbol,version))')
        self.db.execute('CREATE TABLE pending_tickers(symbol TEXT,version TEXT,top TEXT,seq INT)')
        self.db.execute('CREATE INDEX ticker_lookup ON pending_tickers(symbol,version)')
        self.counts = Counter()
        self.examples = []

    def trade(self, symbol, trade):
        self.require_scope(symbol)
        content = canonical([trade.exchange_timestamp_ms, trade.trade_type,
                             decimal_identity(trade.price.value), decimal_identity(trade.quantity.value)])
        row = self.db.execute('SELECT content,n FROM ids WHERE symbol=? AND id=?', (symbol, trade.trade_id)).fetchone()
        result = 'NEW' if row is None else 'DUPLICATE_ID' if row[0] == content else 'CONFLICTING_ID'
        if row is None:
            self.db.execute('INSERT INTO ids VALUES(?,?,?,1)', (symbol, trade.trade_id, content))
        else:
            self.db.execute('UPDATE ids SET n=n+1 WHERE symbol=? AND id=?', (symbol, trade.trade_id))
        self.db.execute('INSERT INTO fingerprints VALUES(?,?,1) ON CONFLICT(symbol,content) DO UPDATE SET n=n+1', (symbol, content))
        self.counts[result] += 1
        return result

    def compare(self, symbol, version, expected, actual, sequence):
        self.require_scope(symbol)
        # Decimal numerical equality, including 372 vs 372.0; never a tolerance.
        equal = [Decimal(x) for x in json.loads(expected)] == [Decimal(x) for x in json.loads(actual)]
        self.counts['top_equal' if equal else 'top_mismatch'] += 1
        if not equal and len(self.examples) < self.universe.limits.max_examples:
            self.examples.append(dict(symbol=symbol, version=version, sequence=sequence,
                                      owned=json.loads(actual), ticker=json.loads(expected)))
        return equal

    def add_top(self, symbol, version, top, sequence, available_ns):
        self.require_scope(symbol)
        text, version = canonical(top), str(version)
        self.db.execute('INSERT INTO tops VALUES(?,?,?,?,?)', (symbol, version, text, sequence, available_ns))
        for expected, seq in self.db.execute('SELECT top,seq FROM pending_tickers WHERE symbol=? AND version=?', (symbol, version)):
            self.compare(symbol, version, expected, text, seq)
            self.counts['compared_after_later_depth'] += 1
        self.db.execute('DELETE FROM pending_tickers WHERE symbol=? AND version=?', (symbol, version))

    def ticker(self, symbol, ticker, sequence):
        self.require_scope(symbol)
        top = [str(ticker.bid.price.value), str(ticker.bid.quantity.value),
               str(ticker.ask.price.value), str(ticker.ask.quantity.value)]
        text, version = canonical(top), str(ticker.version)
        row = self.db.execute('SELECT top FROM tops WHERE symbol=? AND version=?', (symbol, version)).fetchone()
        if row:
            return self.compare(symbol, version, text, row[0], sequence)
        self.db.execute('INSERT INTO pending_tickers VALUES(?,?,?,?)', (symbol, version, text, sequence))
        self.counts['ticker_not_comparable_on_receipt'] += 1
        return None

    def result(self):
        identities = {s: dict(unique_ids=self.db.execute('SELECT COUNT(*) FROM ids WHERE symbol=?', (s,)).fetchone()[0],
            observations=self.db.execute('SELECT COALESCE(SUM(n),0) FROM ids WHERE symbol=?', (s,)).fetchone()[0],
            fingerprints=self.db.execute('SELECT COUNT(*) FROM fingerprints WHERE symbol=?', (s,)).fetchone()[0]) for s in self.universe.symbols}
        unresolved = {s: self.db.execute('SELECT COUNT(*) FROM pending_tickers WHERE symbol=?', (s,)).fetchone()[0] for s in self.universe.symbols}
        return dict(counts=dict(sorted(self.counts.items())), identity=identities,
                    unresolved_tickers=unresolved, mismatch_examples=self.examples)

    def bind_frame(self, frame):
        symbol = self.require_scope(frame.symbol)
        if self.universe.resolve(frame.envelope.symbol) != symbol:
            raise SourceError('frame namespace differs from verified metadata')
        previous = self.lineages.get(symbol)
        if previous is not None and previous != frame.lineage_key:
            self.scope_failures[symbol] = 'SOURCE_LINEAGE_CHANGED_REQUIRES_FRESH_OWNER'
            raise SourceError('SOURCE_LINEAGE_CHANGED_REQUIRES_FRESH_OWNER')
        self.lineages[symbol] = frame.lineage_key

    def require_scope(self, symbol):
        self.universe.require(symbol)
        if symbol in self.scope_failures:
            raise SourceError(self.scope_failures[symbol])
        return symbol

    def close(self):
        self.db.commit()
        self.db.close()


def load_seeds(dataset, exchange, universe):
    candidates = {s: [] for s in universe.symbols}
    for line, row in ndjson(Path(dataset) / 'public_rest.ndjson', universe.limits.max_line_bytes):
        parsed = urlsplit(row['url'])
        if parsed.path != '/api/v3/depth':
            continue
        params = parse_qs(parsed.query)
        native = params.get('symbol', [])
        symbol = universe.resolve(native[0]) if len(native) == 1 else None
        if (symbol is None or parsed.scheme != 'https' or parsed.hostname != 'api.mexc.com'
                or row['method'] != 'GET' or row['outcome'] != 'RECEIVED' or params.get('limit') != ['2000']):
            raise SourceError('REST seed outside public acquisition contract')
        if candidates[symbol]:
            raise SourceError('multiple seeds require an explicitly separate source/owner lineage')
        start, finish = ReceiveClock(**row['started']), ReceiveClock(**row['finished'])
        if start.monotonic_after_ns > finish.monotonic_before_ns:
            raise SourceError('REST response precedes request')
        # Refuse loss of original decimal value in the owner float convention.
        for side in ('bids', 'asks'):
            for price, quantity in row['response'][side]:
                exact_float(WireNumber(price, Decimal(price)))
                exact_float(WireNumber(quantity, Decimal(quantity)))
        snapshot = exchange.parse_order_book(row['response'], symbol,
                                             exchange.safe_integer(row['response'], 'timestamp'))
        snapshot['nonce'] = exchange.safe_integer(row['response'], 'lastUpdateId')
        if structure_reason(snapshot):
            raise SourceError('owned seed structure rejected')
        if any(len(snapshot[side]) > universe.limits.max_owned_levels_per_side for side in ('bids','asks')):
            raise SourceError('RESOURCE_SEED_LEVEL_CAP')
        candidates[symbol].append(dict(snapshot=snapshot, finished_ns=finish.monotonic_after_ns,
            started_ns=start.monotonic_before_ns, line=line, requested_depth=2000,
            bid_floor=str(Decimal(str(snapshot['bids'][-1][0]))),
            ask_ceiling=str(Decimal(str(snapshot['asks'][-1][0])))))
    return {s: rows[0] for s, rows in candidates.items() if len(rows) == 1}


class OwnedL2:
    def __init__(self, seeds, index, *, exchange=None, max_buffer=None, max_levels=None):
        self.universe = index.universe
        if any(symbol not in self.universe.symbol_ids for symbol in seeds):
            raise SourceError('seed symbol outside verified acquisition universe')
        max_buffer = self.universe.limits.max_bootstrap_frames_per_symbol if max_buffer is None else max_buffer
        max_levels = self.universe.limits.max_owned_levels_per_side if max_levels is None else max_levels
        for cap in (max_buffer, max_levels):
            if type(cap) is not int or cap < 1:
                raise SourceError('explicit positive owner resource cap required')
        if (max_buffer > self.universe.limits.max_bootstrap_frames_per_symbol
                or max_levels > self.universe.limits.max_owned_levels_per_side):
            raise SourceError('owner limits exceed declared source capacity')
        self.exchange = exchange or ValidatedMexc(supervisor=BookSupervisor())
        self.exchange.book_supervisor.attach_transport(object())
        self.seeds, self.index = seeds, index
        self.max_buffer, self.max_levels = max_buffer, max_levels
        self.buffers = {s: [] for s in self.universe.symbols}
        self.buffer_bytes = {s: 0 for s in self.universe.symbols}
        self.stats = {s: Counter() for s in self.universe.symbols}
        self.failures, self.seeded = {}, set()
        self.transitions = []
        self.current_sequence = self.current_receive_ns = 0
        self.exchange.book_supervisor.listeners.append(self._transition)
        self.active_start, self.active_end = {}, {}
        self.apply_barriers = {}
        self.symbol_sequences, self.receipt_sequences, self.received_at = {}, {}, {}

    def _transition(self, event):
        # Host profiling clock/object IDs are never historical timestamps.
        clean = {k: v for k, v in event.items() if k != 'monotonic_ns'}
        clean.update(receipt_sequence=self.current_sequence,
                     apply_barrier_receive_ns=self.current_receive_ns)
        if len(self.transitions) < self.universe.limits.max_transitions:
            self.transitions.append(clean)
        if event['state'] == 'ACTIVE':
            self.active_start[event['symbol']] = self.current_receive_ns
        if event['state'] in ('INVALID', 'FAIL_STOP'):
            self.active_end[event['symbol']] = self.current_receive_ns

    def invalidate_transport(self, reason):
        for symbol in self.universe.symbols:
            self.exchange.book_supervisor.register(symbol)
        self.exchange.book_supervisor.invalidate(None, FaultKind.TRANSPORT, reason)
        for symbol in self.universe.symbols:
            self.failures[symbol] = reason

    def push_frame(self, frame):
        """Consume every received frame; isolate market-local sequences/lineages.

        Shared physical transport failure is still handled by invalidate_transport.
        A symbol's replacement source cannot reseed/reuse this owner or audit IDs.
        """
        symbol = self.universe.require(frame.symbol)
        self.current_sequence = frame.receipt.sequence
        self.current_receive_ns = frame.receipt.clock.monotonic_after_ns
        if symbol not in self.failures:
            try:
                self.index.bind_frame(frame)
                if (frame.symbol_sequence != self.symbol_sequences.get(symbol, 0) + 1
                        or frame.receipt.sequence <= self.receipt_sequences.get(symbol, 0)
                        or frame.receipt.clock.monotonic_before_ns < self.received_at.get(symbol, 0)):
                    raise SourceError('MARKET_LOCAL_RECEIPT_SEQUENCE_OR_CLOCK_REJECTED')
                self.symbol_sequences[symbol] = frame.symbol_sequence
                self.receipt_sequences[symbol] = frame.receipt.sequence
                self.received_at[symbol] = frame.receipt.clock.monotonic_after_ns
            except SourceError as error:
                self._fail(symbol, error)
                return
        if frame.envelope.depth:
            self.push(symbol, frame.envelope.depth, self.current_receive_ns, self.current_sequence)

    def _fail(self, symbol, error):
        reason = error.reason if isinstance(error, BookIntegrityError) else str(error)
        self.failures[symbol] = reason
        self.stats[symbol]['owner_rejections'] += 1
        status = self.exchange.book_supervisor.register(symbol)
        if status.state not in (BookValidity.INVALID, BookValidity.FAIL_STOP):
            self.exchange.book_supervisor.invalidate(symbol, FaultKind.BOOK_STRUCTURAL, reason)

    def _apply(self, symbol, data, sequence, receive_ns):
        status = self.exchange.book_supervisor.register(symbol)
        previous = status.nonce
        book = self.exchange.orderbooks[symbol]
        try:
            self.exchange.handle_delta(book, data)
            if status.nonce == previous:
                self.stats[symbol]['superseded_at_seed'] += 1
                return
            self.stats[symbol]['applied'] += 1
            self.apply_barriers[symbol] = max(receive_ns, self.current_receive_ns)
            self.stats[symbol]['active_applied'] += status.state is BookValidity.ACTIVE
            if any(len(book[side]) > self.max_levels for side in ('bids', 'asks')):
                raise SourceError('RESOURCE_BOOK_LEVEL_CAP')
            self.stats[symbol]['max_bid_levels'] = max(self.stats[symbol]['max_bid_levels'], len(book['bids']))
            self.stats[symbol]['max_ask_levels'] = max(self.stats[symbol]['max_ask_levels'], len(book['asks']))
            top = [str(Decimal(str(book[side][0][i]))) for side in ('bids', 'asks') for i in (0, 1)]
            self.index.add_top(symbol, status.nonce, top, sequence, max(receive_ns, self.current_receive_ns))
        except (BookIntegrityError, ValueError, RuntimeError, sqlite3.IntegrityError) as error:
            self._fail(symbol, error)

    def push(self, symbol, depth, receive_ns, sequence):
        self.universe.require(symbol)
        self.current_sequence, self.current_receive_ns = sequence, receive_ns
        stats = self.stats[symbol]
        stats['wire_depth_frames'] += 1
        if symbol in self.failures:
            stats['quarantined'] += 1
            return
        data = dict(fromVersion=str(depth.from_version), toVersion=str(depth.to_version),
            asks=[dict(price=x.price.text, quantity=x.quantity.text) for x in depth.asks],
            bids=[dict(price=x.price.text, quantity=x.quantity.text) for x in depth.bids])
        # Validate conversion at the ownership boundary, including explicit zeros.
        for item in depth.asks + depth.bids:
            exact_float(item.price)
            exact_float(item.quantity)
        if symbol not in self.seeded:
            buffer, seed = self.buffers[symbol], self.seeds.get(symbol)
            buffer.append((data, sequence, receive_ns))
            self.buffer_bytes[symbol] += len(canonical(data).encode('utf-8'))
            stats['max_buffer_frames'] = max(stats['max_buffer_frames'], len(buffer))
            if (len(buffer) > self.max_buffer or self.buffer_bytes[symbol] > self.universe.limits.max_bootstrap_bytes_per_symbol):
                self._fail(symbol, SourceError('RESOURCE_BOOTSTRAP_BUFFER_CAP'))
                buffer.clear()
                self.buffer_bytes[symbol] = 0
                return
            if seed is None:
                # Archive absence is future knowledge; a prefix stays bootstrapping
                # until an explicit resource/deadline boundary, never uses EOF early.
                stats['awaiting_seed'] += 1
                return
            if receive_ns < seed['finished_ns']:
                return
            book = self.exchange.order_book()
            self.exchange.orderbooks[symbol] = book
            try:
                selected = self.exchange.get_cache_index(seed['snapshot'], [r[0] for r in buffer])
                if selected < 0:
                    raise SourceError('SNAPSHOT_BEHIND_CACHE')
                self.exchange.book_supervisor.seeded(symbol, seed['snapshot'], book, 2000)
                book.reset(seed['snapshot'])
                self.exchange._book_symbols[id(book)] = symbol
                self.seeded.add(symbol)
                stats['seeded'] = 1
                stats['superseded_by_cache_selection'] += selected
                for pending in buffer[selected:]:
                    if symbol in self.failures:
                        break
                    self._apply(symbol, *pending)
                buffer.clear()
                self.buffer_bytes[symbol] = 0
            except (BookIntegrityError, ValueError) as error:
                self._fail(symbol, error)
                buffer.clear()
                self.buffer_bytes[symbol] = 0
        else:
            self._apply(symbol, data, sequence, receive_ns)

    def view(self, symbol):
        """Prefix-only owned state. No historical availability or total-depth claim."""
        self.universe.require(symbol)
        status = self.exchange.book_supervisor.register(symbol)
        return dict(state=status.state.value, usable=status.state is BookValidity.ACTIVE,
                    nonce=status.nonce, lineage=status.book_lineage_id,
                    apply_barrier_receive_ns=self.apply_barriers.get(symbol),
                    failure=self.failures.get(symbol))

    def result(self):
        return dict(symbols={s: self.view(s) | dict(counts=dict(sorted(self.stats[s].items())),
            status='NOT_EVALUABLE' if self.failures.get(s, '').startswith('RESOURCE_') else
                'FAIL' if s in self.failures else 'PASS' if self.stats[s]['active_applied'] else 'NOT_EVALUABLE',
            active_start_receive_ns=self.active_start.get(s), active_end_receive_ns=self.active_end.get(s),
            native_classifications={kind: count for (symbol, kind), count in self.exchange.book_supervisor.native_counts.items() if symbol == s})
            for s in self.universe.symbols}, transitions=self.transitions)
