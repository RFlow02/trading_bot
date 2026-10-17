"""Offline execution evidence checks. Native decoding and PaperExchange, no live authority.

FAITHFUL requires the complete original capture, anchored per-cycle input/state
digests, every journal event and the complete responses. Legacy metadata alone
can only support INSUFFICIENT_EVIDENCE. Hashes certify consistency with the
runner's anchored evidence, not authenticity against a filesystem administrator.
"""
from common.instrument import ETH_USDT, Instrument, venue_instrument
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path

from integration.integration_files.causal_clock import MarketEventProvenance, TimedMarketEvent
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, exact_float
from market_data.market_files.mexc_feed_evidence import ReceiveClock, MexcFrameReceipt
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, PaperEventType, TopOfBookUpdate, PlaceArrivalPolicy
from recovery.recovery_files.feedback_batch_journal import _event_metadata, _response

DIAGNOSTICS_SCHEMA = "STARK_EXECUTION_DIAGNOSTICS_V2"
# Opt-in (long-run D-LR-1): Paper order state committed as a chain of exact value deltas.
DIAGNOSTICS_SCHEMA_V3 = "STARK_EXECUTION_DIAGNOSTICS_V3"
DIAGNOSTICS_SCHEMAS = (DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3)
ORDERS_CHAIN_DOMAIN = b"STARK/EVIDENCE/PAPER_ORDERS/V3"
MAX_UNMODELED = 64
MAX_ORDERS = 16
LEVEL_AGE_STATUS = "NOT_EXPOSED_BY_PAPER_EXCHANGE"
ACTIVE = ("PENDING_ARRIVAL", "RESTING", "CANCEL_PENDING")


