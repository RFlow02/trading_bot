"""Read-only, streaming E2A audit. No live acquisition and no execution/replay."""
from __future__ import annotations

import argparse
import base64
from collections import Counter, deque
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import inspect
import importlib.metadata
import json
from pathlib import Path
import platform
import socket
import sqlite3
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from market_data.market_files.book_integrity import BookIntegrityError, structure_reason
from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, MexcDecodeError
from market_data.market_files.mexc_feed_evidence import ReceiveClock, MexcFrameReceipt, clock_anomalies
from market_data.market_files.validated_mexc import ValidatedMexc, native_version, verify_installed_source
from replay.replay_files.raw_market_audit import iter_sized_raw_records
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import verify_bundle, sha256_file, SOURCE_FILES
from research.ER05_C_ETH_STATEFUL_REPLAY import replay
from .observations import SymbolObservations, Scalar, intersect_intervals

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_INPUT = REPO.parent / "stark_evidence/er05_e2a/run_20261014_102759"
DEFAULT_OUTPUT = REPO.parent / "stark_evidence/er05_e3a/run_20261014_102759_audit"
EXTRA_OWNERS = (
    "market_data/market_files/mexc_d1_decoder.py", "market_data/market_files/mexc_causal_driver.py",
    "replay/replay_files/raw_market_audit.py", "replay/replay_files/raw_market_recovery.py",
    "recovery/recovery_files/execution_evidence.py", "integration/integration_files/causal_clock.py",
    "integration/integration_files/paper_closed_loop.py", "integration/integration_files/paper_decision_cycle.py",
    "quote_engine/quote_files/quote_engine.py", "paper_execution/paper_files/paper_exchange.py",
    "paper_execution/paper_files/paper_models.py", "research/ER05_C_ETH_STATEFUL_REPLAY/replay.py",
    "research/ER05_D3_MAKER_ARRIVAL_QUALIFICATION/qualify_maker.py",
)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def save(path, value):
    path.write_text(canonical(value) + "\n", encoding="utf-8", newline="\n")


def gate(name, status, definition, evidence, acceptance, reason=None):
    if status not in {"PASS", "FAIL", "NOT_EVALUABLE"}:
        raise ValueError("unknown gate status")
    return dict(name=name, status=status, formal_definition=definition, evidence=evidence,
                acceptance=acceptance, non_evaluable_reason=reason)


def readiness(checks, local_seconds, band_seconds):
    required = {row["name"]: row["status"] for row in checks}
    technical = ("manifest", "sources", "session_counts", "wire_integrity", "book_integrity",
                 "normalized_binding", "normalized_timing", "duplicate_records")
    if any(required.get(name) != "PASS" for name in technical):
        return "BLOCKED"
    # Hashes/active books never substitute for causal/complete trade evidence.
    causal = ("feed_completeness", "trade_completeness", "clock_projection", "causal_reader")
    if any(required.get(name) != "PASS" for name in causal):
        return "BLOCKED"
    if local_seconds <= 0 or band_seconds <= 0:
        return "BLOCKED"
    return "REPLAY_READY" if band_seconds == local_seconds else "PARTIAL_REPLAY_ONLY"


@contextmanager
def offline_only():
    def deny(*args, **kwargs):
        raise RuntimeError("ER05_E3A_NETWORK_FORBIDDEN")
    with patch.object(socket.socket, "connect", deny), patch.object(socket.socket, "connect_ex", deny), \
            patch.object(socket, "create_connection", deny), patch.object(socket, "getaddrinfo", deny):
        yield


def ndjson(path, max_line_bytes=16 * 1024 * 1024):
    with path.open("rb") as source:
        number = 0
        while line := source.readline(max_line_bytes + 1):
            number += 1
            if len(line) > max_line_bytes or not line.endswith(b"\n"):
                raise ValueError(f"invalid bounded NDJSON physical line {number}: {path.name}")
            yield number, json.loads(line)


def validate_config(config):
    original = json.loads((HERE / "audit_config.json").read_text(encoding="utf-8"))
    if config != original:
        raise ValueError("E3A configuration differs from frozen local reference")
    reference = config["reference"]
    for key in ("num_levels", "bid_k", "ask_k", "bid_step", "ask_step", "bid_target_notional", "ask_target_notional"):
        if reference[key] != replay.PARAMS["quote"][key]:
            raise ValueError("reference geometry differs from ER05-C")
    if reference["capital_quote_usdt"] != replay.PARAMS["capital"]["quote"] or reference["capital_base"] != replay.PARAMS["capital"]["base"]:
        raise ValueError("reference capital differs from ER05-C")
    if reference["latency_ms"] != replay.PARAMS["latency"]:
        raise ValueError("reference latency scenarios differ from ER05-C")
    if config["fresh_book_ms"] != replay.PARAMS["max_book_age_ms"]:
        raise ValueError("freshness differs from ER05-C")
    return config


