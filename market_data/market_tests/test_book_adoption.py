import asyncio
from copy import deepcopy
import hashlib
import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from market_data.market_files.book_integrity import (
    BookSupervisor, BookValidity, FaultKind, RecoveryPolicy, RecoveryLimits, RecoveryBreaker,
    BookIntegrityError, structure_reason,
)
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_files.mexc_client import calculate_depth, create_raw_state, is_state_fresh, is_state_ready
from market_data.market_files.market_state import build_market_state

A, B = 'BTC/USDT', 'PYTH/USDT'


def snapshot(nonce=100):
    return dict(bids=[[99.9, 2], [99.5, 3]], asks=[[100.1, 4], [100.5, 5]], nonce=nonce, timestamp=1000)


def delta(head=99, tail=102, bids=None, asks=None):
    return dict(fromVersion=str(head), toVersion=str(tail),
        bids=[dict(price=str(p), quantity=str(q)) for p,q in (bids or [])],
        asks=[dict(price=str(p), quantity=str(q)) for p,q in (asks or [])])


def seeded(symbol=A, supervisor=None):
    exchange=ValidatedMexc(supervisor=supervisor)
    book=exchange.order_book(snapshot())
    exchange.orderbooks[symbol]=book
    exchange._book_symbols[id(book)]=symbol
    exchange.book_supervisor.seeded(symbol,snapshot(),book)
    return exchange,book


def active(symbol=A,supervisor=None):
    exchange,book=seeded(symbol,supervisor)
    exchange.handle_delta(book,delta())
    exchange.handle_delta(book,delta(103,105))
    return exchange,book


def must_fail(call, reason):
    try: call()
    except BookIntegrityError as error: assert reason in str(error)
    else: raise AssertionError('expected fail-closed integrity error')


def test_initial_seed_validates_before_active():
    exchange,book=seeded(); s=exchange.book_supervisor.books[A]
    assert s.state is BookValidity.VALIDATING and s.book_lineage_id==1
    exchange.handle_delta(book,delta())
    assert book['nonce']==102 and s.state is BookValidity.VALIDATING
    exchange.handle_delta(book,delta(103,105))
    assert s.state is BookValidity.ACTIVE and s.nonce==105


def test_straddling_first_push_not_gap_or_overlap():
    e,b=seeded(); e.handle_delta(b,delta(90,101))
    assert e.book_supervisor.native_counts[(A,'FIRST_OBSERVATION')]==1 and b['nonce']==101


def test_first_push_gap_rejected_before_book_changes():
    e,b=seeded(); before=deepcopy(dict(b))
    must_fail(lambda:e.handle_delta(b,delta(102,105)), 'GAP')
    assert dict(b)==before and not e.book_supervisor.consumable(A)


def test_strict_adjacency_from_second_push():
    e,b=seeded(); e.handle_delta(b,delta()); must_fail(lambda:e.handle_delta(b,delta(105,108)), 'GAP')


def test_active_gap_invalidates_immediately_without_mutation():
    e,b=active(); raw=create_raw_state(); raw.update(bid_depth=10,ask_depth=11,depth_received_ms=1000)
    e.book_supervisor.register(A,raw); nonce=b['nonce']
    must_fail(lambda:e.handle_delta(b,delta(110,112)), 'GAP')
    assert b['nonce']==nonce and raw['bid_depth'] is None and raw['depth_received_ms'] is None


def test_future_deltas_cannot_restore_invalid_lineage():
    e,b=active(); must_fail(lambda:e.handle_delta(b,delta(110,112)), 'GAP')
    e.handle_delta(b,delta(113,115)); assert b['nonce']==105 and not e.book_supervisor.consumable(A)


def test_overlap_fails_closed():
    e,b=active(); must_fail(lambda:e.handle_delta(b,delta(104,108)), 'OVERLAP')


def test_backwards_fails_closed():
    e,b=active(); must_fail(lambda:e.handle_delta(b,delta(101,103)), 'BACKWARDS')


def test_unknown_fails_closed():
    e,b=active(); d=delta(); d.pop('toVersion'); d.pop('fromVersion')
    must_fail(lambda:e.handle_delta(b,d), 'UNKNOWN')


