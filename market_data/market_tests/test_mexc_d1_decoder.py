"""Independent wire fixtures; synthetic inputs never count as live capture."""

from dataclasses import FrozenInstanceError
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from market_data.market_files.mexc_d1_decoder import (
    DecodeLimits, MexcD1Decoder, MexcDecodeError, SCHEMA_COMMIT, exact_float,
)


def varint(value):
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def field(tag, value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    if isinstance(value, bytes):
        return varint((tag << 3) | 2) + varint(len(value)) + value
    return varint(tag << 3) + varint(value)


def wrapper(body, channel_kind="deals", *, symbol="ETHUSDT", send=2000,
            body_tag=None, extra=b"", channel=None):
    tags = {"deals": 314, "depth": 313, "bookTicker": 315}
    topic = channel or f"spot@public.aggre.{channel_kind}.v3.api.pb@100ms@ETHUSDT"
    return (field(1, topic) + field(3, symbol) + field(5, 1800)
            + (field(6, send) if send is not None else b"")
            + field(body_tag or tags[channel_kind], body) + extra)


def deal(*, price="2483.34", quantity="0.00422", side=1, time=1900,
         trade_id="synthetic-trade-1", extra=b""):
    item = field(1, price) + field(2, quantity) + field(3, side) + field(4, time)
    if trade_id is not None:
        item += field(5, trade_id)
    return field(1, item + extra)


def depth(*, head="100", tail="102", asks=(("2484.0", "0"),),
          bids=(("2483.0", "2"),), last_order=1850):
    levels = b"".join(field(1, field(1, p) + field(2, q)) for p, q in asks)
    levels += b"".join(field(2, field(1, p) + field(2, q)) for p, q in bids)
    return levels + field(4, head) + field(5, tail) + field(6, last_order)


def ticker(*, bid="2483.0", ask="2484.0", quantity="2", version="102"):
    return (field(1, bid) + field(2, quantity) + field(3, ask)
            + field(4, quantity) + field(5, version) + field(6, 1850))


class MexcD1DecoderTests(unittest.TestCase):
    def setUp(self):
        self.decoder = MexcD1Decoder()

    def decode(self, raw, decoder=None):
        return (decoder or self.decoder).decode(raw, receive_wall_ms=2100,
                                               receive_monotonic_ns=987654321)

    def test_independent_deal_wire_retains_tag5_and_all_clocks(self):
        raw = wrapper(deal())
        envelope = self.decode(raw)
        trade = envelope.trades[0]
        self.assertEqual(trade.trade_id, "synthetic-trade-1")
        self.assertEqual(trade.price.text, "2483.34")
        self.assertEqual(trade.price.value, Decimal("2483.34"))
        self.assertEqual(trade.quantity.value, Decimal("0.00422"))
        self.assertEqual(trade.side, "BUY")
        self.assertEqual((trade.exchange_timestamp_ms, envelope.send_time_ms,
                          envelope.create_time_ms, envelope.receive_wall_ms,
                          envelope.receive_monotonic_ns),
                         (1900, 2000, 1800, 2100, 987654321))
        self.assertEqual(envelope.raw_sha256, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(FrozenInstanceError):
            envelope.symbol = "BTCUSDT"

    def test_same_wire_has_same_known_fields_in_ccxt_and_no_tradeid_field(self):
        from ccxt.protobuf.mexc import PushDataV3ApiWrapper_pb2
        before = PushDataV3ApiWrapper_pb2.PushDataV3ApiWrapper()
        before.ParseFromString(wrapper(deal(side=2)))
        old = before.publicAggreDeals.deals[0]
        new = self.decode(wrapper(deal(side=2))).trades[0]
        self.assertEqual((old.price, old.quantity, old.tradeType, old.time),
                         (new.price.text, new.quantity.text, new.trade_type, new.exchange_timestamp_ms))
        self.assertNotIn(5, old.DESCRIPTOR.fields_by_number)
        self.assertEqual(new.side, "SELL")
        # Constructing the isolated decoder must not change the CCXT descriptor.
        MexcD1Decoder()
        self.assertNotIn("tradeId", old.DESCRIPTOR.fields_by_name)

    def test_original_decimal_text_is_not_normalized(self):
        trade = self.decode(wrapper(deal(price="2483.3400", quantity="00.0042200"))).trades[0]
        self.assertEqual(trade.price.text, "2483.3400")
        self.assertEqual(trade.quantity.text, "00.0042200")
        self.assertEqual(exact_float(trade.price), 2483.34)

    def test_unrepresentable_value_is_preserved_but_float_boundary_rejects(self):
        trade = self.decode(wrapper(deal(price="2483.3400000000000001"))).trades[0]
        self.assertEqual(trade.price.value, Decimal("2483.3400000000000001"))
        with self.assertRaises(MexcDecodeError):
            exact_float(trade.price)

    def test_missing_empty_blank_and_oversized_ids_are_rejected(self):
        for value in (None, "", " ", "x" * 257):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(trade_id=value)))

    def test_unknown_trade_sides_are_rejected(self):
        for value in (0, 3, 99):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(side=value)))

    def test_invalid_prices_and_quantities_are_rejected(self):
        for value in ("", "NaN", "Infinity", "-1", "1e-3", "0", "1,2", " 2 "):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(price=value)))
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(quantity=value)))

    def test_trade_time_is_positive_and_never_after_publication(self):
        for value in (0, 2001):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(time=value)))

    def test_symbol_channel_and_body_must_agree(self):
        for raw in (wrapper(deal(), symbol="BTCUSDT"),
                    wrapper(deal(), channel="spot@private.deals.v3.api.pb@ETHUSDT"),
                    wrapper(deal(), channel_kind="deals", body_tag=313),
                    wrapper(deal(), body_tag=304)):
            with self.subTest(raw=raw), self.assertRaises(MexcDecodeError):
                self.decode(raw)

    def test_wrapper_publication_is_required(self):
        for value in (None, 0):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(), send=value))

    def test_truncated_and_nonbinary_frames_are_rejected(self):
        for raw in (b"", b"\x0a\xff", "not bytes", bytearray(wrapper(deal())),
                    wrapper(deal(extra=field(1, 42)))):
            with self.subTest(raw=raw), self.assertRaises(MexcDecodeError):
                self.decode(raw)

    def test_unknown_fields_remain_opaque_without_invented_semantics(self):
        result = self.decode(wrapper(deal(extra=field(6, 42)), extra=field(999, b"opaque")))
        self.assertEqual([(f.location, f.field_number, f.wire_type, f.data) for f in result.opaque_fields],
            [("wrapper", 999, 2, b"opaque"), ("wrapper.publicAggreDeals.deals[0]", 6, 0, 42)])
        self.assertEqual(result.trades[0].trade_id, "synthetic-trade-1")
        self.assertFalse(hasattr(result.trades[0], "version"))

    def test_unknown_field_count_has_an_explicit_limit(self):
        decoder = MexcD1Decoder(limits=DecodeLimits(max_unknown_fields=1))
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(deal(extra=field(6, 42)), extra=field(999, 1)), decoder)

    def test_frame_limit_is_explicit(self):
        decoder = MexcD1Decoder(limits=DecodeLimits(max_frame_bytes=10))
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(deal()), decoder)

    def test_deal_item_limit_and_empty_batch_are_rejected(self):
        decoder = MexcD1Decoder(limits=DecodeLimits(max_items=1))
        for body in (b"", deal() + deal(trade_id="synthetic-trade-2")):
            with self.subTest(body=body), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(body), decoder)

    def test_numeric_text_limit_is_explicit(self):
        decoder = MexcD1Decoder(limits=DecodeLimits(max_numeric_characters=4))
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(deal()), decoder)

    def test_depth_preserves_absolute_zero_and_distinguishes_tag6(self):
        envelope = self.decode(wrapper(depth(), "depth"))
        result = envelope.depth
        self.assertEqual((result.from_version, result.to_version), (100, 102))
        self.assertEqual(result.asks[0].quantity.value, Decimal("0"))
        self.assertEqual(len(result.bids), 1)
        self.assertEqual(result.last_order_create_time_ms, 1850)
        self.assertEqual(envelope.send_time_ms, 2000)
        self.assertEqual(envelope.trades, ())

    def test_absent_depth_side_does_not_fabricate_deletions(self):
        result = self.decode(wrapper(depth(asks=()), "depth")).depth
        self.assertEqual(result.asks, ())
        self.assertEqual(len(result.bids), 1)

    def test_depth_reversed_malformed_or_missing_versions_are_rejected(self):
        for head, tail in (("103", "102"), ("", "102"), ("1.0", "2"),
                           ("-1", "2"), ("1", "x"), ("1" * 65, "2")):
            with self.subTest(head=head, tail=tail), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(depth(head=head, tail=tail), "depth"))

    def test_depth_duplicate_prices_and_item_overflow_are_rejected(self):
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(depth(asks=(("2484", "1"), ("2484.0", "2"))), "depth"))
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(depth(), "depth"), MexcD1Decoder(limits=DecodeLimits(max_items=1)))

    def test_book_ticker_retains_version_and_last_order_time(self):
        result = self.decode(wrapper(ticker(), "bookTicker")).book_ticker
        self.assertEqual(result.version, 102)
        self.assertEqual(result.last_order_create_time_ms, 1850)
        self.assertEqual(result.bid.price.value, Decimal("2483"))

    def test_unusable_book_ticker_is_rejected(self):
        for body in (ticker(bid="2485"), ticker(ask="2483"), ticker(quantity="0"), ticker(version="")):
            with self.subTest(body=body), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(body, "bookTicker"))

    def test_receive_clock_domains_are_validated_without_exchange_equality(self):
        for wall, mono in ((True, 1), (1, True), (-1, 1), (1, -1), (1.0, 1)):
            with self.subTest(wall=wall, mono=mono), self.assertRaises(MexcDecodeError):
                self.decoder.decode(wrapper(deal()), receive_wall_ms=wall, receive_monotonic_ns=mono)
        # Offset belongs to the measured clock policy, not the wire decoder.
        result = self.decoder.decode(wrapper(deal()), receive_wall_ms=1, receive_monotonic_ns=1)
        self.assertEqual(result.send_time_ms, 2000)

    def test_invalid_limit_types_are_rejected(self):
        for value in (0, -1, True, 1.0):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                DecodeLimits(max_frame_bytes=value)

    def test_descriptor_and_manifest_corruption_fail_before_use(self):
        source = Path(__file__).parents[1] / "market_files" / "mexc_schema"
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "descriptor.pb").write_bytes((source / "descriptor.pb").read_bytes() + b"x")
            manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
            (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(MexcDecodeError):
                MexcD1Decoder(schema_directory=directory)
            (directory / "descriptor.pb").write_bytes((source / "descriptor.pb").read_bytes())
            manifest["commit"] = "0" * len(SCHEMA_COMMIT)
            (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(MexcDecodeError):
                MexcD1Decoder(schema_directory=directory)


if __name__ == "__main__":
    unittest.main()