class Index:
    """Disk-backed identities and native binding; bounded SQLite cache."""
    def __init__(self, path, cache_kib=2048):
        self.db = sqlite3.connect(path)
        self.db.execute(f"PRAGMA cache_size=-{int(cache_kib)}")
        self.db.execute("PRAGMA temp_store=FILE")
        self.db.execute("CREATE TABLE depth(symbol TEXT,nonce TEXT,receive_ns INT,seq INT,bid REAL,ask REAL,PRIMARY KEY(symbol,nonce))")
        self.db.execute("CREATE TABLE wire_trade(signature TEXT,receive_ns INT,seq INT,remaining INT,PRIMARY KEY(signature,receive_ns,seq))")
        self.db.execute("CREATE INDEX trade_lookup ON wire_trade(signature,receive_ns)")
        self.db.execute("CREATE TABLE records(signature TEXT PRIMARY KEY)")
        self.db.execute("CREATE TABLE trade_ids(symbol TEXT,id TEXT,signature TEXT,PRIMARY KEY(symbol,id))")
        self.db.execute("CREATE TABLE fingerprints(signature TEXT PRIMARY KEY,count INT)")

    def duplicate(self, signature):
        return self.db.execute("INSERT OR IGNORE INTO records VALUES(?)", (signature,)).rowcount == 0

    def add_trade(self, signature, receive_ns, seq):
        self.db.execute("INSERT INTO wire_trade VALUES(?,?,?,1) ON CONFLICT(signature,receive_ns,seq) DO UPDATE SET remaining=remaining+1",
                        (signature, receive_ns, seq))

    def consume_trade(self, signature, available_ns):
        row = self.db.execute("SELECT receive_ns,seq FROM wire_trade WHERE signature=? AND receive_ns<=? AND remaining>0 ORDER BY receive_ns,seq LIMIT 1",
                              (signature, available_ns)).fetchone()
        if row is None:
            return False
        self.db.execute("UPDATE wire_trade SET remaining=remaining-1 WHERE signature=? AND receive_ns=? AND seq=?",
                        (signature, *row))
        return True

    def close(self):
        self.db.commit()
        self.db.close()


def trade_signature(symbol, timestamp, side, price, quantity):
    return hashlib.sha256(canonical([symbol, timestamp, side.lower() if side else None, float(price), float(quantity)]).encode()).hexdigest()


class OwnedBooks:
    """Offline application through exactly the acquisition's existing L2 reducer."""
    def __init__(self, exchange, seeds, symbols, config, index):
        self.exchange, self.seeds, self.config, self.index = exchange, seeds, config, index
        exchange.book_supervisor.attach_transport(object())
        self.buffers = {symbol: [] for symbol in symbols}
        self.stats = {symbol: Counter() for symbol in symbols}
        self.failures, self.seeded = {}, set()
        self.examples = {symbol: [] for symbol in symbols}

    def _apply(self, symbol, data, receive_ns, sequence):
        stats = self.stats[symbol]
        status = self.exchange.book_supervisor.register(symbol)
        previous = status.nonce
        book = self.exchange.orderbooks[symbol]
        try:
            self.exchange.handle_delta(book, data)
            if status.nonce == previous:
                stats["superseded_at_seed"] += 1
                return
            stats["applied"] += 1
            if status.state.value == "ACTIVE":
                stats["active_applied"] += 1
            if any(len(book[side]) > self.config["max_owned_book_levels_per_side"] for side in ("bids", "asks")):
                raise RuntimeError("AUDIT_BOOK_RESOURCE_CAP")
            self.index.db.execute("INSERT INTO depth VALUES(?,?,?,?,?,?)", (symbol, str(status.nonce), receive_ns, sequence,
                                  book["bids"][0][0], book["asks"][0][0]))
        except (BookIntegrityError, ValueError, RuntimeError, sqlite3.IntegrityError) as error:
            self.failures[symbol] = dict(receive_ns=receive_ns, sequence=sequence,
                reason=error.reason if isinstance(error, BookIntegrityError) else str(error))
            stats["owner_rejections"] += 1

    def push(self, symbol, data, receive_ns, sequence):
        self.stats[symbol]["wire_depth_frames"] += 1
        if symbol in self.failures:
            self.stats[symbol]["quarantined_after_failure"] += 1
            return
        if symbol not in self.seeds:
            self.failures[symbol] = dict(reason="NO_UNAMBIGUOUS_REST_SEED", receive_ns=receive_ns, sequence=sequence)
            return
        if symbol not in self.seeded:
            seed = self.seeds[symbol]
            self.buffers[symbol].append((data, receive_ns, sequence))
            if len(self.buffers[symbol]) > self.config["max_bootstrap_buffer_frames_per_symbol"]:
                self.failures[symbol] = dict(reason="AUDIT_BOOTSTRAP_RESOURCE_CAP", receive_ns=receive_ns, sequence=sequence)
                return
            if receive_ns < seed["finished_ns"]:
                return
            book = self.exchange.order_book()
            self.exchange.orderbooks[symbol] = book
            status = self.exchange.book_supervisor.register(symbol)
            try:
                selected = self.exchange.get_cache_index(seed["snapshot"], [row[0] for row in self.buffers[symbol]])
                if selected < 0:
                    raise ValueError("SNAPSHOT_BEHIND_CACHE")
                self.exchange.book_supervisor.seeded(symbol, seed["snapshot"], book, 2000)
                book.reset(seed["snapshot"])
                self.exchange._book_symbols[id(book)] = symbol
                self.seeded.add(symbol)
                self.stats[symbol]["seeded"] = 1
                self.stats[symbol]["superseded_by_cache_selection"] += selected
                for pending in self.buffers[symbol][selected:]:
                    if symbol in self.failures:
                        break
                    self._apply(symbol, *pending)
                self.buffers[symbol].clear()
            except (BookIntegrityError, ValueError) as error:
                self.failures[symbol] = dict(reason=str(error), receive_ns=receive_ns, sequence=sequence)
        else:
            self._apply(symbol, data, receive_ns, sequence)

    def result(self):
        return {symbol: dict(counts=dict(self.stats[symbol]),
            native_classifications={name: value for (item, name), value in self.exchange.book_supervisor.native_counts.items() if item == symbol},
            final_state=self.exchange.book_supervisor.register(symbol).state.value,
            final_nonce=self.exchange.book_supervisor.register(symbol).nonce,
            failure=self.failures.get(symbol),
            status=("NOT_EVALUABLE" if symbol in self.failures and self.failures[symbol]["reason"].startswith("AUDIT_")
                    else "FAIL" if symbol in self.failures
                    else "PASS" if symbol in self.seeded and self.stats[symbol]["active_applied"] else "NOT_EVALUABLE"))
            for symbol in self.stats}


