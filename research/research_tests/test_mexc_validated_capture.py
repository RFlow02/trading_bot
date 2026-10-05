import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch

from market_data.market_files.book_integrity import BookValidity, FaultKind, RecoveryPolicy, RecoveryLimits
from market_data.market_files.mexc_client import is_state_ready
from market_data.market_tests.test_book_adoption import A, B
from market_data.market_tests.test_mexc_scoped_recovery import OfflineManagedMexc, make_owner, eventually
from replay.replay_files.raw_market_models import RawRecordType, StreamEventType
from replay.replay_files.raw_market_recorder import iter_raw_market_records
from replay.replay_files.validated_market_recorder import ValidatedMarketRecorder
from replay.replay_files.market_data_gaps import iter_valid_market_records
from research import run_mexc_validated_capture as capture


def test_clean_cli_defaults_fail_stop_and_explicit_scope_selection():
    args=capture.parse_args(['--symbols',A,B,'--output','unused.raw.jsonl'])
    assert args.book_policy is args.transport_policy is RecoveryPolicy.FAIL_STOP
    assert args.settings.band_bps==100 and args.settings.max_levels_per_side==5000
    args=capture.parse_args(['--symbols',A,B,'--output','unused.raw.jsonl','--recovery-policy','SYMBOL_INVALIDATE_RESEED',
                             '--transport-recovery-policy','SHARED_EXCHANGE_RESEED'])
    assert args.book_policy is RecoveryPolicy.SYMBOL_INVALIDATE_RESEED and args.transport_policy is RecoveryPolicy.SHARED_EXCHANGE_RESEED


def test_clean_cli_help_and_invalid_inputs_do_not_construct_exchange():
    with patch('market_data.market_files.mexc_stream_supervisor.ValidatedMexc',side_effect=AssertionError('network prohibited')):
        try:capture.parse_args(['--help'])
        except SystemExit as error:assert error.code==0
        for extra in (['--duration-seconds','nan'],['--duration-seconds','0'],['--record-band-bps','50'],
                      ['--record-max-levels-per-side','0'],['--symbols',A,A]):
            try:capture.parse_args(['--symbols',A,B,'--output','unused.raw.jsonl']+extra)
            except SystemExit as error:assert error.code==2
            else:raise AssertionError('invalid CLI accepted')


