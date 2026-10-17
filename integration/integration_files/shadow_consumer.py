"""Feed-thread observations for the existing Recovery owner; no execution."""
from dataclasses import asdict
from decimal import Decimal
import json
import math
from threading import get_ident

from market_data.market_files.market_state import MarketState
from market_data.market_files.mexc_causal_driver import MexcCausalDriver, BookHealthEvidence
from market_data.market_files.mexc_client import calculate_depth
from market_data.market_files.mexc_feed_evidence import FeedEvidenceError, sample_receive_clock


def build_shadow_market(source, raw_state, qualification):
    """Current native book top/depth plus already-published normalized features.

    Call and enter Recovery on the feed loop with no yield in between. Source
    timestamps are never refreshed. The final original observation covers the
    copy, including normalized features whose earlier publication bracket is
    unavailable. This is not a historical/as-of snapshot or a worker protocol.
    """
    if type(source) is not MexcCausalDriver or get_ident() != source._health_thread:
        raise FeedEvidenceError("SHADOW_REQUIRES_FEED_THREAD")
    proof = source.health_book()
    if type(proof) is not BookHealthEvidence:
        raise FeedEvidenceError("SHADOW_BOOK_EVIDENCE_MISSING")
    book = source.orderbooks[source.instrument.symbol]
    if book.get('nonce') != proof.frame.book_nonce:
        raise FeedEvidenceError("SHADOW_BOOK_NONCE_DIFFERS")
    depth = calculate_depth(book)
    if depth is None:
        raise FeedEvidenceError("SHADOW_DEPTH_MISSING")
    # This snapshot observes the top through the original depth publication.
    # A REST seed may have no timestamp: never synthesize one or use wall time.
    # send_time remains a publication timestamp, not a proven Paper event time.
    exchange_ms = proof.frame.envelope.send_time_ms
    if type(exchange_ms) is not int or exchange_ms < 0:
        raise FeedEvidenceError("SHADOW_DEPTH_PUBLICATION_TIMESTAMP_MISSING")
    received_ms = qualification.local_ms(proof.frame.receipt.clock)
    values = {key:raw_state.get(key) for key in ('trade_timestamp_ms','trade_received_ms',
        'buy_volume_5s','sell_volume_5s','volatility_bps','volatility_updated_ms')}
    available = sample_receive_clock()
    upper = qualification.exchange_interval(available.monotonic_after_ns)[1]
    if any(type(value) is not int or not 0 <= value <= upper
           for value in (exchange_ms, values['trade_timestamp_ms']) if value is not None):
        raise FeedEvidenceError("SHADOW_EXCHANGE_TIMESTAMP_OUTSIDE_CLOCK")
    local = qualification.local_ms(available)
    if any(type(value) is not int or not 0 <= value <= local
           for value in (values['trade_received_ms'], values['volatility_updated_ms']) if value is not None):
        raise FeedEvidenceError("SHADOW_FEATURE_TIMESTAMP_AFTER_COPY")
    market = MarketState(source.instrument.symbol, local, exchange_ms, received_ms,
        exchange_ms, received_ms, values['trade_timestamp_ms'], values['trade_received_ms'],
        *proof.top, *depth, values['buy_volume_5s'], values['sell_volume_5s'],
        values['volatility_bps'], values['volatility_updated_ms'])
    if source.health_book() is not proof:
        raise FeedEvidenceError("SHADOW_SNAPSHOT_SUPERSEDED_DURING_COPY")
    missing = tuple(key for key,value in asdict(market).items() if value is None)
    return market, available, missing


def percentiles(values):
    """Nearest-rank observations, never a timing guarantee."""
    rows = sorted(values)
    if not rows:
        return dict(n=0,p50=None,p95=None,p99=None,max=None)
    return dict(n=len(rows), **{f'p{p}':rows[math.ceil(p*len(rows)/100)-1] for p in (50,95,99)},max=rows[-1])


def drain_frames(source, output, *, count, written_bytes, max_frames, max_bytes, metrics, progress=None):
    """Persist bounded original prefix before transferring ownership via pop_event.

    Capacity is checked on the immutable next frame before popping it. On
    overflow/storage failure the driver still owns the unresolved suffix.
    Duplicate trade identities remain the driver's responsibility.
    """
    batch = []
    while source._output:
        frame = source._output[0]
        if frame.receipt.sequence != count+1:
            raise FeedEvidenceError("SHADOW_FRAME_SEQUENCE_DIFFERS")
        def binary(value):
            if type(value) is bytes: return {'hex':value.hex()}
            if type(value) is Decimal: return {'decimal':str(value)}
            raise TypeError('unsupported Shadow evidence value')
        row = (json.dumps(asdict(frame),default=binary,allow_nan=False,separators=(',',':'))+'\n').encode()
        if count >= max_frames or written_bytes+len(row) > max_bytes:
            raise FeedEvidenceError("SHADOW_EVIDENCE_CAPACITY_EXCEEDED")
        if output.write(row) != len(row):
            raise OSError('incomplete Shadow evidence write')
        output.flush()
        actual = source.pop_event()
        if actual is not frame:
            raise FeedEvidenceError("SHADOW_FRAME_TRANSFER_DIFFERS")
        count += 1
        written_bytes += len(row)
        if progress is not None:
            progress.update(frames=count,bytes=written_bytes)
        consumed = sample_receive_clock()
        metrics['receipt_to_consumer_ms'].append((consumed.monotonic_after_ns-frame.receipt.clock.monotonic_before_ns)/1e6)
        metrics['receive_to_available_ms'].append((frame.available_at.monotonic_after_ns-frame.receipt.clock.monotonic_before_ns)/1e6)
        metrics['publication_minus_receive_wall_ms'].append(frame.envelope.send_time_ms-frame.receipt.clock.wall_ms)
        batch.append(frame)
    return tuple(batch), count, written_bytes
