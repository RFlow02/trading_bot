"""Read-only scalar capture audit. No recorder, depth or market policy changes."""

from bisect import bisect_right
from dataclasses import dataclass
import json
import math
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import percentile
from replay.replay_files.raw_market_models import MARKET_RECORD_TYPES, RawRecordType, raw_market_record_from_dict


def iter_sized_raw_records(path):
    """Strict streaming parse with exact original UTF-8 physical line byte counts."""
    with Path(path).open("rb") as source:
        for line_number, line in enumerate(source, 1):
            try:
                if not line.endswith(b"\n"):
                    raise ValueError("unterminated JSONL line")
                yield raw_market_record_from_dict(json.loads(line)), len(line)
            except (ValueError, TypeError, UnicodeError) as exception:
                raise ValueError(f"invalid raw market record at line {line_number}: {exception}") from exception


def _stats(values):
    return dict(count=len(values), minimum=min(values) if values else None,
                p50=percentile(values, 0.5), p95=percentile(values, 0.95),
                p99=percentile(values, 0.99), maximum=max(values) if values else None)


@dataclass(frozen=True)
class _Book:
    monotonic_ns: int
    generation: int
    bid_levels: int
    ask_levels: int
    best_bid: float | None
    best_ask: float | None
    encoded_bytes: int


