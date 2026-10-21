"""Verified, causal, offline Research evidence. No exchange or execution object.

Alternate grids describe channel evidence, not a fabricated V1 heartbeat schedule.
Observed checkpoints can reconcile native samples; normalized events are a separate
provenance layer and cannot prove wire-level callback continuity independently.
"""
from collections import Counter, deque
from bisect import bisect_left
import zlib
from dataclasses import asdict
import hashlib
import json
import math
from statistics import median
from pathlib import Path
from types import SimpleNamespace

from market_data.market_files.book_integrity import BookValidity
from common.observation_samples import (
    create_observation_buffer, consume_trade_events, record_market_state,
    build_markout_samples, build_post_fill_move_samples,
)
from market_data.market_files.market_state import build_market_state
from common.market_primitives import is_state_ready, is_state_fresh, calculate_depth, find_pre_trade_mid
from pair_selection.selector_files.pair_metrics_updated import markout_curve, markout_bps, entry_edge_bps
from pair_selection.selector_files.pair_metrics_updated import fixed_horizon_returns, rolling_volatility, markout_profile
from pair_selection.selector_files.pair_selector import build_pair_profile, select_pairs, SelectorConfig
from replay.replay_files.raw_market_models import RawRecordType as K, StreamEventType as S, raw_market_record_from_dict
from replay.replay_files.market_data_gaps import iter_valid_market_records
from common.research_encoding import encoded, digest

VERSION = 'STARK_EVIDENCE_BUILDER_V2_1'


def unique_pairs(items):
    result = {}
    for key,value in items:
        if key in result: raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def nonfinite_json(value):
    raise ValueError('nonfinite JSON: '+value)


def read_json(path, limit):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError('input byte budget exceeded: ' + path.name)
    return json.loads(path.read_bytes(),object_pairs_hook=unique_pairs,parse_constant=nonfinite_json)


