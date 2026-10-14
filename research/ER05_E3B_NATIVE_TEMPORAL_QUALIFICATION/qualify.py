"""Streaming native archive qualification; no market execution or network calls."""
import argparse
from dataclasses import asdict
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import socket
from unittest.mock import patch

from market_data.market_files.validated_mexc import ValidatedMexc
from .books import AuditIndex, OwnedL2, load_seeds, canonical
from .markets import SourceLimits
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


def expected_counts(dataset):
    """Counts declared by the sealed acquisition, never a hardcoded cohort oracle."""
    path = Path(dataset) / 'SUMMARY.json'
    summary = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    raw = summary.get('raw_frame_rows_persisted')
    trades = summary.get('native_trade_observations', summary.get('capture', {}).get('record_counts', {}).get('MARKET_TRADE'))
    for value in (raw, trades):
        if value is not None and (type(value) is not int or value < 0):
            raise SourceError('invalid acquisition-declared count')
    return raw, trades


def count_gate(name, actual, expected):
    status = 'NOT_EVALUABLE' if expected is None else 'PASS' if actual == expected else 'FAIL'
    return gate(name, status, dict(expected=expected, actual=actual))


def qualify(dataset, output, *, limits=SourceLimits()):
    dataset, output = Path(dataset).resolve(), Path(output).resolve()
    if output.is_relative_to(dataset) or dataset.is_relative_to(output):
        raise SourceError('output must be separate from input')
    output.mkdir(parents=True, exist_ok=False)
    source = NativeSource(dataset, limits=limits)
    universe = source.universe
    symbols = universe.symbols
    expected_raw, expected_trades = expected_counts(dataset)
    exchange = ValidatedMexc()
    exchange.set_markets(list(universe.markets.values()))
    seeds = load_seeds(dataset, exchange, universe)
    index = AuditIndex(output / 'audit.sqlite', universe)
    books = OwnedL2(seeds, index, exchange=exchange)
    counts, problems = Counter(), Counter()
    per_symbol = {s: Counter() for s in symbols}
    previous_publication, previous_trade_time, previous_depth = {}, {}, {}
    empirical_envelopes = {s: {} for s in symbols}
    publication_lag = {s: dict(min_ms=None, max_ms=None) for s in symbols}
    first_receive = last_receive = None
    chain = None
    native_trade_digest = hashlib.sha256()
    sample_errors = []
    failure = None
    try:
        for frame in source:
            envelope, receipt = frame.envelope, frame.receipt
            symbol = frame.symbol
            books.push_frame(frame)
            body = 'depth' if envelope.depth else 'ticker' if envelope.book_ticker else 'deals'
            counts['raw_frames'] += 1
            counts['opaque_fields'] += len(envelope.opaque_fields)
            per_symbol[symbol][body] += 1
            first_receive = first_receive if first_receive is not None else receipt.clock.monotonic_before_ns
            last_receive, chain = receipt.clock.monotonic_after_ns, frame.prefix_sha256
            bucket = (last_receive - first_receive) // (300 * 1000000000)
            if bucket >= limits.max_diagnostic_5min_buckets:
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
    unresolved_classes = {s: Counter() for s in symbols}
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
        count_gate('raw_frame_count', counts['raw_frames'], expected_raw),
        count_gate('native_trade_count', counts['trade_observations'], expected_trades),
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
        e3b_1='FAIL' if any(g['status'] == 'FAIL' for g in checks[:8]) else
            'PASS' if all(g['status'] == 'PASS' for g in checks[:8]) else 'NOT_EVALUABLE',
        e3b_2_e2a_physical_scheduling='NOT_EVALUABLE', economic_driver_executed=False,
        market_execution=False, requests=0,
        censorship=dict(seed_ranges={s: {k: v for k, v in seed.items() if k != 'snapshot'} for s, seed in seeds.items()},
            bootstrap='No agent-consumable book until ACTIVE and seed receipt; no backdated availability',
            outside_seed='Unknown untouched prices outside finite seed range; updates only establish their own price',
            unresolved_tickers=audit['unresolved_tickers'],
            end_of_capture='Right-censored. No complete-future horizon or trade watermark inferred from EOF.'),
        memory_contract=dict(max_line_bytes=limits.max_line_bytes, max_frame_bytes=limits.max_frame_bytes,
            sqlite_cache_kib=limits.sqlite_cache_kib, max_bootstrap_frames_per_symbol=limits.max_bootstrap_frames_per_symbol,
            max_owned_levels_per_side=limits.max_owned_levels_per_side, max_examples=limits.max_examples,
            max_transitions=limits.max_transitions, recent_payloads=1024,
            max_diagnostic_5min_buckets=limits.max_diagnostic_5min_buckets),
        temporal_diagnostics=dict(publication_minus_execution_ms=publication_lag,
            min_receive_minus_send_ns_5min={s: sorted(values.items()) for s, values in empirical_envelopes.items()},
            interpretation='Descriptive clock-plus-delay envelopes; neither drift nor one-way latency is separately identified'),
        unresolved_ticker_classification={s: dict(c) for s, c in unresolved_classes.items()})
    (output / 'QUALIFICATION.json').write_text(canonical(result) + '\n', encoding='utf-8', newline='\n')
    context = dict(format='E3B_MARKET_AGNOSTIC_CONTEXT_V1', symbols=list(symbols),
        native_ids=dict(universe.symbol_ids), subscriptions=list(universe.subscriptions), limits=asdict(limits),
        symbol_sequences=books.symbol_sequences,
        symbol_lineages={s: list(key) for s, key in index.lineages.items()},
        qualification_scope='This archive and verified metadata only; other real MEXC markets NOT_TESTED',
        subscriptions_started=0, pair_selector_filters_applied=False, economic_driver=False)
    (output / 'SOURCE_CONTEXT.json').write_text(canonical(context) + '\n', encoding='utf-8', newline='\n')
    print(canonical(dict(e3b_1=result['e3b_1'], e3b_2='NOT_EVALUABLE_FROM_E2A', counts=dict(counts),
                         top_comparisons=audit['counts'], problems=result['problems'])), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='new separate directory')
    parser.add_argument('--limits', type=Path, help='explicit JSON SourceLimits overrides; no live subscriptions')
    args = parser.parse_args()
    with offline_only():
        overrides = json.loads(args.limits.read_text(encoding='utf-8')) if args.limits else {}
        result = qualify(args.input, args.output, limits=SourceLimits(**overrides))
    raise SystemExit(0 if result['e3b_1'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
