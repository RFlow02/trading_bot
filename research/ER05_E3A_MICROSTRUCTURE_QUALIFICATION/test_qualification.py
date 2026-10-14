"""Deterministic fixtures; no live feed, trading or economic outcomes."""
import json
import socket
from dataclasses import replace
from pathlib import Path

import pytest

from market_data.market_files.book_integrity import BookIntegrityError, BookSupervisor, structure_reason
from market_data.market_files.mexc_feed_evidence import ReceiveClock, clock_anomalies
from market_data.market_files.validated_mexc import ValidatedMexc
from replay.replay_files.raw_market_models import ReceiveTiming, TickerData, StreamEventType
from replay.replay_files.validated_market_models import ValidatedBookData, ValidatedStreamEvent
from research.ER05_C_ETH_STATEFUL_REPLAY import replay
from .analyze import Index, OwnedBooks, offline_only, readiness, trade_signature, validate_config, ndjson
from .observations import SymbolObservations, IntervalWriter, intersect_intervals, features


CONFIG = json.loads(Path(__file__).with_name("audit_config.json").read_text(encoding="utf-8"))
SYMBOL = "ETH/USDT"


def book(lineage=1, transport=1):
    return ValidatedBookData(((99.99, 5.0), (99.5, 2.0)), ((100.01, 2.0), (100.5, 1.0)),
        102, None, None, lineage, transport, 100.0, 5000, 99.99, 100.01)


def timing(received=0, available=1000):
    return ReceiveTiming(100, 200, received, received + 1, available)


def active(lineage=1):
    return ValidatedStreamEvent(StreamEventType.DATA_VALID, 200, 0, None, ("depth",),
                               None, lineage, 1, "ACTIVE", 0)


def state(tmp_path, name="intervals"):
    result = SymbolObservations(SYMBOL, tmp_path / f"{name}.jsonl", CONFIG, 0.01)
    result.lifecycle(active(), 1)
    result.advance(1000)
    result.update_ticker(TickerData(99.99, 100.01, 5.0, 2.0), timing())
    result.update_book(book(), timing(), 1, True, 1)
    return result


@pytest.fixture
def owned():
    with offline_only():
        exchange = ValidatedMexc()
        index = Index(":memory:")
        snapshot = dict(bids=[[99.99, 5.0]], asks=[[100.01, 2.0]], nonce=100)
        seeds = {SYMBOL: dict(snapshot=snapshot, finished_ns=0)}
        owner = OwnedBooks(exchange, seeds, [SYMBOL], CONFIG, index)
        yield owner
        index.close()


def delta(head, tail=None):
    return dict(fromVersion=str(head), toVersion=str(head if tail is None else tail),
                bids=[dict(price="99.99", quantity="5")], asks=[dict(price="100.01", quantity="2")])


def test_missing_delta_is_rejected_by_original_owner(owned):
    owned.push(SYMBOL, delta(101), 1000, 1)
    owned.push(SYMBOL, delta(103), 2000, 2)
    assert owned.result()[SYMBOL]["status"] == "FAIL"
    assert owned.result()[SYMBOL]["failure"]["reason"] == "GAP"


def test_out_of_order_delta_is_rejected(owned):
    owned.push(SYMBOL, delta(101), 1000, 1)
    owned.push(SYMBOL, delta(102), 2000, 2)
    owned.push(SYMBOL, delta(100), 3000, 3)
    assert owned.result()[SYMBOL]["failure"]["reason"] == "BACKWARDS"


def test_overlap_is_not_silently_accepted(owned):
    owned.push(SYMBOL, delta(101), 1000, 1)
    owned.push(SYMBOL, delta(101, 102), 2000, 2)
    assert owned.result()[SYMBOL]["failure"]["reason"] == "OVERLAP"