def load_recording(directory):
    from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
    from research.research_files.research_recording import MAX_EVENT_BYTES
    root = Path(directory)
    manifest = read_json(root/'manifest.json', 2*1024*1024)
    if manifest.get('schema') != 'STARK_RESEARCH_RECORDING_V1' or manifest.get('status') != 'COMPLETE':
        raise ValueError('recording manifest is not COMPLETE')
    budget = manifest.get('event_byte_budget')
    if type(budget) is not int or not 4096 <= budget <= MAX_EVENT_BYTES:
        raise ValueError('recording manifest declares no valid event byte budget')
    encoding = manifest.get('event_encoding', 'identity')
    if (encoding, manifest.get('event_file', 'events.jsonl')) not in (('identity', 'events.jsonl'), ('gzip', 'events.jsonl.gz')):
        raise ValueError('unsupported event file encoding')
    event_path = root/manifest.get('event_file', 'events.jsonl')
    if encoding == 'gzip':
        stored = event_path.read_bytes() if event_path.stat().st_size <= budget else None
        if (stored is None or len(stored) != manifest.get('event_file_bytes')
                or hashlib.sha256(stored).hexdigest() != manifest.get('event_file_sha256')):
            raise ValueError('input size/digest mismatch: ' + event_path.name)
        # One bounded inflate: output never exceeds budget+1 bytes, and with wbits=31 zlib itself verifies the gzip
        # trailer (CRC-32 and length) before reporting eof. A torn, multi-member or trailing-garbage stream is refused.
        decoder = zlib.decompressobj(wbits=31)
        try:
            payload = decoder.decompress(stored, budget+1)
        except zlib.error as error:
            raise ValueError('torn or corrupt compressed event file') from error
        if len(payload) > budget:
            raise ValueError('input size/digest mismatch: decompressed events exceed budget')
        if not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
            raise ValueError('torn or corrupt compressed event file')
    else:
        payload = event_path.read_bytes() if event_path.stat().st_size <= budget else None
    if payload is None or hashlib.sha256(payload).hexdigest() != manifest['event_sha256']:
        raise ValueError('input size/digest mismatch: events')
    p = root/'checkpoints.json'
    if p.stat().st_size > 9*1024*1024 or hashlib.sha256(p.read_bytes()).hexdigest() != manifest['checkpoint_sha256']:
        raise ValueError('input size/digest mismatch: checkpoints.json')
    checkpoints = read_json(root/'checkpoints.json', 9*1024*1024)
    if checkpoints.get('status') != 'COMPLETE' or checkpoints.get('errors'):
        raise ValueError('incomplete checkpoints')
    if len(payload) != manifest['event_bytes']:
        raise ValueError('event byte count differs from manifest')
    records = []
    for line in payload.splitlines(keepends=True):
        if not line.endswith(b'\n') or len(line)>2*1024*1024:
            raise ValueError('torn/oversized record')
        records.append(raw_market_record_from_dict(json.loads(line,object_pairs_hook=unique_pairs,parse_constant=nonfinite_json)))
        if len(records)>200000: raise ValueError('event capacity exceeded')
    if not 2 <= len(records) <= 200000 or records[0].record_type is not K.SESSION_START or records[-1].record_type is not K.SESSION_END:
        raise ValueError('missing session envelope or event capacity exceeded')
    if any(r.schema_version != 2 or r.session_id != records[0].session_id for r in records):
        raise ValueError('mixed schema/session')
    counts = Counter(r.record_type for r in records)
    if counts[K.SESSION_START] != 1 or counts[K.SESSION_END] != 1:
        raise ValueError('duplicate session envelope')
    end = records[-1].payload
    if not end.complete or end.dropped_event_count or end.rejected_event_count or end.writer_failure or end.incomplete_reasons:
        raise ValueError('recorder has incomplete/lost evidence')
    for kind, field in ((K.MARKET_TICKER,'total_ticker_records'), (K.MARKET_BOOK,'total_book_records'),
                        (K.MARKET_TRADE,'total_trade_records'), (K.STREAM_EVENT,'stream_lifecycle_record_count'),
                        (K.CLOCK_SAMPLE,'clock_sample_count')):
        if counts[kind] != getattr(end, field): raise ValueError('session end counts differ')
    symbols = set(records[0].payload.symbols)
    metadata = records[0].payload
    if (metadata.ccxt_version != CCXT_VERSION or metadata.ccxt_source_sha256 != SOURCE_PINS['mexc']
            or metadata.book_recovery_policy != 'FAIL_STOP' or metadata.transport_recovery_policy != 'FAIL_STOP'):
        raise ValueError('recording adapter/source/policy differs from qualified Research contract')
    active, last_mono, last_wall, source_times = set(), -1, -1, {}
    last_books, identities, duplicate_trades, duplicate_books, lifetimes = {}, {}, 0, 0, {}
    events = []
    # The schema-2 lifecycle gate is reused, and invalid intervals are never filled.
    valid = {id(r) for r in iter_valid_market_records(records)}
    for r in records[1:-1]:
        if r.record_type is K.CLOCK_SAMPLE: continue
        if r.symbol not in symbols or r.stream_generation != 1:
            raise ValueError('undeclared symbol or unsupported generation/window contamination')
        if r.record_type is K.STREAM_EVENT:
            p = r.payload
            mono, wall = p.observed_monotonic_ns, p.observed_wall_clock_ms
            if p.event is S.STREAM_START:
                if r.symbol in active: raise ValueError('duplicate stream start')
                active.add(r.symbol)
                lifetimes[r.symbol] = [mono,None]
            elif r.symbol not in active: raise ValueError('event outside stream lifetime')
            if p.event is S.STREAM_STOP:
                active.remove(r.symbol)
                lifetimes[r.symbol][1] = mono
            if p.event in (S.DATA_INVALID_GAP, S.STREAM_FAILURE) or p.book_validity in ('INVALID','FAIL_STOP','RESEEDING'):
                raise ValueError('invalid/missing interval; whole-window replay unqualified')
        else:
            if r.symbol not in active or id(r) not in valid:
                raise ValueError('market event outside validated lifecycle')
            mono, wall = r.timing.local_received_monotonic_ns, r.timing.local_received_wall_clock_ms
            source = r.timing.exchange_timestamp_ms
            previous = source_times.get((r.symbol,r.record_type))
            if source is None or (previous is not None and source < previous):
                raise ValueError('missing/nonmonotonic source clock')
            source_times[(r.symbol,r.record_type)] = source
            if r.record_type is K.MARKET_BOOK:
                p = r.payload
                if (p.record_band_bps,p.record_max_levels_per_side) != (metadata.record_band_bps,metadata.record_max_levels_per_side):
                    raise ValueError('book recording bounds differ from session contract')
                old = last_books.get(r.symbol)
                identity = (p.book_lineage_id,p.transport_generation)
                if old is not None:
                    if identity != old[0] or p.nonce < old[1]: raise ValueError('lineage/nonce reversal')
                    if p.nonce == old[1]:
                        if digest(asdict(p)) != old[2]: raise ValueError('same nonce different book')
                        duplicate_books += 1
                last_books[r.symbol] = (identity,p.nonce,digest(asdict(p)))
            if r.record_type is K.MARKET_TRADE:
                key = (r.symbol,r.payload.public_trade_id)
                if key[1] is None: raise ValueError('trade ID missing; deduplication not identifiable')
                value = (source,asdict(r.payload))
                if key in identities:
                    if identities[key] != value: raise ValueError('conflicting duplicate trade ID')
                    duplicate_trades += 1
                else: identities[key] = value
            events.append(r)
        if mono < last_mono or wall < last_wall:
            raise ValueError('nonmonotonic receipt order; never sort to conceal rollback')
        last_mono, last_wall = mono, wall
    if active: raise ValueError('stream stop missing')
    previous = -1
    for i, row in enumerate(checkpoints['checkpoints'], 1):
        if row['sequence'] != i or row['symbol'] not in symbols or row['monotonic_ns'] < previous:
            raise ValueError('checkpoint order/symbol mismatch')
        previous = row['monotonic_ns']
        lifetime = lifetimes.get(row['symbol'])
        if lifetime is None or lifetime[1] is None or not lifetime[0] <= row['monotonic_ns'] <= lifetime[1]:
            raise ValueError('checkpoint outside stream lifetime')
        if type(row['native_ready']) is not bool or type(row['native_fresh']) is not bool:
            raise ValueError('checkpoint readiness must be boolean')
    validate_checkpoint_channels(checkpoints,events)
    return manifest, checkpoints, events, dict(duplicate_trades=duplicate_trades, duplicate_books=duplicate_books)


