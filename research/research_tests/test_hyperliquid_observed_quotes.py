"""Actual L2 quote observations are useful; matching tolerances never change."""
from types import SimpleNamespace as Row
import unittest
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming,TickerData,TradeData
from research.research_files.hyperliquid_v2_channels import SnapshotPayload
from research.research_files.research_evidence import replay_symbol


def event(kind,ms,source,payload):
    return Row(symbol='@1',record_type=kind,timing=ReceiveTiming(source,source,ms*1000000,ms*1000000),payload=payload)


def book(ms,source,bid=99,ask=101):
    return event(K.MARKET_BOOK,ms,source,SnapshotPayload((1,source,str(ms)),((bid,1),),((ask,1),),None))


def trade(ms,source):return event(K.MARKET_TRADE,ms,source,TradeData('sell',100.,1.,str(ms)))


class ObservedQuoteTests(unittest.TestCase):
    def project(self,events):
        from research.research_files.hyperliquid_observation_profile import observed_quote_events
        return observed_quote_events(events)

    def replay(self,events,end=8000):
        return replay_symbol(events,'@1',0,end*1000000,[],markout_clock_ns=True)

    def test_actual_l2_observation_recovers_entry_and_future_without_widening(self):
        events=[book(100,1000),trade(200,1100),book(1200,2100),book(5200,6100)]
        before=self.replay(events);after=self.replay(self.project(events))
        self.assertTrue(all(r['post_fill_bps'] is None for r in before['markouts']))
        self.assertTrue(all(r['post_fill_bps']==0 for r in after['markouts']))
        self.assertEqual([r['known_at_monotonic_ns'] for r in after['markouts']],[1200000000,5200000000])

    def test_identical_endpoints_do_not_prove_unobserved_price_in_between(self):
        events=[book(100,1000),trade(200,1100),book(2200,3100)]
        result=self.replay(self.project(events))
        self.assertIsNone(result['markouts'][0]['post_fill_bps'])
        self.assertGreater(result['markouts'][0]['lag_ms'],250)

    def test_late_and_equal_source_observations_cannot_repair_entry(self):
        for source in (1100,1200):
            result=self.replay(self.project([book(100,source),trade(200,1100),book(1200,2100)]))
            self.assertIsNone(result['markouts'][0]['post_fill_bps'])

    def test_delayed_book_does_not_roll_ticker_back(self):
        events=[event(K.MARKET_TICKER,100,1100,TickerData(99.,101.,1.,1.)),book(200,1000,98,100)]
        quotes=[r for r in self.project(events) if r.record_type is K.MARKET_TICKER]
        self.assertEqual(len(quotes),1);self.assertEqual(quotes[0].timing.exchange_timestamp_ms,1100)

    def test_same_source_conflict_fails_closed_even_if_mid_is_equal(self):
        events=[book(100,1100),event(K.MARKET_TICKER,200,1100,TickerData(98.,102.,1.,1.))]
        with self.assertRaisesRegex(ValueError,'CONFLICT'):self.project(events)

    def test_duplicate_observation_does_not_refresh_receipt(self):
        events=[book(100,1100),event(K.MARKET_TICKER,200,1100,TickerData(99.,101.,1.,1.))]
        quotes=[r for r in self.project(events) if r.record_type is K.MARKET_TICKER]
        self.assertEqual(len(quotes),1);self.assertEqual(quotes[0].timing.local_received_monotonic_ns,100000000)
        self.assertEqual(quotes[0].quote_origin,'ACTUAL_FULL_PRECISION_L2_TOUCH')

    def test_receipt_rollback_is_rejected_without_sorting(self):
        with self.assertRaisesRegex(ValueError,'RECEIPT'):self.project([book(200,1100),book(100,1200)])

    def test_l2_can_be_valid_for_depth_but_expired_for_ticker(self):
        from research.research_files.hyperliquid_observation_profile import observed_quote_events
        row=book(100,1000)
        row.timing=ReceiveTiming(1000,1400,100000000,100000000)
        result=observed_quote_events([row],freshness_ms=250)
        self.assertEqual([r.record_type for r in result],[K.MARKET_BOOK])


if __name__=='__main__':unittest.main()
