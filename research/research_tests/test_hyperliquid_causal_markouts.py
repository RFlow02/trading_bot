"""Causal native regressions and separately versioned missingness diagnostics."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as N
import hashlib,json,tempfile,unittest
from unittest.mock import patch

from common.research_encoding import encoded,digest
from common.temporal_config import TemporalConfig
from orchestration.contracts import canonical_sha256
from replay.replay_files.raw_market_models import RawRecordType as K,ReceiveTiming,TickerData,TradeData
from research.research_files.research_evidence import replay_symbol
from research.research_files.hyperliquid_causal_markouts import diagnose_markouts,CAUSES
from research.research_files.hyperliquid_causal_analysis import analyze_preserved_causal
from research.research_files.hyperliquid_observation_profile import observed_quote_events
from research.research_files.hyperliquid_v2_evidence import code_manifest,build_window
from research.research_files.temporal_adapter import analyze_records
from research.research_tests.hl_v2_fixture import record_fixture,plan_fixture

ANCHOR=dict(clock_domain_id='unit',mono_ns=0,wall_ms=0)

def quote(ns=900000000,source=800,bid=99.,ask=101.):
    return N(symbol='@1',record_type=K.MARKET_TICKER,payload=TickerData(bid,ask,1.,1.),
        timing=ReceiveTiming(source,ns//1000000,ns,ns))

def trade(ns=1000000000,source=900):
    return N(symbol='@1',record_type=K.MARKET_TRADE,payload=TradeData('sell',99.,1.,'public:1'),
        timing=ReceiveTiming(source,ns//1000000,ns,ns))

def native(events,end=8000000000):return replay_symbol(events,'@1',0,end,[],markout_clock_ns=True)['markouts']
def diagnostic(events,end=8000000000,**kwargs):
    return diagnose_markouts(events,'@1',0,end,clock_anchor=ANCHOR,clock_domain='unit',**kwargs)


class CausalNativeTests(unittest.TestCase):
    def test_delayed_trade_keeps_strict_predecessor_after_more_than_1000_quotes(self):
        events=[quote(1100000000,1000)]+[quote((1101+i)*1000000,1002+i) for i in range(1001)]
        events += [trade(2200000000,1001),quote(3200000000,3100)]
        projected=observed_quote_events(events)
        self.assertEqual(native(projected)[0]['post_fill_bps'],0.)
        self.assertEqual(diagnostic(projected)['rows'][0]['entry']['source_ms'],1000)
        # Legacy venue contract is explicitly preserved, including its old cap.
        self.assertIsNone(replay_symbol(projected,'@1',0,8000000000,[])['markouts'][0]['post_fill_bps'])

    def test_same_source_duplicate_cannot_create_post_horizon_observation(self):
        events=[quote(),trade(),quote(2000000000,800)]
        self.assertIsNone(native(events)[0]['post_fill_bps'])
        report=diagnostic(events)
        self.assertEqual(report['duplicate_quotes_removed'],1)
        self.assertEqual(report['rows'][0]['reason'],'FUTURE_QUOTE_ABSENT')

    def test_duplicate_l2_and_bbo_preserve_first_origin_and_availability(self):
        from research.research_files.hyperliquid_v2_channels import SnapshotPayload
        book=quote();book.record_type=K.MARKET_BOOK
        book.payload=SnapshotPayload((1,),((99.,1.),),((101.,1.),),None)
        result=observed_quote_events([book,quote(950000000,800),trade(),quote(2000000000,1900)])
        report=diagnostic(result)
        self.assertEqual(report['rows'][0]['entry']['received_ns'],900000000)
        self.assertEqual(report['rows'][0]['entry']['origin'],'ACTUAL_FULL_PRECISION_L2_TOUCH')
        self.assertEqual(report['rows'][0]['reason'],'VALID')

    def test_same_receipt_timestamp_tie_uses_recorded_order(self):
        for events,valid in (([quote(1000000000,800),trade(),quote(2000000000,1900)],True),
                             ([trade(),quote(1000000000,800),quote(2000000000,1900)],False)):
            with self.subTest(valid=valid):
                self.assertEqual(native(events)[0]['post_fill_bps'] is not None,valid)
                report=diagnostic(events)
                self.assertEqual(report['rows'][0]['reason']=='VALID',valid)
                if not valid:self.assertEqual(report['rows'][0]['entry_reason'],'PRE_ENTRY_EVENT_UNAVAILABLE_AT_RECEIPT')

    def test_equal_exchange_timestamp_never_becomes_strict_pretrade(self):
        events=[quote(source=900),trade(),quote(2000000000,1900)]
        self.assertIsNone(native(events)[0]['post_fill_bps'])
        self.assertEqual(diagnostic(events)['rows'][0]['entry_reason'],'PRE_ENTRY_TIMESTAMP_AMBIGUOUS')

    def test_receipt_and_source_rollbacks_are_refused_without_sorting(self):
        for events in ([trade(),quote()], [quote(),quote(950000000,799),trade()]):
            with self.subTest(events=events):
                with self.assertRaisesRegex(ValueError,'ROLLBACK'):native(events)
                with self.assertRaisesRegex(ValueError,'ROLLBACK'):diagnostic(events)

    def test_conflicting_same_source_touch_refused_even_with_equal_mid(self):
        events=[quote(),quote(950000000,800,bid=98.,ask=102.),trade()]
        with self.assertRaisesRegex(ValueError,'CONFLICT'):native(events)
        with self.assertRaisesRegex(ValueError,'CONFLICT'):diagnostic(events)

    def test_exact_native_250ms_boundary_and_first_quote_selection(self):
        for excess in (-1,0,1):
            events=[quote(),trade(),quote(2250000000+excess,1900),quote(2300000000,2000)]
            with self.subTest(excess=excess):
                self.assertEqual(native(events)[0]['post_fill_bps'] is not None,excess<=0)
                self.assertEqual(diagnostic(events)['rows'][0]['reason']=='VALID',excess<=0)

    def test_future_append_never_changes_frozen_entry_or_recovers_it_retroactively(self):
        events=[trade(),quote(1001000000,800),quote(2000000000,1900)]
        before=diagnostic(events)['rows'][0]
        after=diagnostic(events+[quote(6000000000,5900)])['rows'][0]
        self.assertIsNone(before['entry']);self.assertIsNone(after['entry'])
        self.assertEqual(before['entry_reason'],after['entry_reason'])
        self.assertIsNone(native(events)[0]['post_fill_bps'])


class CausalDiagnosticTests(unittest.TestCase):
    def test_trade_and_quote_channel_freshness_are_not_conflated(self):
        events=[quote(source=800),trade(source=400),quote(2000000000,1900)]
        result=diagnostic(events,freshness_ms=250,trade_freshness_ms=800)
        self.assertEqual(result['unique_trade_proxies'],1)
        self.assertIsNone(result['rows'][0]['entry'])
        with self.assertRaisesRegex(ValueError,'TRADE_SOURCE'):
            diagnostic(events,freshness_ms=250,trade_freshness_ms=250)

    def test_stale_absent_ambiguous_and_late_available_entries_are_distinct(self):
        cases=[([quote(source=600),trade(),quote(2000000000,1900)],'PRE_ENTRY_QUOTE_STALE'),
            ([trade(),quote(2000000000,1900)],'NO_PRECEDING_QUOTE'),
            ([quote(source=900),trade(),quote(2000000000,1900)],'PRE_ENTRY_TIMESTAMP_AMBIGUOUS'),
            ([trade(),quote(1100000000,800),quote(2000000000,1900)],'PRE_ENTRY_EVENT_UNAVAILABLE_AT_RECEIPT')]
        for events,reason in cases:
            with self.subTest(reason=reason):self.assertEqual(diagnostic(events)['rows'][0]['entry_reason'],reason)

    def test_exclusive_accounting_keeps_both_entry_and_future_obstacles(self):
        events=[quote(source=600),trade(),quote(2300000000,2200)]
        result=diagnostic(events,end=3000000000)
        first,second=result['rows']
        self.assertEqual(first['reason'],'FUTURE_QUOTE_OUTSIDE_250MS')
        self.assertEqual(first['entry_reason'],'PRE_ENTRY_QUOTE_STALE')
        self.assertEqual(second['reason'],'WINDOW_END_CENSORED')
        self.assertEqual(sum(result['counts'].values()),2)
        self.assertEqual(set(result['counts']),set(CAUSES))
        self.assertEqual(result['unique_trade_proxies'],1)

    def test_explicit_clock_domain_and_wall_monotonic_mismatch_refused(self):
        with self.assertRaisesRegex(ValueError,'CLOCK_DOMAIN'):
            diagnose_markouts([trade()],'@1',0,8000000000,clock_anchor=ANCHOR,clock_domain='different')
        malformed=trade();malformed.timing=ReceiveTiming(900,1400,1000000000,1000000000)
        with self.assertRaisesRegex(ValueError,'CLOCK_DOMAINS'):diagnostic([quote(),malformed])

    def test_record_and_wire_provenance_survive_quote_projection(self):
        q=quote();q.source_frame_ordinal=7;q.source_event_ordinal=12
        report=diagnostic(observed_quote_events([q,trade(),quote(2000000000,1900)]),
            frame_provenance={7:dict(record_id='event-9',wire_sha256='a'*64)})
        entry=report['rows'][0]['entry']
        self.assertEqual(entry['normalized_event_ordinal'],12)
        self.assertEqual(entry['capture_record']['record_id'],'event-9')
        self.assertEqual(entry['capture_record']['wire_sha256'],'a'*64)

    def test_repeated_run_is_identical_and_input_is_immutable(self):
        events=[quote(),trade(),quote(2000000000,1900)];before=deepcopy(events)
        a=diagnostic(events);b=diagnostic(events)
        self.assertEqual(encoded(a),encoded(b));self.assertEqual(events,before)
        self.assertEqual(a['sha256'],digest({k:v for k,v in a.items() if k!='sha256'}))

    def test_first_observed_estimator_is_separate_and_does_not_replace_native(self):
        events=[quote(),trade(),quote(2300000000,2200)]
        before=encoded(native(events))
        config=TemporalConfig(profile_id='HL_FIRST_OBSERVED_SOURCE_ENTRY_250MS_V1',estimand='FIRST_OBSERVED_AFTER_HORIZON')
        result=analyze_records(events,config,venue='HL',clock_domain='unit',start_ns=0,end_ns=8000000000,
            source_manifest_sha256='0'*64,paper_config=plan_fixture()['paper_config'])
        self.assertEqual(result['report']['results'][0]['status'],'VALID')
        self.assertEqual(result['report']['results'][0]['estimand'],'FIRST_OBSERVED_AFTER_HORIZON')
        self.assertFalse(result['operational_use']);self.assertFalse(result['legacy_samples_replaced'])
        self.assertEqual(before,encoded(native(events)))


class PreservedCausalAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        cls.plan=plan_fixture();cls.plan['windows']=cls.plan['windows'][:1]
        record_fixture(cls.root,cls.plan);cls.source=code_manifest()

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_verified_capture_reconstructs_without_registry_network_or_paper_and_is_not_a_credential(self):
        before={p.relative_to(self.root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()}
        with ExitStack() as stack:
            for target in ('orchestration.instrument_registry.InstrumentRegistry.__init__',
                'orchestration.hyperliquid_campaign.HyperliquidCampaign.__init__','research.run_hyperliquid_v2.PublicMarketClient.__init__'):
                stack.enter_context(patch(target,side_effect=AssertionError('NO_OPERATIONAL_EFFECTS')))
            report=analyze_preserved_causal(self.root,self.plan,capture_source_manifest=self.source)
        after={p.relative_to(self.root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after);self.assertFalse(report['operational_use']);self.assertEqual(report['selection_authority'],'NONE')
        self.assertEqual(len(report['cells']),8)
        self.assertTrue(all(sum(c['causes'].values())==c['raw_proxy_horizons'] for c in report['cells']))
        from orchestration.hyperliquid_policy import CampaignConfig,resolve_paper_trial
        from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
        r=resolve_paper_trial(HyperliquidSpotInstrument.from_payload(self.plan['instruments'][0]),
            CampaignConfig(**self.plan['paper_config']),report,{},self.plan['created_wall_ms'])
        self.assertEqual(r['status'],'REFUSED')

    def test_historical_analysis_cannot_bypass_native_source_manifest_binding(self):
        other=dict(files={'different.py':'0'*64});other['sha256']=canonical_sha256(other['files'])
        with patch('research.research_files.hyperliquid_v2_evidence.code_manifest',return_value=other):
            with self.assertRaisesRegex(ValueError,'SOURCE'):
                build_window(self.root/self.plan['windows'][0]['id'],self.plan,self.plan['windows'][0])
        with self.assertRaisesRegex(ValueError,'SOURCE'):
            analyze_preserved_causal(self.root,self.plan,capture_source_manifest=other)

    def test_cli_is_reproducible_and_refuses_existing_output(self):
        from research.run_hyperliquid_causal_markouts import main
        plan_path=self.root/'plan.json';plan_path.write_bytes(encoded(self.plan))
        manifest_path=self.root/'sources.json';manifest_path.write_bytes(encoded(self.source))
        args=['--plan',str(plan_path),'--plan-sha256',hashlib.sha256(plan_path.read_bytes()).hexdigest(),
            '--research',str(self.root),'--capture-source-manifest',str(manifest_path)]
        main([*args,'--output',str(self.root/'report_a.json')])
        main([*args,'--output',str(self.root/'report_b.json')])
        self.assertEqual((self.root/'report_a.json').read_bytes(),(self.root/'report_b.json').read_bytes())
        with self.assertRaises(FileExistsError):main([*args,'--output',str(self.root/'report_a.json')])


class Authentic107RegressionTests(unittest.TestCase):
    def test_immutable_public_fixture_reproduces_all_four_native_populations(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/hl_explore02_107_causal_v1.json').read_bytes())
        self.assertEqual(digest(fixture['events']),fixture['events_sha256'])
        self.assertEqual(fixture['capture_database_sha256'],'f5ae79d009ff502f4a5ac6d5d20325a7a0d139587e1e180e22f5a8e1b5763928')
        events=[]
        for row in fixture['events']:
            kind=K(row['kind'])
            payload=(TickerData if kind is K.MARKET_TICKER else TradeData)(**row['payload'])
            events.append(N(symbol='@107',record_type=kind,payload=payload,timing=ReceiveTiming(**row['timing']),
                quote_origin=row['origin'],source_frame_ordinal=row['frame_ordinal'],source_event_ordinal=row['event_ordinal']))
        channel=replay_symbol(events,'@107',fixture['start_ns'],fixture['end_ns'],[],markout_clock_ns=True)
        report=diagnose_markouts(events,'@107',fixture['start_ns'],fixture['end_ns'],clock_anchor=fixture['clock_anchor'],
            clock_domain=fixture['clock_anchor']['clock_domain_id'])
        expected={('BID',1.):(12,7,4,1,0),('BID',5.):(12,6,5,1,0),
            ('ASK',1.):(47,19,21,7,0),('ASK',5.):(47,18,22,6,1)}
        for (side,horizon),counts in expected.items():
            rows=[r for r in report['rows'] if r['side']==side and r['horizon_seconds']==horizon]
            got=(len(rows),*[sum(r['reason']==reason for r in rows) for reason in
                ('VALID','PRE_ENTRY_QUOTE_STALE','FUTURE_QUOTE_OUTSIDE_250MS','WINDOW_END_CENSORED')])
            self.assertEqual(got,counts)
        self.assertEqual(sum(r['post_fill_bps'] is not None for r in channel['markouts']),50)
        self.assertEqual(report['counts']['PRE_ENTRY_QUOTE_STALE'],52)


if __name__=='__main__':unittest.main()