def load_seeds(dataset, exchange, symbols):
    candidates = {symbol: [] for symbol in symbols}
    journal = []
    for line, row in ndjson(dataset / "public_rest.ndjson"):
        parsed = urlsplit(row["url"])
        journal.append(dict(line=line, method=row["method"], outcome=row["outcome"], path=parsed.path))
        if not parsed.path.endswith("/depth"):
            continue
        params = parse_qs(parsed.query)
        symbol = next((item for item in symbols if item.replace("/", "") == params.get("symbol", [None])[0]), None)
        if symbol is None or row["outcome"] != "RECEIVED" or params.get("limit") != ["2000"]:
            raise ValueError("REST seed is outside the acquisition contract")
        start, finish = ReceiveClock(**row["started"]), ReceiveClock(**row["finished"])
        if start.monotonic_after_ns > finish.monotonic_before_ns:
            raise ValueError("REST response clock precedes request")
        snapshot = exchange.parse_order_book(row["response"], symbol, exchange.safe_integer(row["response"], "timestamp"))
        snapshot["nonce"] = exchange.safe_integer(row["response"], "lastUpdateId")
        if structure_reason(snapshot):
            raise ValueError("owned snapshot structure rejected")
        candidates[symbol].append(dict(snapshot=snapshot, finished_ns=finish.monotonic_after_ns,
            started_ns=start.monotonic_before_ns, line=line, requested_depth=2000,
            bid_levels=len(snapshot["bids"]), ask_levels=len(snapshot["asks"])))
    return {symbol: rows[0] for symbol, rows in candidates.items() if len(rows) == 1}, journal


