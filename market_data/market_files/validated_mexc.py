"""Repository-owned pinned public spot book adapter; recovery is opt-in supervision."""
import asyncio
from collections import deque
import hashlib
import inspect
import time

import ccxt
import ccxt.pro
from ccxt.async_support.base.exchange import Exchange
from ccxt.async_support.base.ws.client import Client
from market_data.market_files.book_integrity import BookSupervisor, BookValidity, FaultKind, BookIntegrityError
from common.mexc_book_protocol import patched_cache_index, apply_tail_delta

CCXT_VERSION = '4.5.78'
SOURCE_PINS = {
    'mexc': 'f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4',
    'exchange': 'a65c5c2fd4091a28317da3c7608af6731f6d60c8901a90f68405f6582875e49a',
    'client': '338bba38c5f506be26dc68b056408147f7aa40e72c0cd800038e7edb020c9e5c',
}


def native_version(delta, names):
    for name in names:
        value = delta.get(name)
        if value is not None:
            if type(value) is int and value >= 0: return value
            if type(value) is str and value.isascii() and value.isdecimal(): return int(value)
            return None
    return None


def verify_installed_source():
    if ccxt.__version__ != CCXT_VERSION: raise ValueError('MEXC adoption requires reviewed CCXT 4.5.78')
    for name, cls in (('mexc', ccxt.pro.mexc), ('exchange', Exchange), ('client', Client)):
        if hashlib.sha256(inspect.getsource(cls).encode()).hexdigest() != SOURCE_PINS[name]:
            raise ValueError('installed lifecycle source differs from adoption pin: ' + name)


