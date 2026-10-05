import asyncio
from copy import deepcopy
from pathlib import Path
import tempfile
import time

from market_data.market_files.book_integrity import BookSupervisor,FaultKind,RecoveryPolicy,BookValidity
from market_data.market_tests.test_book_adoption import active,snapshot,delta,A,B
from replay.replay_files.raw_market_models import RawRecordType,StreamEventType,raw_market_record_from_dict,raw_market_record_to_dict
from replay.replay_files.raw_market_recorder import RawMarketRecorder,iter_raw_market_records
from replay.replay_files.validated_market_models import BookRecordSettings
from replay.replay_files.validated_market_recorder import ValidatedMarketRecorder,bounded_book_copy
from replay.replay_files.market_data_gaps import iter_valid_market_records,data_gap_intervals,capture_validity_audit


def context():
    s=BookSupervisor(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED,transport_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED)
    s.attach_transport(object());e,b=active(A,s)
    return s,e,b


def rejects(call):
    try:call()
    except ValueError:pass
    else:raise AssertionError('expected explicit contract rejection')


def test_band_copy_excludes_outer_without_mutating_live_book():
    b=snapshot();b['bids'] += [[98,1],[90,5]];b['asks'] += [[102,1],[110,5]]
    original=deepcopy(b);copy=bounded_book_copy(b,BookRecordSettings())
    assert copy['bids']==((99.9,2),(99.5,3)) and copy['asks']==((100.1,4),(100.5,5))
    assert b==original


def test_max_level_guard_rejects_instead_of_truncating():
    rejects(lambda:bounded_book_copy(snapshot(),BookRecordSettings(max_levels_per_side=1)))


def test_recorded_band_includes_proven_minimum_and_margin():
    assert BookRecordSettings().safety_margin_bps==50
    for n in (50,0,float('nan'),10000): rejects(lambda:BookRecordSettings(n))
    assert BookRecordSettings(150).safety_margin_bps==100


def test_schema2_metadata_book_roundtrip_and_legacy_reader():
    async def scenario(folder):
        s,e,b=context();p=folder/'new.jsonl';r=ValidatedMarketRecorder(p,(A,),s)
        await r.start();g=r.start_stream(A)
        s.transition(A,BookValidity.ACTIVE)
        assert r.record_book(A,g,b,1000,time.monotonic_ns())
        r.stop_stream(A,g);await r.close()
        records=list(iter_raw_market_records(p));assert all(x.schema_version==2 for x in records)
        start=records[0].payload
        assert start.book_source=='ccxt_mexc_toversion_deep_v1' and start.bootstrap_depth_levels==2000
        assert start.record_band_bps==100 and start.record_safety_margin_bps==50 and not start.record_truncated
        assert start.book_recovery_policy=='SYMBOL_INVALIDATE_RESEED' and start.transport_recovery_policy=='SHARED_EXCHANGE_RESEED'
        for record in records: assert raw_market_record_from_dict(raw_market_record_to_dict(record))==record
        book=next(x for x in records if x.record_type is RawRecordType.MARKET_BOOK)
        assert book.payload.book_lineage_id==1 and book.payload.transport_generation==1
        assert list(iter_valid_market_records(records))==[book]
        old=folder/'old.jsonl';legacy=RawMarketRecorder(old,(A,));await legacy.start();g=legacy.start_stream(A)
        assert legacy.record_book(A,g,snapshot(),1000,time.monotonic_ns())
        legacy.stop_stream(A,g);await legacy.close()
        records=list(iter_raw_market_records(old));assert all(x.schema_version==1 for x in records)
        assert list(iter_valid_market_records(records))==[]
        assert len(list(iter_valid_market_records(records,allow_legacy_unknown=True)))==1
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)))


def test_cap_rejection_is_counted_and_emits_recording_only_gap():
    async def scenario(path):
        s,e,b=context();r=ValidatedMarketRecorder(path,(A,),s,settings=BookRecordSettings(max_levels_per_side=1))
        await r.start();g=r.start_stream(A);s.transition(A,BookValidity.ACTIVE)
        assert not r.record_book(A,g,b,1000,time.monotonic_ns())
        assert r.health.dropped_event_count==1 and r.health.rejected_event_count==1 and s.consumable(A)
        r.stop_stream(A,g);await r.close()
        records=list(iter_raw_market_records(path));assert not any(x.record_type is RawRecordType.MARKET_BOOK for x in records)
        gap=next(x.payload for x in records if x.record_type is RawRecordType.STREAM_EVENT and x.payload.event is StreamEventType.DATA_INVALID_GAP)
        assert gap.channels==('depth',) and gap.fault_kind=='RECORDING' and not records[-1].payload.complete
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'cap.jsonl'))


def test_invalid_books_block_recording_without_counting_planned_data_loss_as_drop():
    async def scenario(path):
        s,e,b=context();r=ValidatedMarketRecorder(path,(A,),s);await r.start();g=r.start_stream(A)
        s.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'local fault')
        assert not r.record_book(A,g,b,1000,time.monotonic_ns())
        assert r.blocked_record_count==1 and r.health.dropped_event_count==0
        r.stop_stream(A,g);await r.close()
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'invalid.jsonl'))


