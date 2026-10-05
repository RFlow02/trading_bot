"""Schema 2: explicit bounded representation and trusted lineage evidence."""
from dataclasses import dataclass, field, fields
import math
from replay.replay_files.raw_market_models import (
    BookData, SessionStart, StreamEvent, StreamEventType, RawMarketRecord, RawRecordType,
    ReceiveTiming, TickerData, TradeData, ClockSample, SessionEnd,
)


@dataclass(frozen=True)
class BookRecordSettings:
    band_bps: float = 100.0
    max_levels_per_side: int = 5000
    required_consumer_band_bps: float = field(default=50.0, init=False)

    def __post_init__(self):
        if type(self.band_bps) not in (int,float) or not math.isfinite(self.band_bps) or not 50 < self.band_bps < 10000:
            raise ValueError('record band must exceed the required 50 bps with an explicit margin')
        if type(self.max_levels_per_side) is not int or self.max_levels_per_side < 1: raise ValueError('positive recording cap required')

    @property
    def safety_margin_bps(self): return self.band_bps - self.required_consumer_band_bps


@dataclass(frozen=True)
class ValidatedSessionStart(SessionStart):
    ccxt_source_sha256: str = ''
    record_band_bps: float = 100.0
    record_safety_margin_bps: float = 50.0
    record_max_levels_per_side: int = 5000
    book_recovery_policy: str = 'FAIL_STOP'
    transport_recovery_policy: str = 'FAIL_STOP'
    format_id: str = field(default='RAW_MARKET_RECORDER_V2', init=False)
    book_contract: str = field(default='BAND_LIMITED_VALIDATED_MEXC_STATE', init=False)
    book_continuity_verifiable: bool = field(default=True, init=False)
    book_source: str = field(default='ccxt_mexc_toversion_deep_v1', init=False)
    book_patch_id: str = field(default='toVersion_v1', init=False)
    bootstrap_depth_levels: int = field(default=2000, init=False)
    record_book_policy: str = field(default='SIDE_TOUCH_BAND', init=False)
    record_truncated: bool = field(default=False, init=False)
    book_lineage_semantics: str = field(default='AUTHORITATIVE_SEED_PER_SYMBOL', init=False)
    stream_generation_semantics: str = field(default='SYMBOL_TASK_BUNDLE_RESTART_NOT_BOOK_LINEAGE', init=False)

    def __post_init__(self):
        super().__post_init__()
        settings=BookRecordSettings(self.record_band_bps,self.record_max_levels_per_side)
        if self.record_safety_margin_bps != settings.safety_margin_bps: raise ValueError('record margin differs from frozen consumer requirement')
        if len(self.ccxt_source_sha256)!=64 or any(c not in '0123456789abcdef' for c in self.ccxt_source_sha256): raise ValueError('source hash required')
        if self.book_recovery_policy not in ('FAIL_STOP','SYMBOL_INVALIDATE_RESEED') or self.transport_recovery_policy not in ('FAIL_STOP','SHARED_EXCHANGE_RESEED'):
            raise ValueError('invalid recovery scope metadata')


@dataclass(frozen=True)
class ValidatedBookData(BookData):
    book_lineage_id: int = 0
    transport_generation: int = 0
    record_band_bps: float = 100.0
    record_max_levels_per_side: int = 5000
    recorded_bid_touch: float = 0.0
    recorded_ask_touch: float = 0.0
    book_contract: str = field(default='BAND_LIMITED_VALIDATED_MEXC_STATE', init=False)
    continuity_status: str = field(default='VALIDATED_CONTIGUOUS_LINEAGE', init=False)
    book_validity: str = field(default='ACTIVE', init=False)
    record_book_policy: str = field(default='SIDE_TOUCH_BAND', init=False)
    record_truncated: bool = field(default=False, init=False)

    def __post_init__(self):
        super().__post_init__()
        BookRecordSettings(self.record_band_bps,self.record_max_levels_per_side)
        if type(self.nonce) is not int or self.nonce < 0: raise ValueError('validated book requires integer tail nonce')
        for value in (self.book_lineage_id,self.transport_generation):
            if type(value) is not int or value<1: raise ValueError('positive lineage/transport required')
        if not self.bids or not self.asks or self.recorded_bid_touch != self.bids[0][0] or self.recorded_ask_touch != self.asks[0][0]:
            raise ValueError('recorded touches must match bounded ladders')
        if self.recorded_bid_touch >= self.recorded_ask_touch: raise ValueError('validated record cannot be crossed')
        for side in ('bids','asks'):
            levels=getattr(self,side)
            if len(levels)>self.record_max_levels_per_side: raise ValueError('recording cap exceeded')
            previous=None
            touch=self.recorded_bid_touch if side=='bids' else self.recorded_ask_touch
            cutoff=touch*(1-self.record_band_bps/10000 if side=='bids' else 1+self.record_band_bps/10000)
            for row in levels:
                p,q=row[:2]
                if p<=0 or q<=0 or (p<cutoff if side=='bids' else p>cutoff): raise ValueError('level outside declared recording contract')
                if previous is not None and (p>=previous if side=='bids' else p<=previous): raise ValueError('unsorted validated record')
                previous=p