def test_two_contiguous_pushes_reach_active_without_new_reducer(owned):
    owned.push(SYMBOL, delta(101), 1000, 1)
    assert owned.result()[SYMBOL]["final_state"] == "VALIDATING"
    owned.push(SYMBOL, delta(102), 2000, 2)
    result = owned.result()[SYMBOL]
    assert result["status"] == "PASS" and result["final_state"] == "ACTIVE"
    assert result["final_nonce"] == 102


def test_snapshot_supersedes_old_buffer_without_gap_claim(owned):
    owned.seeds[SYMBOL]["finished_ns"] = 1500
    owned.push(SYMBOL, delta(100), 1000, 1)
    owned.push(SYMBOL, delta(101), 2000, 2)
    owned.push(SYMBOL, delta(102), 3000, 3)
    assert owned.result()[SYMBOL]["status"] == "PASS"
    assert owned.result()[SYMBOL]["counts"]["superseded_by_cache_selection"] == 1


def test_missing_seed_not_promoted(owned):
    owned.seeds.clear()
    owned.push(SYMBOL, delta(101), 1000, 1)
    assert owned.result()[SYMBOL]["status"] == "FAIL"


def test_locked_or_crossed_original_structure_checks():
    assert structure_reason(dict(bids=[[100, 1]], asks=[[100, 1]], nonce=1)) == "CROSSED"
    with pytest.raises(ValueError, match="crossed"):
        replace(book(), asks=((99.98, 1),), recorded_ask_touch=99.98)


def test_invalid_receive_enqueue_dequeue_order_rejected():
    with pytest.raises(ValueError, match="enqueue"):
        ReceiveTiming(100, 100, 20, 10, 30)
    with pytest.raises(ValueError, match="dequeue"):
        ReceiveTiming(100, 100, 10, 20, 15)


def test_local_clock_regression_uses_existing_owner():
    old = ReceiveClock(1000, 100, 101)
    current = ReceiveClock(999, 99, 100)
    assert set(clock_anomalies(old, current, tolerance_ns=5)) >= {"MONOTONIC_RECEIPT_REGRESSION", "WALL_RECEIPT_REGRESSION"}


def test_exchange_timestamp_not_used_as_receive_availability(tmp_path):
    s = SymbolObservations(SYMBOL, tmp_path / "cutoff.jsonl", CONFIG, 0.01)
    s.lifecycle(active(), 1)
    s.advance(1000)
    s.update_ticker(TickerData(99.99, 100.01, 5, 2), timing(0, 1000))
    # An old exchange timestamp doesn't make this record available earlier.
    s.advance(5000)
    s.update_book(book(), timing(0, 5000), 1, True, 1)
    s.advance(10000)
    s.finish()
    rows = [json.loads(line) for line in (tmp_path / "cutoff.jsonl").read_text().splitlines()]
    assert all(row["start_ns"] >= 5000 for row in rows if row["status"] == "PASS")


def test_stale_intervals_are_censored_and_not_bridged(tmp_path):
    s = state(tmp_path)
    s.advance(2_000_000_000)
    result = s.finish()
    assert result["qualified_local_seconds"] == pytest.approx(0.999999)
    assert result["intervals"]["duration_seconds"]["NOT_EVALUABLE"] > 0.99
    rows = [json.loads(line) for line in (tmp_path / "intervals.jsonl").read_text().splitlines()]
    assert any("BOOK_STALE" in row["reasons"] for row in rows)


def test_lineage_change_requires_new_book_observation(tmp_path):
    s = state(tmp_path)
    s.advance(10000)
    s.lifecycle(active(2), 1)
    assert "BOOK_UNOBSERVED" in s.reasons_at(10000)
    s.update_book(book(lineage=1), timing(0, 10000), 1, True, 2)
    assert "BOOK_NATIVE_BINDING_UNQUALIFIED" in s.reasons_at(10000)
    s.finish()


