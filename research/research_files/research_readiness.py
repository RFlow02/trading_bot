"""Bounded Research checkpoints; quote readiness never invents a trade or V1 PASS."""
from dataclasses import fields
import json
import math
import time

from market_data.market_files.market_state import MarketState
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_client import is_state_ready, is_state_fresh


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def fresh(raw, name, now, limit):
    value = raw.get(name)
    return number(value) and number(now) and 0 <= now - value <= limit


def capabilities(raw, now, limits=(2000, 2000, 2000)):
    status = raw.get('_book_status')
    ticker = (all(number(raw.get(k)) for k in ('best_bid', 'best_ask', 'bid_quantity', 'ask_quantity'))
              and raw['best_ask'] >= raw['best_bid'] > 0
              and raw['bid_quantity'] >= 0 and raw['ask_quantity'] >= 0
              and number(raw.get('ticker_timestamp_ms')) and raw['ticker_timestamp_ms'] >= 0
              and fresh(raw, 'ticker_received_ms', now, limits[0]))
    book = (status is not None and status.state is BookValidity.ACTIVE
            and status.book_lineage_id > 0 and status.transport_generation > 0
            and all(number(raw.get(k)) and raw[k] > 0 for k in ('bid_depth', 'ask_depth'))
            and number(raw.get('depth_timestamp_ms')) and raw['depth_timestamp_ms'] >= 0
            and fresh(raw, 'depth_received_ms', now, limits[1]))
    trade = (number(raw.get('trade_timestamp_ms')) and raw['trade_timestamp_ms'] >= 0
             and fresh(raw, 'trade_received_ms', now, limits[2]))
    return dict(BOOK_READY=bool(book), TICKER_READY=bool(ticker), TRADE_READY=bool(trade),
                MARKOUT_READY=bool(ticker and trade))


class CapabilityObservation:
    def __init__(self, limits=(2000, 2000, 2000), *, row_limit=4096, byte_limit=8*1024*1024,
                 allow_quote_admission=True):
        if type(row_limit) is not int or not 1 <= row_limit <= 4096:
            raise ValueError('checkpoint row limit must be in [1,4096] per symbol')
        if type(byte_limit) is not int or not 1024 <= byte_limit <= 8*1024*1024:
            raise ValueError('checkpoint bytes must be in [1024,8MiB]')
        self.limits, self.row_limit, self.byte_limit = limits, row_limit, byte_limit
        self.rows, self.errors, self.counts = [], [], {}
        self.bytes = 0
        self.allow_quote_admission = allow_quote_admission

    def quotes_ready(self, raw, now):
        caps = capabilities(raw, now, self.limits)
        return self.allow_quote_admission and caps['BOOK_READY'] and caps['TICKER_READY']

    def capture_snapshot(self,symbol,*,monotonic_ns,wall_ms,raw,capabilities,lineage):
        """Explicit HL checkpoint, not a MEXC supervisor/nonce or invented heartbeat.

        The adapter supplies the actual state and capability evaluation. Both live
        and offline paths use the same bounded V2 observation container.
        """
        try:
            if self.errors:return
            row=dict(sequence=len(self.rows)+1,symbol=symbol,phase='OBSERVATION',venue='HYPERLIQUID_SPOT',
                monotonic_ns=monotonic_ns,wall_ms=wall_ms,raw=raw,capabilities=capabilities,lineage=lineage)
            self._append_bounded(symbol,row)
        except Exception as error:self.errors.append(type(error).__name__+': '+str(error))

    def _append_bounded(self,symbol,row):
        if self.counts.get(symbol,0)>=self.row_limit:raise ValueError('CHECKPOINT_ROW_CAPACITY')
        size=len(json.dumps(row,allow_nan=False,separators=(',', ':')).encode())
        if self.bytes+size>self.byte_limit:raise ValueError('CHECKPOINT_BYTE_CAPACITY')
        self.rows.append(row);self.bytes+=size;self.counts[symbol]=self.counts.get(symbol,0)+1

    def capture(self, symbol, stream, now, phase):
        try:
            if self.errors:
                return
            if self.counts.get(symbol, 0) >= self.row_limit:
                raise ValueError('CHECKPOINT_ROW_CAPACITY')
            raw = stream['raw_state']
            status = raw.get('_book_status')
            pending = stream['trade_events'] if phase == 'OBSERVATION' else ()
            if len(pending) > 256:
                raise ValueError('CHECKPOINT_TRADE_CAPACITY')
            snapshot = {f.name: raw.get(f.name) for f in fields(MarketState)
                        if f.name not in ('symbol', 'local_timestamp_ms')}
            snapshot['flow_updated_ms'] = raw.get('flow_updated_ms')
            row = dict(sequence=len(self.rows)+1, symbol=symbol, phase=phase,
                       wall_ms=now, monotonic_ns=time.monotonic_ns(), raw=snapshot,
                       pending_trade_events=list(pending), capabilities=capabilities(raw, now, self.limits),
                       native_ready=is_state_ready(raw), native_fresh=is_state_fresh(raw, now, *self.limits),
                       book_validity=status.state.value if status is not None else 'UNKNOWN',
                       book_lineage_id=status.book_lineage_id if status is not None else None,
                       transport_generation=status.transport_generation if status is not None else None)
            self._append_bounded(symbol,row)
        except Exception as error:
            self.errors.append(type(error).__name__ + ': ' + str(error))

    def summary(self):
        return dict(schema='STARK_RESEARCH_CAPABILITIES_V1',
                    status='COMPLETE' if self.rows and not self.errors else 'UNAVAILABLE',
                    errors=list(self.errors), limits_ms=list(self.limits),
                    checkpoint_bytes=self.bytes, checkpoints=list(self.rows),
                    meaning='RESEARCH_CHANNEL_EVIDENCE_NOT_V1_PROMOTION; MARKOUT_READY_IS_NOT_A_MATCH')


def safe_summary(observation):
    try:
        result = observation.summary()
        if not isinstance(result,dict) or result.get('status') not in ('COMPLETE','UNAVAILABLE'):
            raise ValueError('malformed capability summary')
        return result
    except Exception as error:
        return dict(status='UNAVAILABLE',errors=[type(error).__name__+': '+str(error)],checkpoints=[])
