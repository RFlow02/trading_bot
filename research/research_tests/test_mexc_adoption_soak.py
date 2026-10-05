import asyncio
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from market_data.market_files.book_integrity import BookValidity, FaultKind
from market_data.market_tests.test_mexc_scoped_recovery import OfflineManagedMexc
from market_data.market_tests.test_book_adoption import A,B,snapshot,delta,active
from replay.replay_files.validated_market_models import BookRecordSettings
from research.mexc_adoption_probe import AdoptionProbe,FORMAT,source_provenance
from research.run_mexc_book_adoption_soak import SoakConfig,parse_config,run_soak,output_paths
from research.analyze_mexc_book_adoption_soak import analyze,main as analyze_main


class OfflineProbedMexc(OfflineManagedMexc):
    def __init__(self,supervisor,probe):super().__init__(supervisor);self.probe=probe
    def handle_delta(self,book,change):
        started=time.monotonic_ns();before=book.get('nonce');result=super().handle_delta(book,change)
        if before!=book.get('nonce'):self.probe.observe_delta(self,book,change,started)
        self.probe.callback_ms.append((time.monotonic_ns()-started)/1e6);self.probe.callback_count+=1
        return result
    async def fetch_order_book(self,symbol,limit=None,params=None):
        if self.book_supervisor.books[symbol].state is BookValidity.ACTIVE:
            self.fetches.append((symbol,limit));return snapshot(self.orderbooks[symbol]['nonce'])
        return await super().fetch_order_book(symbol,limit,params)


def mock_summary():
    config=dict(symbols=[A,B],duration_seconds=900,book_policy='SYMBOL_INVALIDATE_RESEED',transport_policy='FAIL_STOP',
        fault_times_seconds=[300],fault_symbol=A)
    fault=dict(fault_id=1,kind='book_gap',pre_active=True,completed=True,recovered=True,synthetic=True,
        affected_symbols=[A],invalidated_symbols=[A],invalidation_channels={A:['depth']},old_lineages={A:1,B:1},
        new_lineages={A:2,B:1},old_transport_generation=1,new_transport_generation=1,unaffected_active=True,post_fault_rest={A:2})
    counts={k:0 for k in ('active_structural_failures','active_known_gap','invalid_depth_exposed','stale_lineage_exposed','unexplained_near_failures','rest_errors')}
    counts.update(rest_checks=4,rest_aligned=4,rest_unaligned=0,near_comparable_checks=4)
    return dict(format=FORMAT,evidence_kind='USER_RUN_LIVE',configuration=config,
        configuration_sha256=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest(),provenance=source_provenance(),
        runtime_complete=True,observed_duration_seconds=900,counters=counts,aligned_by_symbol={A:3,B:1},faults=[fault],
        metrics=dict(callback_ms=dict(count=10,p95=2),event_loop_lag_ms=dict(count=10,p95=3),
            callback_samples_complete=True,loop_samples_complete=True,callback_observation_count=10,loop_observation_count=10),
        recorder=dict(enabled=True,health=dict(dropped_event_count=0,rejected_event_count=0,writer_failure=None,complete=False),
            schema_version=2,record_truncated=False,explicit_gap_semantics=True,counts=dict(SESSION_END=1,MARKET_BOOK=10)),
        breakers={A:dict(attempts=1,trips=0)},recoveries=[dict(success=True)],rest_checks=[],errors=[],bootstrap_errors=[])


def test_cli_help_never_constructs_exchange():
    with patch('research.run_mexc_book_adoption_soak.ProbedValidatedMexc',side_effect=AssertionError('network prohibited')):
        try:parse_config(['--help'])
        except SystemExit as error:assert error.code==0
        else:raise AssertionError('help should exit')


def test_bad_cli_duration_band_or_scope_rejected_before_network():
    for options in (['--duration-seconds','1'],['--record-band-bps','50'],['--symbols',A],
                    ['--fault-times-seconds','900'],['--rest-cadence-seconds','1']):
        with patch('research.run_mexc_book_adoption_soak.ProbedValidatedMexc',side_effect=AssertionError('network prohibited')):
            try:parse_config(['--output-prefix','unused']+options)
            except SystemExit as error:assert error.code==2
            else:raise AssertionError('invalid CLI accepted')