def test_snapshot_book_state_invalidation_does_not_reuse_old_lineage(tmp_path):
    s = state(tmp_path)
    event = ValidatedStreamEvent(StreamEventType.DATA_INVALID_GAP, 200, 10000, "GAP", ("depth",),
                                 "BOOK_GAP", 1, 1, "INVALID", 0)
    s.advance(10000)
    s.lifecycle(event, 1)
    assert "BOOK_NOT_ACTIVE" in s.reasons_at(10000)
    s.finish()


def test_natural_absence_of_trade_is_not_data_loss(tmp_path):
    s = state(tmp_path)
    s.advance(100_000_000)
    result = s.finish()
    assert result["observed_trade_rate_per_minute"] == 0
    assert "NOT_EVIDENCE_OF_LOSS" in result["zero_trades_interpretation"]
    assert result["trade_rate_status"].startswith("DESCRIPTIVE_PROXY")


def test_duplicate_index_preserves_identity_and_multiplicity():
    index = Index(":memory:")
    try:
        assert not index.duplicate("same-record")
        assert index.duplicate("same-record")
        index.add_trade("same-fingerprint", 100, 1)
        index.add_trade("same-fingerprint", 100, 1)
        assert not index.consume_trade("same-fingerprint", 99)
        assert index.consume_trade("same-fingerprint", 100)
        assert index.consume_trade("same-fingerprint", 100)
        assert not index.consume_trade("same-fingerprint", 100)
    finally:
        index.close()


def test_events_after_decision_cutoff_cannot_bind():
    index = Index(":memory:")
    try:
        index.add_trade("future", 5000, 1)
        assert not index.consume_trade("future", 4999)
        assert index.consume_trade("future", 5000)
    finally:
        index.close()


def test_simultaneous_coverage_insufficient(tmp_path):
    paths = []
    for i, (left, right) in enumerate(((0, 10), (11, 20), (0, 20), (0, 20))):
        path = tmp_path / f"p{i}.jsonl"
        writer = IntervalWriter(path)
        writer.add(left, right, (), True)
        writer.close()
        paths.append(path)
    result = intersect_intervals(paths, tmp_path / "intersection.jsonl")
    assert result["duration_seconds"] == 0 and result["interval_count"] == 0


def test_simultaneous_coverage_and_reference_band_are_separate(tmp_path):
    paths = []
    for i in range(4):
        path = tmp_path / f"p{i}.jsonl"
        writer = IntervalWriter(path)
        writer.add(0, 1_000_000_000, (), i != 2)
        writer.close()
        paths.append(path)
    assert intersect_intervals(paths, tmp_path / "local.jsonl")["duration_seconds"] == 1
    assert intersect_intervals(paths, tmp_path / "reference.jsonl", require_reference=True)["duration_seconds"] == 0


def test_not_qualified_states_never_automatically_promoted():
    technical = ("manifest", "sources", "session_counts", "wire_integrity", "book_integrity",
                 "normalized_binding", "normalized_timing", "duplicate_records")
    checks = [dict(name=name, status="PASS") for name in technical]
    checks += [dict(name=name, status="NOT_EVALUABLE") for name in
               ("feed_completeness", "trade_completeness", "clock_projection", "causal_reader")]
    assert readiness(checks, 7200, 7200) == "BLOCKED"


def test_partial_gate_requires_causal_qualification():
    names = ("manifest", "sources", "session_counts", "wire_integrity", "book_integrity",
             "normalized_binding", "normalized_timing", "duplicate_records", "feed_completeness",
             "trade_completeness", "clock_projection", "causal_reader")
    checks = [dict(name=name, status="PASS") for name in names]
    assert readiness(checks, 100, 40) == "PARTIAL_REPLAY_ONLY"
    assert readiness(checks, 100, 100) == "REPLAY_READY"
    checks[-1]["status"] = "NOT_EVALUABLE"
    assert readiness(checks, 100, 40) == "BLOCKED"