def test_crossed_application_never_becomes_consumable():
    e,b=active(); must_fail(lambda:e.handle_delta(b,delta(106,108,bids=[(101,1)])), 'CROSSED')
    assert e.book_supervisor.books[A].fault_kind is FaultKind.BOOK_CROSSED


def test_empty_required_side_invalidates():
    e,b=active(); must_fail(lambda:e.handle_delta(b,delta(106,108,bids=[(99.9,0),(99.5,0)])), 'EMPTY_BIDS')


def test_nonfinite_and_unsorted_seed_rejected():
    for bad in (dict(snapshot(),bids=[[float('nan'),1]]),dict(snapshot(),asks=[[100.5,1],[100.1,1]])):
        s=BookSupervisor(); s.register(A)
        must_fail(lambda:s.seeded(A,bad,{}), 'BOOTSTRAP')
        assert s.books[A].state is BookValidity.FAIL_STOP


def test_transport_fault_invalidates_two_books_and_all_channels():
    s=BookSupervisor(); e,a=active(A,s); other,b=active(B,s)
    raws={x:create_raw_state() for x in (A,B)}
    for x,raw in raws.items(): raw.update(bid_depth=10,best_bid=99,ticker_received_ms=10); s.register(x,raw)
    s.invalidate(None,FaultKind.TRANSPORT,'real shared transport')
    assert all(not s.consumable(x) for x in (A,B))
    assert all(r['bid_depth'] is None and r['ticker_received_ms'] is None for r in raws.values())
    assert all(row['channels']==['ticker','trades','depth'] for row in list(s.events)[-4:])


def test_local_fault_preserves_other_book_lineage_and_ticker():
    s=BookSupervisor(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)
    e,a=active(A,s); other,b=active(B,s); lineage=s.books[B].book_lineage_id
    raw=create_raw_state(); raw['ticker_received_ms']=123; s.register(A,raw)
    s.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'injected book-only')
    assert not s.consumable(A) and s.consumable(B) and s.books[B].book_lineage_id==lineage
    assert raw['ticker_received_ms']==123 and s.events[-1]['channels']==['depth']


def test_state_reseed_requires_authority_and_two_pushes():
    s=BookSupervisor(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED); e,b=active(A,s)
    s.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'local'); s.begin_reseed(A)
    assert s.books[A].state is BookValidity.RESEEDING
    s.seeded(A,snapshot(200),b); b.reset(snapshot(200))
    e.handle_delta(b,delta(199,201)); assert not s.consumable(A)
    e.handle_delta(b,delta(202,203)); assert s.consumable(A) and s.books[A].book_lineage_id==2


def test_invalid_state_blocks_marketstate_readiness_and_freshness():
    s=BookSupervisor(); raw=create_raw_state(); s.register(A,raw)
    assert not is_state_ready(raw) and not is_state_fresh(raw,1000,1000,1000,1000)
    try: build_market_state(A,raw,1000)
    except ValueError: pass
    else: raise AssertionError('invalid depth was consumed')


def test_quiet_active_book_is_stale_without_continuity_fault():
    e,b=active(); raw=create_raw_state(); e.book_supervisor.register(A,raw)
    raw.update(ticker_received_ms=1000,depth_received_ms=1000,flow_updated_ms=1000)
    assert not is_state_fresh(raw,5000,100,100,100)
    assert e.book_supervisor.consumable(A)


def test_tail_cache_selection_and_exhausted_sentinel():
    e=ValidatedMexc(); assert e.get_cache_index(snapshot(),[delta(90,99),delta(99,103)])==1
    assert e.get_cache_index(snapshot(200),[delta(90,99),delta(99,103)])==2


