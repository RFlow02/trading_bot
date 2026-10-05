"""Schema-2 bounded copy; cap rejection is explicit loss, never truncation."""
import time
from replay.replay_files.raw_market_recorder import RawMarketRecorder
from replay.replay_files.raw_market_models import RawRecordType,StreamEventType
from replay.replay_files.validated_market_models import (
    BookRecordSettings,ValidatedBookData,ValidatedSessionStart,ValidatedStreamEvent,ValidatedRawMarketRecord,
)
from market_data.market_files.book_integrity import BookValidity,FaultKind
from market_data.market_files.validated_mexc import CCXT_VERSION,SOURCE_PINS


def bounded_book_copy(book,settings):
    result={}
    for side in ('bids','asks'):
        source=book[side]
        if not source: raise ValueError('empty validated book')
        touch=source[0][0]
        cutoff=touch*(1-settings.band_bps/10000 if side=='bids' else 1+settings.band_bps/10000)
        levels=[]
        for level in source:
            if (level[0]<cutoff if side=='bids' else level[0]>cutoff): break
            if len(levels)==settings.max_levels_per_side: raise ValueError('RECORD_CAP_EXCEEDED: '+side)
            levels.append(tuple(level))
        result[side]=tuple(levels)
    return result


class ValidatedMarketRecorder(RawMarketRecorder):
    record_class=ValidatedRawMarketRecord

    def __init__(self,path,symbols,supervisor,queue_capacity=10000,*,settings=BookRecordSettings(),session_id=None):
        super().__init__(path,tuple(symbols),queue_capacity,session_id=session_id,ccxt_version=CCXT_VERSION,
            book_subscription_limit=2000,ccxt_new_updates=True)
        self.supervisor,self.settings=supervisor,settings
        self._metadata=ValidatedSessionStart(tuple(symbols),0,queue_capacity,self._metadata.python_version,
            CCXT_VERSION,2000,True,ccxt_source_sha256=SOURCE_PINS['mexc'],record_band_bps=settings.band_bps,
            record_safety_margin_bps=settings.safety_margin_bps,record_max_levels_per_side=settings.max_levels_per_side,
            book_recovery_policy=supervisor.book_policy.value,transport_recovery_policy=supervisor.transport_policy.value)
        self.record_class(RawRecordType.SESSION_START,self.session_id,self._metadata)
        self.blocked_record_count=0; self.recording_gap_symbols=set()
        self.max_queue_backlog=0; self.recorded_levels={s:{'bids':0,'asks':0} for s in symbols}
        supervisor.listeners.append(self.record_validity_transition)

    def _can_enqueue(self):
        self.max_queue_backlog=max(self.max_queue_backlog,self._queue.qsize())
        return super()._can_enqueue()

    def _stream_event_payload(self,event,symbol,generation,reason):
        status=self.supervisor.register(symbol)
        channels=('ticker','trades','depth') if event in (StreamEventType.STREAM_START,StreamEventType.STREAM_STOP,StreamEventType.STREAM_FAILURE) or status.fault_kind is FaultKind.TRANSPORT else ('depth',)
        recording_event=bool(reason and (reason.startswith('BOOK_RECORD_REJECTED:') or reason=='RECORDING_CONTRACT_RESTORED'))
        if recording_event: channels=('depth',)
        return ValidatedStreamEvent(event,time.time_ns()//1_000_000,time.monotonic_ns(),reason,channels,
            'RECORDING' if recording_event else status.fault_kind.value if status.fault_kind else None,status.book_lineage_id,status.transport_generation,
            status.state.value,status.recovery_attempts)

    def record_validity_transition(self,row):
        symbol=row['symbol']
        if symbol not in self._generations or (symbol,self._generations[symbol]) not in self._active: return
        event=StreamEventType.DATA_INVALID_GAP if row['state']=='INVALID' else StreamEventType.DATA_VALID if row['state']=='ACTIVE' else StreamEventType.BOOK_STATE
        if event is StreamEventType.DATA_INVALID_GAP: self.mark_incomplete('explicit data-invalid intervals; missed trades not reconstructible')
        self.record_stream_event(symbol,self._generations[symbol],event,row.get('reason'))

    def _transport_allowed(self,symbol):
        status=self.supervisor.register(symbol)
        return status.fault_kind is not FaultKind.TRANSPORT or status.state is BookValidity.ACTIVE

    def record_ticker(self,symbol,generation,ticker,wall_ms,mono_ns):
        if not self._transport_allowed(symbol): self.blocked_record_count+=1; return False
        return super().record_ticker(symbol,generation,ticker,wall_ms,mono_ns)

    def record_trade(self,symbol,generation,trade,wall_ms,mono_ns):
        if not self._transport_allowed(symbol): self.blocked_record_count+=1; return False
        return super().record_trade(symbol,generation,trade,wall_ms,mono_ns)

    def record_book(self,symbol,generation,book,wall_ms,mono_ns):
        status=self.supervisor.register(symbol)
        if status.state is not BookValidity.ACTIVE:
            self.blocked_record_count+=1; return False
        def payload():
            copy=bounded_book_copy(book,self.settings)
            value=ValidatedBookData(copy['bids'],copy['asks'],book.get('nonce'),book.get('sequence'),book.get('checksum'),
                status.book_lineage_id,status.transport_generation,self.settings.band_bps,self.settings.max_levels_per_side,
                book['bids'][0][0],book['asks'][0][0])
            if book.get('nonce')!=status.nonce: raise ValueError('record nonce differs from active supervisor')
            self.recorded_levels[symbol]={side:len(copy[side]) for side in ('bids','asks')}
            if symbol in self.recording_gap_symbols:
                self.record_stream_event(symbol,generation,StreamEventType.DATA_VALID,'RECORDING_CONTRACT_RESTORED')
                self.recording_gap_symbols.remove(symbol)
            return value
        accepted=self._record_market(RawRecordType.MARKET_BOOK,symbol,generation,book,payload,wall_ms,mono_ns)
        if not accepted and self.health.rejected_event_count and symbol not in self.recording_gap_symbols:
            self.recording_gap_symbols.add(symbol)
            self.record_stream_event(symbol,generation,StreamEventType.DATA_INVALID_GAP,'BOOK_RECORD_REJECTED: '+str(self.health.last_rejection))
        return accepted

    async def close(self,reason='NORMAL'):
        try: return await super().close(reason)
        finally:
            if self.record_validity_transition in self.supervisor.listeners: self.supervisor.listeners.remove(self.record_validity_transition)
