"""Conditional clock arithmetic and unchanged admission through real journals.

All offset witnesses below are synthetic premises, never exchange measurements.
No network, historical repair, Paper session or operational clock-bound consumer.
"""
import asyncio,copy,json,tempfile,unittest
from contextlib import ExitStack
from dataclasses import FrozenInstanceError,replace
from pathlib import Path
from unittest.mock import patch

from common.research_encoding import digest,encoded
from common.source_clock import SourceOffsetBound,SourceClockError,source_age_assessment,source_clock_failures
from market_data.market_files.hyperliquid_public import SerialWorker
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording
from replay.replay_files.raw_market_models import RawRecordType as K
from research import run_hyperliquid_v2 as r
from research.research_files import hyperliquid_clock as c
from research.research_files.hyperliquid_v2_channels import ResearchChannels,channel_expiry
from research.research_files.hyperliquid_causal_markouts import diagnose_markouts
from research.research_tests.hl_v2_fixture import plan_fixture
from research.research_tests.test_hyperliquid_clock import frame,sample
from research.research_tests.test_hyperliquid_checkpoint_startup import StartupCase,Client


def witness(low=0,high=0,**changes):
    values=dict(identity='SYNTHETIC_ASSUMPTION',source_clock='HL:bbo:time',local_domain='test',
        lower_ms=low,upper_ms=high,known_at_ns=10,valid_from_ns=0,valid_until_ns=100000)
    values.update(changes);return SourceOffsetBound(**values)


def assess(source=1000,wall=1000,*,bounds=(),**kw):
    return source_age_assessment(source,wall,1000,8000,source_clock='HL:bbo:time',local_domain='test',bounds=bounds,**kw)


def market_frame(channel,wall=100000,ns=1000000000,*,age=0,tid=1):
    value=frame(sample(ns,wall*c.NS));value['channel']=channel
    raw=dict(coin='@1',time=wall-age)
    if channel=='bbo':raw['bbo']=[dict(px='99',sz='1',n=1),dict(px='101',sz='1',n=1)]
    elif channel=='l2Book':raw['levels']=[[dict(px='99',sz='100',n=1),dict(px='98',sz='100',n=1)],
        [dict(px='101',sz='100',n=1),dict(px='102',sz='100',n=1)]]
    else:raw.update(tid=tid,side='A',px='100',sz='1')
    value['data']=[raw] if channel=='trades' else raw
    return value


