"""Regression: MEXC public trade IDs survive the Research adapter; they are never invented or silently dropped.

Frames are built offline with the pinned official MEXC schema (the wire format of the recorded sessions) and go
through CCXT's real handle_message path, so the test exercises the exact decode that lost the IDs live.
"""
import unittest

from market_data.market_files.validated_mexc import ValidatedMexc
from research.research_files.research_bootstrap import ResearchMexc
from research.research_files.research_trade_ids import PublicTradeIdRecovery, official_wrapper_class

Wrapper = official_wrapper_class()
MARKET = dict(id='IOTXUSDT', symbol='IOTX/USDT', base='IOTX', quote='USDT', baseId='IOTX', quoteId='USDT',
              type='spot', spot=True, margin=False, swap=False, future=False, option=False, contract=False,
              active=True, precision=dict(price=.00001, amount=.01), limits={}, info={})
IDS = ('737945448391626752X0_737945448391626753X0', '737945448391626760X0')


def deals_frame(deals, market_id='IOTXUSDT'):
    message = Wrapper(channel='spot@public.aggre.deals.v3.api.pb@100ms@' + market_id, symbol=market_id,
                      sendTime=1791722141130)
    message.publicAggreDeals.eventType = 'spot@public.aggre.deals.v3.api.pb@100ms'
    for price, quantity, trade_type, time, trade_id in deals:
        item = message.publicAggreDeals.deals.add(price=price, quantity=quantity, tradeType=trade_type, time=time)
        if trade_id is not None:
            item.tradeId = trade_id
    return message.SerializeToString()


DEALS = [('0.01234', '1500.5', 1, 1791722141122, IDS[0]), ('0.01235', '20', 2, 1791722141125, IDS[1])]


class Client:
    def resolve(self, result, message_hash):
        self.resolved = (list(result), message_hash)


def received(exchange, frame):
    exchange.set_markets([MARKET])
    client = Client()
    exchange.handle_message(client, frame)  # CCXT: is_binary -> decode_proto_msg -> handle_protobuf_message
    trades, message_hash = client.resolved
    assert message_hash == 'trades:IOTX/USDT'
    return trades


def semantic(trade):
    return (trade['symbol'], trade['timestamp'], trade['side'], trade['price'], trade['amount'])


