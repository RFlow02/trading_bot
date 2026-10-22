"""Versioned raw completeness is independent of qualified source-clock estimates.

Only synthetic streams, actual acquisition/replay and temporary SQLite journals.
Historical plans retain their strict contract and are never repaired or promoted.
"""
import asyncio,copy,hashlib,json,tempfile,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from common.research_encoding import digest,encoded
from common.source_clock import (source_contract,STRICT_SOURCE_TIME,RECEIPT_CAUSAL_CAPTURE,
    SourceClockError,SourceTimeQualificationError)
from market_data.market_files.hyperliquid_public import SerialWorker
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import code_manifest,_replay_window,build_window
from research.research_files.hyperliquid_v2_plan import validate_plan
from research.research_tests.hl_v2_fixture import plan_fixture
from research.research_tests.test_hyperliquid_clock import plan_v2
from research.research_tests.test_hyperliquid_source_clock import market_frame
from research.research_tests.test_hyperliquid_checkpoint_startup import StartupCase,Client


def receipt_plan():
    plan=plan_v2();plan['source_time_contract']=RECEIPT_CAUSAL_CAPTURE;return plan


class ReceiptContractTests(unittest.TestCase):
    def test_missing_contract_retains_historical_strict_rejection(self):
        self.assertEqual(source_contract(plan_v2()),STRICT_SOURCE_TIME)
        for channel in ('bbo','l2Book','trades'):
            with self.subTest(channel=channel):
                with self.assertRaises(SourceClockError):ResearchChannels(plan_v2()).frame(market_frame(channel,age=-17))

    def test_explicit_strict_contract_keeps_exact_legacy_profile(self):
        from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
        plan=plan_v2();other=copy.deepcopy(plan);other['source_time_contract']=STRICT_SOURCE_TIME
        validate_plan(other);self.assertEqual(qualification_profile(plan),qualification_profile(other))

    def test_receipt_contract_requires_modern_preregistered_clock_plan(self):
        plan=receipt_plan();validate_plan(plan)
        old=plan_fixture();old['source_time_contract']=RECEIPT_CAUSAL_CAPTURE
        with self.assertRaisesRegex(ValueError,'REQUIRES_CLOCK_PLAN_V2'):validate_plan(old)

    def test_unknown_contracts_never_fall_back_to_a_more_permissive_mode(self):
        for mode in (None,True,'',{},'RECEIPT_CAUSAL_CAPTURE_SOURCE_VETO_V2'):
            plan=plan_v2();plan['source_time_contract']=mode
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'CONTRACT_UNKNOWN'):validate_plan(plan)

    def test_new_preparation_defaults_to_frozen_receipt_contract_without_public_io(self):
        plan=plan_v2()
        class MetadataClient:
            client=type('Log',(),dict(log=[]))()
            def metadata(self):return plan['discovery']['metadata']
        with tempfile.TemporaryDirectory() as d,patch.object(r,'PublicMarketClient',MetadataClient),patch.object(r.time,'time_ns',return_value=plan['created_wall_ms']*c.NS):
            root=Path(d);cfg=root/'config.json';cfg.write_bytes(encoded(plan['paper_config']))
            result=r.prepare(root/'design',config=cfg,windows=plan['windows'],purpose='EXPLORATORY',coins=['@1'])
            stored=json.loads(Path(result['plan']).read_bytes());registration=json.loads((root/'design/PREREGISTRATION.json').read_bytes())
            self.assertEqual(stored['source_time_contract'],RECEIPT_CAUSAL_CAPTURE)
            self.assertEqual(registration['canonical_plan_sha256'],digest(stored))
            self.assertFalse((root/'design/capture').exists())

    def test_new_contract_cannot_reuse_legacy_paper_profile(self):
        from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
        from orchestration.hyperliquid_qualification import plan_profile_status
        old=plan_v2();plan=receipt_plan();old_profile=qualification_profile(old)
        self.assertNotEqual(digest(old_profile),digest(qualification_profile(plan)))
        self.assertEqual(plan_profile_status(plan,dict(v2_profile_sha256=digest(old_profile)))['status'],'REFUSED')