def test_cli_default_fail_stop_and_explicit_mixed_policies():
    c,_=parse_config(['--output-prefix','unused']);assert c.book_policy==c.transport_policy=='FAIL_STOP'
    c,_=parse_config(['--output-prefix','unused','--recovery-policy','SYMBOL_INVALIDATE_RESEED',
        '--transport-recovery-policy','SHARED_EXCHANGE_RESEED','--fault-times-seconds','300','600','--fault-kind','book_gap','transport',
        '--fault-durations-seconds','2'])
    assert c.fault_durations_seconds==(2,2) and c.transport_policy=='SHARED_EXCHANGE_RESEED'


def test_mocked_adopted_two_symbol_harness_records_recovery_and_compact_outputs():
    async def run(directory):
        c=SoakConfig(duration_seconds=.3,book_policy='SYMBOL_INVALIDATE_RESEED',fault_times_seconds=(.07,),
            fault_kinds=('book_gap',),fault_durations_seconds=(0,),rest_cadence_seconds=.05,record=True,
            recovery_backoff_seconds=.001,startup_timeout_seconds=.5)
        prefix=Path(directory)/'mock'
        summary=await run_soak(c,prefix,exchange_factory=OfflineProbedMexc,evidence_kind='OFFLINE_MOCK')
        assert summary['runtime_complete'] and summary['faults'][0]['recovered'] and summary['bootstrap_request_count']==3
        assert summary['faults'][0]['new_lineages']=={A:2,B:1} and summary['recorder']['health']['dropped_event_count']==0
        assert summary['recorder']['counts']['SESSION_END']==1 and output_paths(prefix)['summary'].stat().st_size<1000000
        assert not output_paths(prefix)['running'].exists() and analyze(summary)['status']!='PASS_RECORDED_CRITERIA_REVIEW_REQUIRED'
        assert analyze_main([str(output_paths(prefix)['summary'])])==1
        assert output_paths(prefix)['report'].exists() and output_paths(prefix)['analysis'].exists()
        try:await run_soak(c,prefix,exchange_factory=lambda *args:(_ for _ in ()).throw(AssertionError('must not open')))
        except FileExistsError:pass
        else:raise AssertionError('existing capture overwritten')
    with tempfile.TemporaryDirectory() as directory:asyncio.run(run(directory))


def test_bracketed_reference_reuses_tail_replay_and_excludes_next_touched_price():
    async def run():
        exchange,book=active();probe=AdoptionProbe((A,B),BookRecordSettings());probe.observe_ladder(exchange,A)
        from types import SimpleNamespace
        owner=SimpleNamespace(exchange=exchange,book_supervisor=exchange.book_supervisor)
        reference=snapshot(106);reference['bids'][0][1]=8
        async def fetch(*args):return reference
        exchange.fetch_order_book=fetch
        async def advance():
            await asyncio.sleep(.001);change=delta(106,108,bids=[(99.9,9)])
            received=time.monotonic_ns();exchange.handle_delta(book,change);probe.observe_delta(exchange,book,change,received)
        task=asyncio.create_task(advance());row=await probe.rest_check(owner,A,alignment_timeout=.1);await task
        assert row['aligned'] and row['bracket']['alignment_kind']=='STRADDLE' and row['near_failures']==0
        assert row['sides']['bids']['counts']['EXPLAINED_BY_STRADDLE_PUSH']['QUANTITY_MISMATCH']==1
    asyncio.run(run())


def test_quiet_reference_is_unaligned_not_zero_failure_evidence():
    async def run():
        e,book=active();p=AdoptionProbe((A,B),BookRecordSettings());p.observe_ladder(e,A)
        async def fetch(*args):return snapshot(105)
        e.fetch_order_book=fetch
        from types import SimpleNamespace
        row=await p.rest_check(SimpleNamespace(exchange=e,book_supervisor=e.book_supervisor),A,alignment_timeout=.01)
        assert not row['aligned'] and p.counters['rest_aligned']==0 and p.counters['rest_unaligned']==1
        assert p.counters['near_comparable_checks']==0
    asyncio.run(run())


def test_analyzer_accepts_sufficient_scope_and_planned_incomplete_footer():
    r=analyze(mock_summary());assert r['status']=='PASS_RECORDED_CRITERIA_REVIEW_REQUIRED' and r['scope_results']['transport']=='NOT_EXERCISED'