class OffsetIntervalTests(unittest.TestCase):
    def test_missing_evidence_never_proves_age_even_for_positive_apparent_age(self):
        for source in (1000,1017,1344,10000000):
            with self.subTest(source=source):
                row=assess(source);self.assertEqual(row['status'],'AMBIGUOUS')
                self.assertEqual(row['reason'],'NO_INDEPENDENT_OFFSET_BOUND')
                self.assertEqual(row['available_ns'],1000);self.assertFalse(row['operational_use'])

    def test_17ms_ahead_has_conditional_age_interval_without_backdating(self):
        row=assess(1017,bounds=(witness(17,20),))
        self.assertEqual(row['source_age_interval_ms'],[0,3]);self.assertEqual(row['status'],'BOUND_SATISFIED')
        self.assertEqual(row['source_ms'],1017);self.assertEqual(row['local_receipt_wall_ms'],1000)
        self.assertEqual(row['available_ns'],1000);self.assertFalse(row['operational_use'])

    def test_344ms_ahead_cannot_be_rescued_by_an_insufficient_bound(self):
        row=assess(1344,bounds=(witness(-250,250),))
        self.assertEqual(row['source_age_interval_ms'],[-594,-94]);self.assertEqual(row['status'],'INVALID')
        row=assess(1344,bounds=(witness(344,350),))
        self.assertEqual(row['source_age_interval_ms'],[0,6]);self.assertEqual(row['status'],'BOUND_SATISFIED')
        self.assertFalse(row['operational_use'])

    def test_exact_freshness_endpoints_and_crossing_intervals(self):
        cases=((1000,0,0,'BOUND_SATISFIED'),(9000,0,0,'BOUND_SATISFIED'),
            (1000,-1,0,'AMBIGUOUS'),(9000,0,1,'AMBIGUOUS'),(9001,0,0,'INVALID'))
        for wall,low,high,status in cases:
            with self.subTest(wall=wall,low=low):
                row=assess(wall=wall,bounds=(witness(low,high),));self.assertEqual(row['status'],status)

    def test_no_optimistic_midpoint_or_symmetric_tolerance(self):
        row=assess(1017,bounds=(witness(-200,200),))
        self.assertEqual(row['status'],'AMBIGUOUS');self.assertEqual(row['source_age_interval_ms'],[-217,183])

    def test_expired_late_not_yet_valid_and_mismatched_witnesses(self):
        cases=((dict(valid_until_ns=999),'CLOCK_BOUND_EXPIRED'),
            (dict(known_at_ns=1001),'CLOCK_BOUND_NOT_KNOWN_AT_RECEIPT'),
            (dict(valid_from_ns=1001),'CLOCK_BOUND_NOT_YET_VALID'),
            (dict(local_domain='other'),'CLOCK_BOUND_DOMAIN_MISMATCH'),
            (dict(source_clock='HL:trades:time'),'CLOCK_BOUND_DOMAIN_MISMATCH'))
        for change,reason in cases:
            with self.subTest(change=change):
                row=assess(bounds=(witness(**change),));self.assertEqual(row['status'],'AMBIGUOUS')
                self.assertEqual(row['reason'],reason);self.assertIsNone(row['source_age_interval_ms'])

    def test_conflicting_measurements_never_select_a_favorable_witness(self):
        for bounds in ((witness(0,10),witness(11,20)),(witness(11,20),witness(0,10))):
            row=assess(bounds=bounds);self.assertEqual(row['reason'],'CONFLICTING_CLOCK_BOUNDS')
            self.assertEqual(row['status'],'AMBIGUOUS')

    def test_consistent_measurements_intersect_conservatively(self):
        row=assess(1017,bounds=(witness(10,30),witness(17,20)))
        self.assertEqual(row['source_age_interval_ms'],[0,3]);self.assertEqual(row['status'],'BOUND_SATISFIED')

    def test_regression_is_invalid_even_with_missing_or_generous_bounds(self):
        for bounds in ((),(witness(-1000,1000),)):
            row=assess(prior_source_ms=1001,bounds=bounds)
            self.assertEqual(row['status'],'INVALID');self.assertEqual(row['reason'],'SOURCE_TIMESTAMP_REGRESSION')

    def test_evidence_is_immutable_typed_and_bounded(self):
        bound=witness()
        with self.assertRaises(FrozenInstanceError):bound.lower_ms=1
        for values in (dict(lower_ms=True),dict(upper_ms=2**63),dict(identity='x'*129),
                dict(lower_ms=1,upper_ms=0),dict(valid_from_ns=100001),dict(known_at_ns=-1)):
            with self.subTest(values=values),self.assertRaises(ValueError):witness(**values)
        for bounds in ([bound]*5,[{}],iter([bound])):
            with self.assertRaises(ValueError):assess(bounds=bounds)
        for values in (dict(source=True),dict(wall=-1)):
            with self.assertRaises(ValueError):assess(**values)