class ReceiptChannelTests(unittest.TestCase):
    def test_17_344_and_large_future_sources_preserved_without_capture_failure(self):
        for channel in ('bbo','l2Book','trades'):
            for ahead in (17,344,1000000):
                with self.subTest(channel=channel,ahead=ahead):
                    state=ResearchChannels(receipt_plan());value=market_frame(channel,age=-ahead);original=copy.deepcopy(value)
                    state.frame(value);self.assertEqual(value,original)
                    self.assertEqual(state.event_count,0);self.assertEqual(state.excluded,1)
                    row=state.source_time_summary();self.assertEqual(row['status'],'REFUSED')
                    self.assertEqual(row['first_exclusion']['apparent_age_ms'],-ahead)
                    with self.assertRaises(SourceTimeQualificationError):_ = state.events

    def test_stale_sources_are_raw_observations_never_freshness_qualifications(self):
        for channel in ('bbo','l2Book','trades'):
            state=ResearchChannels(receipt_plan());state.frame(market_frame(channel,age=8001))
            self.assertEqual(state.source_time_summary()['by_channel'][0]['stale_apparent_age'],1)
            self.assertEqual(state.latest,{})

    def test_bad_source_invalidates_previous_ready_channel_without_bridging(self):
        for channel,name in (('bbo','TICKER_READY'),('l2Book','BOOK_READY'),('trades','TRADE_READY')):
            state=ResearchChannels(receipt_plan());state.frame(market_frame(channel))
            rows=state.checkpoint(1000000000,100000)
            self.assertTrue(next(x for x in rows if x['symbol']=='@1')['capabilities'][name])
            state.frame(market_frame(channel,wall=100001,ns=1001000000,age=-17,tid=2))
            rows=state.checkpoint(1001000000,100001)
            self.assertFalse(any(x['capabilities'][name] for x in rows))

    def test_later_good_data_does_not_remove_whole_window_missingness_veto(self):
        state=ResearchChannels(receipt_plan());state.frame(market_frame('bbo',age=-17))
        state.frame(market_frame('bbo',wall=100020,ns=1020000000))
        self.assertEqual(state.event_count,1);self.assertEqual(state.excluded,1)
        with self.assertRaises(SourceTimeQualificationError):_ = state.events

    def test_duplicate_does_not_requalify_an_uncertain_event_when_wall_catches_up(self):
        for channel in ('bbo','l2Book','trades'):
            state=ResearchChannels(receipt_plan());state.frame(market_frame(channel,age=-17))
            state.frame(market_frame(channel,wall=100020,ns=1020000000,age=3))
            self.assertEqual(state.excluded,1);self.assertEqual(state.duplicates,1);self.assertEqual(state.latest,{})
            with self.assertRaises(SourceTimeQualificationError):_ = state.events

    def test_source_regression_after_uncertain_frame_still_terminates_all_channels(self):
        for channel in ('bbo','l2Book','trades'):
            with self.subTest(channel=channel):
                state=ResearchChannels(receipt_plan());state.frame(market_frame(channel,age=-17))
                with self.assertRaises(ValueError):state.frame(market_frame(channel,wall=100001,ns=1001000000,tid=2))

    def test_conflicting_same_source_data_remains_terminal(self):
        for channel in ('bbo','l2Book','trades'):
            state=ResearchChannels(receipt_plan());value=market_frame(channel,age=-17);state.frame(value)
            other=copy.deepcopy(value)
            if channel=='bbo':other['data']['bbo'][0]['sz']='2'
            elif channel=='l2Book':other['data']['levels'][0][0]['sz']='200'
            else:other['data'][0]['sz']='2'
            with self.subTest(channel=channel),self.assertRaises(ValueError):state.frame(other)

    def test_uncertain_observations_still_consume_the_frozen_event_budget(self):
        plan=receipt_plan();plan['research_limits']['max_events']=1;state=ResearchChannels(plan)
        state.frame(market_frame('bbo',age=-17))
        with self.assertRaisesRegex(ValueError,'EVENT_BUDGET'):state.frame(market_frame('l2Book',age=-17))

    def test_summary_memory_is_bounded_independently_of_uncertain_frame_count(self):
        state=ResearchChannels(receipt_plan())
        for i in range(1000):state.frame(market_frame('bbo',wall=100000+i,ns=1000000000+i*c.NS,age=-17))
        summary=state.source_time_summary();self.assertEqual(summary['excluded_events'],1000)
        self.assertEqual(len(summary['by_channel']),1);self.assertLess(len(encoded(summary)),1600)
        self.assertEqual(summary['first_exclusion']['frame_ordinal'],1);self.assertEqual(summary['last_exclusion']['frame_ordinal'],1000)

    def test_malformed_source_and_real_local_clock_faults_remain_terminal(self):
        state=ResearchChannels(receipt_plan());value=market_frame('bbo');value['data']['time']=2**100
        with self.assertRaisesRegex(ValueError,'SOURCE_TIME_RANGE'):state.frame(value)
        for value in (market_frame('bbo',wall=99999,ns=1001000000),market_frame('bbo',wall=100001,ns=999000000)):
            state=ResearchChannels(receipt_plan());state.frame(market_frame('bbo'))
            with self.assertRaisesRegex(ValueError,'RECEIPT_CLOCK_ROLLBACK'):state.frame(value)


