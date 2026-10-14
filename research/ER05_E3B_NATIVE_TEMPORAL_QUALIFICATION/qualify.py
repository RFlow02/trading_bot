"""Streaming native archive qualification; no market execution or network calls."""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import socket
from unittest.mock import patch

from market_data.market_files.validated_mexc import ValidatedMexc
from .books import AuditIndex, OwnedL2, load_seeds, canonical
from .native_decoder import SYMBOLS, WIRE_SYMBOLS
from .source import NativeSource, SourceError


@contextmanager
def offline_only():
    def deny(*args, **kwargs):
        raise RuntimeError('ER05_E3B_NETWORK_FORBIDDEN')
    with patch.object(socket.socket, 'connect', deny), patch.object(socket.socket, 'connect_ex', deny), \
            patch.object(socket, 'create_connection', deny), patch.object(socket, 'getaddrinfo', deny):
        yield


def gate(name, status, evidence, condition=None):
    if status not in ('PASS', 'FAIL', 'NOT_EVALUABLE'):
        raise ValueError('unknown qualification status')
    return dict(name=name, status=status, evidence=evidence, conditional_on=condition)


def qualify(dataset, output):
    dataset, output = Path(dataset).resolve(), Path(output).resolve()
    if output.is_relative_to(dataset) or dataset.is_relative_to(output):
        raise SourceError('output must be separate from input')
    output.mkdir(parents=True, exist_ok=False)
    source = NativeSource(dataset)
    metadata = json.loads((dataset / 'market_metadata.json').read_text(encoding='utf-8'))
    exchange = ValidatedMexc()
    exchange.set_markets(list(metadata['markets'].values()))
    seeds = load_seeds(dataset, exchange)
    index = AuditIndex(output / 'audit.sqlite')
    books = OwnedL2(seeds, index, exchange=exchange)
    counts, problems = Counter(), Counter()
    per_symbol = {s: Counter() for s in SYMBOLS}
    previous_publication, previous_trade_time, previous_depth = {}, {}, {}
    empirical_envelopes = {s: {} for s in SYMBOLS}
    publication_lag = {s: dict(min_ms=None, max_ms=None) for s in SYMBOLS}
    first_receive = last_receive = None
    chain = None
    native_trade_digest = hashlib.sha256()
    sample_errors = []
    failure = None
    try:
        for frame in source:
            envelope, receipt = frame.envelope, frame.receipt
            symbol = WIRE_SYMBOLS[envelope.symbol]
            body = 'depth' if envelope.depth else 'ticker' if envelope.book_ticker else 'deals'
            counts['raw_frames'] += 1
            counts['opaque_fields'] += len(envelope.opaque_fields)
            per_symbol[symbol][body] += 1
            first_receive = first_receive if first_receive is not None else receipt.clock.monotonic_before_ns
            last_receive, chain = receipt.clock.monotonic_after_ns, frame.prefix_sha256
            bucket = (last_receive - first_receive) // (300 * 1000000000)
            if bucket >= 256:
                raise SourceError('RESOURCE_DIAGNOSTIC_TIME_BUCKET_CAP')
            delta = last_receive - envelope.send_time_ms * 1000000
            previous_min = empirical_envelopes[symbol].get(bucket)
            empirical_envelopes[symbol][bucket] = min(delta, previous_min if previous_min is not None else delta)
            key = symbol, body
            if key in previous_publication and envelope.send_time_ms < previous_publication[key]:
                problems['publication_regressions'] += 1
            previous_publication[key] = envelope.send_time_ms
            if envelope.depth:
                depth = envelope.depth
                if symbol in previous_depth and depth.from_version != previous_depth[symbol] + 1:
                    problems['native_depth_noncontiguous'] += 1
                previous_depth[symbol] = depth.to_version
                books.push(symbol, depth, last_receive, receipt.sequence)
            if envelope.book_ticker:
                state = books.view(symbol)
                relation = ('no_seed' if state['nonce'] is None else 'equal' if state['nonce'] == envelope.book_ticker.version
                            else 'ahead' if envelope.book_ticker.version > state['nonce'] else 'behind')
                per_symbol[symbol]['ticker_version_' + relation] += 1
                if index.ticker(symbol, envelope.book_ticker, receipt.sequence) is False:
                    problems['top_mismatch_on_receipt'] += 1
            for item_index, trade in enumerate(envelope.trades):
                counts['trade_observations'] += 1
                per_symbol[symbol]['trades'] += 1
                lag = envelope.send_time_ms - trade.exchange_timestamp_ms
                observed = publication_lag[symbol]
                observed['min_ms'] = min(lag, observed['min_ms'] if observed['min_ms'] is not None else lag)
                observed['max_ms'] = max(lag, observed['max_ms'] if observed['max_ms'] is not None else lag)
                classification = index.trade(symbol, trade)
                if classification != 'NEW':
                    problems[classification] += 1
                if symbol in previous_trade_time and trade.exchange_timestamp_ms < previous_trade_time[symbol]:
                    per_symbol[symbol]['trade_execution_reordering'] += 1
                previous_trade_time[symbol] = trade.exchange_timestamp_ms
                identity = [symbol, receipt.sequence, item_index, trade.trade_id,
                            trade.exchange_timestamp_ms, envelope.send_time_ms, trade.price.text,
                            trade.quantity.text, trade.trade_type, envelope.raw_sha256]
                native_trade_digest.update((canonical(identity) + '\n').encode())
            if counts['raw_frames'] % 50000 == 0:
                index.db.commit()
                print('NATIVE_OFFLINE frames=' + str(counts['raw_frames']), flush=True)
    except (ValueError, RuntimeError) as error:
        failure = str(error)
        sample_errors.append(failure)
        books.invalidate_transport('SOURCE_PREFIX_REJECTED:' + failure)
    audit, owned = index.result(), books.result()
    unresolved_classes = {s: Counter() for s in SYMBOLS}
    for symbol, version, seq in index.db.execute('SELECT symbol,version,seq FROM pending_tickers ORDER BY seq'):
        seed_nonce = seeds.get(symbol, {}).get('snapshot', {}).get('nonce')
        last_nonce = owned['symbols'][symbol]['nonce']
        kind = ('before_or_at_seed' if seed_nonce is not None and int(version) <= seed_nonce else
                'after_last_owned' if last_nonce is not None and int(version) > last_nonce else
                'no_exact_aggregate_tail_observed')
        unresolved_classes[symbol][kind] += 1
    index.close()
    if failure:
        problems['source_prefix_rejected'] += 1
    checks = [
        gate('manifest_source_pins', 'PASS', source.provenance),
        gate('raw_frame_count', 'PASS' if counts['raw_frames'] == 533055 else 'FAIL', dict(expected=533055, actual=counts['raw_frames'])),
        gate('native_trade_count', 'PASS' if counts['trade_observations'] == 23511 else 'FAIL', dict(expected=23511, actual=counts['trade_observations'])),
        gate('native_identity_multiplicity', 'PASS' if not problems['DUPLICATE_ID'] and not problems['CONFLICTING_ID'] else 'FAIL', audit['identity']),
        gate('native_depth_continuity', 'PASS' if not problems['native_depth_noncontiguous'] else 'FAIL', problems['native_depth_noncontiguous']),
        gate('owned_seed_delta', 'PASS' if all(v['status'] == 'PASS' for v in owned['symbols'].values()) else
             'FAIL' if any(v['status'] == 'FAIL' for v in owned['symbols'].values()) else 'NOT_EVALUABLE', owned),
        gate('comparable_version_top', 'FAIL' if audit['counts'].get('top_mismatch', 0) else
             'PASS' if audit['counts'].get('top_equal', 0) else 'NOT_EVALUABLE', audit),
        gate('publication_order', 'PASS' if not problems['publication_regressions'] else 'FAIL', problems['publication_regressions']),
        gate('agent_original_availability', 'NOT_EVALUABLE', 'E2A has receive clocks, no original applied/available timestamps'),
        gate('physical_order_scheduling_from_e2a', 'NOT_EVALUABLE', 'no finite bilateral venue-now/one-way-latency bounds'),
        gate('trade_feed_completeness', 'NOT_EVALUABLE', 'IDs are not contiguous sequence and no independent captured ID source'),
        gate('fifo_and_depth_execution_time', 'NOT_EVALUABLE', 'aggregated L2/publication time is not L3 or individual depth execution'),
    ]
    result = dict(format='ER05_E3B_NATIVE_QUALIFICATION_V1', counts=dict(counts),
        problems={k: v for k, v in sorted(problems.items()) if v}, errors=sample_errors,
        per_symbol={s: dict(sorted(c.items())) for s, c in per_symbol.items()},
        provenance=source.provenance, prefix_sha256=chain, native_trade_identity_sha256=native_trade_digest.hexdigest(),
        receive_interval_ns=[first_receive, last_receive], owned_l2=owned, audit=audit, gates=checks,
        e3b_1='PASS' if all(g['status'] == 'PASS' for g in checks[:8]) else 'FAIL',
        e3b_2_e2a_physical_scheduling='NOT_EVALUABLE', economic_driver_executed=False,
        market_execution=False, requests=0,
        censorship=dict(seed_ranges={s: {k: v for k, v in seed.items() if k != 'snapshot'} for s, seed in seeds.items()},
            bootstrap='No agent-consumable book until ACTIVE and seed receipt; no backdated availability',
            outside_seed='Unknown untouched prices outside finite seed range; updates only establish their own price',
            unresolved_tickers=audit['unresolved_tickers'],
            end_of_capture='Right-censored. No complete-future horizon or trade watermark inferred from EOF.'),
        memory_contract=dict(max_line_bytes=16*1024*1024, max_frame_bytes=1048576, sqlite_cache_kib=2048,
            max_bootstrap_frames_per_symbol=256, max_owned_levels_per_side=10000,
            max_examples=20, max_transitions=64, recent_payloads=1024, max_diagnostic_5min_buckets=256),
        temporal_diagnostics=dict(publication_minus_execution_ms=publication_lag,
            min_receive_minus_send_ns_5min={s: sorted(values.items()) for s, values in empirical_envelopes.items()},
            interpretation='Descriptive clock-plus-delay envelopes; neither drift nor one-way latency is separately identified'),
        unresolved_ticker_classification={s: dict(c) for s, c in unresolved_classes.items()})
    (output / 'QUALIFICATION.json').write_text(canonical(result) + '\n', encoding='utf-8', newline='\n')
    print(canonical(dict(e3b_1=result['e3b_1'], e3b_2='NOT_EVALUABLE_FROM_E2A', counts=dict(counts),
                         top_comparisons=audit['counts'], problems=result['problems'])), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='new separate directory')
    args = parser.parse_args()
    with offline_only():
        result = qualify(args.input, args.output)
    raise SystemExit(0 if result['e3b_1'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