class TradeIdTests(unittest.TestCase):
    def test_stock_ccxt_decoding_drops_the_wire_trade_id(self):
        # Root cause, pinned: CCXT 4.5.78's bundled schema has no field 5 and MessageToDict drops unknown fields.
        stock = received(ValidatedMexc(), deals_frame(DEALS))
        self.assertEqual([t['id'] for t in stock], [None, None])
        self.assertNotIn('tradeId', ValidatedMexc().decode_proto_msg(deals_frame(DEALS))['publicAggreDeals']['deals'][0])

    def test_research_adapter_preserves_the_authoritative_trade_id_and_nothing_else_changes(self):
        research = ResearchMexc()
        trades = received(research, deals_frame(DEALS))
        self.assertEqual([t['id'] for t in trades], list(IDS))
        stock = received(ValidatedMexc(), deals_frame(DEALS))
        self.assertEqual([semantic(t) for t in trades], [semantic(t) for t in stock])
        report = research.bootstrap_report()['public_trade_ids']
        self.assertEqual((report['recovered_trades'], report['unrecoverable_trades'], report['status']),
                         (2, 0, 'COMPLETE'))

    def test_a_deal_without_wire_id_is_never_given_one_and_the_loss_is_counted(self):
        research = ResearchMexc()
        partial = [DEALS[0], DEALS[1][:4] + (None,)]
        trades = received(research, deals_frame(partial))
        self.assertEqual([t['id'] for t in trades], [None, None])  # all-or-nothing per frame, no partial identity
        self.assertEqual(len(trades), 2)  # not dropped either
        report = research.bootstrap_report()['public_trade_ids']
        self.assertEqual(report['unrecoverable_by_reason'], {'TRADE_ID_ABSENT_OR_INVALID_ON_WIRE': 2})
        self.assertEqual(report['status'], 'INCOMPLETE')
        blank = [DEALS[0][:4] + (' ',)]
        self.assertEqual([t['id'] for t in received(ResearchMexc(), deals_frame(blank))], [None])

    def test_an_identity_is_attached_only_when_both_decodings_agree(self):
        recovery = PublicTradeIdRecovery()
        frame = deals_frame(DEALS)
        normalized = ValidatedMexc().decode_proto_msg(frame)
        normalized['publicAggreDeals']['deals'][1]['price'] = '0.01236'
        self.assertEqual(recovery.attach(frame, normalized), 0)
        normalized = ValidatedMexc().decode_proto_msg(frame)
        normalized['publicAggreDeals']['deals'].pop()
        self.assertEqual(recovery.attach(frame, normalized), 0)
        self.assertEqual(recovery.attach(b'\xff\xff\xff', ValidatedMexc().decode_proto_msg(frame)), 0)
        self.assertEqual(recovery.unrecoverable, {'DEAL_CONTENT_DIFFERS': 2, 'DEAL_COUNT_DIFFERS': 1,
                                                  'OFFICIAL_SCHEMA_DECODE_FAILED': 2})
        self.assertTrue(all('tradeId' not in d for d in normalized['publicAggreDeals']['deals']))

    def test_other_channels_are_untouched(self):
        recovery = PublicTradeIdRecovery()
        message = Wrapper(channel='spot@public.aggre.depth.v3.api.pb@100ms@IOTXUSDT', symbol='IOTXUSDT')
        message.publicAggreDepths.eventType = 'spot@public.aggre.depth.v3.api.pb@100ms'
        frame = message.SerializeToString()
        normalized = ValidatedMexc().decode_proto_msg(frame)
        before = repr(normalized)
        self.assertEqual(recovery.attach(frame, normalized), 0)
        self.assertEqual((repr(normalized), recovery.recovered, sum(recovery.unrecoverable.values())), (before, 0, 0))

    def test_recorded_trade_carries_the_wire_id_end_to_end(self):
        # frame -> ResearchMexc decode -> CCXT trade cache -> recorder.record_trade -> TradeData.public_trade_id
        import asyncio, tempfile
        from pathlib import Path
        from replay.replay_files.raw_market_models import RawRecordType
        from replay.replay_files.raw_market_recorder import RawMarketRecorder, iter_raw_market_records

        async def record(exchange, path):
            trades = received(exchange, deals_frame(DEALS))
            recorder = RawMarketRecorder(path, ('IOTX/USDT',), 100, session_id='trade-id')
            await recorder.start()
            generation = recorder.start_stream('IOTX/USDT')
            for trade in trades:
                self.assertTrue(recorder.record_trade('IOTX/USDT', generation, trade, 1, 1))
            recorder.stop_stream('IOTX/USDT', generation)
            await recorder.close()
            return [r.payload.public_trade_id for r in iter_raw_market_records(path)
                    if r.record_type is RawRecordType.MARKET_TRADE]

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(asyncio.run(record(ResearchMexc(), Path(folder)/'research.jsonl')), list(IDS))
            self.assertEqual(asyncio.run(record(ValidatedMexc(), Path(folder)/'stock.jsonl')), [None, None])

    def test_schema_pin_is_enforced(self):
        import tempfile, shutil
        from pathlib import Path
        from research.research_files.research_trade_ids import SCHEMA_DIRECTORY
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(SCHEMA_DIRECTORY/'manifest.json', Path(folder)/'manifest.json')
            Path(folder, 'descriptor.pb').write_bytes((SCHEMA_DIRECTORY/'descriptor.pb').read_bytes() + b'\x00')
            with self.assertRaisesRegex(ValueError, 'schema pin'):
                PublicTradeIdRecovery(folder)


if __name__ == '__main__':
    unittest.main()