def wire_audit(dataset, config, metadata, index):
    verify_installed_source()
    exchange = ValidatedMexc()
    exchange.set_markets(list(metadata["markets"].values()))
    seeds, journal = load_seeds(dataset, exchange, config["symbols"])
    books = OwnedBooks(exchange, seeds, config["symbols"], config, index)
    decoder = MexcD1Decoder()
    counts, problems, eth_decoder = Counter(), Counter(), Counter()
    per_symbol = {symbol: Counter() for symbol in config["symbols"]}
    offset = {symbol: Scalar() for symbol in config["symbols"]}
    previous_clock, binding, sequence = None, None, 0
    recent, recent_counts = deque(), Counter()
    previous_publication = {}
    for number, row in ndjson(dataset / "frames.ndjson", config["max_frame_bytes"] * 2):
        receipt = row["receipt"]
        clock = ReceiveClock(**receipt["clock"])
        frame = base64.b64decode(row["frame_base64"], validate=True)
        observed = MexcFrameReceipt(receipt["source_id"], receipt["provenance"], receipt["transport_generation"], receipt["sequence"], clock, frame)
        if len(frame) > config["max_frame_bytes"] or hashlib.sha256(frame).hexdigest() != row["payload_sha256"]:
            raise ValueError("native payload hash/cap mismatch")
        if receipt["frame"] is not None or observed.sequence != sequence + 1:
            problems["RAW_SEQUENCE_OR_ENVELOPE"] += 1
        sequence = observed.sequence
        current_binding = (observed.source_id, observed.provenance, observed.transport_generation)
        if binding is not None and binding != current_binding:
            problems["RAW_SOURCE_BINDING_CHANGED"] += 1
        binding = current_binding
        if previous_clock:
            for issue in clock_anomalies(previous_clock, clock, tolerance_ns=config["wall_monotonic_diagnostic_tolerance_ns"]):
                problems[issue] += 1
        previous_clock = clock
        digest = row["payload_sha256"]
        duplicate = recent_counts[digest] > 0
        if duplicate != row["duplicate_payload_within_last_1024"]:
            problems["DUPLICATE_FLAG_MISMATCH"] += 1
        counts["identical_payloads_in_recent_window"] += int(duplicate)
        recent.append(digest)
        recent_counts[digest] += 1
        if len(recent) > 1024:
            old = recent.popleft()
            recent_counts[old] -= 1
            if not recent_counts[old]:
                del recent_counts[old]
        message = exchange.decode_proto_msg(frame)
        symbol = next((item for item in config["symbols"] if item.replace("/", "") == message.get("symbol")), None)
        if symbol is None:
            raise ValueError("wire symbol outside frozen universe")
        body = next((name for name in ("publicAggreDepths", "publicAggreDeals", "publicAggreBookTicker") if name in message), None)
        suffix = {"publicAggreDepths": "depth", "publicAggreDeals": "deals", "publicAggreBookTicker": "bookTicker"}.get(body)
        if body is None or message.get("channel") != f"spot@public.aggre.{suffix}.v3.api.pb@100ms@{message['symbol']}":
            raise ValueError("wire channel/body binding rejected")
        publication = native_version(message, ["sendTime"])
        if publication is None:
            problems["MISSING_PUBLICATION_TIME"] += 1
        else:
            offset[symbol].add(clock.wall_ms - publication)
            key = (symbol, body)
            if key in previous_publication and publication < previous_publication[key]:
                per_symbol[symbol]["publication_regressions_" + body] += 1
            previous_publication[key] = publication
        counts["raw_frames"] += 1
        per_symbol[symbol][body] += 1
        if symbol == "ETH/USDT":
            try:
                strict = decoder.decode(frame, receive_wall_ms=clock.wall_ms, receive_monotonic_ns=clock.monotonic_after_ns)
                eth_decoder["accepted"] += 1
                eth_decoder["trades_with_native_identity"] += len(strict.trades)
                eth_decoder["opaque_fields"] += len(strict.opaque_fields)
            except MexcDecodeError as error:
                eth_decoder["rejected"] += 1
                eth_decoder[str(error)] += 1
        if body == "publicAggreDepths":
            books.push(symbol, message[body], clock.monotonic_after_ns, number)
        elif body == "publicAggreDeals":
            for raw_trade in message[body].get("deals", ()):
                trade = exchange.parse_ws_trade(raw_trade, metadata["markets"][symbol])
                signature = trade_signature(symbol, trade["timestamp"], trade["side"], trade["price"], trade["amount"])
                index.add_trade(signature, clock.monotonic_after_ns, number)
                per_symbol[symbol]["wire_trade_items"] += 1
        if number % 50000 == 0:
            index.db.commit()
            print(f"WIRE_AUDIT frames={number}", flush=True)
    index.db.commit()
    return dict(counts=dict(counts), problems=dict(problems), source_binding=binding,
        last_receive_clock=asdict(previous_clock) if previous_clock else None,
        symbols={symbol: dict(counts=dict(per_symbol[symbol]), receive_wall_minus_publication_ms=offset[symbol].result()) for symbol in config["symbols"]},
        books=books.result(), eth_strict_decoder=dict(eth_decoder),
        strict_decoder_other_symbols="NOT_EVALUABLE_FROZEN_ETH_ONLY",
        seeds={symbol: {key: value for key, value in seed.items() if key != "snapshot"} | {"nonce": seed["snapshot"]["nonce"]} for symbol, seed in seeds.items()},
        rest_journal=journal, full_band_equality="NOT_CLAIMED; NATIVE_NONCE_AND_TOP_BOUNDING_ONLY")