def test_deep_rest_bootstrap_single_request_and_no_shared_client_deletion():
    async def scenario():
        e=ValidatedMexc(); b=e.order_book(); b.cache.extend([delta(),delta(103,105)])
        e.orderbooks[A]=b; e.book_supervisor.register(A)
        c=SimpleNamespace(resolve=lambda *a:None,reject=lambda *a:None,url='PUBLIC')
        e.clients[c.url]=c
        with patch.object(e,'fetch_order_book',AsyncMock(return_value=snapshot())) as fetch:
            await e.load_order_book(c,'orderbook:'+A,A)
            fetch.assert_awaited_once_with(A,2000,{})
        assert e.book_supervisor.consumable(A) and b['nonce']==105
        e2=ValidatedMexc(); e2.orderbooks[A]=e2.order_book(); e2.book_supervisor.register(A); e2.clients[c.url]=c
        with patch.object(e2,'fetch_order_book',AsyncMock(side_effect=ValueError('REST failure'))) as fetch:
            await e2.load_order_book(c,'orderbook:'+A,A)
            assert fetch.await_count==1
        assert e2.clients[c.url] is c and e2.book_supervisor.books[A].state is BookValidity.FAIL_STOP
    asyncio.run(scenario())


def test_breaker_bounded_backoff_and_time_window():
    b=RecoveryBreaker(RecoveryLimits(2,10,1,2))
    assert b.reserve(0)==1 and b.reserve(1)==2 and b.reserve(2) is None
    assert b.total_attempts==2 and b.trips==1 and b.reserve(11)==1


def test_two_breaker_scopes_do_not_share_budget():
    a,b=RecoveryBreaker(),RecoveryBreaker()
    assert a.reserve(0)==1 and a.reserve(1)==2 and a.reserve(2) is None and b.reserve(2)==1


def test_calculate_depth_algorithm_source_unchanged():
    assert hashlib.sha256(inspect.getsource(calculate_depth).encode()).hexdigest()=='0e0e99a97542feb0bc66dadd8d8d3a326e5e742fb4e6fd17de195d647f88f5be'


def test_same_input_same_depth_and_deeper_input_changes_depth():
    shallow=snapshot(); shallow['bids']=shallow['bids'][:1]; shallow['asks']=shallow['asks'][:1]
    assert calculate_depth(shallow)==(199.8,400.4)
    assert calculate_depth(snapshot())==(498.3,902.9)


def test_bad_default_policy_scope_rejected():
    try: BookSupervisor(book_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED)
    except ValueError: pass
    else: raise AssertionError('connection policy allowed for local scope')


def test_malformed_native_versions_are_unknown_not_rounded():
    for value in (True, 106.5, '106.5', '-1'):
        e,b=active(); d=delta(106,108); d['fromVersion']=value
        must_fail(lambda:e.handle_delta(b,d), 'UNKNOWN')


def test_adapter_context_dictionaries_are_instance_owned():
    a,b=ValidatedMexc(),ValidatedMexc()
    a.clients['fake']=object(); a.orderbooks[A]={}
    assert b.clients=={} and b.orderbooks=={}


def test_aggregated_ack_auxiliary_key_never_becomes_managed_symbol():
    e,b=active(); c=SimpleNamespace()
    e.handle_order_book_subscription(c,dict(id=0,code=0,msg='spot@public.aggre.depth.v3.api.pb@100ms@BTCUSDT'))
    assert '100ms' in e.orderbooks and '100ms' not in e.book_supervisor.books
    assert e.book_supervisor.consumable(A) and e.orderbooks[A] is b


def test_raw_stock_mexc_cannot_bypass_validity_gate():
    import ccxt.pro
    from market_data.market_files.mexc_client import start_market_stream,start_market_streams
    async def scenario():
        e=ccxt.pro.mexc()
        for call in (lambda:start_market_stream(e,A),):
            try: call()
            except ValueError: pass
            else: raise AssertionError('stock book bypassed adoption')
        try: await start_market_streams(e,[A])
        except ValueError: pass
        else: raise AssertionError('stock streams bypassed adoption')
    asyncio.run(scenario())


def test_repeated_breaker_requests_do_not_reserve_unbounded_attempts():
    b=RecoveryBreaker()
    for n in range(100): b.reserve(n/100)
    assert b.total_attempts==2 and b.trips==98


def test_wrong_bootstrap_depth_never_activates():
    s=BookSupervisor()
    must_fail(lambda:s.seeded(A,snapshot(),{},100), 'WRONG_DEPTH')
    assert not s.consumable(A)