class ChannelClockTests(unittest.TestCase):
    def test_valid_all_channels_preserve_original_source_and_receipt(self):
        state=ResearchChannels(plan_fixture());sent=[]
        for channel in ('bbo','l2Book','trades'):
            value=market_frame(channel,age=5);sent.append(copy.deepcopy(value));state.frame(value)
            event=state.events[-1]
            self.assertEqual(event.timing.exchange_timestamp_ms,99995)
            self.assertEqual(event.timing.local_received_wall_clock_ms,100000)
            self.assertEqual(event.timing.local_received_monotonic_ns,1000000000)
            self.assertEqual(value,sent[-1])
        self.assertEqual(len(state.events),3)

    def test_future_17_344_and_large_ahead_refused_consistently_on_all_channels(self):
        for channel in ('bbo','l2Book','trades'):
            for ahead in (17,344,1000000):
                with self.subTest(channel=channel,ahead=ahead):
                    state=ResearchChannels(plan_fixture());value=market_frame(channel,age=-ahead);original=copy.deepcopy(value)
                    with self.assertRaises(SourceClockError) as caught:state.frame(value)
                    row=caught.exception.diagnostic
                    self.assertEqual(str(caught.exception),'HL_RESEARCH_SOURCE_CLOCK_INVALID')
                    self.assertEqual(row['status'],'AMBIGUOUS');self.assertEqual(row['apparent_age_ms'],-ahead)
                    self.assertFalse(row['source_order_regressed']);self.assertEqual(row['channel'],channel)
                    self.assertEqual(row['clock_observation'],value['clock_observation'])
                    self.assertEqual(value,original);self.assertEqual(state.events,[])

    def test_stale_all_channels_still_refused_without_claiming_measured_clock_offset(self):
        for channel in ('bbo','l2Book','trades'):
            with self.subTest(channel=channel):
                state=ResearchChannels(plan_fixture())
                with self.assertRaises(SourceClockError) as caught:state.frame(market_frame(channel,age=8001))
                self.assertEqual(caught.exception.diagnostic['legacy_veto'],'APPARENT_AGE_EXCEEDS_LIMIT')
                self.assertEqual(caught.exception.diagnostic['status'],'AMBIGUOUS')

    def test_bound_fields_in_plan_or_payload_cannot_enable_admission(self):
        plan=plan_fixture();plan['source_clock_offset_ms']=1000
        for channel in ('bbo','l2Book','trades'):
            state=ResearchChannels(plan);value=market_frame(channel,age=-17)
            value.update(source_clock_status='QUALIFIED',source_clock_offset_ms=17)
            with self.assertRaises(SourceClockError):state.frame(value)
            self.assertEqual(state.events,[])

    def test_source_regression_contracts_are_unchanged_for_all_channels(self):
        for channel in ('bbo','l2Book','trades'):
            with self.subTest(channel=channel):
                state=ResearchChannels(plan_fixture());state.frame(market_frame(channel))
                with self.assertRaises(ValueError):state.frame(market_frame(channel,wall=100001,ns=1001000000,age=2,tid=2))
                self.assertEqual(len(state.events),1)

    def test_duplicate_never_refreshes_quote_book_or_trade_availability(self):
        for channel in ('bbo','l2Book','trades'):
            with self.subTest(channel=channel):
                state=ResearchChannels(plan_fixture());state.frame(market_frame(channel))
                event=state.events[0];state.frame(market_frame(channel,wall=100100,ns=1100000000,age=100))
                self.assertEqual(len(state.events),1);self.assertEqual(state.duplicates,1)
                self.assertEqual(event.timing.local_received_monotonic_ns,1000000000)
                self.assertEqual(channel_expiry(event,8000),9000000000)
                rows=state.checkpoint(9001000000,108001)
                self.assertTrue(all(not any(row['capabilities'].values()) for row in rows))

    def test_wall_and_monotonic_receipt_rollback_remain_independent_vetoes(self):
        for value in (market_frame('bbo',wall=99999,ns=1001000000),market_frame('bbo',wall=100001,ns=999000000)):
            state=ResearchChannels(plan_fixture());state.frame(market_frame('bbo'))
            with self.assertRaisesRegex(ValueError,'RECEIPT_CLOCK_ROLLBACK'):state.frame(value)

    def test_grouped_diagnostics_are_bounded_and_copy_original_brackets(self):
        state=ResearchChannels(plan_fixture());value=market_frame('bbo',age=-17)
        with self.assertRaises(SourceClockError) as caught:state.frame(value)
        rows=source_clock_failures(ExceptionGroup('many',[caught.exception]*100))
        self.assertEqual(len(rows),2);self.assertLess(len(encoded(rows)),4096)
        value['clock_observation']['wall_ns']=1
        self.assertNotEqual(rows[0]['clock_observation']['wall_ns'],1)
        rows[0]['available_ns']=0
        self.assertEqual(caught.exception.diagnostic['available_ns'],1000000000)

    def test_out_of_range_source_keeps_legacy_refusal_and_bounded_diagnostic(self):
        state=ResearchChannels(plan_fixture());value=market_frame('bbo');value['data']['time']=2**100
        with self.assertRaisesRegex(SourceClockError,'HL_RESEARCH_SOURCE_CLOCK_INVALID') as caught:state.frame(value)
        self.assertEqual(caught.exception.diagnostic['reason'],'CLOCK_DIAGNOSTIC_VALUE_OUT_OF_RANGE')
        self.assertLess(len(encoded(caught.exception.diagnostic)),1024)