@dataclass(frozen=True)
class ValidatedStreamEvent(StreamEvent):
    channels: tuple[str,...] = ('ticker','trades','depth')
    fault_kind: str | None = None
    book_lineage_id: int = 0
    transport_generation: int = 0
    book_validity: str = 'BOOTSTRAPPING'
    recovery_attempts: int = 0
    continuity_status: str = field(default='EXPLICIT_VALIDITY_INTERVALS', init=False)

    def __post_init__(self):
        super().__post_init__()
        if type(self.channels) is not tuple or not self.channels or len(set(self.channels))!=len(self.channels) or set(self.channels)-{'ticker','trades','depth'}:
            raise ValueError('explicit affected channels required')
        for value in (self.book_lineage_id,self.transport_generation,self.recovery_attempts):
            if type(value) is not int or value<0: raise ValueError('nonnegative lifecycle counters required')
        if self.book_validity not in ('BOOTSTRAPPING','VALIDATING','ACTIVE','INVALID','RESEEDING','FAIL_STOP'): raise ValueError('unknown book validity')
        if self.event is StreamEventType.DATA_VALID and (self.book_validity!='ACTIVE' or self.book_lineage_id<1 or self.transport_generation<1):
            raise ValueError('DATA_VALID requires trusted active lineage')
        if self.book_validity=='ACTIVE' and (self.book_lineage_id<1 or self.transport_generation<1):
            raise ValueError('ACTIVE event requires trusted lineage and transport')
        if self.event is StreamEventType.DATA_INVALID_GAP and not self.reason: raise ValueError('gap requires reason')
        if self.fault_kind not in (None,'TRANSPORT','BOOK_GAP','BOOK_CROSSED','BOOK_STRUCTURAL','BOOTSTRAP','EXPLICIT_INVALIDATION','RECORDING'):
            raise ValueError('unknown fault scope')
        if self.event is StreamEventType.DATA_INVALID_GAP and self.fault_kind=='TRANSPORT' and set(self.channels)!={'ticker','trades','depth'}:
            raise ValueError('transport gap must cover all shared public channels')


@dataclass(frozen=True)
class ValidatedRawMarketRecord(RawMarketRecord):
    schema_version: int = field(default=2, init=False)


def validated_record_from_dict(data):
    if set(data)!={'schema_version','record_type','session_id','symbol','stream_generation','timing','payload'} or type(data['schema_version']) is not int or data['schema_version']!=2:
        raise ValueError('invalid schema-2 envelope')
    kind=RawRecordType(data['record_type'])
    if kind in (RawRecordType.SESSION_START,RawRecordType.MARKET_BOOK) and data['payload'].get('book_contract')!='BAND_LIMITED_VALIDATED_MEXC_STATE':
        raise ValueError('schema_version 2 cannot relabel a schema-1 book contract')
    classes={RawRecordType.SESSION_START:ValidatedSessionStart,RawRecordType.MARKET_BOOK:ValidatedBookData,
        RawRecordType.STREAM_EVENT:ValidatedStreamEvent,RawRecordType.MARKET_TICKER:TickerData,RawRecordType.MARKET_TRADE:TradeData,
        RawRecordType.CLOCK_SAMPLE:ClockSample,RawRecordType.SESSION_END:SessionEnd}
    cls=classes[kind]; payload=dict(data['payload']); constants={}
    for item in fields(cls):
        if not item.init: constants[item.name]=payload.pop(item.name)
    for name in ('symbols','incomplete_reasons','channels'):
        if name in payload:
            if type(payload[name]) is not list: raise ValueError('array required: '+name)
            payload[name]=tuple(payload[name])
    if cls is ValidatedBookData:
        for side in ('bids','asks'):
            if type(payload[side]) is not list or any(type(row) is not list for row in payload[side]): raise ValueError('book arrays required')
            payload[side]=tuple(tuple(row) for row in payload[side])
    if cls is ValidatedStreamEvent: payload['event']=StreamEventType(payload['event'])
    derived={name:payload.pop(name) for name in ('observed_rtt_ms','approximate_server_minus_local_offset_ms','approximate_uncertainty_ms')} if cls is ClockSample else {}
    value=cls(**payload)
    if any(getattr(value,key)!=expected for key,expected in {**constants,**derived}.items()): raise ValueError('tampered contract metadata')
    timing=ReceiveTiming(**data['timing']) if data['timing'] is not None else None
    return ValidatedRawMarketRecord(kind,data['session_id'],value,data['symbol'],data['stream_generation'],timing)
