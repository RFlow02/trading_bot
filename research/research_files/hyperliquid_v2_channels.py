"""HL full snapshots -> native V2 causal channel math, with bounded checkpoints.

Connection provenance is observed, not a wire sequence proof. A gap invalidates
the whole fixed window. No invented nonce, MEXC lifecycle, or market heartbeat.
"""
from dataclasses import dataclass
from types import SimpleNamespace
from decimal import Decimal
import hashlib,json
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument,L2SnapshotBook
from market_data.market_files.hyperliquid_events import trade_identity,bbo_fields
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming,TickerData,TradeData
from research.research_files.research_readiness import CapabilityObservation
from common.research_encoding import digest,encoded
from common.source_clock import SourceClockError,SourceTimeQualificationError,source_contract,RECEIPT_CAUSAL_CAPTURE
from common.temporal_config import MAX_NS
from research.research_files.hyperliquid_v2_plan import ResearchLimits
from research.research_files.hyperliquid_observation_profile import data_profile,OBSERVATION_PROFILE
from market_data.market_files.hyperliquid_snapshot_feed import snapshot_core


@dataclass(frozen=True)
class SnapshotPayload:
    identity:tuple
    bids:tuple
    asks:tuple
    depth:object


@dataclass(frozen=True)
class BoundedSnapshotPayload(SnapshotPayload):
    bounds:dict


def snapshot_identity(event):return event.payload.identity
def snapshot_depth(event):return event.payload.depth
def channel_expiry(event,limit):
    timing=event.timing
    age=timing.local_received_wall_clock_ms-timing.exchange_timestamp_ms
    return timing.local_received_monotonic_ns+(limit-age)*1000000