def validate_checkpoint_channels(checkpoints,events):
    index, latest, histories, pending = 0, {}, {}, {}
    for row in checkpoints['checkpoints']:
        while index < len(events) and events[index].timing.local_received_monotonic_ns <= row['monotonic_ns']:
            r = events[index]
            latest[(r.symbol,r.record_type)] = r
            history = histories.setdefault(r.symbol,deque(maxlen=1000))
            if r.record_type is K.MARKET_TICKER and quote_valid(r.payload):
                history.append((r.timing.exchange_timestamp_ms,
                                r.payload.best_bid+(r.payload.best_ask-r.payload.best_bid)/2))
            elif r.record_type is K.MARKET_TRADE:
                entry_mid,_ = find_pre_trade_mid(history,r.timing.exchange_timestamp_ms,250)
                pending.setdefault(r.symbol,[]).append((r.timing.local_received_wall_clock_ms,
                    r.timing.exchange_timestamp_ms,r.payload.side,r.payload.quantity,r.payload.price,entry_mid))
            index += 1
        raw = row['raw']
        if row['phase'] == 'OBSERVATION' and digest(row['pending_trade_events']) != digest(pending.get(row['symbol'],[])):
            raise ValueError('checkpoint trade proxies or causal entry mid differ from channel')
        pending[row['symbol']] = []
        for kind, clock in ((K.MARKET_TICKER,'ticker_received_ms'),(K.MARKET_BOOK,'depth_received_ms'),
                            (K.MARKET_TRADE,'trade_received_ms')):
            r = latest.get((row['symbol'],kind))
            if r is None:
                if raw.get(clock) is not None: raise ValueError('checkpoint channel has no source event')
                continue
            if raw.get(clock) != r.timing.local_received_wall_clock_ms:
                raise ValueError('checkpoint receive clock differs from channel')
            if kind is K.MARKET_TICKER:
                values = (r.payload.best_bid,r.payload.best_ask,r.payload.bid_quantity,r.payload.ask_quantity)
                if values != tuple(raw[k] for k in ('best_bid','best_ask','bid_quantity','ask_quantity')):
                    raise ValueError('checkpoint quote differs from channel')
            elif kind is K.MARKET_BOOK:
                depth = calculate_depth(dict(bids=r.payload.bids,asks=r.payload.asks))
                if depth != (raw.get('bid_depth'),raw.get('ask_depth')):
                    raise ValueError('checkpoint depth differs from channel')
                if (row['book_lineage_id'],row['transport_generation']) != (r.payload.book_lineage_id,r.payload.transport_generation):
                    raise ValueError('checkpoint lineage differs from channel')
            source_field = {K.MARKET_TICKER:'ticker_timestamp_ms',K.MARKET_BOOK:'depth_timestamp_ms',K.MARKET_TRADE:'trade_timestamp_ms'}[kind]
            if raw.get(source_field) != r.timing.exchange_timestamp_ms:
                raise ValueError('checkpoint source clock differs from channel')


