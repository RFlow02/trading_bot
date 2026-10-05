"""Instance-only deep bootstrap and paired telemetry over the validated patch."""

import hashlib
import json
import time

from research.mexc_book_coverage_models import PairedCoverageBook
from research.mexc_book_patch import PatchedInstrumentedMexc


class DeepCoverageMexc(PatchedInstrumentedMexc):
    def __init__(self, experiment, ccxt_config=None):
        super().__init__(ccxt_config or {})
        self.experiment = experiment
        self.coverage_pair = None
        self.coverage_started_ns = None
        self.coverage_events = []
        self.decoded_push_digest = hashlib.sha256()
        self.callback_elapsed_ms = []
        self.snapshot_requests = []
        self.model_checks = []
        self.coverage_error = None
        self._coverage_bootstrapping = False

    def _observe(self, data, symbol, exchange_timestamp_ms=None, receive_ns=None, phase='LIVE'):
        if len(self.coverage_events) >= self.experiment['max_native_pushes_per_trial']:
            raise RuntimeError('bounded native push capacity exceeded; trial failed, no silent drop')
        row = super()._observe(data, symbol, exchange_timestamp_ms, receive_ns, phase)
        delta = self._frozen_delta(data)
        self.coverage_events.append(dict(index=row['index'], from_version=row['from_version'], to_version=row['to_version'],
            received_monotonic_ns=row['received_monotonic_ns'], phase=phase, delta=delta))
        self.decoded_push_digest.update(json.dumps(delta, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()+b'\n')
        return row

    def get_cache_index(self, orderbook, cache):
        index = super().get_cache_index(orderbook, cache)
        if index >= 0:
            if self.coverage_pair is not None:
                raise RuntimeError('unexpected repeated bootstrap in one independent trial')
            self.coverage_started_ns = self.bootstrap_attempts[-1]['selected_monotonic_ns']
            self.coverage_pair = PairedCoverageBook(orderbook, self.experiment['shallow_depth'],
                band_percent=self.experiment['depth_band_percent'], thresholds=self.experiment['coverage_thresholds'], processor=self)
        return index

    def handle_delta(self, orderbook, delta):
        super().handle_delta(orderbook, delta)
        if self.coverage_pair is not None:
            applied = self.coverage_pair.apply(delta)
            row = self._frame_by_delta_id[id(delta)]
            if applied and row['phase'] == 'LIVE':
                self.coverage_pair.observe((time.monotonic_ns()-self.coverage_started_ns)/1e9, 'LIVE')

    def handle_order_book(self, client, message):
        start = time.monotonic_ns()
        try:
            return super().handle_order_book(client, message)
        except Exception as exception:
            self.coverage_error = f'{type(exception).__name__}: {exception}'
            symbol = self.safe_symbol(self.safe_string_2(message, 's', 'symbol'))
            client.reject(exception, 'orderbook:'+symbol)
        finally:
            self.callback_elapsed_ms.append((time.monotonic_ns()-start)/1e6)

    async def load_order_book(self, client, messageHash, symbol, limit=None, params=None):
        self._coverage_bootstrapping = True
        try:
            # The inherited retry limit is set to one by the public factory.
            return await super().load_order_book(client, messageHash, symbol, self.experiment['deep_rest_limit'], params)
        finally:
            self._coverage_bootstrapping = False
            if self.coverage_pair is not None:
                self.coverage_pair.observe((time.monotonic_ns()-self.coverage_started_ns)/1e9, 'POST_SPLICE')
                self.check_actual_model()

    async def fetch_order_book(self, symbol, limit=None, params=None):
        start = time.monotonic_ns()
        row = dict(phase='BOOTSTRAP' if self._coverage_bootstrapping else 'REFERENCE', requested_limit=limit,
                   started_monotonic_ns=start, error=None)
        self.snapshot_requests.append(row)
        try:
            book = await super().fetch_order_book(symbol, limit, {} if params is None else params)
            row.update(nonce=book.get('nonce'), bid_count=len(book['bids']), ask_count=len(book['asks']))
            return book
        except Exception as exception:
            row['error'] = f'{type(exception).__name__}: {exception}'
            raise
        finally:
            row['completed_monotonic_ns'] = time.monotonic_ns()
            row['elapsed_ms'] = (row['completed_monotonic_ns']-start)/1e6

    def check_actual_model(self):
        actual = self.orderbooks.get(self.experiment['symbol'])
        model = self.coverage_pair.deep if self.coverage_pair else None
        matches = bool(actual is not None and model is not None and actual.get('nonce') == model.get('nonce') and
                       all([list(level[:2]) for level in actual[side]] == [list(level[:2]) for level in model[side]]
                           for side in ('bids', 'asks')))
        self.model_checks.append(dict(monotonic_ns=time.monotonic_ns(), matches=matches))
        return matches
