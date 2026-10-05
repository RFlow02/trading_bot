from dataclasses import replace
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from replay.replay_files.raw_market_audit import audit_raw_market_capture
from replay.replay_files.raw_market_models import (
    BookData, RawMarketRecord, RawRecordType, ReceiveTiming, SessionEnd, SessionStart,
    TickerData, TradeData, raw_market_record_to_dict,
)

SYMBOL = "BTC/USDT"


def event(kind, payload, ms, symbol=SYMBOL, generation=1):
    mono = ms * 1_000_000
    return RawMarketRecord(kind, "audit-session", payload, symbol, generation, ReceiveTiming(1000 + ms, 1100 + ms, mono, mono + 1000, mono + 2000))


def ticker(ms=0, bid=99, ask=101, symbol=SYMBOL, generation=1):
    return event(RawRecordType.MARKET_TICKER, TickerData(bid, ask, 1, 1), ms, symbol, generation)


def book(ms=0, bid=99, ask=101, bids=2, asks=2, symbol=SYMBOL, generation=1):
    return event(RawRecordType.MARKET_BOOK, BookData(tuple((bid - i, 1) for i in range(bids)),
                                                   tuple((ask + i, 1) for i in range(asks))), ms, symbol, generation)


def write_capture(path, records, symbols=(SYMBOL,)):
    counts = {kind: sum(record.record_type is kind for record in records) for kind in RawRecordType}
    start = RawMarketRecord(RawRecordType.SESSION_START, "audit-session", SessionStart(symbols, 1000, 100, "3.14"))
    end = RawMarketRecord(RawRecordType.SESSION_END, "audit-session",
                          SessionEnd(3000, counts[RawRecordType.MARKET_TICKER], counts[RawRecordType.MARKET_BOOK],
                                     counts[RawRecordType.MARKET_TRADE], 0, 0, 0, 0, 0, 0, None, True, "NORMAL", ()))
    lines = [json.dumps(raw_market_record_to_dict(record), ensure_ascii=False, sort_keys=True) + "\n"
             for record in [start, *records, end]]
    path.write_text("".join(lines), encoding="utf-8")
    return lines


def summary(records, max_age=1000):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "audit.jsonl"
        write_capture(path, records)
        return audit_raw_market_capture(path, max_ticker_age_ms=max_age)["symbols"][0]


def test_two_symbols_activity_rates_and_no_invented_ticks():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "audit.jsonl"
        records = [ticker(), book(100), ticker(1000), ticker(symbol="PYTH/USDT"),
                   book(1000, symbol="PYTH/USDT"), event(RawRecordType.MARKET_TRADE, TradeData("buy", 100, 1, None), 500)]
        write_capture(path, records, (SYMBOL, "PYTH/USDT"))
        report = audit_raw_market_capture(path)
        assert len(report["symbols"]) == 2 and report["session_complete"]
        first = report["symbols"][0]
        assert (first["ticker_record_count"], first["book_record_count"], first["trade_record_count"]) == (2, 1, 1)
        assert first["trade_rate_per_second"] == 1 and first["trade_rate_per_minute"] == 60
        assert "tick_size" not in first


def test_ladder_start_end_quantiles_and_deterministic_elapsed_growth():
    result = summary([book(0, bids=2, asks=3), book(500, bids=4, asks=5), book(1000, bids=6, asks=7)])
    assert (result["starting_bid_level_count"], result["ending_bid_level_count"]) == (2, 6)
    assert (result["starting_ask_level_count"], result["ending_ask_level_count"]) == (3, 7)
    assert result["bid_level_counts"]["p50"] == 4 and result["bid_level_counts"]["p95"] == pytest.approx(5.8)
    assert result["ask_level_counts"]["maximum"] == 7
    assert [r["elapsed_fraction"] for r in result["ladder_growth"]] == [0, .1, .25, .5, .75, .9, 1]
    assert [r["bid_levels"] for r in result["ladder_growth"]] == [2, 2, 2, 4, 4, 4, 6]


def test_byte_accounting_uses_original_physical_utf8_lines_not_reencoded_guesses():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "audit.jsonl"
        write_capture(path, [ticker(), book(), book(1000, bids=4)])
        result = audit_raw_market_capture(path)
        symbol = result["symbols"][0]
        with path.open("rb") as source:
            physical_lines = list(source)
        book_bytes = [len(line) for line in physical_lines[2:4]]
        assert result["total_encoded_bytes"] == path.stat().st_size
        assert symbol["total_book_record_bytes"] == sum(book_bytes)
        assert symbol["encoded_book_record_bytes"]["p50"] == sum(book_bytes) / 2
        assert symbol["observed_book_bytes_per_minute"] == sum(book_bytes) * 60
        # Changing only line endings changes book-byte attribution by exactly one
        # byte per book, while leaving the parsed market evidence unchanged.
        unix_bytes = b"".join(physical_lines).replace(b"\r\n", b"\n")
        path.write_bytes(unix_bytes)
        lf = audit_raw_market_capture(path)["symbols"][0]
        path.write_bytes(unix_bytes.replace(b"\n", b"\r\n"))
        crlf = audit_raw_market_capture(path)["symbols"][0]
        assert crlf["total_book_record_bytes"] == lf["total_book_record_bytes"] + 2