def reconcile_observed(checkpoints, acquisition, manifest):
    if acquisition is None:
        return dict(status='UNAVAILABLE', reason='acquisition report required for native reconciliation')
    source = acquisition.get('targeted_research', {}).get('sample_evidence', {})
    if digest(source) != manifest['native_evidence_sha256']:
        raise ValueError('native acquisition evidence digest differs')
    limits = checkpoints['limits_ms']
    buffers = {}
    for row in checkpoints['checkpoints']:
        if row['phase'] != 'OBSERVATION': continue
        symbol, raw = row['symbol'], dict(row['raw'])
        raw['_book_status'] = SimpleNamespace(state=BookValidity(row['book_validity']))
        ready, fresh = is_state_ready(raw), is_state_fresh(raw, row['wall_ms'], *limits)
        if (ready, fresh) != (row['native_ready'], row['native_fresh']):
            raise ValueError('checkpoint native readiness/freshness mismatch')
        buffer = buffers.setdefault(symbol, create_observation_buffer(symbol))
        consume_trade_events(buffer, deque(row['pending_trade_events']))
        if ready and fresh:
            record_market_state(buffer, build_market_state(symbol, raw, row['wall_ms']))
    if not buffers:
        return dict(status='UNAVAILABLE', reason='no observation checkpoints')
    profiles = []
    full_parameters = 'volatility_horizon_seconds' in acquisition.get('configuration',{}).get('observation',{})
    for symbol, buffer in buffers.items():
        if symbol not in source or digest(buffer) != digest(source[symbol]['observation_buffer']):
            raise ValueError('native observation buffer differs: ' + symbol)
        obs = acquisition['configuration']['observation']
        for field, function in (('markout_samples',build_markout_samples), ('post_fill_move_samples',build_post_fill_move_samples)):
            if source[symbol].get(field) is not None:
                value = function(buffer['fill_proxy_samples'], buffer['mid_samples'],
                                 obs['markout_horizons'], obs['markout_max_lag_seconds'])
                if digest(value) != digest(source[symbol][field]): raise ValueError('native markout samples differ')
        if full_parameters and buffer['mid_samples']:
            returns = fixed_horizon_returns(buffer['mid_samples'],obs['volatility_horizon_seconds'],obs['max_return_lag_seconds'])
            vols = rolling_volatility(returns,obs['volatility_window_size']) if returns else []
            if vols:
                mk = build_markout_samples(buffer['fill_proxy_samples'],buffer['mid_samples'],obs['markout_horizons'],obs['markout_max_lag_seconds'])
                pf = build_post_fill_move_samples(buffer['fill_proxy_samples'],buffer['mid_samples'],obs['markout_horizons'],obs['markout_max_lag_seconds'])
                params = {k:obs[k] for k in ('spread_threshold_bps','order_notional','max_depth_participation_ratio',
                          'volatility_thresholds_bps','volatility_horizon_seconds','volatility_window_size','max_gap_seconds')}
                profiles.append(build_pair_profile(symbol,buffer['window_start'],buffer['window_end'],
                    buffer['spread_samples'],buffer['bid_depth_samples'],buffer['ask_depth_samples'],returns,vols,
                    markout_profile=markout_profile(mk['BID'],mk['ASK']),
                    post_fill_move_profile=markout_profile(pf['BID'],pf['ASK']),**params))
    profile_status = 'UNAVAILABLE_INCOMPLETE_NATIVE_CONFIGURATION'
    if full_parameters:
        if digest([asdict(p) for p in profiles]) != digest(acquisition['profiles']):
            raise ValueError('native profiles differ')
        cfg = SelectorConfig(**acquisition['configuration']['selector_config']['contents'])
        if digest([asdict(r) for r in select_pairs(profiles,cfg)]) != digest(acquisition['selector_results']):
            raise ValueError('native selector results differ')
        profile_status = 'EXACT_NATIVE_PROFILES_AND_SELECTOR'
    return dict(status='EXACT_NATIVE_BUFFERS_AND_MARKOUTS', symbols=sorted(buffers),
                profile_selector_recomputation=profile_status,
                evidence_sha256=digest(source))