def test_clean_capture_schema2_provenance_and_only_authoritative_seed_requests():
    async def run(folder):
        contexts=[]
        def factory(s):
            exchange=OfflineManagedMexc(s);contexts.append(exchange);return exchange
        path=folder/'clean.raw.jsonl'
        result=await capture.capture_validated_market(symbols=(A,B),duration_seconds=.05,output=path,exchange_factory=factory,startup_timeout_seconds=.5)
        assert result['status']=='COMPLETE' and result['book_policy']==result['transport_policy']=='FAIL_STOP'
        assert len(contexts)==1 and contexts[0].fake_client.closed() and contexts[0].fetches==[(A,2000),(B,2000)]
        assert result['bootstrap_requests']==2 and all(n==0 for n in result['recovery_attempts'].values())
        records=list(iter_raw_market_records(path));assert all(r.schema_version==2 for r in records)
        start=records[0].payload
        assert start.book_source=='ccxt_mexc_toversion_deep_v1' and start.book_patch_id=='toVersion_v1' and len(start.ccxt_source_sha256)==64
        assert start.record_band_bps==100 and start.record_max_levels_per_side==5000 and not start.record_truncated
        assert any(r.record_type is RawRecordType.MARKET_BOOK for r in records) and records[-1].payload.complete
        assert capture.capture_summary_path(path).exists() and result['recorder_health']['dropped_event_count']==0
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_refuses_existing_output_before_factory():
    async def run(folder):
        path=folder/'existing.raw.jsonl';path.write_text('preserved',encoding='utf-8')
        def prohibited(s):raise AssertionError('must not construct public exchange')
        try:await capture.capture_validated_market(symbols=(A,),duration_seconds=1,output=path,exchange_factory=prohibited)
        except FileExistsError:pass
        else:raise AssertionError('existing output not rejected')
        assert path.read_text(encoding='utf-8')=='preserved'
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_rejects_credentials_before_public_market_request():
    async def run(folder):
        contexts=[]
        def factory(s):
            e=OfflineManagedMexc(s);e.apiKey='offline-forbidden';contexts.append(e)
            async def prohibited():raise AssertionError('credentials must be rejected before load_markets')
            e.load_markets=prohibited;return e
        result=await capture.capture_validated_market(symbols=(A,B),duration_seconds=.01,output=folder/'auth.raw.jsonl',exchange_factory=factory)
        assert result['status']=='FAILED' and 'public-only' in result['error'] and contexts[0].fake_client.closed()
        assert not contexts[0].fetches
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_reports_writer_failure_and_closes_resources():
    class FailedRecorder(ValidatedMarketRecorder):
        def _write_record(self,output,record):
            if record.record_type is RawRecordType.MARKET_BOOK:raise OSError('offline disk full')
            super()._write_record(output,record)
    async def run(folder):
        contexts=[]
        def factory(s):
            e=OfflineManagedMexc(s);contexts.append(e);return e
        with patch.object(capture,'ValidatedMarketRecorder',FailedRecorder):
            result=await capture.capture_validated_market(symbols=(A,B),duration_seconds=1,output=folder/'disk.raw.jsonl',exchange_factory=factory)
        assert result['status']=='FAILED' and result['close_reason']=='WRITER_FAILURE'
        assert 'offline disk full' in result['recorder_health']['writer_failure'] and contexts[0].fake_client.closed()
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_interrupt_drains_footer_and_closes_resources():
    async def run(folder):
        contexts=[]
        def factory(s):
            e=OfflineManagedMexc(s);contexts.append(e);return e
        path=folder/'interrupt.raw.jsonl'
        task=asyncio.create_task(capture.capture_validated_market(symbols=(A,B),duration_seconds=3600,output=path,exchange_factory=factory))
        await eventually(lambda:bool(contexts) and all(contexts[0].book_supervisor.consumable(s) for s in (A,B)))
        task.cancel();result=await task
        assert result['close_reason']=='INTERRUPTED' and contexts[0].fake_client.closed()
        footer=list(iter_raw_market_records(path))[-1].payload
        assert footer.close_reason=='INTERRUPTED' and not footer.complete and footer.writer_failure is None
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_real_invalidation_fail_stop_ends_capture_without_reseed():
    async def run(folder):
        contexts=[]
        def factory(s):
            e=OfflineManagedMexc(s);contexts.append(e);return e
        path=folder/'fault.raw.jsonl'
        task=asyncio.create_task(capture.capture_validated_market(symbols=(A,B),duration_seconds=10,output=path,exchange_factory=factory))
        await eventually(lambda:bool(contexts) and all(contexts[0].book_supervisor.consumable(s) for s in (A,B)))
        await asyncio.sleep(.02)  # Fault after the initial capture gate, not during bootstrap.
        contexts[0].book_supervisor.invalidate(A,FaultKind.BOOK_GAP,'offline observed invalidation')
        result=await task
        assert result['status']=='FAILED' and result['close_reason']=='FAIL_STOP' and result['bootstrap_requests']==2
        assert result['final_states'][A]['state']=='FAIL_STOP' and result['final_states'][B]['state']=='ACTIVE'
        events=[r for r in iter_raw_market_records(path) if r.record_type is RawRecordType.STREAM_EVENT]
        gap=next(r.payload for r in events if r.payload.event is StreamEventType.DATA_INVALID_GAP)
        assert gap.channels==('depth',) and gap.fault_kind=='BOOK_GAP'
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_clean_capture_opt_in_local_recovery_keeps_explicit_gap_and_valid_lineage():
    async def run(folder):
        contexts=[]
        def factory(s):
            e=OfflineManagedMexc(s);contexts.append(e);return e
        path=folder/'recover.raw.jsonl'
        task=asyncio.create_task(capture.capture_validated_market(symbols=(A,B),duration_seconds=1.3,output=path,
            book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED,exchange_factory=factory,startup_timeout_seconds=.5))
        await eventually(lambda:bool(contexts) and all(contexts[0].book_supervisor.consumable(s) for s in (A,B)))
        await asyncio.sleep(.02)
        contexts[0].book_supervisor.invalidate(A,FaultKind.BOOK_CROSSED,'offline local fault')
        result=await task
        assert result['status']=='COMPLETED_WITH_DATA_GAPS' and result['error'] is None and result['bootstrap_requests']==3
        assert result['final_states'][A]['book_lineage_id']==2 and result['final_states'][B]['book_lineage_id']==1
        assert result['final_states'][A]['transport_generation']==result['final_states'][B]['transport_generation']==1
        records=list(iter_raw_market_records(path));assert not records[-1].payload.complete and records[-1].payload.dropped_event_count==0
        assert any(r.record_type is RawRecordType.MARKET_BOOK and r.symbol==A and r.payload.book_lineage_id==2 for r in iter_valid_market_records(records))
    with tempfile.TemporaryDirectory() as folder:asyncio.run(run(Path(folder)))