def normalized_audit(dataset, output, config, metadata, index, wire, summary):
    states = {symbol: SymbolObservations(symbol, output / f"intervals_{symbol.replace('/', '_')}.jsonl", config,
                metadata["markets"][symbol]["precision"]["price"]) for symbol in config["symbols"]}
    counts, problems = Counter(), Counter()
    per_symbol = {symbol: Counter() for symbol in states}
    timing = {symbol: {} for symbol in states}
    intervals, previous = {}, {}
    global_available = None
    session_id = start = end = None
    for number, (record, size) in enumerate(iter_sized_raw_records(dataset / "market.raw.jsonl"), 1):
        kind = record.record_type.value
        if end is not None:
            raise ValueError("record after SESSION_END")
        if start is None:
            if kind != "SESSION_START":
                raise ValueError("missing SESSION_START")
            start, session_id = record.payload, record.session_id
            if list(start.symbols) != config["symbols"]:
                raise ValueError("session symbol universe mismatch")
        elif kind == "SESSION_START":
            raise ValueError("duplicate SESSION_START")
        if record.session_id != session_id:
            raise ValueError("mixed normalized session identity")
        counts[kind] += 1
        counts["encoded_bytes"] += size
        if kind == "SESSION_END":
            end = record.payload
            continue
        if record.symbol is None:
            continue
        symbol = record.symbol
        if symbol not in states:
            raise ValueError("undeclared normalized symbol")
        state = states[symbol]
        per_symbol[symbol][kind] += 1
        if kind == "STREAM_EVENT":
            if global_available is not None:
                state.advance(global_available)
            state.lifecycle(record.payload, record.stream_generation)
            per_symbol[symbol]["state_" + record.payload.book_validity] += 1
            continue
        if kind not in {"MARKET_BOOK", "MARKET_TICKER", "MARKET_TRADE"}:
            continue
        t = record.timing
        if t.writer_dequeued_monotonic_ns is None:
            raise ValueError("immutable observation availability upper bound missing")
        if global_available is not None and t.writer_dequeued_monotonic_ns < global_available:
            raise ValueError("writer availability regressed")
        global_available = t.writer_dequeued_monotonic_ns
        state.advance(global_available)
        key = (symbol, kind)
        old = previous.get(key)
        local_regression = False
        if old:
            if t.local_received_monotonic_ns < old.local_received_monotonic_ns:
                per_symbol[symbol]["receive_regressions_" + kind] += 1
                local_regression = True
            if t.local_received_wall_clock_ms < old.local_received_wall_clock_ms:
                per_symbol[symbol]["wall_regressions_" + kind] += 1
                local_regression = True
            if t.exchange_timestamp_ms is not None and old.exchange_timestamp_ms is not None and t.exchange_timestamp_ms < old.exchange_timestamp_ms:
                per_symbol[symbol]["exchange_regressions_" + kind] += 1
        if not local_regression:
            previous[key] = t
        stats = intervals.setdefault(symbol, {}).setdefault(kind, dict(count=0, missing_exchange_timestamps=0))
        stats["count"] += 1
        stats["missing_exchange_timestamps"] += int(t.exchange_timestamp_ms is None)
        for name in ("exchange_timestamp_ms", "local_received_wall_clock_ms", "local_received_monotonic_ns"):
            value = getattr(t, name)
            if value is not None:
                stats[name + "_min"] = min(stats.get(name + "_min", value), value)
                stats[name + "_max"] = max(stats.get(name + "_max", value), value)
        family_timing = timing[symbol].setdefault(kind, {name: Scalar() for name in ("enqueue_after_receive_ms", "dequeue_after_enqueue_ms", "local_wall_minus_exchange_ms")})
        family_timing["enqueue_after_receive_ms"].add((t.recorder_enqueued_monotonic_ns - t.local_received_monotonic_ns) / 1e6)
        family_timing["dequeue_after_enqueue_ms"].add((t.writer_dequeued_monotonic_ns - t.recorder_enqueued_monotonic_ns) / 1e6)
        family_timing["local_wall_minus_exchange_ms"].add(t.local_received_wall_clock_ms - t.exchange_timestamp_ms if t.exchange_timestamp_ms is not None else None)
        # Trades in one batch can share receipt time and numeric fingerprint.
        # Exact recorder duplicates must include every timing field.
        signature = hashlib.sha256(repr((record.schema_version, session_id, symbol, kind,
            record.stream_generation, t, record.payload)).encode()).hexdigest()
        duplicate = index.duplicate(signature)
        per_symbol[symbol]["duplicate_immutable_observations"] += int(duplicate)
        if kind == "MARKET_BOOK":
            payload = record.payload
            reason = structure_reason(dict(bids=payload.bids, asks=payload.asks, nonce=payload.nonce))
            if reason:
                per_symbol[symbol]["book_structure_rejections"] += 1
            native = index.db.execute("SELECT receive_ns,bid,ask FROM depth WHERE symbol=? AND nonce=?", (symbol, str(payload.nonce))).fetchone()
            bound = (native is not None and native[0] <= t.local_received_monotonic_ns
                     and native[1:] == (payload.recorded_bid_touch, payload.recorded_ask_touch)
                     and payload.book_lineage_id == 1 and payload.transport_generation == 1)
            if not bound:
                per_symbol[symbol]["unbound_book_nonce_or_top"] += 1
            state.update_book(payload, t, record.stream_generation,
                bound and not duplicate and not reason and not local_regression and not wire["problems"], number)
        elif kind == "MARKET_TICKER":
            if local_regression:
                state.ticker = None
                state.ticker_received = None
            else:
                state.update_ticker(record.payload, t)
        else:
            p = record.payload
            per_symbol[symbol]["missing_public_trade_ids"] += int(p.public_trade_id in (None, ""))
            fingerprint = trade_signature(symbol, t.exchange_timestamp_ms, p.side, p.price, p.quantity)
            trade_bound = not duplicate and index.consume_trade(fingerprint, t.local_received_monotonic_ns)
            if not duplicate and not trade_bound:
                per_symbol[symbol]["unbound_normalized_trade"] += 1
            cursor = index.db.execute("INSERT OR IGNORE INTO fingerprints VALUES(?,0)", (fingerprint,))
            per_symbol[symbol]["indistinguishable_trade_fingerprint_repeats"] += int(cursor.rowcount == 0)
            index.db.execute("UPDATE fingerprints SET count=count+1 WHERE signature=?", (fingerprint,))
            if p.public_trade_id not in (None, ""):
                old_id = index.db.execute("SELECT signature FROM trade_ids WHERE symbol=? AND id=?", (symbol, str(p.public_trade_id))).fetchone()
                per_symbol[symbol]["repeated_trade_ids"] += int(old_id is not None)
                per_symbol[symbol]["conflicting_trade_ids"] += int(old_id is not None and old_id[0] != fingerprint)
                index.db.execute("INSERT OR IGNORE INTO trade_ids VALUES(?,?,?)", (symbol, str(p.public_trade_id), fingerprint))
            state.trade(global_available, duplicate or not trade_bound or local_regression)
        if number % 50000 == 0:
            index.db.commit()
            print(f"NORMALIZED_AUDIT records={number}", flush=True)
    if start is None or end is None or not end.complete:
        raise ValueError("capture is not a complete strict session")
    field_counts = {"MARKET_BOOK": "total_book_records", "MARKET_TICKER": "total_ticker_records",
                    "MARKET_TRADE": "total_trade_records", "STREAM_EVENT": "stream_lifecycle_record_count", "CLOCK_SAMPLE": "clock_sample_count"}
    for kind, field in field_counts.items():
        if counts[kind] != getattr(end, field) or counts[kind] != summary["record_counts"][kind]:
            problems["SUMMARY_SESSION_COUNT_MISMATCH"] += 1
    if summary["session_id"] != session_id or counts["SESSION_START"] != 1 or counts["SESSION_END"] != 1:
        problems["SESSION_IDENTITY_MISMATCH"] += 1
    if intervals != json.loads((dataset / "SUMMARY.json").read_text(encoding="utf-8"))["observed_intervals"]:
        problems["SUMMARY_OBSERVED_INTERVALS_MISMATCH"] += 1
    if global_available is not None:
        for state in states.values():
            state.advance(global_available)
    result = {symbol: state.finish() for symbol, state in states.items()}
    for symbol in states:
        result[symbol]["integrity_counts"] = dict(per_symbol[symbol])
        result[symbol]["timing"] = {kind: {name: scalar.result() for name, scalar in values.items()} for kind, values in timing[symbol].items()}
        result[symbol]["observed_family_envelopes"] = intervals.get(symbol, {})
        families = intervals.get(symbol, {})
        if all(kind in families for kind in ("MARKET_BOOK", "MARKET_TICKER", "MARKET_TRADE")):
            first = max(families[kind]["local_received_monotonic_ns_min"] for kind in families)
            last = min(families[kind]["local_received_monotonic_ns_max"] for kind in families)
            result[symbol]["three_family_observed_envelope"] = dict(start_ns=first, end_ns=last,
                duration_seconds=max(0, last - first) / 1e9, status="DESCRIPTIVE_ENVELOPE_NOT_CONTINUOUS_TRADE_COVERAGE")
        else:
            result[symbol]["three_family_observed_envelope"] = dict(status="NOT_EVALUABLE", reason="UNOBSERVED_FAMILY_NOT_PROOF_OF_LOSS")
    remaining = index.db.execute("SELECT COALESCE(sum(remaining),0) FROM wire_trade").fetchone()[0]
    return dict(session_id=session_id, counts=dict(counts), problems=dict(problems), symbols=result,
                unmatched_wire_trade_items=remaining, availability_axis="WRITER_DEQUEUE_UPPER_BOUND_OF_NORMALIZED_IMMUTABLE_RECORD",
                source_order="STRICT_PHYSICAL_RECORDER_ORDER; NO_EXCHANGE_SORT")


