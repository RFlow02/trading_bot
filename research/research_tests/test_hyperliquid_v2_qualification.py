"""Qualification diagnostics and collection boundary regressions; entirely offline."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from research.research_tests.hl_v2_fixture import plan_fixture


class QualificationTests(unittest.TestCase):
    def test_paper_header_preserves_frozen_observation_universe(self):
        from orchestration.hyperliquid_campaign import HyperliquidCampaign
        from orchestration.orchestration_tests.hyperliquid_fixture import header
        h=header();h['universe_policy']['max_candidates']=100;h['observation_coins']=['@1']
        with tempfile.TemporaryDirectory() as d:
            campaign=HyperliquidCampaign(Path(d),h,object())
            try:self.assertEqual(set(campaign.instruments),{'@1'})
            finally:campaign.close_resources()
        h['observation_coins']=['@999999']
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):HyperliquidCampaign(Path(d),h,object())

    def test_v2_paper_forwards_frozen_coins_instead_of_new_volume_cohort(self):
        import asyncio
        from unittest.mock import AsyncMock
        from research import run_hyperliquid_v2 as runner
        plan=plan_fixture();plan['purpose']='VALIDATION'
        with patch.object(runner,'load_plan',return_value=plan),patch.object(runner,'select_verified',return_value=({},dict(ranking=['@1']))),patch('research.run_hyperliquid_paper.run_public',new_callable=AsyncMock) as run:
            asyncio.run(runner.run_paper('unused','unused','unused','unused',180))
            self.assertEqual(run.call_args.kwargs['header_extra'].get('observation_coins'),[i['coin'] for i in plan['instruments']])

    def test_warmup_follows_long_idle_and_still_precedes_fixed_window(self):
        import asyncio
        from research import run_hyperliquid_v2 as runner
        plan=plan_fixture();window=plan['windows'][0];start=3600000000000
        now=[1000000000];observed=[]
        async def advance(seconds):now[0]+=round(seconds*1000000000)
        class Observed(Exception):pass
        class Client:
            def closed_candles(self,*args):observed.append(now[0]);raise Observed()
        anchor=dict(clock_domain_id=plan['clock_domain_id'],mono_ns=start,wall_ms=window['start_wall_ms'])
        with patch.object(runner.time,'monotonic_ns',side_effect=lambda:now[0]),patch.object(runner.asyncio,'sleep',side_effect=advance):
            with self.assertRaises(Observed):asyncio.run(runner._window(Path('unused'),plan,window,anchor,Client()))
        self.assertEqual(observed,[start-120000000000])

    def test_in_window_transport_frame_cannot_disappear_after_deadline(self):
        from research import run_hyperliquid_v2 as runner
        payload=dict(received_ms=9,received_wall_ms=1009)
        with self.assertRaisesRegex(ValueError,'IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE'):
            runner.frame_for_window(payload,11000000,1011,10000000)

    def test_after_window_transport_is_countable_outside_population(self):
        from research.run_hyperliquid_v2 import frame_for_window
        self.assertIsNone(frame_for_window(dict(received_ms=11,received_wall_ms=1011),12000000,1012,10000000))
        value=frame_for_window(dict(received_ms=9,received_wall_ms=1009),10000000,1010,10000000)
        self.assertEqual(value['source_received_ms'],9);self.assertEqual(value['received_ms'],10)

    def test_explicit_universe_is_frozen_metadata_identity_and_not_top_volume_only(self):
        from research.run_hyperliquid_v2 import prepare
        plan=plan_fixture()
        class Client:
            def __init__(self):self.client=type('Log',(),dict(log=[]))()
            def metadata(self):return plan['discovery']['metadata']
        with tempfile.TemporaryDirectory() as d,patch('research.run_hyperliquid_v2.PublicMarketClient',Client),patch('research.run_hyperliquid_v2.time.time_ns',return_value=(plan['created_wall_ms'])*1000000):
            root=Path(d);cfg=root/'config.json';cfg.write_text(json.dumps(plan['paper_config']))
            result=prepare(root/'design',config=cfg,windows=plan['windows'],purpose='EXPLORATORY',coins=['@1'],limits=dict(max_mib=16))
            frozen=json.loads((root/'design/plan.json').read_bytes())
            self.assertEqual(result['candidates'],['@1']);self.assertEqual(frozen['research_limits']['max_mib'],16)
            self.assertEqual(frozen['instruments'],[i for i in plan['instruments'] if i['coin']=='@1'])
            for coins in (['@1','@1'],['@999999']):
                with self.assertRaisesRegex(ValueError,'metadata-admitted'):
                    prepare(root/str(len(list(root.iterdir()))),config=cfg,windows=plan['windows'],purpose='EXPLORATORY',coins=coins)

    def test_depth_metric_preserves_original_strict_outer_witness_and_units(self):
        from research.run_hyperliquid_v2_diagnostics import depth_observation
        from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
        instrument=HyperliquidSpotInstrument.from_payload(plan_fixture()['instruments'][0])
        raw=dict(coin=instrument.coin,time=1000,levels=[
            [dict(px='100',sz='1',n=1),dict(px='99.9',sz='1',n=1)],
            [dict(px='101',sz='1',n=1),dict(px='101.101',sz='1',n=1)]])
        row=depth_observation(raw,instrument,10.)
        self.assertAlmostEqual(row['bid_extent_bps'],10.);self.assertFalse(row['full_band_covered'])
        raw['levels'][0][1]['px']='99.89';raw['levels'][1][1]['px']='101.112'
        row=depth_observation(raw,instrument,10.)
        self.assertTrue(row['full_band_covered']);self.assertEqual(row['observed_bid_band_notional'],100.)
        self.assertEqual(row['bid_levels'],2)

    def test_coverage_clips_source_age_and_never_counts_unobserved_tail(self):
        from research.run_hyperliquid_v2_diagnostics import causal_durations
        from research.research_files.hyperliquid_v2_plan import ResearchLimits
        raw=dict(source_ms=5000,received_wall_ms=10000,received_ns=1000000000,payload=dict(depth=[1.,1.]))
        rows=[dict(monotonic_ns=1000000000,raw={k:copy.deepcopy(raw) for k in ('book','ticker','trade')}),
              dict(monotonic_ns=6000000000,raw={k:copy.deepcopy(raw) for k in ('book','ticker','trade')})]
        result=causal_durations(rows,100000000000,ResearchLimits())
        self.assertEqual(result['all_three_ready_ns'],3000000000)
        self.assertEqual(result['observed_interval_ns'],5000000000)

    def test_distribution_empty_and_sparse_correlation_stay_unknown(self):
        from research.run_hyperliquid_v2_diagnostics import distribution,correlation
        self.assertIsNone(distribution([])['p95']);self.assertEqual(distribution([1,2,3])['p95'],3)
        self.assertIsNone(correlation([(1,2)]));self.assertIsNone(correlation([(1,1)]*5))

    def test_missing_capture_retained_and_not_qualified(self):
        from research.run_hyperliquid_v2_diagnostics import diagnose
        with tempfile.TemporaryDirectory() as d:result=diagnose(d,plan_fixture())
        self.assertEqual(len(result['windows']),3);self.assertFalse(result['operational_use'])
        self.assertTrue(all(w['errors'] and w['recording_status']=='MISSING' for w in result['windows']))

    def test_crashed_unsealed_prefix_never_promotes(self):
        from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info
        from research.research_files.hyperliquid_v2_evidence import build_campaign
        plan=plan_fixture()
        with tempfile.TemporaryDirectory() as d:
            cap=HyperliquidRecording(Path(d)/'0',header=dict(schema='INTERRUPTED_TEST'))
            cap.append('frame',dict(channel='gap',data=dict(reason='INTERRUPTED_TEST')))
            cap.journal.close()  # simulated abrupt end: OPEN manifest, no close/seal
            with self.assertRaisesRegex(ValueError,'incomplete'):recording_info(Path(d)/'0')
            evidence=build_campaign(d,plan)
            self.assertEqual(len(evidence['failures']),3)
            self.assertTrue(all(s['state']=='DATA_INVALID' for s in evidence['shadow'].values()))


if __name__=='__main__':unittest.main()