def test_server_close_callback_invalidates_all_shared_channels_before_consumption():
    async def run():
        owner,_=make_owner()
        try:
            await owner.start();await owner.wait_active();exchange=owner.exchange
            client=exchange.fake_client;client.error=None;client.url=exchange.urls['api']['ws']['spot']
            exchange.on_close(client,RuntimeError('offline server close'))
            for symbol in (A,B):
                assert owner.book_supervisor.books[symbol].state is BookValidity.FAIL_STOP
                raw=owner.book_supervisor.raw_states[symbol]
                assert not is_state_ready(raw) and raw['bid_depth'] is None and raw['best_bid'] is None and raw['trade_received_ms'] is None
            invalid=[e for e in owner.book_supervisor.events if e['state']=='INVALID']
            assert {e['symbol'] for e in invalid}=={A,B} and all(set(e['channels'])=={'depth','ticker','trades'} for e in invalid)
            assert exchange.snapshot_request_count==2 and not owner.recovery_history
        finally:await owner.close()
    asyncio.run(run())


def test_failed_shared_seed_never_exposes_active_or_retries_until_success():
    class FailedSharedSeed(OfflineManagedMexc):
        async def fetch_order_book(self,symbol,limit=None,params=None):
            if symbol==A and self.book_supervisor.books[symbol].recovery_attempts:
                self.fetches.append((symbol,limit));raise RuntimeError('offline fresh context seed failed')
            return await super().fetch_order_book(symbol,limit,params)
    async def run():
        owner,_=make_owner(transport_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED)
        owner.exchange_factory=lambda s:FailedSharedSeed(s)
        try:
            await owner.start();await owner.wait_active()
            owner.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'offline shared failure')
            await eventually(lambda:not owner.streams)
            assert all(s.state is BookValidity.FAIL_STOP for s in owner.book_supervisor.books.values())
            assert all(not is_state_ready(raw) and raw['bid_depth'] is None for raw in owner.book_supervisor.raw_states.values())
            assert len(owner.recovery_history)==1 and not owner.recovery_history[0]['success']
            count=sum(e.snapshot_request_count for e in owner.contexts)
            await asyncio.sleep(.04)
            assert 3<=count<=4 and sum(e.snapshot_request_count for e in owner.contexts)==count
        finally:await owner.close()
    asyncio.run(run())


def test_local_breaker_exhaustion_blocks_failed_symbol_and_preserves_healthy_transport():
    async def run():
        owner,_=make_owner(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED,limits=RecoveryLimits(max_attempts=1))
        try:
            await owner.start();await owner.wait_active();tg=owner.book_supervisor.transport_generation
            owner.book_supervisor.invalidate(A,FaultKind.BOOK_GAP,'first local fault')
            await eventually(lambda:bool(owner.recovery_history) and owner.recovery_history[0].get('success'))
            owner.book_supervisor.invalidate(A,FaultKind.BOOK_CROSSED,'second local fault')
            await eventually(lambda:A not in owner.streams)
            assert owner.book_supervisor.books[A].state is BookValidity.FAIL_STOP and not is_state_ready(owner.book_supervisor.raw_states[A])
            assert owner.book_supervisor.books[B].state is BookValidity.ACTIVE and owner.book_supervisor.books[B].book_lineage_id==1
            assert owner.book_supervisor.transport_generation==tg and owner.exchange.snapshot_request_count==3
            await asyncio.sleep(.04)
            assert owner.exchange.snapshot_request_count==3 and len(owner.recovery_history)==1 and owner.breakers[A].trips==1
        finally:await owner.close()
    asyncio.run(run())