def _symbol_summary(symbol, state, max_age_ms, total_bytes):
    books = sorted(state["books"], key=lambda row: row.monotonic_ns)
    ticker_index = {}
    for generation, values in state["tickers"].items():
        ordered = sorted(values, key=lambda row: row[0])
        ticker_index[generation] = ([row[0] for row in ordered], ordered)
    matched = agreement = bid_mismatch = ask_mismatch = both_mismatch = 0
    unmatched_reasons = {}
    bid_differences, ask_differences, bid_bps, ask_bps = [], [], [], []
    gaps, bursts = [], []
    burst_first = burst_last = None
    previous = None
    crossed_count = incomplete_book_count = 0
    for book in books:
        if previous is not None and previous.generation == book.generation:
            gaps.append((book.monotonic_ns - previous.monotonic_ns) / 1_000_000)
        if previous is not None and previous.generation != book.generation and burst_first is not None:
            bursts.append((burst_last - burst_first) / 1_000_000)
            burst_first = burst_last = None
        crossed = book.best_bid is not None and book.best_ask is not None and book.best_bid >= book.best_ask
        if crossed:
            crossed_count += 1
            if burst_first is None:
                burst_first = book.monotonic_ns
            burst_last = book.monotonic_ns
        elif burst_first is not None:
            bursts.append((burst_last - burst_first) / 1_000_000)
            burst_first = burst_last = None
        if book.best_bid is None or book.best_ask is None:
            incomplete_book_count += 1
        times, ticks = ticker_index.get(book.generation, ([], []))
        index = bisect_right(times, book.monotonic_ns) - 1
        reason = None
        if index < 0:
            reason = "no_preceding_ticker_in_segment"
        elif (book.monotonic_ns - times[index]) / 1_000_000 > max_age_ms:
            reason = "ticker_too_old"
        elif None in (ticks[index][1], ticks[index][2], book.best_bid, book.best_ask):
            reason = "missing_top_of_book"
        if reason:
            unmatched_reasons[reason] = unmatched_reasons.get(reason, 0) + 1
        else:
            matched += 1
            _, bid, ask = ticks[index]
            bid_delta, ask_delta = book.best_bid - bid, book.best_ask - ask
            if bid_delta != 0:
                bid_differences.append(abs(bid_delta))
                if bid > 0:
                    bid_bps.append(abs(bid_delta) / bid * 10000)
            if ask_delta != 0:
                ask_differences.append(abs(ask_delta))
                if ask > 0:
                    ask_bps.append(abs(ask_delta) / ask * 10000)
            bid_mismatch += bid_delta != 0
            ask_mismatch += ask_delta != 0
            both_mismatch += bid_delta != 0 and ask_delta != 0
            agreement += bid_delta == 0 and ask_delta == 0
        previous = book
    if burst_first is not None:
        bursts.append((burst_last - burst_first) / 1_000_000)
    duration = (max(state["market_times"]) - min(state["market_times"])) / 1_000_000_000 if state["market_times"] else None
    growth = []
    if books:
        times = [book.monotonic_ns for book in books]
        for fraction in (0, 0.10, 0.25, 0.50, 0.75, 0.90, 1):
            target = times[0] + fraction * (times[-1] - times[0])
            selected = books[max(0, bisect_right(times, target) - 1)]
            growth.append(dict(elapsed_fraction=fraction,
                               observed_offset_seconds=(selected.monotonic_ns - times[0]) / 1_000_000_000,
                               stream_generation=selected.generation,
                               bid_levels=selected.bid_levels, ask_levels=selected.ask_levels))
    book_bytes = sum(book.encoded_bytes for book in books)
    trade_count = state["counts"][RawRecordType.MARKET_TRADE]
    return dict(
        symbol=symbol, ticker_record_count=state["counts"][RawRecordType.MARKET_TICKER],
        book_record_count=len(books), trade_record_count=trade_count,
        observed_market_window_monotonic_seconds=duration,
        trade_rate_per_second=trade_count / duration if duration else None,
        trade_rate_per_minute=trade_count * 60 / duration if duration else None,
        missing_public_trade_id_count=state["missing_ids"],
        missing_public_trade_id_ratio=state["missing_ids"] / trade_count if trade_count else None,
        starting_bid_level_count=books[0].bid_levels if books else None,
        starting_ask_level_count=books[0].ask_levels if books else None,
        ending_bid_level_count=books[-1].bid_levels if books else None,
        ending_ask_level_count=books[-1].ask_levels if books else None,
        bid_level_counts=_stats([b.bid_levels for b in books]),
        ask_level_counts=_stats([b.ask_levels for b in books]), ladder_growth=growth,
        encoded_book_record_bytes=_stats([b.encoded_bytes for b in books]),
        total_book_record_bytes=book_bytes, total_symbol_record_bytes=state["bytes"],
        book_fraction_of_file_bytes=book_bytes / total_bytes if total_bytes else None,
        observed_symbol_bytes_per_minute=state["bytes"] * 60 / duration if duration else None,
        observed_book_bytes_per_minute=book_bytes * 60 / duration if duration else None,
        crossed_book_count=crossed_count, crossed_book_ratio=crossed_count / len(books) if books else None,
        crossed_burst_count=len(bursts), crossed_burst_observed_span_ms=_stats(bursts),
        longest_crossed_burst_observed_span_ms=max(bursts) if bursts else None,
        incomplete_book_count=incomplete_book_count, book_interarrival_ms=_stats(gaps),
        ticker_book_concordance=dict(max_ticker_age_ms=max_age_ms, matched_count=matched,
                                     unmatched_count=len(books) - matched, unmatched_reasons=unmatched_reasons,
                                     exact_agreement_count=agreement, bid_mismatch_count=bid_mismatch,
                                     ask_mismatch_count=ask_mismatch, both_mismatch_count=both_mismatch,
                                     absolute_bid_price_difference=_stats(bid_differences),
                                     absolute_ask_price_difference=_stats(ask_differences),
                                     absolute_bid_difference_bps=_stats(bid_bps),
                                     absolute_ask_difference_bps=_stats(ask_bps)),
    )