def quote_valid(payload):
    bid, ask = payload.best_bid, payload.best_ask
    return (type(bid) in (int,float) and type(ask) in (int,float)
            and math.isfinite(bid) and math.isfinite(ask) and 0 < bid <= ask)


def replay_symbol(events, symbol, start_ns, end_ns, deadlines, limits=(2000,2000,2000), *,
                  book_identity=None, book_depth=None, channel_expiry=None, markout_clock_ns=False,book_bounds=None):
    """Shared causal channel math; explicit HL callbacks never manufacture a nonce.

    Defaults retain the qualified schema-2/MEXC contract and historical outputs.
    A venue callback may declare unavailable full-band depth by returning None.
    HL opts into exact integer-nanosecond matching at the unchanged 250ms boundary.
    """
    if type(markout_clock_ns) is not bool:
        raise ValueError('explicit boolean markout clock mode required')
    identity=book_identity or (lambda event:event.payload.nonce)
    expires=channel_expiry or (lambda event,limit:event.timing.local_received_monotonic_ns+limit*1000000)
    rows = [r for r in events if r.symbol == symbol]
    if markout_clock_ns:
        if len(rows)>200000:raise ValueError('HL_CAUSAL_EVENT_BUDGET')
        if any(a.timing.local_received_monotonic_ns>b.timing.local_received_monotonic_ns for a,b in zip(rows,rows[1:])):
            raise ValueError('HL_CAUSAL_RECEIPT_ROLLBACK')
    index, ticker, book, book_nonce = 0, None, None, None
    samples, distinct_quotes, distinct_books = [], set(), set()
    for deadline in deadlines:
        while index < len(rows) and rows[index].timing.local_received_monotonic_ns <= deadline:
            r = rows[index]
            if r.record_type is K.MARKET_TICKER: ticker = r
            if r.record_type is K.MARKET_BOOK and identity(r) != book_nonce:
                book, book_nonce = r, identity(r)
            index += 1
        ticker_ok = (ticker is not None and quote_valid(ticker.payload)
                     and ticker.timing.local_received_monotonic_ns<=deadline<=expires(ticker,limits[0]))
        depth_ok = book is not None and book.timing.local_received_monotonic_ns<=deadline<=expires(book,limits[1])
        mid = (ticker.payload.best_bid+(ticker.payload.best_ask-ticker.payload.best_bid)/2) if ticker_ok else None
        depth = ((book_depth(book) if book_depth is not None else calculate_depth(dict(bids=book.payload.bids,asks=book.payload.asks)))
                 if depth_ok else None)
        bounds=book_bounds(book) if depth_ok and book_bounds is not None else None
        if book_depth is not None and depth is None and bounds is None:depth_ok=False
        if ticker_ok: distinct_quotes.add((ticker.payload.best_bid,ticker.payload.best_ask))
        if depth_ok: distinct_books.add(identity(book))
        samples.append(dict(monotonic_ns=deadline, mid=mid, depth=depth,
                            **(dict(depth_bounds=bounds) if book_bounds is not None else {}),
                            ticker_source_ns=ticker.timing.local_received_monotonic_ns if ticker_ok else None,
                            depth_source_ns=book.timing.local_received_monotonic_ns if depth_ok else None,
                            **(dict(ticker_expiry_ns=expires(ticker,limits[0]) if ticker_ok else None,
                                    depth_expiry_ns=expires(book,limits[1]) if depth_ok else None) if channel_expiry else {}),
                            label='LIVE_VALID' if ticker_ok and depth_ok else 'CHANNEL_PARTIAL_OR_UNAVAILABLE'))
    mids, history, proxies, seen = [], deque(maxlen=1000), [], set()
    mid_ns, proxy_ns = [], []
    # HL quotes have monotone source time after projection. Keep the complete
    # bounded window index: delayed trades can legitimately reference a quote
    # behind more than 1000 later-source updates already received locally.
    entry_sources, entry_mids, last_touch = [], [], None
    for r in rows:
        ns = r.timing.local_received_monotonic_ns
        if ns > end_ns: break
        if r.record_type is K.MARKET_TICKER and quote_valid(r.payload):
            mid = r.payload.best_bid+(r.payload.best_ask-r.payload.best_bid)/2
            source=r.timing.exchange_timestamp_ms
            if markout_clock_ns:
                touch=(r.payload.best_bid,r.payload.best_ask)
                if entry_sources and source<entry_sources[-1]:raise ValueError('HL_CAUSAL_SOURCE_ROLLBACK')
                if entry_sources and source==entry_sources[-1]:
                    if touch!=last_touch:raise ValueError('HL_CAUSAL_SAME_SOURCE_CONFLICT')
                    continue  # never refresh availability with a duplicate observation
                entry_sources.append(source);entry_mids.append(mid);last_touch=touch
            else:history.append((source,mid))
            if ns >= start_ns:
                mids.append((ns/1e9,mid))
                mid_ns.append(ns)
        if r.record_type is K.MARKET_TRADE and ns >= start_ns and r.payload.public_trade_id not in seen:
            seen.add(r.payload.public_trade_id)
            p = r.payload
            if p.side not in ('buy','sell') or p.price <= 0 or p.quantity <= 0:
                raise ValueError('trade cannot support a valid fill proxy')
            if markout_clock_ns:
                prior=bisect_left(entry_sources,r.timing.exchange_timestamp_ms)-1
                entry_mid=(entry_mids[prior] if prior>=0 and r.timing.exchange_timestamp_ms-entry_sources[prior]<=250 else None)
            else:entry_mid, _ = find_pre_trade_mid(history, r.timing.exchange_timestamp_ms, 250)
            proxies.append(dict(fill_time=ns/1e9,fill_price=p.price,entry_mid=entry_mid,
                                side='BID' if p.side == 'sell' else 'ASK'))
            proxy_ns.append(ns)
    markouts = []
    mid_times = [t for t,m in mids]
    for proxy, fill_ns in zip(proxies,proxy_ns):
        for horizon in (1.,5.):
            target = proxy['fill_time']+horizon
            eligible = target <= end_ns/1e9
            first = bisect_left(mid_times,target)
            curve = markout_curve(proxy['fill_time'],proxy['fill_price'],proxy['side'],mids[first:first+1],[horizon],.25)
            value = curve.get(horizon) if eligible else None
            if markout_clock_ns:
                target_ns=fill_ns+int(horizon)*1_000_000_000
                eligible=target_ns<=end_ns
                first=bisect_left(mid_ns,target_ns)
                matched_ns=mid_ns[first] if eligible and first<len(mid_ns) else None
                value=(markout_bps(proxy['fill_price'],mids[first][1],proxy['side'])
                    if matched_ns is not None and matched_ns-target_ns<=250_000_000 else None)
            edge = entry_edge_bps(proxy['fill_price'],proxy['entry_mid'],proxy['side']) if proxy['entry_mid'] is not None else None
            match = mid_times[first] if eligible and first<len(mid_times) else None
            markouts.append(dict(side=proxy['side'],horizon_seconds=horizon,fill_time=proxy['fill_time'],
                                 gross_bps=value,post_fill_bps=value-edge if value is not None and edge is not None else None,
                                 lag_ms=((matched_ns-target_ns)/1_000_000 if matched_ns is not None else None) if markout_clock_ns
                                     else ((match-target)*1000 if match is not None else None),
                                 known_at_monotonic_ns=(matched_ns if markout_clock_ns else round(match*1e9)) if value is not None else None,
                                 horizon_within_window=eligible,
                                 label='VALID_MARKOUT_PROXY_NOT_EXECUTION' if value is not None else 'UNAVAILABLE'))
    coverage = 0
    for a,b in zip(samples,samples[1:]):
        if a['label'] == 'LIVE_VALID':
            # Integrate only until the actual channel expires, not a whole grid cell.
            until = min(b['monotonic_ns'],a.get('ticker_expiry_ns',a['ticker_source_ns']+limits[0]*1_000_000),
                        a.get('depth_expiry_ns',a['depth_source_ns']+limits[1]*1_000_000))
            coverage += max(0,until-a['monotonic_ns'])
    span = end_ns-start_ns
    minutes = span/60_000_000_000
    summaries = {}
    for side in ('BID','ASK'):
        summaries[side] = {}
        for horizon in (1.,5.):
            relevant = [m for m in markouts if m['side']==side and m['horizon_seconds']==horizon]
            valid = [m['post_fill_bps'] for m in relevant if m['post_fill_bps'] is not None]
            censored = sum(not m['horizon_within_window'] for m in relevant)
            summaries[side][str(horizon)] = dict(raw_proxies=len(relevant),valid_post_fill=len(valid),
                unavailable=len(relevant)-len(valid),
                # horizon ends after the window: unobservable by design, not a missing outcome
                censored_by_window_end=censored,unavailable_observable=len(relevant)-len(valid)-censored,
                median_post_fill_bps=median(valid) if valid else None,
                negative_ratio=sum(x<0 for x in valid)/len(valid) if valid else None,
                valid_per_minute=len(valid)/minutes if minutes else None,
                valid_per_proxy=len(valid)/len(relevant) if relevant else None)
    return dict(symbol=symbol,samples=samples,proxy_count=len(proxies),markouts=markouts,
                event_markout_summary=summaries,
                rejected_by_cause=dict(TICKER_UNAVAILABLE=sum(r['ticker_source_ns'] is None for r in samples),
                                      DEPTH_UNAVAILABLE=sum(r['depth_source_ns'] is None for r in samples)),
                informative_quote_states_per_minute=len(distinct_quotes)/minutes if minutes else None,
                simultaneous_coverage_lower_bound=coverage/span if span else None,
                distinct_quote_states=len(distinct_quotes),distinct_book_nonces=len(distinct_books),
                temporal_axis=('LOCAL_RECEIPT_MONOTONIC_SECONDS; INTEGER_NS_MATCHING; NOT_V1_WALL_CLOCK_EQUIVALENCE'
                    if markout_clock_ns else 'LOCAL_RECEIPT_MONOTONIC_SECONDS; NOT_V1_WALL_CLOCK_EQUIVALENCE'),
                v1_grid_reconciliation='UNAVAILABLE_LOCAL_HEARTBEAT_SCHEDULE_NOT_RECORDED',
                retrospective='NOT_IMPLEMENTED',wire_continuity='NATIVE_SUPERVISOR_PROVENANCE_NOT_REPROVED')


