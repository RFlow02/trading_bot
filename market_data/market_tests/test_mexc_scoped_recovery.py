"""Actual adapter/supervisor with offline public-I/O fixtures; no sockets."""
import asyncio
import time
from unittest.mock import AsyncMock

from market_data.market_files.book_integrity import BookValidity, FaultKind, RecoveryPolicy, RecoveryLimits, BookIntegrityError
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_files.mexc_stream_supervisor import MexcStreamSupervisor
from market_data.market_tests.test_book_adoption import A, B, snapshot, delta


class OfflineClient:
    def __init__(self):
        self.futures={};self.subscriptions={};self.rejections={};self.rejected=[];self.is_closed=False
    def closed(self): return self.is_closed
    def resolve(self,book,key):
        future=self.futures.pop(key,None)
        if future and not future.done():future.set_result(book)
    def reject(self,error,key):self.rejected.append((key,error))


class OfflineManagedMexc(ValidatedMexc):
    """Only public I/O replaced; load, delta validation and symbol reset are real."""
    def __init__(self,supervisor,fail_reseed=False):
        super().__init__(supervisor=supervisor)
        self.fake_client=OfflineClient();self.clients[self.urls['api']['ws']['spot']]=self.fake_client
        supervisor.attach_transport(self.fake_client);supervisor.transport_healthy=True
        self.markets={s:dict(symbol=s,spot=True) for s in (A,B)}
        self.fetches=[];self.fail_reseed=fail_reseed;self.close_count=0
    async def load_markets(self,*args,**kwargs):return self.markets
    async def fetch_order_book(self,symbol,limit=None,params=None):
        self.fetches.append((symbol,limit))
        if self.fail_reseed and self.book_supervisor.books[symbol].recovery_attempts:raise RuntimeError('offline authoritative seed failure')
        return snapshot(100+100*self.book_supervisor.books[symbol].recovery_attempts)
    async def watch_order_book(self,symbol,*args,**kwargs):
        await asyncio.sleep(.002)
        status=self.book_supervisor.register(symbol)
        if status.state in (BookValidity.INVALID,BookValidity.FAIL_STOP):
            raise BookIntegrityError(symbol,status.fault_kind,'offline invalid watch blocked')
        key='orderbook:'+symbol;self.fake_client.subscriptions[key]=True
        if status.state in (BookValidity.BOOTSTRAPPING,BookValidity.RESEEDING):
            book=self.orderbooks.setdefault(symbol,self.order_book());base=100+100*status.recovery_attempts
            book.cache.extend([delta(base-2,base+2),delta(base+3,base+5)])
            await self.load_order_book(self.fake_client,key,symbol)
        else:
            book=self.orderbooks[symbol];self.handle_delta(book,delta(book['nonce']+1,book['nonce']+2))
        if not self.book_supervisor.consumable(symbol):raise BookIntegrityError(symbol,status.fault_kind or FaultKind.BOOTSTRAP,'gate closed')
        return self.orderbooks[symbol]
    async def watch_ticker(self,symbol,*args,**kwargs):
        await asyncio.sleep(.004);self._check_channel(symbol)
        return dict(bid=99.9,ask=100.1,bidVolume=2,askVolume=3,timestamp=time.time_ns()//1000000)
    async def watch_trades(self,symbol,*args,**kwargs):
        await asyncio.sleep(.004);self._check_channel(symbol)
        return [dict(price=100.1,amount=.1,side='buy',timestamp=time.time_ns()//1000000,id=None)]
    async def close(self):
        self._intentional_close=True;self.close_count+=1;self.fake_client.is_closed=True


async def eventually(condition,seconds=2):
    until=time.monotonic()+seconds
    while not condition():
        if time.monotonic()>until:raise AssertionError('offline lifecycle did not finish')
        await asyncio.sleep(.005)


def make_owner(**kwargs):
    delays=[]
    async def sleep(value):delays.append(value);await asyncio.sleep(0)
    owner=MexcStreamSupervisor((A,B),exchange_factory=lambda s:OfflineManagedMexc(s),sleep=sleep,startup_timeout_seconds=.5,**kwargs)
    return owner,delays


def test_local_reseed_preserves_other_lineage_book_and_all_healthy_tasks():
    async def run():
        o,_=make_owner(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)
        try:
            await o.start();await o.wait_active();exchange=o.exchange
            bbook=exchange.orderbooks[B];bline=o.book_supervisor.books[B].book_lineage_id;tg=o.book_supervisor.transport_generation
            atasks=list(o.streams[A]['tasks']);btasks=list(o.streams[B]['tasks'])
            bfuture=asyncio.get_running_loop().create_future();exchange.fake_client.futures['orderbook:'+B]=bfuture
            exchange.fake_client.rejections['ticker:'+B]='retained';exchange.fake_client.subscriptions['ticker:'+B]='retained'
            o.book_supervisor.invalidate(A,FaultKind.BOOK_GAP,'synthetic gap')
            assert o.book_supervisor.books[B].state is BookValidity.ACTIVE and o.streams[A]['raw_state']['bid_depth'] is None
            await eventually(lambda:bool(o.recovery_history) and 'finished_monotonic_ns' in o.recovery_history[-1])
            assert o.recovery_history[-1]['success'] and o.book_supervisor.books[A].book_lineage_id==2
            assert o.exchange is exchange and exchange.orderbooks[B] is bbook and o.book_supervisor.books[B].book_lineage_id==bline
            assert o.book_supervisor.transport_generation==tg and o.streams[B]['tasks']==btasks
            assert all(o.streams[A]['tasks'][i] is atasks[i] for i in (0,2,3,4)) and o.streams[A]['tasks'][1] is not atasks[1]
            assert exchange.fake_client.futures['orderbook:'+B] is bfuture and not bfuture.cancelled()
            assert exchange.fake_client.subscriptions['ticker:'+B]=='retained' and exchange.fake_client.rejections['ticker:'+B]=='retained'
            assert exchange.fetches==[(A,2000),(B,2000),(A,2000)]
        finally:await o.close()
    asyncio.run(run())


def test_shared_transport_invalidation_blocks_both_and_reseeds_both():
    async def run():
        o,_=make_owner(transport_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED)
        try:
            await o.start();await o.wait_active();old=o.exchange
            o.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'synthetic shared fault')
            assert all(s.state is BookValidity.INVALID for s in o.book_supervisor.books.values())
            assert all(x['raw_state']['bid_depth'] is None and x['raw_state']['best_bid'] is None for x in o.streams.values())
            await eventually(lambda:bool(o.recovery_history) and 'finished_monotonic_ns' in o.recovery_history[-1])
            assert o.recovery_history[-1]['success'] and o.exchange is not old and old.fake_client.closed()
            assert all(s.state is BookValidity.ACTIVE and s.book_lineage_id==2 for s in o.book_supervisor.books.values())
            assert o.book_supervisor.transport_generation==2 and o.exchange.fetches==[(A,2000),(B,2000)]
        finally:await o.close()
    asyncio.run(run())


def test_default_fail_stop_no_reseed_and_local_scope_only():
    async def run():
        o,_=make_owner()
        try:
            await o.start();await o.wait_active();o.book_supervisor.invalidate(A,FaultKind.BOOK_CROSSED,'synthetic crossed')
            await eventually(lambda:A not in o.streams)
            assert o.book_supervisor.books[B].state is BookValidity.ACTIVE and o.exchange.snapshot_request_count==2
            assert not o.recovery_history and len(o.contexts)==1
        finally:await o.close()
    asyncio.run(run())


def test_default_transport_fail_stop_no_new_exchange():
    async def run():
        o,_=make_owner()
        try:
            await o.start();await o.wait_active();o.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'abort')
            await eventually(lambda:not o.streams)
            assert all(s.state is BookValidity.FAIL_STOP for s in o.book_supervisor.books.values())
            assert o.exchange.snapshot_request_count==2 and len(o.contexts)==1 and not o.recovery_history
        finally:await o.close()
    asyncio.run(run())


def test_local_circuit_breaker_bounds_rest_and_exponential_backoff():
    async def run():
        o,delays=make_owner(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)
        try:
            await o.start();await o.wait_active()
            for number in (1,2):
                o.book_supervisor.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'fault '+str(number))
                await eventually(lambda:len(o.recovery_history)==number and 'finished_monotonic_ns' in o.recovery_history[-1])
                assert o.recovery_history[-1]['success']
            o.book_supervisor.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'third fault');await eventually(lambda:A not in o.streams)
            assert o.exchange.snapshot_request_count==4 and o.breakers[A].trips==1 and delays==[1,2]
            assert o.book_supervisor.books[B].state is BookValidity.ACTIVE
        finally:await o.close()
    asyncio.run(run())