class ResearchChannels:
    def __init__(self,plan,*,window_start_wall_ms=None):
        self.data_profile=data_profile(plan)
        self.clock_domain=plan['clock_domain_id']
        self.source_contract=source_contract(plan)
        self.isolate_source_time=self.source_contract==RECEIPT_CAUSAL_CAPTURE
        self.l2_fast=plan.get('l2_fast',False)
        self.limits=ResearchLimits(**plan['research_limits'])
        self.instruments={i['coin']:HyperliquidSpotInstrument.from_payload(i) for i in plan['instruments']}
        self.books={c:L2SnapshotBook(i,self.limits.depth_band_bps/100) for c,i in self.instruments.items()}
        self.checkpoints=CapabilityObservation(limits=self.limits.freshness)
        self._events=[];self.latest={};self.source={};self.ids={};self.last=(-1,-1)
        self.observations=0;self.excluded=0;self.source_vetoes={};self.first_exclusion=None;self.last_exclusion=None
        self.frames=0;self.event_bytes=0;self.duplicates=0;self.bbo={}
        self.window_start_wall_ms=window_start_wall_ms;self.pre_window_trades=0

    @property
    def event_count(self):return len(self._events)

    @property
    def events(self):
        # Never let a caller silently analyze a population with uncertain events
        # removed. The entire fixed window is unavailable for qualified estimates.
        if self.excluded:raise SourceTimeQualificationError(self.source_time_summary())
        return self._events

    def source_time_summary(self):
        return dict(schema='STARK_SOURCE_TIME_CAPTURE_QUALIFICATION_V1',contract=self.source_contract,
            status='REFUSED' if self.excluded else 'LEGACY_SOURCE_GATES_SATISFIED',
            independent_offset_measured=False,observations=self.observations,excluded_events=self.excluded,
            by_channel=[dict(coin=coin,channel=channel,**counts) for (coin,channel),counts in sorted(self.source_vetoes.items())],
            first_exclusion=None if self.first_exclusion is None else dict(self.first_exclusion),
            last_exclusion=None if self.last_exclusion is None else dict(self.last_exclusion))

    def capture_fields(self):
        return dict(source_time_qualification=self.source_time_summary()) if self.isolate_source_time else {}

    def _budget(self,coin,kind,source,ns,payload):
        self.observations+=1
        self.event_bytes+=len(encoded(dict(coin=coin,kind=kind.value,source=source,ns=ns,payload=payload.__dict__)))
        if self.observations>self.limits.max_events or self.event_bytes>self.limits.max_mib*1024*1024:
            raise ValueError('HL_RESEARCH_NORMALIZED_EVENT_BUDGET')

    def _clock(self,ns,wall):
        if type(ns) is not int or type(wall) is not int or ns<self.last[0] or wall<self.last[1]:
            raise ValueError('HL_RESEARCH_RECEIPT_CLOCK_ROLLBACK')
        self.last=(ns,wall)

    def _event(self,coin,kind,source,ns,wall,payload):
        key=(coin,kind);prior=self.source.get(key)
        limit={K.MARKET_TICKER:self.limits.ticker_ms,K.MARKET_BOOK:self.limits.depth_ms,K.MARKET_TRADE:self.limits.trade_ms}[kind]
        if not 0<=wall-source<=limit or (prior is not None and source<prior):
            channel={K.MARKET_TICKER:'bbo',K.MARKET_BOOK:'l2Book',K.MARKET_TRADE:'trades'}[kind]
            if not self.isolate_source_time or (prior is not None and source<prior):
                raise SourceClockError(coin=coin,channel=channel,source_ms=source,wall_ms=wall,received_ns=ns,
                    limit_ms=limit,prior_source_ms=prior,local_domain=self.clock_domain)
            self._budget(coin,kind,source,ns,payload)
            self.source[key]=source;self.latest.pop(key,None);self.excluded+=1
            reason='negative_apparent_age' if source>wall else 'stale_apparent_age'
            counts=self.source_vetoes.get((coin,channel))
            if counts is None:
                counts=dict(negative_apparent_age=0,stale_apparent_age=0);self.source_vetoes[(coin,channel)]=counts
            counts[reason]+=1
            fact=dict(frame_ordinal=self.frames,coin=coin,channel=channel,source_ms=source,received_ns=ns,
                received_wall_ms=wall,apparent_age_ms=wall-source,freshness_limit_ms=limit,reason=reason)
            if self.first_exclusion is None:self.first_exclusion=dict(fact)
            self.last_exclusion=fact
            return
        self.source[key]=source
        row=SimpleNamespace(symbol=coin,record_type=kind,payload=payload,
            timing=ReceiveTiming(source,wall,ns,ns),source_frame_ordinal=self.frames,
            source_event_ordinal=self.event_count)
        self._budget(coin,kind,source,ns,payload)
        self._events.append(row);self.latest[key]=row

    def frame(self,frame):
        try:return self._frame(frame)
        except SourceClockError as error:
            error.bind_frame(frame);raise

    def _frame(self,frame):
        ns,wall=frame['received_ms']*1000000,frame['received_wall_ms'];self._clock(ns,wall)
        self.frames+=1
        if self.frames>self.limits.max_frames:raise ValueError('HL_RESEARCH_FRAME_BUDGET')
        channel=frame['channel'];data=frame['data']
        if 'wire_text' in frame:
            wire=frame['wire_text']
            if hashlib.sha256(wire.encode()).hexdigest()!=frame['wire_sha256']:raise ValueError('HL_WIRE_DIGEST_DIFFERS')
            parsed=json.loads(wire)
            if parsed.get('channel')!=channel or parsed.get('data')!=data:raise ValueError('HL_WIRE_NORMALIZATION_DIFFERS')
        if channel=='gap':raise ValueError('HL_RESEARCH_GAP_WHOLE_WINDOW_INVALID')
        if channel not in ('bbo','l2Book','trades'):raise ValueError('HL_RESEARCH_UNDECLARED_CHANNEL')
        for raw in data if channel=='trades' else [data]:
            coin=raw.get('coin')
            if coin not in self.books:raise ValueError('HL_RESEARCH_UNDECLARED_IDENTITY')
            source=raw.get('time')
            if type(source) is not int or source<=0:raise ValueError('HL_SOURCE_TIME_REQUIRED')
            if self.isolate_source_time and source>MAX_NS:raise ValueError('HL_SOURCE_TIME_RANGE')
            if channel=='trades':
                key,terms=trade_identity(raw,coin)
                if key in self.ids:
                    if self.ids[key]!=terms:raise ValueError('HL_RESEARCH_CONFLICTING_TRADE')
                    self.duplicates+=1;continue
                if len(self.ids)>=self.limits.max_events:raise ValueError('HL_RESEARCH_TRADE_ID_BUDGET')
                self.ids[key]=terms
                if self.window_start_wall_ms is not None and source<self.window_start_wall_ms:
                    self.pre_window_trades+=1
                    continue  # raw historical snapshot retained; outside this fixed window's proxy population
                self._event(coin,K.MARKET_TRADE,source,ns,wall,TradeData(
                    'buy' if raw['side']=='B' else 'sell',float(raw['px']),float(raw['sz']),key))
            elif channel=='bbo':
                bid,ask=bbo_fields(raw,coin);terms=(bid,ask,*(Decimal(x['sz']) for x in raw['bbo']))
                prior=self.bbo.get(coin)
                if prior and source<=prior[0]:
                    if source<prior[0] or terms!=prior[1]:raise ValueError('HL_RESEARCH_BBO_CONFLICT_OR_ROLLBACK')
                    self.duplicates+=1;continue
                self.bbo[coin]=(source,terms)
                self._event(coin,K.MARKET_TICKER,source,ns,wall,TickerData(bid,ask,float(terms[2]),float(terms[3])))
            else:
                book=self.books[coin]
                if self.l2_fast:raw=snapshot_core(raw,self.instruments[coin],fast=True)
                if not book.apply(raw,ns//1000000):self.duplicates+=1;continue
                s=book.snapshot;fields=book.raw_state_fields()
                depth=(fields['bid_depth'],fields['ask_depth']) if fields['bid_depth_band_covered'] and fields['ask_depth_band_covered'] else None
                payload=SnapshotPayload((1,source,digest(raw)),
                    tuple((float(x.price),float(x.size)) for x in s.bids),
                    tuple((float(x.price),float(x.size)) for x in s.asks),depth)
                if self.data_profile==OBSERVATION_PROFILE:
                    from market_data.market_files.hyperliquid_experimental_depth import visible_depth
                    observation=visible_depth(raw,self.instruments[coin],request=dict(type='l2Book',coin=coin,fast=self.l2_fast))
                    bounds={side:dict(lower_quote=d['visible_lower_bound_quote'],upper_quote=d['exact_full_band_quote'])
                        for side,d in observation['sides'].items()}
                    payload=BoundedSnapshotPayload(payload.identity,payload.bids,payload.asks,payload.depth,bounds)
                self._event(coin,K.MARKET_BOOK,source,ns,wall,payload)

    def checkpoint(self,ns,wall):
        self._clock(ns,wall);before=len(self.checkpoints.rows)
        for coin in sorted(self.books):
            raw={};fresh={}
            for kind,name,limit in ((K.MARKET_TICKER,'ticker',self.limits.ticker_ms),
                                    (K.MARKET_BOOK,'book',self.limits.depth_ms),(K.MARKET_TRADE,'trade',self.limits.trade_ms)):
                row=self.latest.get((coin,kind))
                fresh[name]=bool(row and 0<=ns-row.timing.local_received_monotonic_ns<=limit*1000000
                    and 0<=wall-row.timing.exchange_timestamp_ms<=limit)
                raw[name]=None if row is None else dict(source_ms=row.timing.exchange_timestamp_ms,
                    received_ns=row.timing.local_received_monotonic_ns,received_wall_ms=row.timing.local_received_wall_clock_ms,
                    payload=row.payload.__dict__)
            full=bool(raw['book'] and raw['book']['payload']['depth'] is not None)
            if self.data_profile==OBSERVATION_PROFILE:
                full=bool(raw['book'] and raw['book']['payload'].get('bounds') is not None)
            caps=dict(BOOK_READY=fresh['book'] and full,TICKER_READY=fresh['ticker'],TRADE_READY=fresh['trade'],
                QUOTE_READY=fresh['book'] and full and fresh['ticker'],MARKOUT_READY=fresh['ticker'] and fresh['trade'])
            self.checkpoints.capture_snapshot(coin,monotonic_ns=ns,wall_ms=wall,raw=json.loads(json.dumps(raw)),capabilities=caps,
                lineage=dict(connection_generation=1,contract='FULL_L2_SNAPSHOT',wire_sequence_proof=False))
        if self.checkpoints.errors:raise ValueError('HL_RESEARCH_CHECKPOINT_UNAVAILABLE:'+str(self.checkpoints.errors))
        return self.checkpoints.rows[before:]