def test_frozen_configuration_rejects_tuning():
    assert validate_config(CONFIG) == CONFIG
    changed = json.loads(json.dumps(CONFIG))
    changed["reference"]["bid_k"] = 3
    with pytest.raises(ValueError, match="frozen"):
        validate_config(changed)


def test_geometry_uses_original_owner_and_does_not_fund_asks():
    result = features(book(), 0.01, CONFIG["reference"])
    assert len(result["reference_distances"]) == 6
    assert result["reference_band_covered"]
    assert CONFIG["reference"]["capital_base"] == "0"
    assert replay.PARAMS["capital"] == dict(base="0", quote="1000")


def test_wide_spread_reference_prices_outside_record_band():
    wider = replace(book(), bids=((99.0, 1.0),), asks=((101.0, 1.0),),
                    recorded_bid_touch=99.0, recorded_ask_touch=101.0)
    assert not features(wider, 0.01, CONFIG["reference"])["reference_band_covered"]


def test_determinism_and_future_leakage_of_measurements(tmp_path):
    outputs = []
    for name in ("first", "second"):
        s = state(tmp_path, name)
        s.advance(10000)
        # Latest state applies only forward, not across the closed prefix.
        s.update_book(replace(book(), bids=((99.98, 1.0),), recorded_bid_touch=99.98), timing(9000, 10000), 1, True, 2)
        s.advance(20000)
        outputs.append(s.finish())
    assert outputs[0] == outputs[1]
    assert (tmp_path / "first.jsonl").read_bytes() == (tmp_path / "second.jsonl").read_bytes()


def test_public_ws_normalizer_uses_quantity_and_time():
    with offline_only():
        exchange = ValidatedMexc()
        parsed = exchange.parse_ws_trade(dict(price="100", quantity="2", tradeType=1, time="1000"),
            dict(symbol=SYMBOL, id="ETHUSDT", spot=True, type="spot", base="ETH", quote="USDT", contract=False))
        assert parsed["amount"] == 2 and parsed["price"] == 100
        assert parsed["timestamp"] == 1000 and parsed["side"] == "buy"
        assert parsed["id"] is None


def test_equal_batch_trade_fingerprints_are_not_equal_recorder_envelopes():
    first = timing(0, 1000)
    second = timing(0, 2000)
    assert first.local_received_monotonic_ns == second.local_received_monotonic_ns
    assert first.exchange_timestamp_ms == second.exchange_timestamp_ms
    assert first != second  # Distinct dequeues; not an exact duplicate record.
    assert trade_signature(SYMBOL, 100, "buy", 100, 1) == trade_signature(SYMBOL, 100, "buy", 100, 1)


def test_network_guard_forbids_even_loopback():
    with offline_only(), pytest.raises(RuntimeError, match="NETWORK_FORBIDDEN"):
        socket.create_connection(("127.0.0.1", 1))


def test_torn_ndjson_never_repaired(tmp_path):
    path = tmp_path / "torn.ndjson"
    path.write_bytes(b'{"one":1}\n{"two":2}')
    with pytest.raises(ValueError, match="physical line"):
        list(ndjson(path))
    assert path.read_bytes() == b'{"one":1}\n{"two":2}'


def test_causal_reader_remains_eth_only_and_capacity_bounded():
    from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, MexcDecodeError
    decoder = MexcD1Decoder()
    message = decoder._message_class()
    message.channel = "spot@public.aggre.bookTicker.v3.api.pb@100ms@APRUSDT"
    message.symbol = "APRUSDT"
    message.sendTime = 1000
    message.publicAggreBookTicker.bidPrice = "100"
    message.publicAggreBookTicker.bidQuantity = "1"
    message.publicAggreBookTicker.askPrice = "101"
    message.publicAggreBookTicker.askQuantity = "1"
    message.publicAggreBookTicker.version = "1"
    with pytest.raises(MexcDecodeError, match="symbol"):
        decoder.decode(message.SerializeToString(), receive_wall_ms=1000, receive_monotonic_ns=1000)