def test_shared_circuit_breaker_counts_one_attempt_for_all_symbols():
    async def run():
        o,delays=make_owner(transport_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED)
        try:
            await o.start();await o.wait_active()
            for number in (1,2):
                o.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'fault')
                await eventually(lambda:len(o.recovery_history)==number and 'finished_monotonic_ns' in o.recovery_history[-1])
                assert o.recovery_history[-1]['success']
            o.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'third fault');await eventually(lambda:not o.streams)
            assert sum(e.snapshot_request_count for e in o.contexts)==6 and o.breakers['TRANSPORT'].trips==1
            assert len(o.contexts)==3 and delays==[1,2]
        finally:await o.close()
    asyncio.run(run())


def test_failed_seed_escalates_without_retry_until_success():
    async def run():
        o,_=make_owner(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)
        try:
            await o.start();await o.wait_active();o.exchange.fail_reseed=True
            o.book_supervisor.invalidate(A,FaultKind.BOOK_GAP,'fault');await eventually(lambda:A not in o.streams)
            await asyncio.sleep(.05)
            assert len(o.recovery_history)==1 and not o.recovery_history[0]['success'] and o.exchange.snapshot_request_count==3
            assert o.book_supervisor.books[A].state is BookValidity.FAIL_STOP and o.book_supervisor.books[B].state is BookValidity.ACTIVE
        finally:await o.close()
    asyncio.run(run())


