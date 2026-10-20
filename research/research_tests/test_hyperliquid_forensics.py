import copy
from types import SimpleNamespace as N
import unittest
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming,TickerData,TradeData
from research.research_files.hyperliquid_v2_channels import SnapshotPayload
from research.research_files.hyperliquid_forensics import trace_markouts,observed_quotes
from research.research_files.research_evidence import replay_symbol

def quote(ns,source=900,wall=None):
    return N(symbol='@1',record_type=K.MARKET_TICKER,payload=TickerData(99.,101.,1.,1.),
        timing=ReceiveTiming(source,source if wall is None else wall,ns,ns))

def trade(ns=1_000_000_000,source=1000,identity='t:1',side='sell'):
    return N(symbol='@1',record_type=K.MARKET_TRADE,payload=TradeData(side,99.,1.,identity),
        timing=ReceiveTiming(source,source,ns,ns))

class MarkoutForensicTests(unittest.TestCase):
    def test_integer_matching_fixes_float_boundary_without_extending_tolerance(self):
        for shift_ms in (0,1000,1_000_000,1_000_000_000,10_000_000_000):
            shift=shift_ms*1_000_000
            for late in (-1,0,1):
                events=[quote(shift+100_000_000,100+shift_ms),trade(shift+118_000_000,118+shift_ms),quote(shift+1_368_000_000+late,1368+shift_ms)]
                exact=replay_symbol(events,'@1',shift,shift+10_000_000_000,[],markout_clock_ns=True)['markouts'][0]
                self.assertEqual(exact['post_fill_bps'] is not None,late<=0)
                if late<=0:self.assertEqual(exact['known_at_monotonic_ns'],shift+1_368_000_000+late)
        legacy=replay_symbol([quote(100_000_000,100),trade(118_000_000,118),quote(1_368_000_000,1368)],'@1',0,10_000_000_000,[])['markouts'][0]
        self.assertIsNone(legacy['post_fill_bps'])  # preserved MEXC default, explicitly documented limitation

    def test_horizon_and_window_boundary_use_exact_integer_clock(self):
        events=[quote(100_000_000,100),trade(118_000_000,118),quote(1_118_000_000,1118)]
        row=replay_symbol(events,'@1',0,1_118_000_000,[],markout_clock_ns=True)['markouts'][0]
        self.assertTrue(row['horizon_within_window']);self.assertEqual(row['lag_ms'],0)
        self.assertIsNotNone(row['post_fill_bps'])
    def test_precise_missing_causes_and_both_failure_axes(self):
        cases=[([trade()], 'NO_FUTURE_BBO_OBSERVED_IN_WINDOW','NO_PRIOR_RECEIVED_BBO'),
            ([quote(900_000_000,1000),trade(),quote(2_000_000_000,2000)],'NO_STRICTLY_EARLIER_SOURCE_BBO','NO_STRICTLY_EARLIER_SOURCE_BBO'),
            ([quote(900_000_000,700),trade(),quote(2_000_000_000,2000)],'STRICT_PRETRADE_BBO_OLDER_THAN_250MS','STRICT_PRETRADE_BBO_OLDER_THAN_250MS'),
            ([quote(900_000_000),trade(),quote(2_250_000_001,2000)],'FIRST_FUTURE_BBO_AFTER_250MS','STRICT_PRETRADE_MID_OBSERVED')]
        for events,reason,entry in cases:
            with self.subTest(reason=reason):
                row=trace_markouts(events,'@1',0,10_000_000_000)['rows'][0]
                self.assertEqual(row['reason'],reason);self.assertEqual(row['entry_reason'],entry)

    def test_first_admissible_event_and_exact_lag_boundary(self):
        events=[quote(900_000_000),trade(),quote(1_999_999_999,1800),quote(2_250_000_000,2000),quote(2_251_000_000,2100)]
        row=trace_markouts(events,'@1',0,10_000_000_000)['rows'][0]
        self.assertEqual(row['reason'],'VALID_POST_FILL_PROXY')
        self.assertEqual(row['future_lag_ns'],250_000_000)
        self.assertEqual(row['first_future']['received_ns'],2_250_000_000)

    def test_censorship_is_not_missing_and_future_append_cannot_change_entry(self):
        events=[quote(900_000_000),trade()]
        a=trace_markouts(events,'@1',0,3_000_000_000)['rows']
        b=trace_markouts(events+[quote(2_100_000_000,2000)],'@1',0,3_000_000_000)['rows']
        self.assertEqual(a[1]['reason'],'CENSORED_BY_FIXED_WINDOW_END')
        self.assertEqual(a[0]['entry_mid'],b[0]['entry_mid'])

    def test_l2_derived_bbo_preserves_actual_source_and_receipt(self):
        l2=N(symbol='@1',record_type=K.MARKET_BOOK,
            payload=SnapshotPayload((1,),((99.,1.),),((101.,1.),),None),
            timing=ReceiveTiming(900,950,900_000_000,900_000_000))
        events=[l2,trade(),quote(2_100_000_000,2000)]
        original=copy.deepcopy(events)
        self.assertNotEqual(trace_markouts(events,'@1',0,8_000_000_000)['rows'][0]['reason'],'VALID_POST_FILL_PROXY')
        result=trace_markouts(events,'@1',0,8_000_000_000,include_l2=True)
        self.assertEqual(result['rows'][0]['reason'],'VALID_POST_FILL_PROXY')
        self.assertFalse(result['operational_use'])
        q=observed_quotes(events,'@1',include_l2=True)[0]
        self.assertEqual((q['source_ms'],q['received_ns']),(900,900_000_000))
        self.assertEqual(events,original)

    def test_stale_l2_never_refreshes_from_a_deadline(self):
        events=[quote(900_000_000,900,wall=10000),trade(),quote(2_100_000_000,2000)]
        result=trace_markouts(events,'@1',0,8_000_000_000)
        self.assertEqual(result['rows'][0]['entry_reason'],'NO_PRIOR_RECEIVED_BBO')

    def test_conflicting_l2_bbo_same_source_is_not_an_improved_entry(self):
        l2=N(symbol='@1',record_type=K.MARKET_BOOK,
            payload=SnapshotPayload((1,),((100.,1.),),((102.,1.),),None),
            timing=ReceiveTiming(900,950,950_000_000,950_000_000))
        events=[quote(900_000_000,900),l2,trade(),quote(2_100_000_000,2000)]
        row=trace_markouts(events,'@1',0,8_000_000_000,include_l2=True)['rows'][0]
        self.assertEqual(row['reason'],'CONFLICTING_QUOTE_SOURCES_SAME_EXCHANGE_TIME')
        self.assertIsNone(row['entry_mid'])

    def test_dedup_conflict_rollback_and_invalid_proxy(self):
        e=trade();events=[quote(900_000_000),e,e,quote(2_100_000_000,2000)]
        self.assertEqual(len(trace_markouts(events,'@1',0,8_000_000_000)['rows']),2)
        with self.assertRaisesRegex(ValueError,'conflicting'):
            trace_markouts([e,trade(identity='t:1',side='buy')],'@1',0,8_000_000_000)
        with self.assertRaisesRegex(ValueError,'rollback'):
            trace_markouts([trade(),quote(1)],'@1',0,8_000_000_000)
        with self.assertRaises(ValueError):trace_markouts([trade(identity=None)],'@1',0,8_000_000_000)
        with self.assertRaises(ValueError):trace_markouts([trade(side='bad')],'@1',0,8_000_000_000)

    def test_independent_integer_join_agrees_with_native_on_millisecond_grid(self):
        for lag_ms in (0,1,249,250,251,999):
            events=[quote(900_000_000),trade(),quote((2000+lag_ms)*1_000_000,2000)]
            t=trace_markouts(events,'@1',0,8_000_000_000)['rows'][0]
            native=replay_symbol(events,'@1',0,8_000_000_000,[])['markouts'][0]
            self.assertEqual(t['reason']=='VALID_POST_FILL_PROXY',native['post_fill_bps'] is not None)

    def test_resource_limit_is_explicit_not_truncation(self):
        with self.assertRaisesRegex(ValueError,'event capacity'):
            trace_markouts([trade()]*200001,'@1',0,8_000_000_000)

if __name__=='__main__':unittest.main()
