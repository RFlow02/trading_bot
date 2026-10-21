"""Opt-in native research boundary and immutable legacy comparison."""
import copy,json,tempfile,unittest
from dataclasses import asdict,replace
from pathlib import Path
from types import SimpleNamespace as NS
from common.temporal_config import TemporalConfig,StatisticsConfig,strict_json
from common.temporal_engine import TemporalObservationEngine
from common.research_encoding import encoded,digest
from replay.replay_files.raw_market_models import RawRecordType as K,StreamEventType as S,ReceiveTiming,TickerData,TradeData,StreamEvent
from research.research_files.temporal_adapter import normalized_observations,analyze_records,evaluate_temporal_campaign
from research.research_files.hyperliquid_v2_evidence import build_window
from research.research_files.hyperliquid_v2_plan import validate_plan
from research.research_tests.hl_v2_fixture import plan_fixture,record_fixture
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified,qualification_profile


def record(ns,kind,payload,source=None):
    return NS(symbol='TOKEN',record_type=kind,payload=payload,
        timing=ReceiveTiming(1000+ns//1000000 if source is None else source,1000+ns//1000000,ns,ns,ns+999999))


class NormalizationTests(unittest.TestCase):
    def test_writer_dequeue_is_not_processing_and_source_units_are_exact(self):
        row=record(123456789,K.MARKET_TICKER,TickerData(99.,101.,1.,1.))
        event=next(normalized_observations([row],venue='OTHER',clock_domain='CLOCK'))
        self.assertIsNone(event.processing_ns);self.assertEqual(event.received_ns,123456789)
        self.assertEqual(event.source_ns,1123000000)

    def test_buy_and_sell_are_opposite_maker_proxy_sides(self):
        rows=[record(i,K.MARKET_TRADE,TradeData(side,100.,1.,i)) for i,side in enumerate(('buy','sell'))]
        self.assertEqual([r.side for r in normalized_observations(rows,venue='V',clock_domain='C')],['ASK','BID'])

    def test_missing_trade_identity_rejected(self):
        with self.assertRaises(ValueError):list(normalized_observations([record(0,K.MARKET_TRADE,TradeData('buy',100.,1.))],venue='V',clock_domain='C'))

    def test_gap_and_disconnect_are_preserved(self):
        rows=[record(0,K.STREAM_EVENT,StreamEvent(S.DATA_INVALID_GAP,1000,0)),
              record(1,K.STREAM_EVENT,StreamEvent(S.STREAM_FAILURE,1000,1,'failure')),
              record(2,K.STREAM_EVENT,StreamEvent(S.STREAM_START,1000,2))]
        self.assertEqual([r.kind for r in normalized_observations(rows,venue='V',clock_domain='C')],['GAP','DISCONNECTED','CONNECTED'])

    def test_lifecycle_payload_clock_used_when_record_timing_is_none(self):
        row=NS(symbol='TOKEN',record_type=K.STREAM_EVENT,timing=None,payload=StreamEvent(S.DATA_INVALID_GAP,1000,123))
        self.assertEqual(next(normalized_observations([row],venue='V',clock_domain='C')).received_ns,123)

    def test_strict_json_rejects_duplicate_keys_and_nan(self):
        for raw in ('{"window":1,"window":2}','{"future_max_lag_ns":NaN}'):
            with self.assertRaises(ValueError):strict_json(raw)

    def test_invalid_temporal_config_is_rejected_before_any_public_call(self):
        from unittest.mock import patch
        from research.run_hyperliquid_v2 import prepare
        with patch('research.run_hyperliquid_v2.PublicMarketClient',side_effect=AssertionError('network forbidden')):
            with self.assertRaises(ValueError):prepare('unused',config='unused',windows=[],purpose='EXPLORATORY',temporal_config={'risk':{}})

    def test_perfect_coverage_and_no_missingness_are_valid_nonvacuous_settings(self):
        self.assertEqual(StatisticsConfig(missing_num=0,coverage_num=5).coverage_num,5)

    def test_empty_instrument_window_is_insufficient_evidence_not_clock_mismatch(self):
        plan=plan_fixture();plan['temporal_config']=TemporalConfig().payload()
        temporal=analyze_records([],TemporalConfig(),venue='V',clock_domain=plan['clock_domain_id'],start_ns=1,end_ns=100,
            source_manifest_sha256='a'*64,paper_config=plan['paper_config'],instruments=('TOKEN',))
        row=dict(id=plan['windows'][0]['id'],regime=plan['windows'][0]['regime'],start_ns=1,end_ns=100,
            acquisition_status='COMPLETE',channel={},temporal_evidence=temporal)
        summary=evaluate_temporal_campaign([row],plan)
        self.assertEqual(summary['state'],'INSUFFICIENT_OR_UNQUALIFIED')
        self.assertIn('TEMPORAL_WINDOWS_MISSING_OR_CONFIG_DIFFERENT',summary['reasons'])

    def test_offline_cli_roundtrip_and_never_overwrites(self):
        from research.run_temporal import run
        from research.research_tests.test_temporal_engine import quote,reference,config
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cfg=root/'config.json';inp=root/'input.jsonl';out=root/'output.json'
            cfg.write_bytes(encoded(config().payload()))
            inp.write_text('\n'.join(json.dumps(asdict(x)) for x in [quote(0),reference(100),quote(200)]),encoding='utf-8')
            run(inp,cfg,out,start_ns=0,end_ns=1000)
            self.assertEqual(json.loads(out.read_bytes())['results'][0]['status'],'VALID')
            with self.assertRaises(FileExistsError):run(inp,cfg,out,start_ns=0,end_ns=1000)

    def test_cli_bounds_configuration_and_input_line_before_unbounded_read(self):
        from research.run_temporal import run,read_config
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cfg=root/'config.json';inp=root/'input.jsonl'
            cfg.write_bytes(b' '*(1024*1024+1))
            with self.assertRaisesRegex(ValueError,'CONFIGURATION_BYTE_BUDGET'):read_config(cfg)
            cfg.write_bytes(encoded(TemporalConfig().payload()));inp.write_text('x'*20000,encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'INPUT_LINE_BYTE_BUDGET'):run(inp,cfg,root/'out',start_ns=0,end_ns=1000)


class NativeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        cls.legacy=plan_fixture();cls.plan=copy.deepcopy(cls.legacy)
        cls.plan['temporal_config']=replace(TemporalConfig(),horizons_ns=(500000000,1000000000,5000000000)).payload()
        record_fixture(cls.root/'legacy',cls.legacy);record_fixture(cls.root/'new',cls.plan)
        cls.old_e,cls.old_s=select_verified(cls.root/'legacy',cls.legacy)
        cls.new_e,cls.new_s=select_verified(cls.root/'new',cls.plan)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_native_old_statistics_identical_with_optin_evidence_added(self):
        for coin in self.old_e['shadow']:
            self.assertEqual(self.old_e['shadow'][coin]['dimensions'],self.new_e['shadow'][coin]['dimensions'])
            self.assertEqual(self.old_e['shadow'][coin]['state'],self.new_e['shadow'][coin]['state'])
        for coin,rows in self.new_e['windows'].items():
            for old,new in zip(self.old_e['windows'][coin],rows):
                self.assertEqual(old['channel'],new['channel'])
                self.assertEqual(old['profile'],new['profile'])
                self.assertEqual(new['temporal_evidence']['report']['configuration_sha256'],TemporalConfig.from_payload(self.plan['temporal_config']).sha256)

    def test_new_estimand_never_inherits_legacy_paper_admission(self):
        self.assertTrue(self.old_s['ranking']);self.assertEqual(self.new_s['ranking'],[])
        for row in self.new_s['selection']:
            self.assertEqual(row['reasons'],['TEMPORAL_PROFILE_REQUIRES_SEPARATE_QUALIFICATION'])
            self.assertFalse(row['eligible'])

    def test_new_profile_has_separate_qualification_identity(self):
        self.assertNotIn('temporal_contract',qualification_profile(self.legacy))
        self.assertNotEqual(digest(qualification_profile(self.plan)),digest(qualification_profile(self.legacy)))
        self.assertEqual(self.plan['paper_config'],self.legacy['paper_config'])

    def test_replay_is_byte_identical(self):
        rebuilt=build_window(self.root/'new'/'0',self.plan,self.plan['windows'][0])
        for coin in rebuilt:self.assertEqual(encoded(rebuilt[coin]),encoded(self.new_e['windows'][coin][0]))

    def test_statistics_are_new_family_and_config_cannot_mix(self):
        report=self.new_e['temporal_shadow']['@1']
        for cells in report['side_and_horizon'].values():
            self.assertEqual(set(cells),{'500000000','1000000000','5000000000'})
            for cell in cells.values():self.assertEqual(cell['independence_falsification']['family_size'],6)
        bad=copy.deepcopy(self.new_e['windows']['@1']);bad[0]['temporal_evidence']['report']['results'][0]['estimand']='OTHER'
        with self.assertRaisesRegex(ValueError,'MIXTURE'):evaluate_temporal_campaign(bad,self.plan)

    def test_missing_duplicate_and_overlapping_windows_fail_closed(self):
        rows=self.new_e['windows']['@1']
        self.assertNotEqual(evaluate_temporal_campaign(rows[:1],self.plan)['state'],'CONDITIONAL_RESEARCH_ONLY')
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):evaluate_temporal_campaign([rows[0],rows[0]],self.plan)
        bad=copy.deepcopy(rows);bad[1]['start_ns']=bad[0]['end_ns']
        with self.assertRaisesRegex(ValueError,'OVERLAPPING'):evaluate_temporal_campaign(bad,self.plan)

    def test_unknown_config_field_and_excessive_output_fail_preflight(self):
        for change in ({'risk':{}},{'max_output_bytes':256*1024*1024}):
            bad=copy.deepcopy(self.plan);bad['temporal_config'].update(change)
            with self.assertRaises(ValueError):validate_plan(bad)

    def test_campaign_rejects_duplicate_samples_clock_mix_config_spoof_and_missing_horizon(self):
        for kind in ('duplicate','clock','configuration','horizon','nonfinite'):
            rows=copy.deepcopy(self.new_e['windows']['@1']);report=rows[0]['temporal_evidence']['report']
            if kind=='duplicate':report['results'].append(copy.deepcopy(report['results'][0]))
            elif kind=='clock':rows[1]['temporal_evidence']['report']['clock_domain']='OTHER'
            elif kind=='configuration':report['configuration']['future_max_lag_ns']+=1
            elif kind=='horizon':report['results'].pop(0)
            else:next(r for r in report['results'] if r['status']=='VALID')['post_fill_bps']=float('nan')
            with self.assertRaises(ValueError,msg=kind):evaluate_temporal_campaign(rows,self.plan)


if __name__=='__main__':unittest.main()