def test_reset_clears_exact_symbol_hash_cache_future_and_retains_other_state():
    async def run():
        o,_=make_owner(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)
        try:
            await o.start();await o.wait_active();o._maintenance_task.cancel();await asyncio.gather(o._maintenance_task,return_exceptions=True)
            e=o.exchange;old=e.orderbooks[A];cache_delta=delta();old.cache.append(cache_delta);e._delta_received_ns[id(cache_delta)]=1
            future=asyncio.get_running_loop().create_future();e.fake_client.futures['orderbook:'+A]=future
            e.fake_client.rejections['orderbook:'+A]='old';e.fake_client.subscriptions['orderbook:'+B]='healthy'
            o.book_supervisor.invalidate(A,FaultKind.EXPLICIT_INVALIDATION,'fault');o.book_supervisor.begin_reseed(A)
            await e.reset_symbol_book(A)
            assert e.orderbooks[A] is not old and not e.orderbooks[A].cache and future.cancelled()
            assert 'orderbook:'+A not in e.fake_client.futures and 'orderbook:'+A not in e.fake_client.rejections
            assert id(cache_delta) not in e._delta_received_ns and id(old) not in e._book_symbols
            assert e.fake_client.subscriptions['orderbook:'+B]=='healthy'
        finally:await o.close()
    asyncio.run(run())


def test_symbol_reset_refuses_transport_fault():
    async def run():
        o,_=make_owner()
        try:
            await o.start();await o.wait_active();o.book_supervisor.invalidate(None,FaultKind.TRANSPORT,'abort');o.book_supervisor.begin_reseed(A)
            try:await o.exchange.reset_symbol_book(A)
            except BookIntegrityError as error:assert error.kind is FaultKind.TRANSPORT
            else:raise AssertionError('transport cannot use symbol reset')
        finally:await o.close()
    asyncio.run(run())


def test_late_retired_bootstrap_error_cannot_poison_new_context():
    async def run():
        o,_=make_owner()
        try:
            await o.start();await o.wait_active();e=o.exchange;old=e.orderbooks[A]
            gate=asyncio.Event()
            async def fail(*args):await gate.wait();raise RuntimeError('late old REST failure')
            e.fetch_order_book=fail
            task=asyncio.create_task(e.load_order_book(e.fake_client,'orderbook:'+A,A));await asyncio.sleep(0)
            e.orderbooks[A]=e.order_book();gate.set();await task
            assert o.book_supervisor.books[A].state is BookValidity.ACTIVE and not e.fake_client.rejected
            assert old is not e.orderbooks[A]
        finally:await o.close()
    asyncio.run(run())


def test_invalid_scope_policy_combinations_rejected():
    for options in (dict(book_policy=RecoveryPolicy.SHARED_EXCHANGE_RESEED),dict(transport_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED)):
        try:make_owner(**options)
        except ValueError:pass
        else:raise AssertionError('policy scope mismatch accepted')