class ValidatedMexc(ccxt.pro.mexc):
    def __init__(self, config=None, *, supervisor=None):
        verify_installed_source()
        super().__init__(config or {'newUpdates': True, 'enableRateLimit': True})
        self.clients = {}
        self.orderbooks = {}
        if any(getattr(self, key, None) for key in ('apiKey', 'secret', 'password', 'uid')): raise ValueError('public-only adapter disallows credentials')
        self.options['defaultType'] = 'spot'
        self.options['watchOrderBook'] = dict(self.options.get('watchOrderBook', {}), frequency='100ms', maxRetries=1)
        self.enableRateLimit = True
        self.book_supervisor = supervisor or BookSupervisor()
        self.bootstrap_tasks = {}
        self.snapshot_request_count = 0
        self.snapshot_errors = deque(maxlen=30)
        self.ack_evidence = deque(maxlen=20)
        self.callback_ms = deque(maxlen=200000)
        self.receive_to_update_ms = deque(maxlen=200000)
        self.callback_count = 0
        self._delta_received_ns = {}
        self.bootstrap_evidence = deque(maxlen=50)
        self._book_symbols = {}
        self._intentional_close = False
        self._context_transport_healthy = True

    def client(self, url):
        client = super().client(url)
        if url == self.urls['api']['ws']['spot']: self.book_supervisor.attach_transport(client)
        return client

    def on_error(self, client, error):
        if not self._intentional_close and client is self.book_supervisor.current_client:
            self._context_transport_healthy = False
            self.book_supervisor.invalidate(None, FaultKind.TRANSPORT, f'{type(error).__name__}: {error}')
        super().on_error(client, error)

    def on_close(self, client, error):
        if not self._intentional_close and client is self.book_supervisor.current_client:
            self._context_transport_healthy = False
            self.book_supervisor.invalidate(None, FaultKind.TRANSPORT, 'CONNECTION_CLOSE: ' + str(error))
        super().on_close(client, error)

    def on_connected(self, client, message=None):
        super().on_connected(client, message)
        if client is self.book_supervisor.current_client:
            self._context_transport_healthy = True
            self.book_supervisor.transport_healthy = True

    async def watch_order_book(self, symbol, limit=None, params=None):
        if self.markets is None: await self.load_markets()
        symbol = self.market(symbol)['symbol']
        if self.market(symbol).get('spot') is not True: raise ValueError('validated adapter supports public spot only')
        status = self.book_supervisor.register(symbol)
        while status.state not in (BookValidity.INVALID, BookValidity.FAIL_STOP):
            book = await super().watch_order_book(symbol, None, {} if params is None else params)
            if self.book_supervisor.consumable(symbol): return book
        raise BookIntegrityError(symbol, status.fault_kind or FaultKind.BOOTSTRAP, status.invalidation_reason or 'NOT_ACTIVE')

    def _check_channel(self, symbol):
        status = self.book_supervisor.register(symbol)
        if not self._context_transport_healthy and status.fault_kind is FaultKind.TRANSPORT:
            raise BookIntegrityError(symbol, FaultKind.TRANSPORT, status.invalidation_reason or 'TRANSPORT_UNAVAILABLE')

    async def watch_ticker(self, symbol, params=None):
        self._check_channel(symbol)
        return await super().watch_ticker(symbol, {} if params is None else params)

    async def watch_trades(self, symbol, since=None, limit=None, params=None):
        self._check_channel(symbol)
        return await super().watch_trades(symbol, since, limit, {} if params is None else params)

    def handle_order_book_subscription(self, client, message):
        if self._intentional_close or (self.book_supervisor.current_client is not None and client is not self.book_supervisor.current_client): return
        before = {key: id(book) for key, book in self.orderbooks.items()}
        super().handle_order_book_subscription(client, message)
        self.ack_evidence.append(dict(raw=message.copy(), before=before,
            after={key: id(book) for key, book in self.orderbooks.items()},
            unexpected_keys=sorted(set(self.orderbooks)-set(self.book_supervisor.books))))
        for symbol, status in self.book_supervisor.books.items():
            if status.state is BookValidity.ACTIVE and id(self.orderbooks.get(symbol)) != status.seed_object_id:
                self.book_supervisor.invalidate(symbol, FaultKind.BOOK_STRUCTURAL, 'ACK_REPLACED_ACTIVE_BOOK')

    def handle_order_book(self, client, message):
        if self._intentional_close or (self.book_supervisor.current_client is not None and client is not self.book_supervisor.current_client): return
        started = time.monotonic_ns()
        symbol = self.safe_symbol(self.safe_string_2(message, 's', 'symbol'))
        status = self.book_supervisor.register(symbol)
        if status.state in (BookValidity.INVALID, BookValidity.FAIL_STOP):
            self.book_supervisor.quarantined_pushes[symbol] += 1
            return
        if status.state is BookValidity.ACTIVE and id(self.orderbooks.get(symbol)) != status.seed_object_id:
            self.book_supervisor.invalidate(symbol, FaultKind.BOOK_STRUCTURAL, 'SILENT_BOOK_REPLACEMENT')
            client.reject(BookIntegrityError(symbol, FaultKind.BOOK_STRUCTURAL, 'SILENT_BOOK_REPLACEMENT'), 'orderbook:' + symbol)
            return
        try:
            data = self.safe_dict_n(message, ['d', 'data', 'publicAggreDepths'])
            self._delta_received_ns[id(data)] = started
            if symbol in self.orderbooks: self._book_symbols[id(self.orderbooks[symbol])] = symbol
            super().handle_order_book(client, message)
            if symbol in self.orderbooks: self._book_symbols[id(self.orderbooks[symbol])] = symbol
        finally:
            self.callback_ms.append((time.monotonic_ns() - started) / 1e6)
            self.callback_count += 1

    def get_cache_index(self, book, cache):
        return patched_cache_index(self, book, cache)

    def handle_delta(self, book, delta):
        symbol = self._book_symbols.get(id(book))
        if symbol is None: raise RuntimeError('unowned book cannot be applied')
        head = native_version(delta, ['fromVersion', 'version', 'r'])
        tail = native_version(delta, ['toVersion', 'version', 'r'])
        if not self.book_supervisor.before_delta(symbol, head, tail): return
        start = time.monotonic_ns()
        apply_tail_delta(self, book, delta)
        self.book_supervisor.applied(symbol, book)
        self.receive_to_update_ms.append((time.monotonic_ns() - self._delta_received_ns.pop(id(delta), start)) / 1e6)

    async def load_order_book(self, client, messageHash, symbol, limit=None, params=None):
        task = asyncio.current_task()
        self.bootstrap_tasks[symbol] = task
        stored = self.orderbooks.get(symbol)
        try:
            if stored is None: raise BookIntegrityError(symbol, FaultKind.BOOTSTRAP, 'NO_BOOK')
            self.snapshot_request_count += 1
            snapshot = await asyncio.wait_for(self.fetch_order_book(symbol, 2000, {} if params is None else params), self.timeout / 1000)
            if self._intentional_close or (self.book_supervisor.current_client is not None and client is not self.book_supervisor.current_client): return
            if self.orderbooks.get(symbol) is not stored: return  # retired bootstrap cannot revive a reset book
            status = self.book_supervisor.register(symbol)
            if status.state not in (BookValidity.BOOTSTRAPPING, BookValidity.RESEEDING): return
            cache = stored.cache
            index = self.get_cache_index(snapshot, cache)
            if index < 0: raise BookIntegrityError(symbol, FaultKind.BOOTSTRAP, 'SNAPSHOT_BEHIND_CACHE')
            self.book_supervisor.seeded(symbol, snapshot, stored, 2000)
            self._book_symbols[id(stored)] = symbol
            stored.reset(snapshot)
            self.bootstrap_evidence.append(dict(symbol=symbol, requested_depth=2000, snapshot_nonce=snapshot['nonce'],
                bid_levels=len(snapshot['bids']), ask_levels=len(snapshot['asks']), selected_index=index,
                book_lineage_id=status.book_lineage_id, transport_generation=status.transport_generation))
            self.handle_deltas(stored, cache[index:])
            cache.clear()
            client.resolve(stored, messageHash)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if self._intentional_close or self.orderbooks.get(symbol) is not stored or (self.book_supervisor.current_client is not None and client is not self.book_supervisor.current_client): return
            self.snapshot_errors.append(f'{type(error).__name__}: {error}')
            status = self.book_supervisor.register(symbol)
            if status.state not in (BookValidity.INVALID, BookValidity.FAIL_STOP):
                self.book_supervisor.invalidate(symbol, FaultKind.BOOTSTRAP, f'{type(error).__name__}: {error}')
            client.reject(error, messageHash)  # local bootstrap failure never deletes the shared Client
        finally:
            if self.bootstrap_tasks.get(symbol) is task: self.bootstrap_tasks.pop(symbol, None)

    async def reset_symbol_book(self, symbol):
        status = self.book_supervisor.register(symbol)
        client = self.clients.get(self.urls['api']['ws']['spot'])
        if status.fault_kind is FaultKind.TRANSPORT or not self.book_supervisor.transport_healthy or client is None or client.closed():
            raise BookIntegrityError(symbol, FaultKind.TRANSPORT, 'symbol reset requires the healthy shared transport')
        if status.state is not BookValidity.RESEEDING:
            raise BookIntegrityError(symbol, FaultKind.EXPLICIT_INVALIDATION, 'explicit invalidation/reseed transition required')
        task = self.bootstrap_tasks.get(symbol)
        if task is not None and task is not asyncio.current_task():
            task.cancel(); await asyncio.gather(task, return_exceptions=True)
        message_hash = 'orderbook:' + symbol
        future = client.futures.pop(message_hash, None)
        if future is not None and not future.done(): future.cancel()
        client.rejections.pop(message_hash, None)
        client.subscriptions.pop(message_hash, None)
        old = self.orderbooks.pop(symbol, None)
        if old is not None:
            self._book_symbols.pop(id(old), None)
            for delta in old.cache: self._delta_received_ns.pop(id(delta), None)
        self.orderbooks[symbol] = self.order_book()
        self._book_symbols[id(self.orderbooks[symbol])] = symbol

    async def close(self):
        self._intentional_close = True
        tasks = [task for task in self.bootstrap_tasks.values() if task is not asyncio.current_task()]
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await super().close()