def test_two_symbol_transport_gap_records_all_channels_and_only_new_lineages_restore():
    async def scenario(path):
        s,e,b=context();other,c=active(B,s);r=ValidatedMarketRecorder(path,(A,B),s)
        await r.start();ga=r.start_stream(A);gb=r.start_stream(B)
        for symbol in (A,B):s.transition(symbol,BookValidity.ACTIVE)
        assert r.record_book(A,ga,b,1000,time.monotonic_ns())
        s.invalidate(None,FaultKind.TRANSPORT,'transport abort')
        assert not r.record_book(A,ga,b,1000,time.monotonic_ns()) and not r.record_book(B,gb,c,1000,time.monotonic_ns())
        s.attach_transport(object())
        for symbol,exchange,book in ((A,e,b),(B,other,c)):
            s.begin_reseed(symbol);s.seeded(symbol,snapshot(200),book);book.reset(snapshot(200))
            exchange.handle_delta(book,delta(199,201));exchange.handle_delta(book,delta(202,205))
        assert r.record_book(A,ga,b,1000,time.monotonic_ns())
        for symbol,g in ((A,ga),(B,gb)):r.stop_stream(symbol,g)
        await r.close();records=list(iter_raw_market_records(path));gaps=data_gap_intervals(records)
        assert len(gaps)==6 and all(x['end_monotonic_ns'] is not None for x in gaps)
        assert all(x['new_book_lineage_id']==2 and x['new_transport_generation']==2 for x in gaps)
        books=list(iter_valid_market_records(records));assert [x.payload.book_lineage_id for x in books]==[1,2]
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'transport.jsonl'))


def test_local_gap_keeps_other_symbol_and_trade_channel_valid():
    async def scenario(path):
        s,e,b=context();other,c=active(B,s);r=ValidatedMarketRecorder(path,(A,B),s)
        await r.start();ga=r.start_stream(A);gb=r.start_stream(B)
        for symbol in (A,B):s.transition(symbol,BookValidity.ACTIVE)
        s.invalidate(A,FaultKind.BOOK_GAP,'local gap')
        assert r.record_book(B,gb,c,1000,time.monotonic_ns())
        assert r.record_trade(A,ga,dict(side='buy',price=100,amount=1,timestamp=1000),1000,time.monotonic_ns())
        for symbol,g in ((A,ga),(B,gb)):r.stop_stream(symbol,g)
        await r.close();records=list(iter_raw_market_records(path));gaps=data_gap_intervals(records)
        assert len(gaps)==1 and gaps[0]['symbol']==A and gaps[0]['channel']=='depth'
        valid=list(iter_valid_market_records(records));assert [x.record_type for x in valid]==[RawRecordType.MARKET_BOOK,RawRecordType.MARKET_TRADE]
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'local.jsonl'))


def test_schema2_rejects_tampered_bounded_contract():
    async def scenario(path):
        s,e,b=context();r=ValidatedMarketRecorder(path,(A,),s);await r.start();g=r.start_stream(A)
        r.record_book(A,g,b,1000,time.monotonic_ns());r.stop_stream(A,g);await r.close()
        d=raw_market_record_to_dict(next(x for x in iter_raw_market_records(path) if x.record_type is RawRecordType.MARKET_BOOK))
        d['payload']['record_truncated']=True;rejects(lambda:raw_market_record_from_dict(d))
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'tampered.jsonl'))


def test_band_copy_stops_before_visiting_outer_ladder():
    class OuterMustNotBeCopied:
        def __init__(self): self.visits=0
        def __getitem__(self,index):return (100,1)
        def __iter__(self):
            self.visits+=1;yield (100,1)
            self.visits+=1;yield (90,1)
            raise AssertionError('bounded copy visited unnecessary outer levels')
    side=OuterMustNotBeCopied()
    assert bounded_book_copy(dict(bids=side,asks=[(101,1)]),BookRecordSettings())['bids']==((100,1),)
    assert side.visits==2


def test_missing_footer_requires_whole_capture_rejection():
    assert capture_validity_audit([])['requires_whole_capture_rejection']


def test_known_recording_loss_requires_capture_rejection_before_replay():
    async def scenario(path):
        s,e,b=context();r=ValidatedMarketRecorder(path,(A,),s,settings=BookRecordSettings(max_levels_per_side=1))
        await r.start();g=r.start_stream(A);r.record_book(A,g,b,1000,time.monotonic_ns());r.stop_stream(A,g);await r.close()
        audit=capture_validity_audit(iter_raw_market_records(path))
        assert audit['requires_whole_capture_rejection'] and not audit['exact_missed_trade_reconstruction']
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'loss.jsonl'))


def test_retired_transport_book_is_excluded_despite_same_lineage():
    from dataclasses import replace
    async def scenario(path):
        s,e,b=context();r=ValidatedMarketRecorder(path,(A,),s);await r.start();g=r.start_stream(A)
        s.transition(A,BookValidity.ACTIVE);r.record_book(A,g,b,1000,time.monotonic_ns());r.stop_stream(A,g);await r.close()
        records=list(iter_raw_market_records(path))
        i=next(i for i,x in enumerate(records) if x.record_type is RawRecordType.MARKET_BOOK)
        records[i]=replace(records[i],payload=replace(records[i].payload,transport_generation=2))
        assert list(iter_valid_market_records(records))==[]
    with tempfile.TemporaryDirectory() as folder:asyncio.run(scenario(Path(folder)/'retired.jsonl'))
