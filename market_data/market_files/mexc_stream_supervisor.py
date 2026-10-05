"""Opt-in bounded recovery; transport and book-local faults have different scopes."""
import asyncio
from collections import deque
import time

from market_data.market_files.book_integrity import (
    BookSupervisor,BookValidity,FaultKind,BookIntegrityError,RecoveryPolicy,RecoveryLimits,RecoveryBreaker,
)
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_files.mexc_client import start_market_streams,stop_market_streams,get_stream_failure,depth_loop


class MexcStreamSupervisor:
    def __init__(self,symbols,*,book_policy=RecoveryPolicy.FAIL_STOP,transport_policy=RecoveryPolicy.FAIL_STOP,
                 limits=RecoveryLimits(),exchange_factory=None,recorder=None,startup_timeout_seconds=90,
                 sleep=asyncio.sleep,clock=time.monotonic):
        self.symbols=tuple(symbols)
        if not self.symbols or len(set(self.symbols))!=len(self.symbols): raise ValueError('distinct symbols required')
        if startup_timeout_seconds<=0: raise ValueError('positive validation timeout required')
        self.book_supervisor=BookSupervisor(book_policy=book_policy,transport_policy=transport_policy)
        self.exchange_factory=exchange_factory or (lambda supervisor:ValidatedMexc(
            {'newUpdates':True,'enableRateLimit':True,'timeout':20000},supervisor=supervisor))
        self.recorder=recorder
        self.startup_timeout_seconds=startup_timeout_seconds
        self.sleep,self.clock=sleep,clock
        self.breakers={'TRANSPORT':RecoveryBreaker(limits)}
        self.streams={};self.wanted=set(self.symbols);self.exchange=None;self.contexts=[]
        self.pending=deque();self.recovery_history=[];self.errors=[]
        self.hold_until={};self._transport_pending=False;self._recovering=set();self._recovering_transport=False
        self._maintenance_task=None;self._closed=False;self._started=False
        self.book_supervisor.listeners.append(self._transition)

    def _transition(self,row):
        if row['state']!='INVALID': return
        if row['fault_kind']=='TRANSPORT':
            if not self._transport_pending and not self._recovering_transport:
                self.pending.append(dict(row));self._transport_pending=True
        elif row['symbol'] not in self._recovering:
            self.pending.append(dict(row))

    def defer_recovery(self,symbol,seconds,kind):
        if seconds<0: raise ValueError('nonnegative imposed hold required')
        key='TRANSPORT' if FaultKind(kind) is FaultKind.TRANSPORT else symbol
        self.hold_until[key]=self.clock()+seconds

    async def _new_exchange(self):
        exchange=self.exchange_factory(self.book_supervisor)
        if exchange.book_supervisor is not self.book_supervisor: raise ValueError('factory must share the supervisor')
        self.contexts.append(exchange)
        if any(getattr(exchange,key,None) for key in ('apiKey','secret','password','uid')): raise ValueError('public-only streams required')
        await asyncio.wait_for(exchange.load_markets(),self.startup_timeout_seconds)
        for symbol in self.wanted:
            if exchange.market(symbol).get('spot') is not True: raise ValueError('public spot symbol unavailable: '+symbol)
        return exchange

    async def start(self):
        if self._started or self._closed: raise RuntimeError('supervisor cannot start twice or after close')
        self._started=True
        try:
            self.exchange=await self._new_exchange()
            self.streams=await start_market_streams(self.exchange,self.symbols,recorder=self.recorder)
            self._maintenance_task=asyncio.create_task(self._maintain(),name='mexc-scoped-supervision')
        except BaseException:
            await self.close();raise
        return self.streams

    async def wait_active(self,symbols=None,old_lineages=None):
        symbols=tuple(self.wanted if symbols is None else symbols)
        deadline=time.monotonic()+self.startup_timeout_seconds
        while time.monotonic()<deadline:
            statuses=[self.book_supervisor.register(symbol) for symbol in symbols]
            if all(s.state is BookValidity.ACTIVE and (old_lineages is None or s.book_lineage_id>old_lineages[s.symbol]) for s in statuses): return
            for status in statuses:
                if status.state in (BookValidity.INVALID,BookValidity.FAIL_STOP):
                    raise BookIntegrityError(status.symbol,status.fault_kind or FaultKind.BOOTSTRAP,status.invalidation_reason or 'VALIDATION_FAILED')
                stream=self.streams.get(status.symbol)
                if stream and get_stream_failure(stream): raise RuntimeError(get_stream_failure(stream))
            await asyncio.sleep(.01)
        raise TimeoutError('authoritative seed/two-push integrity gate timed out; not a silence-derived version gap')

    async def _stop(self,symbols,*,remove_wanted=False):
        subset={symbol:self.streams[symbol] for symbol in symbols if symbol in self.streams}
        if subset: await stop_market_streams(subset)
        for symbol in subset: self.streams.pop(symbol,None)
        if remove_wanted: self.wanted.difference_update(symbols)

    async def _terminal(self,symbols,reason):
        for symbol in symbols:
            raw=self.book_supervisor.raw_states.get(symbol)
            if raw is not None:
                raw.update(bid_depth=None,ask_depth=None,depth_timestamp_ms=None,depth_received_ms=None)
            self.book_supervisor.transition(symbol,BookValidity.FAIL_STOP,reason=reason)
        await self._stop(symbols,remove_wanted=True)

    async def _recover(self,row):
        transport=row['fault_kind']=='TRANSPORT'
        if transport:
            self._transport_pending=False
            symbols=sorted(self.wanted)
            self.pending=deque(x for x in self.pending if x['fault_kind']!='TRANSPORT')
            policy=self.book_supervisor.transport_policy
            key='TRANSPORT'
        else:
            if row['symbol'] not in self.wanted: return
            status=self.book_supervisor.books[row['symbol']]
            if status.fault_kind is FaultKind.TRANSPORT: return  # shared event owns this scope
            symbols=[row['symbol']];policy=self.book_supervisor.book_policy;key=symbols[0]
        if not symbols: return
        if policy is RecoveryPolicy.FAIL_STOP:
            await self._terminal(symbols,row.get('reason') or 'FAIL_STOP_POLICY');return
        breaker=self.breakers.setdefault(key,RecoveryBreaker(self.breakers['TRANSPORT'].limits))
        delay=breaker.reserve(self.clock())
        if delay is None:
            await self._terminal(symbols,'RECOVERY_CIRCUIT_BREAKER');return
        self._recovering.update(symbols);self._recovering_transport=transport
        old={symbol:self.book_supervisor.books[symbol].book_lineage_id for symbol in symbols}
        record=dict(fault_kind=row['fault_kind'],affected_symbols=symbols,scope_key=key,
            started_monotonic_ns=time.monotonic_ns(),fault_monotonic_ns=row['monotonic_ns'],
            old_lineages=old,old_transport_generation=self.book_supervisor.transport_generation,
            requested_backoff_seconds=delay,success=False,error=None)
        self.recovery_history.append(record)
        try:
            if transport:
                await self._stop(symbols)
                await asyncio.wait_for(self.exchange.close(),self.startup_timeout_seconds)
            else:
                old_task=self.streams[symbols[0]]['tasks'][1]
                old_task.cancel();await asyncio.gather(old_task,return_exceptions=True)
            await self.sleep(max(delay,self.hold_until.pop(key,self.clock())-self.clock()))
            for symbol in symbols: self.book_supervisor.begin_reseed(symbol)
            if transport:
                self.exchange=await self._new_exchange()
                self.streams.update(await start_market_streams(self.exchange,symbols,recorder=self.recorder))
            else:
                symbol=symbols[0]
                await self.exchange.reset_symbol_book(symbol)
                stream=self.streams[symbol]
                args={} if self.recorder is None else dict(recorder=self.recorder,stream_generation=self.recorder.generation_for(symbol))
                stream['tasks'][1]=asyncio.create_task(depth_loop(self.exchange,symbol,stream['raw_state'],**args),name=symbol+':depth')
            await self.wait_active(symbols,old)
            record.update(success=True,new_lineages={s:self.book_supervisor.books[s].book_lineage_id for s in symbols},
                new_transport_generation=self.book_supervisor.transport_generation)
        except asyncio.CancelledError:
            record['error']='CancelledError: recovery interrupted';raise
        except Exception as error:
            record['error']=f'{type(error).__name__}: {error}';self.errors.append(record['error'])
            if not transport and any(self.book_supervisor.books[s].fault_kind is FaultKind.TRANSPORT for s in symbols):
                pass  # all shared books already invalid; queued transport recovery owns escalation
            else: await self._terminal(symbols,'RECOVERY_FAILED: '+record['error'])
        finally:
            record['finished_monotonic_ns']=time.monotonic_ns()
            record['recovery_seconds']=(record['finished_monotonic_ns']-record['fault_monotonic_ns'])/1e9
            self._recovering.difference_update(symbols);self._recovering_transport=False

    async def _maintain(self):
        try:
            while not self._closed:
                if self.pending: await self._recover(self.pending.popleft())
                else:
                    for symbol,stream in list(self.streams.items()):
                        failure=get_stream_failure(stream)
                        status=self.book_supervisor.books[symbol]
                        if failure and status.state not in (BookValidity.INVALID,BookValidity.FAIL_STOP):
                            # A consumer task error is not evidence of a transport or native book gap.
                            self.errors.append(failure)
                            self.book_supervisor.invalidate(symbol,FaultKind.EXPLICIT_INVALIDATION,'CONSUMER_TASK_FAILURE: '+failure)
                            await self._terminal([symbol],failure)
                await asyncio.sleep(.02)
        except asyncio.CancelledError: raise
        except Exception as error:
            self.errors.append(f'{type(error).__name__}: supervision failed: {error}')
            for symbol in list(self.wanted):
                self.book_supervisor.invalidate(symbol,FaultKind.EXPLICIT_INVALIDATION,'SUPERVISION_FAILURE')
            await self._terminal(list(self.wanted),'SUPERVISION_FAILURE')

    async def close(self):
        if self._closed:return
        self._closed=True
        if self._maintenance_task is not None:
            self._maintenance_task.cancel();await asyncio.gather(self._maintenance_task,return_exceptions=True)
        await self._stop(list(self.streams))
        for exchange in self.contexts:
            try:await asyncio.wait_for(exchange.close(),self.startup_timeout_seconds)
            except Exception as error:self.errors.append(f'{type(error).__name__}: cleanup: {error}')
        if self._transition in self.book_supervisor.listeners:self.book_supervisor.listeners.remove(self._transition)