class SourceClockPipelineTests(unittest.TestCase):
    def refused(self,ahead=17,*,worker=None):
        case=StartupCase();sent=[]
        async def stream(*a,**kw):
            value=frame(case.sim.read(),case.plan['instruments'][0]['coin']);value['data']['time']+=ahead
            sent.append(copy.deepcopy(value));yield value
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ExceptionGroup) as caught:case.run(root,worker=worker,stream=stream)
            rows=source_clock_failures(caught.exception);self.assertEqual(len(rows),1)
            path=root/case.window['id'];header,manifest=recording_info(path,allow_incomplete=True)
            records=list(iter_recording(path,manifest));stored=[p for k,p in records if k=='frame']
            self.assertEqual(manifest['status'],'UNAVAILABLE');self.assertEqual(len(stored),1)
            self.assertFalse(any(k=='seal' for k,_ in records));self.assertTrue(case.owner.sequence.failed)
            self.assertEqual(stored[0]['data'],sent[0]['data'])
            self.assertEqual(stored[0]['source_received_ms'],sent[0]['received_ms'])
            self.assertEqual(stored[0]['clock_observation'],sent[0]['clock_observation'])
            diagnostic=manifest['failure_diagnostics']
            self.assertEqual(diagnostic['source_clock_failures'],rows);self.assertEqual(diagnostic['checkpoint_failures'],[])
            self.assertLessEqual(len(encoded(diagnostic)),8192)
            with self.assertRaises(ValueError):case.replay(root)
            # Receipt metadata alone cannot promote failed Research into a Paper domain.
            from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
            with patch('orchestration.hyperliquid_campaign.HyperliquidCampaign.__init__') as paper_init:
                with self.assertRaises((ValueError,OSError,KeyError)):
                    HyperliquidV2Campaign(root/'paper',{'source_clock_offset_ms':ahead},None,research_root=root,plan=case.plan)
                paper_init.assert_not_called()
            self.assertFalse((root/'paper').exists())
            return rows[0]

    def test_17ms_future_real_runner_and_sqlite_remain_unavailable(self):self.refused(17)
    def test_344ms_future_real_owner_thread_and_sqlite_remain_unavailable(self):self.refused(344,worker=SerialWorker)

    def test_valid_capture_replays_every_checkpoint_and_original_timestamp_exactly(self):
        case=StartupCase();sent=[]
        async def stream(*a,**kw):
            value=frame(case.sim.read(),case.plan['instruments'][0]['coin']);value['data']['time']-=5
            sent.append(copy.deepcopy(value));yield value
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=case.run(root,worker=SerialWorker,stream=stream)
            self.assertEqual(result['status'],'COMPLETE')
            _,m=recording_info(root/case.window['id']);records=list(iter_recording(root/case.window['id'],m))
            replayed=case.replay(root);state=replayed[2]
            checkpoints=[p for k,p in records if k=='checkpoint']
            self.assertEqual(replayed[-1],[p['monotonic_ns'] for p in checkpoints])
            self.assertEqual(records[-1][1]['checkpoint_sha256'],digest(state.checkpoints.summary()))
            self.assertTrue(all(not row['capabilities']['TICKER_READY'] for row in checkpoints[0]['rows']))
            event=state.events[0];self.assertEqual(event.timing.exchange_timestamp_ms,sent[0]['data']['time'])
            self.assertEqual(event.timing.local_received_monotonic_ns,sent[0]['received_ms']*c.NS)

    def test_wall_jump_remains_clock_failure_before_source_assessment(self):
        case=StartupCase()
        async def stream(*a,**kw):
            case.sim.adjustment+=300*c.NS;yield frame(case.sim.read())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ExceptionGroup) as caught:case.run(Path(d),stream=stream)
            self.assertEqual(source_clock_failures(caught.exception),[])
            self.assertTrue(case.owner.sequence.failed)

    def test_source_failure_terminally_refuses_following_windows(self):
        case=StartupCase();case.plan['purpose']='EXPLORATORY';first=case.window
        case.plan['windows']=[first]+[dict(first,id=str(i),start_wall_ms=first['start_wall_ms']+i*100000,
            end_wall_ms=first['end_wall_ms']+i*100000) for i in (1,2)]
        async def stream(*a,**kw):
            value=frame(case.sim.read());value['data']['time']+=17;yield value
        class PublicClient(Client):
            def metadata(self):return case.plan['discovery']['metadata']
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            case.patches(stack,stream=stream)
            run_window=r._window
            async def frozen_owner(root,plan,window,owner,client):
                case.owner=owner;case.original_begin=owner.begin
                with patch.object(owner,'begin',case.begin):return await run_window(root,plan,window,owner,client)
            stack.enter_context(patch.object(r,'_window',frozen_owner))
            stack.enter_context(patch.object(r,'load_plan',return_value=case.plan))
            stack.enter_context(patch.object(r,'PublicMarketClient',PublicClient))
            stack.enter_context(patch.object(r,'evaluate',return_value={}))
            root=Path(d)/'capture';asyncio.run(r.acquire('unused','unused',root))
            result=json.loads((root/'ACQUISITION_END.json').read_bytes())
            self.assertFalse(result['complete']);self.assertIn('SOURCE_CLOCK_INVALID',result['windows'][0]['error'])
            self.assertTrue(all(x['error']=='ValueError:HL_CLOCK_DISCIPLINE_TERMINAL' for x in result['windows'][1:]))
            self.assertTrue(all(not (root/str(i)).exists() for i in (1,2)))