def health_audit(dataset, config):
    result = {symbol: Counter() for symbol in config["symbols"]}
    for _, row in ndjson(dataset / "health.ndjson"):
        ReceiveClock(**row["observed"])
        if row["symbol"] not in result:
            raise ValueError("health universe differs")
        for channel, data in row["channels"].items():
            expected = "UNOBSERVED" if data["receipt_age_ms"] is None else "CLOCK_REGRESSION" if data["receipt_age_ms"] < 0 else "STALE" if data["receipt_age_ms"] > config["health_stale_ms"] else "RECENT"
            if expected != data["status"]:
                raise ValueError("health diagnostic classification differs")
            result[row["symbol"]][channel + "_" + expected] += 1
    return {symbol: dict(counts) for symbol, counts in result.items()}


def run(dataset, output, config):
    dataset, output = Path(dataset).resolve(), Path(output).resolve()
    if output == dataset or output.is_relative_to(dataset) or dataset.is_relative_to(output) or output.is_relative_to(REPO):
        raise ValueError("output must be a separate evidence directory outside repository/input")
    if output.exists():
        raise ValueError("refusing to overwrite an audit run")
    config = validate_config(config)
    manifest = verify_bundle(dataset)
    intent = json.loads((dataset / "intent.json").read_text(encoding="utf-8"))
    summary = json.loads((dataset / "SUMMARY.json").read_text(encoding="utf-8"))
    capture = json.loads((dataset / "market.summary.json").read_text(encoding="utf-8"))
    metadata = json.loads((dataset / "market_metadata.json").read_text(encoding="utf-8"))
    owner_names = set(SOURCE_FILES) | set(EXTRA_OWNERS)
    for folder in ("quote_engine/quote_files", "oms/oms_files", "risk/risk_files", "accounting/accounting_files",
                   "paper_execution/paper_files", "integration/integration_files"):
        owner_names.update(path.relative_to(REPO).as_posix() for path in (REPO / folder).glob("*.py"))
    current = {name: sha256_file(REPO / name) for name in sorted(owner_names) if (REPO / name).is_file()}
    audit_sources = {path.name: sha256_file(path) for path in sorted(HERE.glob("*.py"))}
    installed_versions = {name: importlib.metadata.version(name) for name in intent["installed_versions"]}
    mismatches = [name for name, digest in intent["source_sha256"].items() if current.get(name) != digest]
    if mismatches:
        raise ValueError("frozen acquisition owner differs; stop before modifying any owner: " + ",".join(mismatches))
    verify_installed_source()
    if installed_versions != intent["installed_versions"] or platform.python_version() != intent["python_version"]:
        raise ValueError("runtime versions differ from acquisition profile")
    output.mkdir(parents=True, exist_ok=False)
    save(output / "audit_config.json", config)
    save(output / "SOURCE_BASELINE.json", current)
    save(output / "INPUT_VERIFICATION_BEFORE.json", manifest)
    index = Index(output / "binding_index.sqlite", config["sqlite_cache_kib"])
    try:
        print("MANIFEST_AND_SOURCE_PINS_VERIFIED", flush=True)
        wire = wire_audit(dataset, config, metadata, index)
        save(output / "WIRE_AUDIT.json", wire)
        normalized = normalized_audit(dataset, output, config, metadata, index, wire, capture)
        health = health_audit(dataset, config)
        save(output / "HEALTH_AUDIT.json", health)
        paths = [output / f"intervals_{symbol.replace('/', '_')}.jsonl" for symbol in config["symbols"]]
        simultaneous = intersect_intervals(paths, output / "simultaneous_local.jsonl", max_examples=config["max_examples"])
        reference = intersect_intervals(paths, output / "simultaneous_reference_band.jsonl", require_reference=True, max_examples=config["max_examples"])
        raw_count = wire["counts"].get("raw_frames", 0)
        expected_raw = [summary[name] for name in ("raw_frame_total_received", "raw_frame_rows_drained", "raw_frame_rows_persisted")]
        recorder_health = capture["recorder_health"]
        count_ok = (not normalized["problems"] and all(value == raw_count for value in expected_raw)
            and summary["capture"] == capture and not summary["errors"]
            and capture["status"] == "COMPLETE" and capture["close_reason"] == "DURATION_REACHED"
            and not capture["record_truncated"] and recorder_health["complete"]
            and recorder_health["dropped_event_count"] == recorder_health["rejected_event_count"] == 0
            and normalized["counts"]["encoded_bytes"] == manifest["files"]["market.raw.jsonl"]["bytes"])
        binding_errors = sum(row["integrity_counts"].get("unbound_book_nonce_or_top", 0) + row["integrity_counts"].get("unbound_normalized_trade", 0) for row in normalized["symbols"].values())
        duplicates = sum(row["integrity_counts"].get("duplicate_immutable_observations", 0) for row in normalized["symbols"].values())
        regressions = sum(value for row in normalized["symbols"].values() for name, value in row["integrity_counts"].items() if name.startswith(("receive_regressions_", "wall_regressions_")))
        checks = [
            gate("manifest", "PASS", "Exact manifest digest, file set, byte counts and SHA256", manifest,
                 "All declared files match and no added/missing file"),
            gate("sources", "PASS", "Acquisition/reducer/recorder hashes and installed CCXT pins equal original intent",
                 dict(intent_git_head=intent["git_head"], source_hashes=current, auditor_hashes=audit_sources,
                      installed_versions=installed_versions, python_version=platform.python_version()), "No owner hash or pinned class mismatch"),
            gate("session_counts", "PASS" if count_ok else "FAIL", "One session, matching physical/summary counters and EOF completion",
                 dict(raw_frames=raw_count, expected=expected_raw, normalized_counts=normalized["counts"], problems=normalized["problems"]), "All counters/session metadata agree"),
            gate("wire_integrity", "PASS" if not wire["problems"] else "FAIL", "Payload SHA, strict receive prefix and source/clock consistency",
                 wire["problems"], "No sequence, provenance, clock or duplicate-flag violations"),
            gate("book_integrity", "FAIL" if any(row["status"] == "FAIL" for row in wire["books"].values()) else "NOT_EVALUABLE" if any(row["status"] == "NOT_EVALUABLE" for row in wire["books"].values()) else "PASS",
                 "REST seed plus every native delta through frozen owned reducer; no gap/overlap/crossed state", wire["books"], "Owner reaches ACTIVE and rejects no delta"),
            gate("normalized_binding", "PASS" if not binding_errors and not normalized["unmatched_wire_trade_items"] else "FAIL",
                 "Normalized book nonce/top present in earlier native prefix; observed trade multiset causal binding",
                 dict(unbound=binding_errors, unmatched_wire_trades=normalized["unmatched_wire_trade_items"]), "All normalized observations bind; no unexplained native trade surplus"),
            gate("normalized_timing", "PASS" if not regressions else "FAIL", "Receive/enqueue/dequeue ordering and per-family local monotonic/wall ordering",
                 dict(local_regressions=regressions), "No invalid availability/regression; exchange regressions reported separately"),
            gate("duplicate_records", "PASS" if not duplicates else "FAIL", "Equal complete recorder envelope including ALL receive/enqueue/dequeue fields and payload",
                 dict(duplicate_records=duplicates), "No duplicate immutable observation; equal trade fingerprints are not automatically duplicate trades"),
        ]
        for name, field, definition in (
            ("feed_completeness", "feed_completeness", "Every venue feed event in the interval has been acquired"),
            ("trade_completeness", "trade_completeness", "All trades, multiplicities and authoritative identities are present"),
            ("clock_projection", "clock_projection", "Approved ClockQualification, expiry/drift/skew and event-domain bounds cover all decisions"),
            ("fifo", "fifo", "Real venue queue position and FIFO priority are identified")):
            checks.append(gate(name, "NOT_EVALUABLE", definition,
                dict(acquisition_state=summary[field], clock_samples=normalized["counts"].get("CLOCK_SAMPLE", 0)),
                "Independent sufficient evidence required; hash success cannot promote state", "Original acquisition state remains unchanged; evidence insufficient"))
        checks.append(gate("causal_reader", "NOT_EVALUABLE", "Existing captured_events accepts format/semantics with owned availability and trade admission",
            dict(eth_decoder=wire["eth_strict_decoder"], other_symbols=wire["strict_decoder_other_symbols"], native_bytes=manifest["files"]["frames.ndjson"]["bytes"], native_frames=raw_count,
                 missing=["decoded_at", "applied_at", "available_at", "disposition", "accepted_trade_indices", "prefix_sha256"]),
            "Streaming multisymbol source-backed adapter plus approved clock/causal ownership", "E2A tap format is incompatible with ETH-only D1 causal reader and capacity bounds"))
        checks.append(gate("trade_identity_deduplication", "NOT_EVALUABLE", "Every normalized trade binds to its authoritative native ID without invented identity",
            {symbol: row["integrity_counts"].get("missing_public_trade_ids", 0) for symbol, row in normalized["symbols"].items()},
            "Owned native-ID mapping required; equal fingerprints preserve multiplicity",
            "Recorder public_trade_id absent; strict D1 decoder ETH-only; no causal trade admission recorded"))
        checks.append(gate("reference_band", "PASS" if reference["duration_seconds"] == simultaneous["duration_seconds"] and reference["duration_seconds"] > 0 else "FAIL" if simultaneous["duration_seconds"] else "NOT_EVALUABLE",
            "All three quantized BID and ASK reference prices stay within recorded side-touch band simultaneously",
            reference, "No uncaptured reference level over requested replay windows", "No local observation interval" if not simultaneous["duration_seconds"] else None))
        final = readiness(checks, simultaneous["duration_seconds"], reference["duration_seconds"])
        result = dict(format="ER05_E3A_MICROSTRUCTURE_QUALIFICATION_V1", input_manifest_sha256=sha256_file(dataset / "manifest.json"),
            config_sha256=hashlib.sha256((canonical(config) + "\n").encode()).hexdigest(),
            session_id=normalized["session_id"], gate=final, checks=checks,
            acquisition_states={field: summary[field] for field in ("feed_completeness", "trade_completeness", "clock_projection", "fifo")},
            wire=wire, normalized=normalized, health=health, simultaneous_local=simultaneous,
            simultaneous_reference_band=reference, qualified_stateful_replay_windows=[],
            metric_classes=dict(observable="Immutable local records, receive stamps, visible band levels and native ranges",
                proxy="Held/time-weighted spread/depth and observed trade intensity, never venue completeness",
                unidentifiable=["clock-projected exchange decisions", "real fills", "FIFO position", "economic edge", "profitability"]),
            execution=dict(strategy_cycles=0, replay_runs=0, real_orders=0, authentication=0, live_requests=0),
            replay_compatibility=dict(reference=config["reference"], frozen_owners_modified=False,
                source_reader="INCOMPATIBLE_E2A_TAP_FORMAT_ETH_ONLY_CAPACITY",
                base_zero_asks="NO_UNFUNDED_INITIAL_ASK; GEOMETRY_IS_NOT_ORDER_PERMISSION",
                trade_matching="FROZEN_PAPER_ASSUMPTIONS; REAL_FIFO_NOT_VALIDATED",
                future_step="ER05_E3B_ADAPTER_DESIGN_ONLY_UNTIL_CLOCK_AND_CAUSAL_EVIDENCE_ARE_APPROVED"))
        after = verify_bundle(dataset)
        if manifest != after:
            raise ValueError("dataset changed during audit")
        if current != {name: sha256_file(REPO / name) for name in current}:
            raise ValueError("frozen owner changed during audit")
        if audit_sources != {path.name: sha256_file(path) for path in sorted(HERE.glob("*.py"))}:
            raise ValueError("auditor source changed during execution")
        save(output / "INPUT_VERIFICATION_AFTER.json", after)
        save(output / "AUDIT.json", result)
        save(output / "DETERMINISTIC_DIGEST.json", dict(audit_sha256=sha256_file(output / "AUDIT.json"),
            inputs_preserved=True, frozen_owners_preserved=True))
        print(canonical(dict(gate=final, raw_frames=raw_count, normalized_records=sum(normalized["counts"].get(k, 0) for k in capture["record_counts"]),
            simultaneous_local_seconds=simultaneous["duration_seconds"], reference_band_seconds=reference["duration_seconds"])), flush=True)
        return result
    finally:
        index.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--config", type=Path, default=HERE / "audit_config.json")
    args = parser.parse_args(argv)
    with offline_only():
        result = run(args.input, args.output, json.loads(args.config.read_text(encoding="utf-8")))
    # Audit completion is not a replay PASS. Gate is carried in JSON.
    return 0 if result["gate"] in {"BLOCKED", "PARTIAL_REPLAY_ONLY", "REPLAY_READY"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