class ReceiptPipelineTests(unittest.TestCase):
    def complete(self,ahead=17,*,worker=None,channels=('bbo',),check=None):
        case=StartupCase();case.plan['source_time_contract']=RECEIPT_CAUSAL_CAPTURE;sent=[]
        async def stream(*a,**kw):
            for channel in channels:
                ns,wall=c.point(case.sim.read());value=market_frame(channel,wall,ns,age=-ahead)
                sent.append(copy.deepcopy(value));yield value
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=case.run(root,worker=worker,stream=stream)
            path=root/case.window['id'];h,m=recording_info(path);records=list(iter_recording(path,m));replay=case.replay(root)
            state=replay[2];quality=state.source_time_summary()
            self.assertEqual(result['status'],'COMPLETE');self.assertEqual(m['status'],'COMPLETE')
            self.assertFalse(case.owner.sequence.failed);self.assertEqual(h['source_time_contract'],RECEIPT_CAUSAL_CAPTURE)
            self.assertEqual(result['source_time_qualification'],quality)
            self.assertEqual(records[-1][1]['source_time_qualification'],quality)
            self.assertEqual(records[-1][1]['checkpoint_sha256'],digest(state.checkpoints.summary()))
            self.assertEqual(replay[-1],[v['monotonic_ns'] for k,v in records if k=='checkpoint'])
            raw=[v for k,v in records if k=='frame'];self.assertEqual(len(raw),len(sent))
            for stored,original in zip(raw,sent):
                self.assertEqual(stored['data'],original['data'])
                self.assertEqual(stored['source_received_ms'],original['received_ms'])
                self.assertEqual(stored['source_received_wall_ms'],original['received_wall_ms'])
                self.assertEqual(stored['clock_observation'],original['clock_observation'])
            if ahead>0:
                self.assertEqual(quality['excluded_events'],len(channels))
                with self.assertRaises(SourceTimeQualificationError):build_window(path,case.plan,case.window)
            else:self.assertEqual(quality['excluded_events'],0)
            if check:check(root,case,h,m,records,state)

    def test_actual_runner_retains_17ms_future_frame_then_exact_replay(self):self.complete(17)
    def test_real_owner_thread_sqlite_retains_344ms_future_all_channels(self):self.complete(344,worker=SerialWorker,channels=('bbo','l2Book','trades'))
    def test_large_future_values_are_retained_without_becoming_qualified(self):self.complete(1000000)
    def test_good_source_data_still_has_exact_native_checkpoints(self):self.complete(-5,worker=SerialWorker)

    def test_native_metric_and_shadow_entrypoints_cannot_read_filtered_event_population(self):
        def check(root,case,h,m,records,state):
            from research.research_files.hyperliquid_temporal_shadow import analyze_preserved
            from research.research_files.hyperliquid_causal_analysis import analyze_preserved_causal
            from common.temporal_config import TemporalConfig
            with self.assertRaises(SourceTimeQualificationError):analyze_preserved_causal(root,case.plan,capture_source_manifest=code_manifest())
            temporal=analyze_preserved(root,case.plan,TemporalConfig().payload(),capture_source_manifest=code_manifest())
            self.assertTrue(temporal['failures']);self.assertFalse(temporal['operational_use'])
            self.assertTrue(all(w['acquisition_status']=='FAILED' for rows in temporal['windows'].values() for w in rows))
        self.complete(check=check)

    def test_source_veto_appears_in_real_selection_and_cannot_rank(self):
        def check(root,case,h,m,records,state):
            from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
            evidence,selection=select_verified(root,case.plan)
            self.assertEqual(selection['ranking'],[])
            self.assertEqual(evidence['failures'][0]['raw_capture_status'],'COMPLETE')
            self.assertEqual(evidence['failures'][0]['source_time_qualification']['status'],'REFUSED')
            row=evidence['windows']['@1'][0]
            self.assertEqual(row['recording_sha256'],m['database_sha256']);self.assertEqual(row['acquisition_status'],'COMPLETE')
            self.assertTrue(all(x['data_status']=='UNAVAILABLE' for rows in evidence['windows'].values() for x in rows))
        self.complete(check=check)

    def test_source_qualification_seal_tampering_is_refused_on_real_journals(self):
        def check(root,case,h,m,records,state):
            for i,mutation in enumerate(('remove','count','status','time')):
                copied=copy.deepcopy(records);seal=copied[-1][1]
                if mutation=='remove':seal.pop('source_time_qualification')
                elif mutation=='count':seal['source_time_qualification']['excluded_events']=0
                elif mutation=='status':seal['source_time_qualification']['status']='LEGACY_SOURCE_GATES_SATISFIED'
                else:seal['source_time_qualification']['first_exclusion']['source_ms']-=17
                path=root/('tamper'+str(i));cap=HyperliquidRecording(path,header=h)
                try:
                    for k,v in copied:cap.append(k,v)
                finally:cap.close()
                with self.assertRaisesRegex(ValueError,'SEAL_OR_COUNTS_DIFFERS'):
                    _replay_window(path,case.plan,case.window,capture_source_manifest=code_manifest())
        self.complete(check=check)

    def test_missing_or_changed_header_contract_cannot_downgrade_qualification(self):
        def check(root,case,h,m,records,state):
            for mode in (None,STRICT_SOURCE_TIME,'unknown'):
                header=copy.deepcopy(h)
                if mode is None:header.pop('source_time_contract')
                else:header['source_time_contract']=mode
                with self.assertRaisesRegex(ValueError,'HEADER_CONTRACT_DIFFERS'):c.verify_header(case.plan,case.window,header)
            legacy=copy.deepcopy(case.plan);legacy.pop('source_time_contract')
            with self.assertRaises(ValueError):_replay_window(root/case.window['id'],legacy,case.window,capture_source_manifest=code_manifest())
        self.complete(check=check)

    def test_uncertain_event_never_creates_ready_checkpoint_capabilities(self):
        def check(root,case,h,m,records,state):
            for kind,row in records:
                if kind=='checkpoint':self.assertTrue(all(not any(p['capabilities'].values()) for p in row['rows']))
        self.complete(channels=('bbo','l2Book','trades'),check=check)

    def test_bad_real_clock_and_checkpoint_deadline_still_fail_whole_capture(self):
        for kind in ('wall_jump','checkpoint'):
            case=StartupCase();case.plan['source_time_contract']=RECEIPT_CAUSAL_CAPTURE
            async def stream(*a,**kw):
                case.sim.adjustment+=300*c.NS
                ns,wall=c.point(case.sim.read());yield market_frame('bbo',wall,ns,age=-17)
            if kind=='checkpoint':case.first_delay_ms=1001
            with tempfile.TemporaryDirectory() as d:
                root=Path(d)
                with self.assertRaises(ExceptionGroup):case.run(root,stream=stream if kind=='wall_jump' else None)
                self.assertEqual(recording_info(root/case.window['id'],allow_incomplete=True)[1]['status'],'UNAVAILABLE')
                self.assertTrue(case.owner.sequence.failed)

    def test_incomplete_recording_remains_refused_under_new_contract(self):
        def check(root,case,h,m,records,state):
            path=root/'incomplete';cap=HyperliquidRecording(path,header=h)
            try:cap.append(*records[0])
            finally:cap.close(False,'injected incomplete capture')
            with self.assertRaises(ValueError):_replay_window(path,case.plan,case.window,capture_source_manifest=code_manifest())
        self.complete(check=check)

    def campaign(self,uncertain_windows):
        case=StartupCase();case.plan.update(source_time_contract=RECEIPT_CAUSAL_CAPTURE,purpose='EXPLORATORY');first=case.window
        case.plan['windows']=[first]+[dict(first,id=str(i),start_wall_ms=first['start_wall_ms']+i*100000,
            end_wall_ms=first['end_wall_ms']+i*100000) for i in (1,2)]
        called=[]
        async def stream(*a,**kw):
            index=len(called);called.append(index)
            ns,wall=c.point(case.sim.read());value=market_frame('bbo',wall,ns,age=-17 if index in uncertain_windows else 0)
            value['wire_text']=json.dumps(dict(channel=value['channel'],data=value['data']))
            value['wire_sha256']=hashlib.sha256(value['wire_text'].encode()).hexdigest();yield value
        class MetadataClient(Client):
            def metadata(self):return case.plan['discovery']['metadata']
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            case.patches(stack,stream=stream);run_window=r._window
            async def frozen_owner(root,plan,window,owner,client):
                case.owner=owner;case.original_begin=owner.begin
                with patch.object(owner,'begin',case.begin):return await run_window(root,plan,window,owner,client)
            stack.enter_context(patch.object(r,'_window',frozen_owner));stack.enter_context(patch.object(r,'load_plan',return_value=case.plan))
            stack.enter_context(patch.object(r,'PublicMarketClient',MetadataClient))
            root=Path(d)/'capture';result=asyncio.run(r.acquire('unused','unused',root))
            end=json.loads((root/'ACQUISITION_END.json').read_bytes());self.assertTrue(end['complete'])
            self.assertEqual([row['source_time_qualification']['status']=='REFUSED' for row in end['windows']],
                [i in uncertain_windows for i in range(3)])
            self.assertEqual(result['selection']['ranking'],[])
            for w in case.plan['windows']:self.assertEqual(recording_info(root/w['id'])[1]['status'],'COMPLETE')
            self.assertEqual(len(result['evidence']['failures']),len(uncertain_windows),result['evidence']['failures'])
            self.assertTrue(all('SOURCE_TIME_WINDOW_UNQUALIFIED' in x['error'] for x in result['evidence']['failures']))

    def test_new_mode_captures_following_windows_instead_of_false_clock_terminal(self):self.campaign({0,1,2})
    def test_first_uncertain_window_does_not_break_verified_later_clock_bridges(self):self.campaign({0})
    def test_middle_uncertain_window_preserves_first_and_final_clock_bridges(self):self.campaign({1})

    def test_end_barrier_remains_independent_of_feed_shutdown_with_uncertain_source(self):
        from research.research_tests.test_hyperliquid_end_barrier import LifecycleCase
        case=LifecycleCase(shutdown=400,writer=400);case.plan['source_time_contract']=RECEIPT_CAUSAL_CAPTURE
        original=case.stream()
        async def stream(*a,**kw):
            ns,wall=c.point(case.sim.read());yield market_frame('bbo',wall,ns,age=-17)
            async for value in original(*a,**kw):yield value
        with tempfile.TemporaryDirectory() as d,patch.object(case,'stream',return_value=stream):
            root=Path(d);result=case.run(root);state=case.replay(root)[2]
            self.assertEqual(result['status'],'COMPLETE');self.assertEqual(state.excluded,1)
            self.assertEqual(result['resources']['lifecycle']['monotonic_lateness_ns'],0)
            self.assertEqual(result['resources']['lifecycle_durations']['feed_shutdown_ns'],400*c.NS)

    def test_run_paper_refuses_new_profile_before_research_or_network(self):
        from unittest.mock import AsyncMock
        with patch.object(r,'load_plan',return_value=receipt_plan()),patch.object(r,'select_verified') as select,patch('research.run_hyperliquid_paper.run_public',new_callable=AsyncMock) as public:
            with self.assertRaisesRegex(ValueError,'REQUIRES_SEPARATE_PAPER_QUALIFICATION'):
                asyncio.run(r.run_paper('unused','unused','unused','unused',180))
            select.assert_not_called();public.assert_not_called()

    def test_receipt_profile_refuses_paper_before_any_resource_or_selection(self):
        from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
        with tempfile.TemporaryDirectory() as d,patch('orchestration.hyperliquid_campaign.HyperliquidCampaign.__init__') as paper:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,'REQUIRES_SEPARATE_PAPER_QUALIFICATION'):
                HyperliquidV2Campaign(root/'paper',{},None,research_root=root,plan=receipt_plan())
            paper.assert_not_called();self.assertFalse((root/'paper').exists())


if __name__=='__main__':unittest.main()