def test_crossed_single_record_includes_locked_touch_and_zero_observed_span():
    result = summary([book(0, bid=101, ask=101), book(100, bid=99, ask=101)])
    assert result["crossed_book_count"] == 1 and result["crossed_book_ratio"] == .5
    assert result["crossed_burst_count"] == 1 and result["longest_crossed_burst_observed_span_ms"] == 0


def test_crossed_consecutive_burst_duration_uses_monotonic_receive():
    result = summary([book(0, bid=102), book(50, bid=102), book(100, bid=102), book(200)])
    assert result["crossed_book_count"] == 3 and result["crossed_burst_count"] == 1
    assert result["longest_crossed_burst_observed_span_ms"] == 100


def test_multiple_crossed_bursts_and_segment_boundaries_do_not_merge():
    result = summary([book(0, bid=102), book(100), book(200, bid=102), book(250, bid=102), book(300, bid=102, generation=2)])
    assert result["crossed_burst_count"] == 3
    assert result["longest_crossed_burst_observed_span_ms"] == 50


def test_no_crossed_books_reports_zero_bursts_and_unavailable_duration():
    result = summary([book(), book(100)])
    assert result["crossed_book_count"] == result["crossed_burst_count"] == 0
    assert result["longest_crossed_burst_observed_span_ms"] is None


def test_latest_preceding_ticker_temporal_concordance_not_array_index():
    result = summary([ticker(0, bid=98), ticker(100), book(100), ticker(200, bid=97)])
    match = result["ticker_book_concordance"]
    assert match["matched_count"] == match["exact_agreement_count"] == 1
    assert match["bid_mismatch_count"] == match["ask_mismatch_count"] == 0


def test_stale_ticker_excluded_threshold_equality_included():
    match = summary([ticker(), book(100), book(101)], max_age=100)["ticker_book_concordance"]
    assert match["matched_count"] == 1 and match["unmatched_count"] == 1
    assert match["unmatched_reasons"] == {"ticker_too_old": 1}


def test_mismatches_separated_and_magnitude_in_price_and_bps():
    match = summary([ticker(), book(10, bid=98), book(20, ask=102), book(30, bid=98, ask=102)])["ticker_book_concordance"]
    assert (match["bid_mismatch_count"], match["ask_mismatch_count"], match["both_mismatch_count"]) == (2, 2, 1)
    assert match["absolute_bid_price_difference"]["p50"] == match["absolute_ask_price_difference"]["p50"] == 1
    assert match["absolute_bid_difference_bps"]["p50"] == pytest.approx(10000 / 99)


def test_missing_ticker_future_ticker_and_previous_generation_are_unmatched():
    match = summary([book(0), ticker(100), book(200, generation=2)])["ticker_book_concordance"]
    assert match["matched_count"] == 0 and match["unmatched_count"] == 2


def test_missing_public_trade_ids_preserve_count_and_ratio():
    records = [event(RawRecordType.MARKET_TRADE, TradeData("buy", 100, 1, identifier), index * 100)
               for index, identifier in enumerate((None, "", "public-id"))]
    result = summary(records)
    assert result["missing_public_trade_id_count"] == 2
    assert result["missing_public_trade_id_ratio"] == pytest.approx(2 / 3)


def test_book_interarrival_gaps_do_not_claim_data_loss():
    result = summary([book(0), book(100), book(500), book(1000, generation=2)])
    assert result["book_interarrival_ms"]["p50"] == 250
    assert result["book_interarrival_ms"]["maximum"] == 400


def test_streaming_audit_does_not_use_full_file_loading():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "audit.jsonl"
        write_capture(path, [ticker(), book()])
        with patch.object(Path, "read_text", side_effect=AssertionError("full file read forbidden")), patch.object(
            Path, "read_bytes", side_effect=AssertionError("full file read forbidden")
        ):
            assert audit_raw_market_capture(path)["symbols"][0]["book_record_count"] == 1


def test_incomplete_book_and_invalid_age_are_explicit():
    result = summary([ticker(), book(bids=0)])
    assert result["incomplete_book_count"] == 1
    assert result["ticker_book_concordance"]["unmatched_reasons"] == {"missing_top_of_book": 1}
    for age in (-1, float("nan"), True):
        with pytest.raises(ValueError, match="max_ticker_age"):
            audit_raw_market_capture("unread-file", max_ticker_age_ms=age)


def test_declared_inactive_symbol_is_reported_with_zero_activity_not_hidden():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "audit.jsonl"
        write_capture(path, [ticker(), book()], (SYMBOL, "PYTH/USDT"))
        inactive = audit_raw_market_capture(path)["symbols"][1]
        assert inactive["symbol"] == "PYTH/USDT" and inactive["book_record_count"] == 0
        assert inactive["trade_rate_per_second"] is None
