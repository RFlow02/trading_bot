"""Offline audit of original public receipts; no CCXT batches or execution."""
from collections import Counter
from decimal import Decimal
import hashlib

from google.protobuf.unknown_fields import UnknownFieldSet
from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, WireNumber, exact_float
from market_data.market_files.mexc_feed_evidence import MexcFrameReceipt, clock_anomalies


def analyse_mexc_receipts(receipts, *, decoder=None, max_frames=512,
                          max_bytes=8 * 1024 * 1024, max_trade_ids=50_000,
                          wall_monotonic_tolerance_ns=5_000_000):
    """Fresh bounded state per call: a future suffix cannot mutate its output.

    The private pinned message class is used solely to inspect rejected wire
    input independently of the decoder's semantic/budget acceptance. Its
    protobuf unknown fields retain tag/type/repetitions from the original bytes.
    """
    for limit in (max_frames, max_bytes, max_trade_ids):
        if type(limit) is not int or limit <= 0:
            raise ValueError("positive audit limits required")
    if type(wall_monotonic_tolerance_ns) is not int or wall_monotonic_tolerance_ns < 0:
        raise ValueError("nonnegative native clock tolerance required")
    decoder = decoder or MexcD1Decoder()
    counts = {name: Counter() for name in (
        "deals_per_frame", "frame_bytes", "tag6_repetitions_per_deal", "tag6_wire_types",
        "decoder_rejections", "exact_float_rejections", "receipt_anomalies", "channels")}
    ledger, details, ranges = {}, [], {}
    totals = dict(frames=0, bytes=0, deals=0, missing_ids=0, identical_id_repeats=0,
                  conflicting_id_repeats=0, within_frame_id_repeats=0, exact_float_attempts=0,
                  publication_regressions=0, trade_event_regressions=0, repeated_tag6_deals=0)
    source = previous = None
    last_publication, last_trade = {}, None
    digest = hashlib.sha256()

    def observe(name, value):
        low, high = ranges.get(name, (value, value))
        ranges[name] = (min(low, value), max(high, value))

    for receipt in receipts:
        if not isinstance(receipt, MexcFrameReceipt):
            raise ValueError("original MEXC frame receipt required")
        receipt.__post_init__()
        identity = (receipt.source_id, receipt.provenance, receipt.transport_generation)
        if source is None: source = identity
        if identity != source or receipt.sequence != totals["frames"] + 1:
            raise ValueError("mixed provenance or noncontiguous receipt sequence")
        if (totals["frames"] >= max_frames or totals["bytes"] + len(receipt.frame) > max_bytes
                or len(receipt.frame) > decoder.limits.max_frame_bytes):
            raise ValueError("original receipt audit resource budget exceeded")
        totals["frames"] += 1
        totals["bytes"] += len(receipt.frame)
        counts["frame_bytes"][len(receipt.frame)] += 1
        frame_hash = hashlib.sha256(receipt.frame).hexdigest()
        digest.update((str(receipt.sequence) + ":" + frame_hash + "\n").encode("ascii"))
        observe("receive_bracket_ns", receipt.clock.monotonic_after_ns - receipt.clock.monotonic_before_ns)
        if previous is not None:
            counts["receipt_anomalies"].update(clock_anomalies(previous.clock, receipt.clock,
                tolerance_ns=wall_monotonic_tolerance_ns))
            observe("receive_spacing_ns", receipt.clock.monotonic_before_ns - previous.clock.monotonic_after_ns)
        previous = receipt
        rejection = None
        try:
            decoder.decode(receipt.frame, receive_wall_ms=receipt.clock.wall_ms,
                           receive_monotonic_ns=receipt.clock.monotonic_after_ns)
        except ValueError as error:
            rejection = str(error)
            counts["decoder_rejections"][rejection] += 1
        row = dict(sequence=receipt.sequence, sha256=frame_hash, bytes=len(receipt.frame),
                   decoder_rejection=rejection)
        try:
            message = decoder._message_class.FromString(receipt.frame)
        except Exception:
            row["wire_audit"] = "MALFORMED_PROTOBUF"
            details.append(row)
            continue
        channel = message.channel
        counts["channels"][channel] += 1
        publication = message.sendTime if message.HasField("sendTime") else None
        row.update(channel=channel, publication_ms=publication)
        if publication is not None:
            if channel in last_publication and publication < last_publication[channel]:
                totals["publication_regressions"] += 1
            last_publication[channel] = publication
            observe("receive_wall_minus_publication_ns", receipt.clock.wall_ns - publication * 1_000_000)
        if message.WhichOneof("body") == "publicAggreDeals":
            items = message.publicAggreDeals.deals
            if len(items) > decoder.limits.max_items:
                row["wire_audit"] = "DEAL_ITEM_BUDGET_EXCEEDED"
                details.append(row)
                continue
            counts["deals_per_frame"][len(items)] += 1
            totals["deals"] += len(items)
            seen, opaque_count = set(), 0
            for item in items:
                opaque = []
                for index, unknown in enumerate(UnknownFieldSet(item)):
                    if index >= decoder.limits.max_unknown_fields_per_message:
                        raise ValueError("wire audit per-message opaque budget exceeded")
                    if unknown.field_number == 6:
                        opaque.append(unknown)
                counts["tag6_repetitions_per_deal"][len(opaque)] += 1
                counts["tag6_wire_types"].update(field.wire_type for field in opaque)
                totals["repeated_tag6_deals"] += len(opaque) > 1
                opaque_count += len(opaque)
                identity = item.tradeId
                if not identity or not identity.strip(): totals["missing_ids"] += 1
                elif identity in seen: totals["within_frame_id_repeats"] += 1
                seen.add(identity)
                try:
                    if any(len(text) > decoder.limits.max_numeric_characters for text in (item.price, item.quantity)):
                        raise ValueError("wire audit numeric capacity exceeded")
                    payload = (Decimal(item.price), Decimal(item.quantity), item.tradeType, item.time)
                    for text, value in zip((item.price, item.quantity), payload[:2]):
                        totals["exact_float_attempts"] += 1
                        try: exact_float(WireNumber(text, value))
                        except ValueError as error: counts["exact_float_rejections"][str(error)] += 1
                    if identity and identity.strip():
                        if identity in ledger:
                            totals["identical_id_repeats" if ledger[identity] == payload else "conflicting_id_repeats"] += 1
                        else:
                            if len(ledger) >= max_trade_ids:
                                raise ValueError("trade ID audit ledger capacity exceeded")
                            ledger[identity] = payload
                except ArithmeticError:
                    row["wire_audit"] = "INVALID_DECIMAL_TEXT"
                if last_trade is not None and item.time < last_trade:
                    totals["trade_event_regressions"] += 1
                last_trade = item.time
                if publication is not None:
                    observe("publication_minus_trade_ms", publication - item.time)
            row.update(deals=len(items), opaque_tag6_fields=opaque_count)
        details.append(row)
    return dict(format="MEXC_FEED_EVIDENCE_V1", observational_only=True, source=source,
                totals=totals, unique_trade_ids=len(ledger), counters={k: dict(v) for k, v in counts.items()},
                observed_ranges=ranges, raw_prefix_sha256=digest.hexdigest(), frames=details,
                notes="Receipt/event regressions are observations; there is no Paper frontier, loss guarantee or one-way latency estimate")
