"""Streaming data-quality gate for future replay; no economic replay execution."""
from replay.replay_files.raw_market_models import RawRecordType,StreamEventType


def iter_valid_market_records(records,*,allow_legacy_unknown=False):
    """Exclude invalid channel intervals; legacy continuity is never upgraded."""
    valid={}; generation={}; lineage={}; transport={}
    for record in records:
        if record.schema_version==1:
            if allow_legacy_unknown and record.record_type in (RawRecordType.MARKET_BOOK,RawRecordType.MARKET_TICKER,RawRecordType.MARKET_TRADE): yield record
            continue
        symbol=record.symbol
        if record.record_type is RawRecordType.STREAM_EVENT:
            p=record.payload
            if p.event is StreamEventType.STREAM_START:
                generation[symbol]=record.stream_generation
                for channel in ('ticker','trades','depth'):
                    valid[(symbol,channel)]=channel!='depth' and p.fault_kind!='TRANSPORT'
                if p.book_validity=='ACTIVE':
                    valid[(symbol,'depth')]=True
                    lineage[symbol]=p.book_lineage_id;transport[symbol]=p.transport_generation
            elif p.event in (StreamEventType.DATA_INVALID_GAP,StreamEventType.STREAM_FAILURE,StreamEventType.STREAM_STOP):
                for channel in p.channels: valid[(symbol,channel)]=False
            elif p.event is StreamEventType.DATA_VALID:
                if p.book_validity!='ACTIVE': raise ValueError('untrusted DATA_VALID')
                for channel in p.channels: valid[(symbol,channel)]=True
                lineage[symbol]=p.book_lineage_id
                transport[symbol]=p.transport_generation
            continue
        channels={RawRecordType.MARKET_BOOK:'depth',RawRecordType.MARKET_TICKER:'ticker',RawRecordType.MARKET_TRADE:'trades'}
        if record.record_type not in channels: continue
        if generation.get(symbol)!=record.stream_generation or not valid.get((symbol,channels[record.record_type]),False): continue
        if record.record_type is RawRecordType.MARKET_BOOK and (lineage.get(symbol)!=record.payload.book_lineage_id or transport.get(symbol)!=record.payload.transport_generation): continue
        yield record


def data_gap_intervals(records):
    opened={}; intervals=[]
    for record in records:
        if record.record_type is not RawRecordType.STREAM_EVENT: continue
        p=record.payload
        if record.schema_version==1:
            if p.event is StreamEventType.STREAM_FAILURE:
                intervals.append(dict(symbol=record.symbol,channels=['ticker','trades','depth'],start_monotonic_ns=p.observed_monotonic_ns,
                    end_monotonic_ns=None,continuity='UNKNOWN_LEGACY_FAILURE'))
            continue
        for channel in p.channels:
            key=(record.symbol,channel)
            if p.event is StreamEventType.DATA_INVALID_GAP and key not in opened:
                opened[key]=dict(symbol=record.symbol,channel=channel,start_monotonic_ns=p.observed_monotonic_ns,
                    end_monotonic_ns=None,fault_kind=p.fault_kind,old_book_lineage_id=p.book_lineage_id,
                    old_transport_generation=p.transport_generation,reason=p.reason)
            elif p.event is StreamEventType.DATA_VALID and key in opened:
                row=opened.pop(key);row.update(end_monotonic_ns=p.observed_monotonic_ns,
                    new_book_lineage_id=p.book_lineage_id,new_transport_generation=p.transport_generation)
                intervals.append(row)
    return intervals+list(opened.values())


def capture_validity_audit(records):
    """First pass before replay: unspecified recorder loss rejects the whole capture."""
    start=end=None
    schema=None
    for record in records:
        schema=record.schema_version if schema is None else schema
        if record.schema_version!=schema: raise ValueError('mixed capture schemas')
        if record.record_type is RawRecordType.SESSION_START: start=record.payload
        if record.record_type is RawRecordType.SESSION_END: end=record.payload
    return dict(schema_version=schema,continuity_provenance='VALIDATED' if schema==2 else 'UNKNOWN',
        requires_whole_capture_rejection=start is None or end is None or bool(end.dropped_event_count or end.rejected_event_count or end.writer_failure),
        invalid_intervals_must_be_skipped=True,exact_missed_trade_reconstruction=False)