def test_analyzer_rejects_disturbed_healthy_symbol_loss_and_performance_failure():
    mutations=(lambda s:s['faults'][0]['new_lineages'].update({B:2}),
        lambda s:s['recorder']['health'].update(dropped_event_count=1),lambda s:s['metrics']['callback_ms'].update(p95=21),
        lambda s:s['counters'].update(active_known_gap=1),lambda s:s.update(configuration_sha256='tampered'))
    for mutate in mutations:
        summary=mock_summary();mutate(summary);assert analyze(summary)['status']=='FAIL'


def test_analyzer_unaligned_or_mock_evidence_is_insufficient():
    for mutate in (lambda s:s['faults'][0].update(post_fault_rest={A:0}),lambda s:s.update(evidence_kind='OFFLINE_MOCK'),
                   lambda s:s['metrics'].update(callback_samples_complete=False)):
        summary=mock_summary();mutate(summary);assert analyze(summary)['status']=='INSUFFICIENT_EVIDENCE'


def test_analyzer_requires_genuine_shared_abort_and_all_new_lineages():
    s=mock_summary();s['configuration']['transport_policy']='SHARED_EXCHANGE_RESEED';s['configuration']['book_policy']='FAIL_STOP'
    s['configuration_sha256']=hashlib.sha256(json.dumps(s['configuration'],sort_keys=True).encode()).hexdigest()
    s['faults'][0].update(kind='transport',synthetic=False,invalidated_symbols=[A,B],invalidation_channels={A:['ticker','trades','depth'],B:['ticker','trades','depth']},
        new_lineages={A:2,B:2},new_transport_generation=2,mechanism=dict(mechanism='aiohttp websocket writer transport.abort()'),post_fault_rest={A:1,B:1})
    assert analyze(s)['status']=='PASS_RECORDED_CRITERIA_REVIEW_REQUIRED'
    s['faults'][0]['new_lineages'][B]=1;assert analyze(s)['status']=='FAIL'
    s['faults'][0]['new_lineages'][B]=2;s['faults'][0]['synthetic']=True;assert analyze(s)['status']=='FAIL'


def test_invalid_config_does_not_create_output_or_exchange():
    with tempfile.TemporaryDirectory() as directory:
        prefix=Path(directory)/'bad'
        try:asyncio.run(run_soak(SoakConfig(duration_seconds=float('nan')),prefix))
        except ValueError:pass
        else:raise AssertionError('nonfinite duration accepted')
        assert not any(output_paths(prefix)[k].exists() for k in output_paths(prefix))


def test_retired_native_callback_and_ack_cannot_poison_recovered_lineage():
    e,book=active();supervisor=e.book_supervisor
    old=object();current=object();supervisor.current_client=current
    # Invalid messages deliberately prove the guard precedes native parsing and ACK mutation.
    e.handle_order_book(old,None);e.handle_order_book_subscription(old,None)
    assert supervisor.books[A].state is BookValidity.ACTIVE and e.orderbooks[A] is book
    e._intentional_close=True
    e.handle_order_book(current,None);e.handle_order_book_subscription(current,None)
    assert supervisor.books[A].state is BookValidity.ACTIVE and not e.ack_evidence


def test_shared_harness_uses_abort_callback_and_reports_two_new_lineages():
    async def run(directory):
        c=SoakConfig(duration_seconds=.3,transport_policy='SHARED_EXCHANGE_RESEED',fault_times_seconds=(.07,),
            fault_kinds=('transport',),fault_durations_seconds=(0,),rest_cadence_seconds=.05,record=True,
            recovery_backoff_seconds=.001,startup_timeout_seconds=.5)
        called=[]
        def abort(exchange):
            called.append(exchange);exchange.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'OFFLINE_CALLBACK')
            return dict(mechanism='OFFLINE_MOCK_TRANSPORT_CALLBACK')
        s=await run_soak(c,Path(directory)/'shared',exchange_factory=OfflineProbedMexc,transport_aborter=abort,evidence_kind='OFFLINE_MOCK')
        assert len(called)==1 and s['faults'][0]['recovered'] and s['faults'][0]['new_lineages']=={A:2,B:2}
        assert s['faults'][0]['invalidated_symbols']==sorted([A,B]) and s['faults'][0]['new_transport_generation']==2
        assert s['bootstrap_request_count']==4 and s['recorder']['health']['dropped_event_count']==0
        assert s['evidence_kind']=='OFFLINE_MOCK'
    with tempfile.TemporaryDirectory() as directory:asyncio.run(run(directory))