def build(directory, *, acquisition=None, window=None):
    manifest, checkpoints, events, duplicates = load_recording(directory)
    obs = [r for r in checkpoints['checkpoints'] if r['phase'] == 'OBSERVATION']
    if not obs: raise ValueError('no observation window')
    start, end = window or (min(r['monotonic_ns'] for r in obs),max(r['monotonic_ns'] for r in obs))
    if type(start) is not int or type(end) is not int or start >= end:
        raise ValueError('strict positive monotonic window required')
    if start < min(r['monotonic_ns'] for r in obs) or end > max(r['monotonic_ns'] for r in obs):
        raise ValueError('requested window outside recorded observation')
    if (end-start)//200_000_000+1 > 20000:
        raise ValueError('replay schedule capacity exceeded (20000 deadlines per symbol)')
    schedules = {'OBSERVED': sorted(set(r['monotonic_ns'] for r in obs if start <= r['monotonic_ns'] <= end)),
                 '500MS': list(range(start,end+1,500_000_000)), '200MS': list(range(start,end+1,200_000_000))}
    if sum(map(len,schedules.values()))*len({r.symbol for r in events}) > 100000:
        raise ValueError('aggregate replay deadline capacity exceeded')
    return dict(schema=VERSION, status='QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE',
                input_digests={k:manifest[k] for k in ('event_sha256','checkpoint_sha256','native_evidence_sha256')},
                parameters=dict(window_monotonic_ns=[start,end],freshness_ms=checkpoints['limits_ms'],
                                markout_lag_seconds=.25,horizons_seconds=[1.,5.]),
                provenance_layers=['VALIDATED_NORMALIZED_EVENT','RECONSTRUCTED_CHANNEL_STATE','OBSERVED_CHECKPOINT',
                                   'TEMPORALLY_VALID_CHANNEL_SAMPLE','FILL_PROXY','VALID_MARKOUT','AGGREGATE'],
                duplicates=duplicates,observed_reconciliation=reconcile_observed(checkpoints,acquisition,manifest),
                schedules={name:[replay_symbol(events,s,start,end,
                                 [r['monotonic_ns'] for r in obs if r['symbol'] == s and start <= r['monotonic_ns'] <= end]
                                 if name == 'OBSERVED' else deadlines,checkpoints['limits_ms'])
                                 for s in sorted({r.symbol for r in events})] for name,deadlines in schedules.items()},
                economic_status='NOT_DEMONSTRATED',operational_use=False)