def _exact(value):
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("nonfinite diagnostic number")
        return {"float_hex": value.hex()}
    if isinstance(value, dict):
        return {k: _exact(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_exact(v) for v in value]
    return value


def digest(value):
    return hashlib.sha256(json.dumps(_exact(value), allow_nan=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def inputs_digest(items):
    return digest([dict(type=type(i.event).__name__, **asdict(i)) for i in items])


def orders_digest(orders):
    return digest([asdict(o) for o in orders])


def order_json(order):
    """Canonical JSON of one Paper order: exactly the element text inside orders_digest's list."""
    return json.dumps(_exact(asdict(order)), allow_nan=False, sort_keys=True, separators=(",", ":"))


class OrdersDigestCache:
    """orders_digest(orders), byte-identical, re-encoding only orders whose object changed.

    json.dumps of a list with separators (",", ":") is "[" + ",".join(elements) + "]",
    so caching each order's canonical text by client ID gives the same bytes. PaperOrder
    is frozen with immutable fields: the same object always encodes the same text.
    Still linear in the retained orders (join and SHA256); see diagnostics V3.
    """

    def __init__(self):
        self._cache = {}

    def digest(self, orders):
        cache, fresh = self._cache, {}
        for order in orders:
            entry = cache.get(order.client_order_id)
            if entry is None or entry[0] is not order:
                entry = (order, order_json(order))
            fresh[order.client_order_id] = entry
        self._cache = fresh
        return hashlib.sha256(("[" + ",".join(entry[1] for entry in fresh.values()) + "]").encode()).hexdigest()


def orders_chain_start(session_id):
    """V3 Paper-order delta chain origin, bound to the execution session."""
    return hashlib.sha256(ORDERS_CHAIN_DOMAIN + b"\x00" + session_id.encode("utf-8")).hexdigest()


def orders_chain_step(previous, index, delta_texts):
    """C_k = SHA256(domain || 0x00 || C_(k-1) || u64(k) || u64(len) || canonical delta list).

    delta_texts: order_json of every order whose canonical value changed in cycle k
    (or is new), sorted by client ID. Never equal to, nor a substitute for, orders_digest.
    """
    data = ("[" + ",".join(delta_texts) + "]").encode("utf-8")
    return hashlib.sha256(ORDERS_CHAIN_DOMAIN + b"\x00" + bytes.fromhex(previous) + index.to_bytes(8, "big")
                          + len(data).to_bytes(8, "big") + data).hexdigest()


def orders_delta(changes):
    """Exact value delta from {client_id: (previous_or_None, current)}.

    Returns (delta_texts sorted by client ID, status_changed_ids). A rewrite with an
    identical canonical value is not a change; a new order always is.
    """
    texts, status_changed = [], set()
    for client_id in sorted(changes):
        previous, current = changes[client_id]
        text = order_json(current)
        if previous is None or order_json(previous) != text:
            texts.append(text)
        if previous is None or previous.status is not current.status:
            status_changed.add(client_id)
    return texts, status_changed


def order_view(order):
    resting = order.status.value in ("RESTING", "CANCEL_PENDING")
    return dict(client_order_id=order.client_order_id, side=order.side, price=repr(order.price),
        quantity=repr(order.quantity), filled_quantity=repr(order.filled_quantity), status=order.status.value,
        submitted_at_ms=order.submitted_at_ms, arrival_at_ms=order.arrival_at_ms,
        cancel_effective_at_ms=order.cancel_effective_at_ms,
        queue=None if order.arrival_at_ms is None else "KNOWN" if order.queue_initialized else "UNKNOWN",
        queue_ahead_quantity=repr(order.queue_ahead_quantity) if resting and order.queue_initialized else None)


def opportunity_view(index, opportunity, order, timed):
    trade = opportunity.trade
    return dict(index=index, client_order_id=opportunity.client_order_id, reason=opportunity.reason,
        queue_at_trade="UNKNOWN", certified_fill=False, available_quantity=repr(opportunity.available_quantity),
        order=order_view(order), trade=dict(trade_id=trade.trade_id, taker_side=trade.taker_side,
            price=repr(trade.price), quantity=repr(trade.quantity), exchange_timestamp_ms=trade.exchange_timestamp_ms),
        received=None if timed is None else asdict(timed.received),
        available=None if timed is None else asdict(timed.available),
        provenance=None if timed is None or timed.provenance is None else asdict(timed.provenance),
        provenance_status="ADMITTED_THIS_CYCLE" if timed is not None else "NOT_FOUND_IN_THIS_CYCLE_ADMISSION",
        level_age_at_arrival_ms=None, level_age_status=LEVEL_AGE_STATUS)


def _json_frame(value):
    if type(value) is Decimal:
        return {"decimal": str(value)}
    if type(value) is bytes:
        return {"hex": value.hex()}
    raise TypeError("unsupported captured value")


@dataclass(frozen=True)
class CapturedEvents:
    """Immutable source-backed sequence; bare event lists are never a verified capture."""
    timed: tuple
    raw: bytes
    excluded: dict

    def __iter__(self):
        return (i.event for i in self.timed)

    def __len__(self):
        return len(self.timed)


# Offline verifier capacity for one capture file (D-LR-10 will make captures segmented).
CAPTURE_MAX_BYTES, CAPTURE_MAX_FRAMES = 256 * 1024 * 1024, 200000


class DictTradeIdentities:
    """captured_events' in-memory identity map: exact tuple equality, as before."""

    def __init__(self):
        self._identity = {}

    def get(self, key):
        return self._identity.get(key)

    def same(self, stored, content):
        return stored == content

    def put(self, key, content):
        self._identity[key] = content


def genesis_instrument(genesis):
    """The instrument of a verified GENESIS payload: its venue market row, which its accounting must name.

    Legacy sessions without a venue contract are ETH/USDT, as their code was.
    """
    trial = genesis["configuration"].get("trial")
    venue = None if trial is None else trial.get("venue")
    instrument = ETH_USDT if venue is None else venue_instrument(venue["market"])
    if genesis["initial_state"]["accounting"]["symbol"] != instrument.symbol:
        raise ValueError("GENESIS accounting and venue instrument differ")
    return instrument


class CaptureFrames:
    """captured_events one frame at a time: the same checks, in the same order, with the same errors.

    D-LR-10: the bounded streaming verifier feeds frames from disk and keeps the trade
    identities in its own store; captured_events keeps them in memory, unchanged.
    """

    def __init__(self, identity=None, instrument=ETH_USDT):
        if type(instrument) is not Instrument:
            raise ValueError("explicit Instrument required")
        self.instrument = instrument
        self.decoder, self.previous, self.source = MexcD1Decoder(instrument=instrument), "0" * 64, None
        self.identity = DictTradeIdentities() if identity is None else identity
        self.excluded = Counter()

    def frame(self, number, line):
        """Verify frame `number` (one complete line) and return its timed events."""
        frame = json.loads(line)
        r = frame["receipt"]
        received = ReceiveClock(**r["clock"])
        receipt = MexcFrameReceipt(r["source_id"], r["provenance"], r["transport_generation"],
                                   r["sequence"], received, bytes.fromhex(r["frame"]["hex"]))
        available = ReceiveClock(**frame["available_at"])
        decoded = ReceiveClock(**frame["decoded_at"])
        if r["sequence"] != number or available.monotonic_after_ns < max(received.monotonic_after_ns, decoded.monotonic_after_ns):
            raise ValueError("capture sequence or availability invalid")
        if frame["applied_at"] is not None:
            applied = ReceiveClock(**frame["applied_at"])
            if not decoded.monotonic_before_ns <= applied.monotonic_before_ns <= available.monotonic_after_ns:
                raise ValueError("capture application timing invalid")
        binding = (r["source_id"], r["provenance"], r["transport_generation"])
        if self.source is not None and self.source != binding:
            raise ValueError("capture source changed")
        self.source = binding
        envelope = self.decoder.decode(receipt.frame, receive_wall_ms=received.wall_ms,
                                       receive_monotonic_ns=received.monotonic_after_ns)
        wire = json.loads(json.dumps(asdict(envelope), default=_json_frame))
        if digest(wire) != digest(frame["envelope"]):
            raise ValueError("captured envelope differs from original wire")
        accepted, identity = [], self.identity
        for index, trade in enumerate(envelope.trades):
            key = trade.trade_id
            content = MexcCausalDriver._identity(None, envelope, index)
            stored = identity.get(key)
            if stored is not None:
                if not identity.same(stored, content):
                    raise ValueError("conflicting captured trade identity")
            else:
                identity.put(key, content)
                accepted.append(index)
        if accepted != frame["accepted_trade_indices"]:
            raise ValueError("captured admission differs from native trade identity")
        semantic = [*binding, number, envelope.raw_sha256, frame["disposition"], accepted,
                    frame["book_nonce"], frame["book_state"]]
        self.previous = hashlib.sha256(bytes.fromhex(self.previous) + json.dumps(semantic, separators=(",", ":"),
                                                                                ensure_ascii=True).encode()).hexdigest()
        if self.previous != frame["prefix_sha256"]:
            raise ValueError("capture prefix digest differs")
        if envelope.symbol != self.instrument.market_id:
            raise ValueError("unsupported capture symbol")
        return _frame_events(frame, number, envelope, accepted, self.previous, self.excluded, self.instrument.symbol)


def verified_frame_events(number, line, instrument=ETH_USDT):
    """The timed events of a frame CaptureFrames already verified (bounded re-reads, no check repeated)."""
    frame = json.loads(line)
    r = frame["receipt"]
    received = ReceiveClock(**r["clock"])
    envelope = MexcD1Decoder(instrument=instrument).decode(bytes.fromhex(r["frame"]["hex"]), receive_wall_ms=received.wall_ms,
                                                           receive_monotonic_ns=received.monotonic_after_ns)
    return _frame_events(frame, number, envelope, frame["accepted_trade_indices"], frame["prefix_sha256"], Counter(),
                         instrument.symbol)


def _frame_events(frame, number, envelope, accepted, previous, excluded, symbol=ETH_USDT.symbol):
    r, result = frame["receipt"], []
    received, available = ReceiveClock(**r["clock"]), ReceiveClock(**frame["available_at"])

    def add(event, item, semantics, price, quantity):
        origin = MarketEventProvenance(r["source_id"], r["transport_generation"], number,
            envelope.raw_sha256, previous, item, semantics, price, quantity)
        result.append(TimedMarketEvent(event, received, available, origin))
    for index in accepted:
        t = envelope.trades[index]
        add(AggressiveTradeEvent(symbol, t.side, exact_float(t.price), exact_float(t.quantity),
            t.exchange_timestamp_ms, t.trade_id), f"deals[{index}]", "TRADE_TIME", t.price.text, t.quantity.text)
    excluded["trades_not_accepted_by_driver"] += len(envelope.trades) - len(accepted)
    if envelope.depth is not None:
        if frame["disposition"] != "APPLIED" or frame["book_state"] != "ACTIVE":
            excluded[f"depth_frames_{frame['disposition']}_{frame['book_state']}"] += 1
            return result
        for side, levels in (("ASK", envelope.depth.asks), ("BID", envelope.depth.bids)):
            for index, level in enumerate(levels):
                add(BookLevelUpdate(symbol, side, exact_float(level.price), exact_float(level.quantity), envelope.send_time_ms),
                    f"depth.{side.lower()}s[{index}]", "DEPTH_PUBLICATION_TIME", level.price.text, level.quantity.text)
        if frame["top"] is not None:
            bid, ask, _, _ = frame["top"]
            add(TopOfBookUpdate(symbol, bid, ask, envelope.send_time_ms), "depth.top",
                "DEPTH_PUBLICATION_TIME", f"{bid!r}/{ask!r}", None)
    elif envelope.book_ticker is not None:
        excluded["book_ticker_frames_not_a_paper_source"] += 1
    return result


def captured_events(*, path=None, data=None, instrument=ETH_USDT):
    raw = Path(path).read_bytes() if data is None else data
    if type(raw) is not bytes or len(raw) > CAPTURE_MAX_BYTES:
        raise ValueError("capture capacity or type invalid")
    frames, result = CaptureFrames(instrument=instrument), []
    for number, line in enumerate(raw.splitlines(keepends=True), start=1):
        if number > CAPTURE_MAX_FRAMES or not line.endswith(b"\n"):
            raise ValueError("capture truncated or capacity exceeded")
        result.extend(frames.frame(number, line))
    return CapturedEvents(tuple(result), raw, dict(frames.excluded))


def _float(value):
    if type(value) is dict:
        if type(value["value"]) is not str: raise ValueError("journal number must retain its encoded text")
        if value["type"] == "int": return int(value["value"])
        if value["type"] != "float": raise ValueError("unsupported journal number")
        result = float.fromhex(value["value"])
        if not math.isfinite(result): raise ValueError("nonfinite journal number")
        return result
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
        raise ValueError("unsupported journal numeric value")
    return value


def replay_result(status, problems=(), **values):
    return dict(status=status, mismatches=list(problems), queue_at_arrival=None, unmodeled=None,
                cycles={}, **values)


def exchange_time_index(timed):
    """Capture positions sorted by exchange time, with those times, for bisecting a cycle window."""
    order = sorted(range(len(timed)), key=lambda n: timed[n].event.exchange_timestamp_ms)
    return [timed[n].event.exchange_timestamp_ms for n in order], order


def admitted_inputs(timed, index, previous, target, first_sequence, start):
    """A cycle's admitted events in capture order: the full-scan filter applied to its time window only."""
    times, order = index
    window = sorted(order[bisect_right(times, previous):bisect_right(times, target)])
    return tuple(i for i in map(timed.__getitem__, window) if previous < i.event.exchange_timestamp_ms <= target
                 and i.provenance.receipt_sequence >= first_sequence
                 and i.available.monotonic_after_ns <= start["decision_clock"]["monotonic_before_ns"])


def native_replay(records, events, amount_step, symbol=None, *, evidence_rows=None, expected_final_sha256=None):
    """Replay verified inputs with the frozen native Paper model; no invented payloads or times.

    The instrument is the one of the journal's GENESIS (ETH/USDT for legacy sessions without a venue);
    an explicit symbol must agree with it.
    """
    try:
        genesis = next((p for _, k, p in records if k == "SESSION_GENESIS"), None)
        instrument = ETH_USDT if genesis is None else genesis_instrument(genesis)
        if symbol is not None and symbol != instrument.symbol:
            return replay_result("NOT_FAITHFUL", ["REPLAY_SYMBOL_DIFFERS_FROM_GENESIS"])
        symbol = instrument.symbol
        starts = [p for _, k, p in records if k == "RECOVERY_CYCLE_STARTED"]
        if not starts:
            return replay_result("NO_CYCLES")
        if type(events) is not CapturedEvents:
            return replay_result("NOT_FAITHFUL", ["ORIGINAL_CAPTURE_REQUIRED"])
        original = captured_events(data=events.raw, instrument=instrument)
        if inputs_digest(events.timed) != inputs_digest(original.timed):
            return replay_result("NOT_FAITHFUL", ["EVENT_PAYLOAD_DIFFERS_FROM_CAPTURE"])
        anchored = evidence_rows is not None and expected_final_sha256 is not None
        if anchored:
            tail = "0" * 64
            for number, row in enumerate(evidence_rows):
                if row["sequence"] != number or row["previous_sha256"] != tail:
                    raise ValueError("semantic proof chain differs")
                tail = hashlib.sha256(json.dumps(row, allow_nan=False, sort_keys=True,
                                                separators=(",", ":")).encode()).hexdigest()
            if tail != expected_final_sha256:
                raise ValueError("semantic proof tail differs")
        prepared = {p["decision_id"]: p for _, k, p in records if k == "OMS_PREPARED_BATCH"}
        feedback = {p["observing_cycle_id"]: p for _, k, p in records if k == "PAPER_FEEDBACK_OBSERVED"}
        proof = {r["payload"]["cycle_id"]: r["payload"].get("execution_diagnostics")
                 for r in evidence_rows or () if r["kind"] == "CYCLE"}
        first_sequences = [d.get("capture_first_sequence") for d in proof.values() if type(d) is dict
                           and d.get("schema") in DIAGNOSTICS_SCHEMAS and d.get("capture_first_sequence") is not None]
        chained = any(type(d) is dict and d.get("schema") == DIAGNOSTICS_SCHEMA_V3 for d in proof.values())
        first_sequence = min(first_sequences) if first_sequences else 1
        if any(type(v) is not int or v < 1 or v != first_sequence for v in first_sequences):
            return replay_result("NOT_FAITHFUL", ["CAPTURE_SCOPE_CHANGED"])
        genesis = records[0][2]
        exchange = PaperExchange(SimulatedClock(starts[0]["previous_frontier_ms"]), EventQueue(),
            max_book_age_ms=1000, amount_steps={symbol: amount_step}, execution_session_id=genesis["session_id"],
            place_arrival_policy=PlaceArrivalPolicy(genesis['configuration'].get('place_arrival_policy',
                PlaceArrivalPolicy.HISTORICAL_REST.value)))
        if chained:
            # V3: the native replay tracks every order write and recomputes the exact delta chain.
            exchange.enable_evidence_tracking()
            chain, chain_index = orders_chain_start(genesis["session_id"]), 0
        lifecycle = {(e["client_order_id"], e["event_type"]): e["scheduled_at_ms"] for p in feedback.values()
                     for e in p["processed_event_metadata"] if e["client_order_id"]}
        mismatches, missing, cycles, queue_at_arrival, seen, statuses = [], [], {}, {}, 0, {}
        time_index = exchange_time_index(original.timed)
        if not anchored:
            missing.append("SEMANTIC_PROOF_NOT_ANCHORED")
        for start in starts:
            key, previous, target = start["cycle_id"], start["previous_frontier_ms"], start["target_exchange_ms"]
            if key not in feedback or key not in prepared:
                missing.append(key + ": incomplete journal cycle")
                break
            if exchange.current_time_ms != previous or target <= previous:
                mismatches.append(key + ": frontier differs")
                break
            admitted = admitted_inputs(original.timed, time_index, previous, target, first_sequence, start)
            d = proof.get(key)
            required = (("inputs_sha256", "paper_orders_chain_sha256", "paper_orders_delta_count")
                        if type(d) is dict and d.get("schema") == DIAGNOSTICS_SCHEMA_V3 else ("inputs_sha256", "paper_orders_sha256"))
            if type(d) is not dict or d.get("schema") not in DIAGNOSTICS_SCHEMAS or not all(
                    name in d for name in required + ("capture_first_sequence", "base_latency")):
                missing.append(key + ": complete semantic input/state proof not recorded")
            elif inputs_digest(admitted) != d["inputs_sha256"]:
                mismatches.append(key + ": semantic input digest differs")
            if (type(d) is dict and d.get("schema") in DIAGNOSTICS_SCHEMAS
                    and Decimal(d["amount_step"]) != Decimal(str(amount_step))):
                mismatches.append(key + ": declared amount grid differs")
            for item in admitted:
                e = item.event
                kind, field = ((PaperEventType.MARKET_TRADE, "trade") if type(e) is AggressiveTradeEvent else
                    (PaperEventType.BOOK_UPDATE, "book_update") if type(e) is BookLevelUpdate else
                    (PaperEventType.TOP_OF_BOOK_UPDATE, "top_of_book"))
                exchange.event_queue.schedule(e.exchange_timestamp_ms, kind, None, previous, **{field: e})
            for command in prepared[key]["commands"]:
                client = command["order"]["client_order_id"]
                base = d.get("base_latency") if type(d) is dict and d.get("schema") in DIAGNOSTICS_SCHEMAS else None
                def latency(name, event):
                    return base[name] + start["compensation_ms"] if base is not None else lifecycle[(client, event)] - previous
                if command["command_type"] == "PLACE":
                    order = command["order"]
                    exchange.submit_place(client, order["symbol"], order["side"], _float(order["price"]),
                        _float(order["original_quantity"]), latency("place_arrival_ms", "PLACE_ARRIVAL"),
                        latency("place_ack_ms", "ORDER_ACK"))
                else:
                    exchange.submit_cancel(client, latency("cancel_arrival_ms", "CANCEL_ARRIVAL"),
                                           latency("cancel_effective_ms", "CANCEL_EFFECTIVE"))
            processed, responses = [], []
            stops = sorted({t for (client, kind), t in lifecycle.items() if kind == "PLACE_ARRIVAL" and previous < t <= target})
            for stop in stops + [target]:
                result = exchange.advance_to(stop)
                processed.extend(result.processed_events)
                responses.extend(result.execution_responses)
                for order in exchange.orders_snapshot():
                    if order.arrival_at_ms == stop and order.client_order_id not in queue_at_arrival:
                        queue_at_arrival[order.client_order_id] = "KNOWN" if order.queue_initialized else "UNKNOWN"
            if digest([_event_metadata(e) for e in processed]) != digest(feedback[key]["processed_event_metadata"]):
                mismatches.append(key + ": complete processed event metadata differs")
            if digest([_response(r) for r in responses]) != digest(feedback[key]["execution_responses"]):
                mismatches.append(key + ": complete responses differ")
            orders = exchange.orders_snapshot()
            if type(d) is dict and "paper_orders_sha256" in d and orders_digest(orders) != d["paper_orders_sha256"]:
                mismatches.append(key + ": complete Paper order state differs")
            if chained:
                chain_index += 1
                texts, _ = orders_delta(exchange.drain_evidence_changes())
                chain = orders_chain_step(chain, chain_index, texts)
                if type(d) is dict and d.get("schema") == DIAGNOSTICS_SCHEMA_V3 and (
                        d.get("paper_orders_chain_sha256") != chain or d.get("paper_orders_delta_count") != len(texts)):
                    mismatches.append(key + ": Paper order delta chain differs")
            opportunities = exchange.unmodeled_fill_opportunities()
            new = opportunities[seen:]
            by_identity = {id(i.event): i for i in admitted}
            by_order = {o.client_order_id: o for o in orders}
            items = [opportunity_view(n, u, by_order[u.client_order_id], by_identity.get(id(u.trade)))
                     for n, u in enumerate(new, start=seen)]
            changed = [o for o in orders if o.status.value in ACTIVE or statuses.get(o.client_order_id) != o.status.value]
            cycles[key] = dict(items=items, orders=[order_view(o) for o in changed[:MAX_ORDERS]],
                               orders_truncated=max(0, len(changed)-MAX_ORDERS), first_index=seen,
                               total=len(opportunities))
            statuses = {o.client_order_id: o.status.value for o in orders}
            seen = len(opportunities)
        status = "NOT_FAITHFUL" if mismatches else "INSUFFICIENT_EVIDENCE" if missing else "FAITHFUL"
        values = dict(status=status, mismatches=mismatches + missing, cycles=cycles,
                      queue_at_arrival=queue_at_arrival if status == "FAITHFUL" else None,
                      unmodeled=None if status != "FAITHFUL" else [dict(client_order_id=u.client_order_id,
                          reason=u.reason, trade_id=u.trade.trade_id, taker_side=u.trade.taker_side,
                          price=repr(u.trade.price), quantity=repr(u.trade.quantity), available_quantity=repr(u.available_quantity),
                          exchange_timestamp_ms=u.trade.exchange_timestamp_ms) for u in exchange.unmodeled_fill_opportunities()])
        return values
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        return replay_result("NOT_FAITHFUL", [f"REPLAY_INVALID: {type(error).__name__}: {error}"])