class SourceClockMetricTests(unittest.TestCase):
    def markout(self,*,entry_age=251,future_lag=0):
        state=ResearchChannels(plan_fixture());start=1000000000
        state.frame(market_frame('bbo',wall=100000,ns=start))
        state.frame(market_frame('trades',wall=100000+entry_age,ns=start+entry_age*c.NS))
        for horizon in (1,5):
            wall=100000+entry_age+horizon*1000+future_lag
            state.frame(market_frame('bbo',wall=wall,ns=start+(wall-100000)*c.NS))
        # A diagnostic result is not consumed by the existing metric, even when injected.
        for event in state.events:event.source_clock_assessment=assess(bounds=(witness(),))
        result=diagnose_markouts(state.events,'@1',start,start+8000*c.NS,
            clock_anchor=dict(clock_domain_id='test',wall_ms=100000,mono_ns=start),clock_domain='test')
        return result,state

    def test_conditional_bound_cannot_satisfy_251ms_entry_age(self):
        result,_=self.markout();self.assertEqual(result['counts']['PRE_ENTRY_QUOTE_STALE'],2)
        self.assertTrue(all(row['post_fill_bps'] is None for row in result['rows']))

    def test_conditional_bound_cannot_satisfy_251ms_future_lag(self):
        result,_=self.markout(entry_age=1,future_lag=251)
        self.assertEqual(result['counts']['FUTURE_QUOTE_OUTSIDE_250MS'],2)
        self.assertTrue(all(row['known_at_monotonic_ns'] is None for row in result['rows']))

    def test_bound_never_changes_trade_or_quote_causal_availability(self):
        result,state=self.markout(entry_age=1)
        self.assertEqual(result['counts']['VALID'],2)
        for row in result['rows']:
            self.assertGreaterEqual(row['known_at_monotonic_ns'],row['first_future_quote']['received_ns'])
            self.assertLess(row['entry']['order'],row['trade']['order'])
        self.assertEqual([e.timing.local_received_monotonic_ns for e in state.events],
            [1000000000,1001000000,2001000000,6001000000])

    def test_later_received_quote_cannot_become_an_entry_via_clock_bound(self):
        _,state=self.markout(entry_age=1)
        # Source precedes the trade, but this quote becomes available only later.
        state.events[0].timing=replace(state.events[0].timing,local_received_monotonic_ns=1002000000,
            local_received_wall_clock_ms=100002,recorder_enqueued_monotonic_ns=1002000000)
        events=[state.events[1],state.events[0],*state.events[2:]]
        result=diagnose_markouts(events,'@1',1000000000,9000000000,
            clock_anchor=dict(clock_domain_id='test',wall_ms=100000,mono_ns=1000000000),clock_domain='test')
        self.assertEqual(result['counts']['PRE_ENTRY_EVENT_UNAVAILABLE_AT_RECEIPT'],2)
        self.assertTrue(all(row['entry'] is None for row in result['rows']))

    def test_injected_bound_cannot_repair_stale_trade_in_metric(self):
        _,state=self.markout(entry_age=1)
        trade=state.events[1];trade.timing=replace(trade.timing,exchange_timestamp_ms=trade.timing.exchange_timestamp_ms-8001)
        with self.assertRaisesRegex(ValueError,'TRADE_SOURCE_DOMAIN_OR_FRESHNESS'):
            diagnose_markouts(state.events,'@1',1000000000,9000000000,
                clock_anchor=dict(clock_domain_id='test',wall_ms=100000,mono_ns=1000000000),clock_domain='test')

    def test_injected_bound_cannot_promote_future_source_quote_in_metric(self):
        _,state=self.markout(entry_age=1)
        quote=state.events[0];quote.timing=replace(quote.timing,exchange_timestamp_ms=quote.timing.exchange_timestamp_ms+17)
        result=diagnose_markouts(state.events,'@1',1000000000,9000000000,
            clock_anchor=dict(clock_domain_id='test',wall_ms=100000,mono_ns=1000000000),clock_domain='test')
        self.assertEqual(result['counts']['NO_PRECEDING_QUOTE'],2)


if __name__=='__main__':unittest.main()
