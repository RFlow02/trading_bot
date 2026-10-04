from dataclasses import FrozenInstanceError, replace
import json

import pytest

from replay.replay_files.raw_market_models import (
    BOOK_CONTRACT, BookData, ClockSample, RawMarketRecord, RawRecordType, ReceiveTiming,
    SessionEnd, SessionStart, StreamEvent, StreamEventType, TickerData, TradeData,
    raw_market_record_from_dict, raw_market_record_to_dict,
)


def market_record(kind, payload):
    return RawMarketRecord(kind, "session", payload, "TEST/USDT", 1, ReceiveTiming(900, 1000, 100, 200, 300))


def round_trip(record):
    encoded = json.dumps(raw_market_record_to_dict(record), sort_keys=True, allow_nan=False)
    assert raw_market_record_from_dict(json.loads(encoded)) == record
    return json.loads(encoded)


def test_schema_session_metadata_version_round_trip_and_immutable():
    record = RawMarketRecord(RawRecordType.SESSION_START, "session", SessionStart(("TEST/USDT",), 1000, 10, "3.14", "4.5.78"))
    data = round_trip(record)
    assert data["schema_version"] == 1
    assert data["payload"]["format_id"] == "RAW_MARKET_RECORDER_V1"
    assert data["payload"]["source_layer"] == "CCXT_PRO"
    assert data["payload"]["public_market_data_only"] is True
    assert data["payload"]["book_continuity_verifiable"] is False
    with pytest.raises(FrozenInstanceError):
        record.payload.symbols = ()
    data["schema_version"] = 2
    with pytest.raises(ValueError, match="schema_version"):
        raw_market_record_from_dict(data)


def test_ticker_round_trip_preserves_none_crossed_and_public_id_without_repair():
    record = market_record(RawRecordType.MARKET_TICKER, TickerData(102, 100, None, 3, "id"))
    round_trip(record)
    assert record.payload.best_bid > record.payload.best_ask
    assert record.payload.bid_quantity is None


def test_trade_round_trip_preserves_side_exactly_and_missing_id():
    for side in ("buy", "sell", "unknown", None):
        record = market_record(RawRecordType.MARKET_TRADE, TradeData(side, 99, 0.2))
        round_trip(record)
        assert record.payload.side == side
        assert record.payload.public_trade_id is None


def test_full_book_round_trip_preserves_order_extras_and_all_continuity_identifiers():
    bids = tuple((100 - i, i + 1, i) for i in range(200))
    asks = tuple((101 + i, i + 2) for i in range(200))
    record = market_record(RawRecordType.MARKET_BOOK, BookData(bids, asks, nonce=123, sequence="456", checksum="abc"))
    data = round_trip(record)
    assert len(data["payload"]["bids"]) == 200
    assert record.payload.bids == bids and record.payload.asks == asks
    assert (record.payload.nonce, record.payload.sequence, record.payload.checksum) == (123, "456", "abc")
    assert record.payload.book_contract == BOOK_CONTRACT
    assert record.payload.continuity_status == "UNKNOWN"


def test_missing_book_sequence_and_one_sided_books_are_honest():
    for bids, asks in (((), ((101, 1),)), (((99, 1),), ()), ((), ())):
        record = market_record(RawRecordType.MARKET_BOOK, BookData(bids, asks))
        round_trip(record)
        assert record.payload.nonce is None and record.payload.sequence is None
        assert record.payload.continuity_status == "UNKNOWN"


def test_clock_sample_round_trip_approximate_offset_rtt_and_uncertainty():
    sample = ClockSample(1000, 1_000_000, 1015, 1020, 21_000_000)
    record = RawMarketRecord(RawRecordType.CLOCK_SAMPLE, "session", sample, timing=ReceiveTiming(1015, 1020, 21_000_000, 22_000_000, 23_000_000))
    data = round_trip(record)
    assert data["payload"]["observed_rtt_ms"] == 20
    assert data["payload"]["approximate_server_minus_local_offset_ms"] == 5
    assert data["payload"]["approximate_uncertainty_ms"] == 10
    data["payload"]["observed_rtt_ms"] = 99
    with pytest.raises(ValueError, match="derived"):
        raw_market_record_from_dict(data)


def test_stream_lifecycle_round_trip_and_separate_generations():
    for event in StreamEventType:
        first = RawMarketRecord(RawRecordType.STREAM_EVENT, "session", StreamEvent(event, 1000, 100, "failure"), "TEST/USDT", 1)
        second = replace(first, stream_generation=2)
        round_trip(first)
        round_trip(second)
        assert first != second and first.payload.continuity_status == "UNKNOWN"


def test_session_end_round_trip_and_no_false_complete_with_loss():
    end = SessionEnd(2000, 1, 2, 3, 4, 0, 1, 0, 0, 0, None, False, "NORMAL", ("loss",))
    round_trip(RawMarketRecord(RawRecordType.SESSION_END, "session", end))
    with pytest.raises(ValueError, match="complete"):
        replace(end, complete=True)


def test_models_reject_structural_corruption_and_unknown_schema_contract():
    with pytest.raises(ValueError):
        TickerData(float("nan"), 101, 1, 1)
    with pytest.raises(ValueError):
        TradeData("buy", float("inf"), 1)
    with pytest.raises(ValueError):
        BookData(([99, 1],), ())
    with pytest.raises(ValueError):
        ReceiveTiming(None, 1000, 300, 200)
    data = raw_market_record_to_dict(market_record(RawRecordType.MARKET_BOOK, BookData((), ())))
    data["payload"]["continuity_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        raw_market_record_from_dict(data)


def test_market_record_requires_timing_symbol_generation_and_matching_payload():
    record = market_record(RawRecordType.MARKET_TICKER, TickerData(99, 101, 1, 1))
    for changes in ({"timing": None}, {"symbol": None}, {"stream_generation": 0}, {"payload": TradeData("buy", 99, 1)}):
        with pytest.raises(ValueError):
            replace(record, **changes)


def test_session_and_stream_records_reject_nonnull_timing_even_if_not_timing_type():
    start = RawMarketRecord(RawRecordType.SESSION_START, "session", SessionStart(("TEST/USDT",), 1000, 10, "3.14"))
    stream = RawMarketRecord(RawRecordType.STREAM_EVENT, "session", StreamEvent(StreamEventType.STREAM_START, 1000, 100), "TEST/USDT", 1)
    for record in (start, stream):
        for invalid in (1, "timing", {}):
            with pytest.raises(ValueError):
                replace(record, timing=invalid)