def audit_raw_market_capture(path, *, max_ticker_age_ms=1000):
    """Keep scalar book/ticker evidence only; never retain full ladders or trades."""
    if type(max_ticker_age_ms) not in (int, float) or not math.isfinite(max_ticker_age_ms) or max_ticker_age_ms < 0:
        raise ValueError("max_ticker_age_ms must be finite nonnegative")
    symbols, counts, total_bytes = {}, {kind: 0 for kind in RawRecordType}, 0
    start = end = session_id = None
    for record, encoded_bytes in iter_sized_raw_records(path):
        if end is not None:
            raise ValueError("records after SESSION_END")
        if start is None:
            if record.record_type is not RawRecordType.SESSION_START:
                raise ValueError("session must begin with SESSION_START")
            start, session_id = record.payload, record.session_id
            symbols = {symbol: dict(counts={kind: 0 for kind in MARKET_RECORD_TYPES},
                                    books=[], tickers={}, missing_ids=0, bytes=0, market_times=[])
                       for symbol in start.symbols}
        elif record.record_type is RawRecordType.SESSION_START:
            raise ValueError("duplicate session start")
        if record.session_id != session_id:
            raise ValueError("mixed session IDs")
        counts[record.record_type] += 1
        total_bytes += encoded_bytes
        if record.record_type is RawRecordType.SESSION_END:
            end = record.payload
        if record.symbol is None:
            continue
        if record.symbol not in start.symbols:
            raise ValueError("undeclared market symbol")
        state = symbols[record.symbol]
        state["bytes"] += encoded_bytes
        if record.record_type not in MARKET_RECORD_TYPES:
            continue
        state["counts"][record.record_type] += 1
        stamp = record.timing.local_received_monotonic_ns
        state["market_times"].append(stamp)
        if record.record_type is RawRecordType.MARKET_TICKER:
            state["tickers"].setdefault(record.stream_generation, []).append((stamp, record.payload.best_bid, record.payload.best_ask))
        elif record.record_type is RawRecordType.MARKET_TRADE:
            state["missing_ids"] += record.payload.public_trade_id in (None, "")
        else:
            payload = record.payload
            state["books"].append(_Book(stamp, record.stream_generation, len(payload.bids), len(payload.asks),
                                        payload.bids[0][0] if payload.bids else None,
                                        payload.asks[0][0] if payload.asks else None, encoded_bytes))
    if start is None:
        raise ValueError("empty raw market capture")
    if end is not None:
        for kind, name in ((RawRecordType.MARKET_TICKER, "total_ticker_records"),
                           (RawRecordType.MARKET_BOOK, "total_book_records"),
                           (RawRecordType.MARKET_TRADE, "total_trade_records"),
                           (RawRecordType.STREAM_EVENT, "stream_lifecycle_record_count"),
                           (RawRecordType.CLOCK_SAMPLE, "clock_sample_count")):
            if counts[kind] != getattr(end, name):
                raise ValueError(f"SESSION_END count mismatch: {name}")
    return dict(format_id="RAW_CAPTURE_AUDIT_V1", session_id=session_id,
                session_complete=end is not None and end.complete, total_encoded_bytes=total_bytes,
                max_ticker_age_ms=max_ticker_age_ms,
                timing_contract="MONOTONIC_RECEIVE; LATEST_PRECEDING_TICKER_WITHIN_SAME_GENERATION",
                gap_interpretation="OBSERVED_SPACING_NOT_PROOF_OF_DATA_LOSS",
                growth_contract="LATEST_BOOK_AT_OR_BEFORE_ELAPSED_TIME_FRACTION",
                symbols=[_symbol_summary(symbol, state, max_ticker_age_ms, total_bytes) for symbol, state in sorted(symbols.items())])


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Streaming read-only raw capture audit")
    parser.add_argument("capture")
    parser.add_argument("--max-ticker-age-ms", type=float, default=1000)
    parser.add_argument("--json", action="store_true", help="emit complete compact scalar evidence")
    args = parser.parse_args()
    result = audit_raw_market_capture(args.capture, max_ticker_age_ms=args.max_ticker_age_ms)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        print(f"{result['session_id']}: complete={result['session_complete']} bytes={result['total_encoded_bytes']}")
        for symbol in result["symbols"]:
            match = symbol["ticker_book_concordance"]
            print(f"{symbol['symbol']}: ticker/book/trade={symbol['ticker_record_count']}/{symbol['book_record_count']}/{symbol['trade_record_count']}; "
                  f"ladder={symbol['starting_bid_level_count']}/{symbol['starting_ask_level_count']} -> {symbol['ending_bid_level_count']}/{symbol['ending_ask_level_count']}; "
                  f"book_bytes={symbol['total_book_record_bytes']}; crossed={symbol['crossed_book_count']}; "
                  f"concordance={match['exact_agreement_count']}/{match['matched_count']} unmatched={match['unmatched_count']}; "
                  f"missing_trade_ids={symbol['missing_public_trade_id_count']}")


if __name__ == "__main__":
    main()
