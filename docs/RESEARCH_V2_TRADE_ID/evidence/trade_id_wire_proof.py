"""Offline proof: where the MEXC public trade ID is lost (no network, read-only on stored original frames).

python -B -s docs/RESEARCH_V2_TRADE_ID/evidence/trade_id_wire_proof.py OUTPUT.json FRAMES.ndjson[.xz] [...]

Input: frame journals written by the D1 frame tap (original WebSocket protobuf payloads received by the shared CCXT
client, hex encoded). For every public aggregated-deals payload the script compares:
  ccxt         CCXT 4.5.78 exactly as installed: decode_proto_msg (bundled schema + MessageToDict) -> handle_trades
  ccxt_unknown unknown fields left on CCXT's bundled-schema message (what MessageToDict discards)
  official     the repository's pinned official MEXC schema (mexcdevelop/websocket-proto 0c9c4f3, D1 decoder)
"""
import hashlib
import json
import lzma
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

import ccxt  # noqa: E402
import ccxt.pro  # noqa: E402
from ccxt.protobuf.mexc import PushDataV3ApiWrapper_pb2  # noqa: E402
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory  # noqa: E402
from google.protobuf.unknown_fields import UnknownFieldSet  # noqa: E402

SCHEMA = REPO / 'market_data/market_files/mexc_schema/descriptor.pb'


def official_class():
    pool = descriptor_pool.DescriptorPool()
    for file in descriptor_pb2.FileDescriptorSet.FromString(SCHEMA.read_bytes()).file:
        pool.Add(file)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName('PushDataV3ApiWrapper'))


def frames(path):
    opener = lzma.open if str(path).endswith('.xz') else open
    with opener(path, 'rb') as source:
        for line in source:
            row = json.loads(line)
            frame = (row.get('receipt') or row).get('frame') or {}
            if 'hex' in frame:
                yield bytes.fromhex(frame['hex'])


def main():
    output, paths = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]
    exchange = ccxt.pro.mexc()
    exchange.markets = None
    Official = official_class()
    rows, examples = [], []
    for path in paths:
        payloads = deal_items = ccxt_ids = official_ids = unknown_tag5 = equal = 0
        for data in frames(path):
            official = Official.FromString(data)
            if official.WhichOneof('body') != 'publicAggreDeals':
                continue
            payloads += 1
            items = official.publicAggreDeals.deals
            deal_items += len(items)
            official_ids += sum(bool(item.tradeId) for item in items)
            # CCXT: the exact installed decode path, then its own trade parser on the resulting dict
            decoded = exchange.decode_proto_msg(data)
            deals = decoded.get('publicAggreDeals', {}).get('deals', [])
            parsed = [exchange.parse_ws_trade(deal, {'symbol': 'ETH/USDT', 'spot': True}) for deal in deals]
            ccxt_ids += sum(trade['id'] is not None for trade in parsed)
            raw = PushDataV3ApiWrapper_pb2.PushDataV3ApiWrapper.FromString(data)
            for item in raw.publicAggreDeals.deals:
                unknown_tag5 += sum(field.field_number == 5 for field in UnknownFieldSet(item))
            equal += all(str(d.get('price')) == i.price and str(d.get('quantity')) == i.quantity
                         and int(d.get('time')) == i.time for d, i in zip(deals, items)) and len(deals) == len(items)
            if len(examples) < 3:
                examples.append(dict(file=path.name, payload_sha256=hashlib.sha256(data).hexdigest(),
                                     ccxt_deal=deals[0], ccxt_parsed_id=parsed[0]['id'],
                                     official_trade_id=items[0].tradeId))
        rows.append(dict(file=str(path), aggregated_deal_payloads=payloads, deal_items=deal_items,
                         ccxt_trade_ids=ccxt_ids, ccxt_unknown_field_5=unknown_tag5,
                         official_schema_trade_ids=official_ids, price_quantity_time_identical_payloads=equal))
        print(json.dumps(rows[-1]), flush=True)
    result = dict(ccxt_version=ccxt.__version__,
                  ccxt_bundled_item_fields=[f.name for f in PushDataV3ApiWrapper_pb2.DESCRIPTOR.message_types_by_name[
                      'PushDataV3ApiWrapper'].fields_by_name['publicAggreDeals'].message_type.fields_by_name[
                      'deals'].message_type.fields],
                  official_schema_sha256=hashlib.sha256(SCHEMA.read_bytes()).hexdigest(),
                  files=rows, examples=examples)
    output.write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
