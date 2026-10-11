"""Bounded diagnostics around the native pinned public HTTP client; no new client."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from aiohttp import TraceConfig
from market_data.market_files.mexc_feed_evidence import sample_receive_clock


class PublicRESTRecorder:
    """Public GET allowlist, original outcomes and native connection reuse evidence.

    Output capacity is checked after the native HTTP response was parsed. This is
    an evidence bound, not a claim that HTTP transport bodies have a byte limit.
    Request attempts include failures. Native retries must remain disabled.
    """

    def __init__(self, source, output, *, max_requests, max_bytes):
        if type(max_requests) is not int or not 1<=max_requests<=64:
            raise ValueError('bounded public request capacity required')
        if type(max_bytes) is not int or not 1024<=max_bytes<=8*1024*1024:
            raise ValueError('bounded REST evidence capacity required')
        self.source=source
        self.output=Path(output)
        self.max_requests,self.max_bytes=max_requests,max_bytes
        self.requests=self.bytes=self.connections=self.reuses=0
        if self.output.exists(): raise ValueError('REST evidence already exists')
        self.original=source.fetch2
        source.open()  # The existing native owner creates its keep-alive session.
        trace=TraceConfig()
        async def connected(*args): self.connections+=1
        async def reused(*args): self.reuses+=1
        trace.on_connection_create_end.append(connected)
        trace.on_connection_reuseconn.append(reused)
        trace.freeze()
        source.session.trace_configs.append(trace)
        source.fetch2=self.fetch2

    def _check(self,path,api,method,params):
        if any(getattr(self.source,key,None) for key in ('apiKey','secret','password','uid')):
            raise ValueError('PUBLIC_RUNNER_CREDENTIALS_FORBIDDEN')
        if list(api)!=['spot','public'] or method!='GET' or path not in ('time','exchangeInfo','depth','trades','aggTrades'):
            raise ValueError('PUBLIC_RUNNER_REST_PATH_FORBIDDEN')
        if set(params)-{'symbol','limit'} or self.source.options.get('maxRetriesOnFailure',0)!=0:
            raise ValueError('PUBLIC_RUNNER_RETRY_OR_PARAMETERS_FORBIDDEN')
        if params.get('symbol') not in (None,'ETHUSDT') or (path in ('depth','trades','aggTrades') and params.get('symbol')!='ETHUSDT'):
            raise ValueError('PUBLIC_RUNNER_SYMBOL_FORBIDDEN')
        if path=='time' and params: raise ValueError('PUBLIC_CLOCK_PARAMETERS_FORBIDDEN')
        limit_cap=5000 if path=='depth' else 1000
        if 'limit' in params and (type(params['limit']) is not int or not 1<=params['limit']<=limit_cap):
            raise ValueError('PUBLIC_RUNNER_REST_LIMIT_INVALID')
        if self.requests>=self.max_requests: raise ValueError('PUBLIC_RUNNER_REQUEST_CAPACITY_EXCEEDED')

    async def fetch2(self,path,api='public',method='GET',params=None,headers=None,body=None,config=None):
        params={} if params is None else params
        self._check(path,api,method,params)
        if headers is not None or body is not None: raise ValueError('PUBLIC_RUNNER_CUSTOM_REQUEST_FORBIDDEN')
        self.requests+=1
        row=dict(index=self.requests,path=path,api=list(api),method=method,params=dict(params),
            before=asdict(sample_receive_clock()),connections_before=self.connections,reuses_before=self.reuses)
        try:
            result=await self.original(path,api,method,params,headers,body,{} if config is None else config)
            row.update(status='RECEIVED',response=result)
            return result
        except BaseException as error:
            row.update(status='REJECTED',reason=type(error).__name__+': '+str(error))
            raise
        finally:
            row.update(after=asdict(sample_receive_clock()),connections_after=self.connections,reuses_after=self.reuses)
            payload=json.dumps(row,allow_nan=False,separators=(',',':')).encode()
            if self.bytes+len(payload)+1>self.max_bytes:
                raise ValueError('PUBLIC_RUNNER_REST_EVIDENCE_CAPACITY_EXCEEDED')
            with self.output.open('ab') as stream:
                if stream.write(payload+b'\n')!=len(payload)+1: raise OSError('incomplete REST evidence write')
                stream.flush()
            self.bytes+=len(payload)+1

    def summary(self):
        return dict(requests=self.requests,evidence_bytes=self.bytes,connections=self.connections,
            connection_reuses=self.reuses,sha256=hashlib.sha256(self.output.read_bytes()).hexdigest() if self.output.exists() else None,
            response_body_limit_enforced_before_parse=False)


def compare_trades(stream_trades, rest_trades):
    """Exact raw ID AND economics only. No insertion, fill or completeness claim.

    Missing IDs or REST aggregation cannot establish identity. Finite recent
    list coverage is unknown, so absence is only potentially missing.
    """
    from decimal import Decimal
    def identity(row):
        identifier=row.get('id')
        if not isinstance(identifier,str) or not identifier: return None
        try:
            timestamp, maker = row['time'], row['isBuyerMaker']
            price, quantity = Decimal(str(row['price'])),Decimal(str(row['qty']))
            if (type(timestamp) is not int or timestamp<0 or type(maker) is not bool
                    or not price.is_finite() or not quantity.is_finite() or price<=0 or quantity<=0):
                return None
            return identifier,timestamp,price,quantity,maker
        except (KeyError,ValueError,TypeError): return None
    rest={}
    ambiguous=set()
    for row in rest_trades:
        key=identity(row)
        if key is None: continue
        if key[0] in rest and rest[key[0]]!=key: ambiguous.add(key[0])
        rest[key[0]]=key
    result=dict(verified=0,not_comparable=0,potentially_missing=0,identity_conflicts=0,
        rest_rows=len(rest_trades),rest_comparable_ids=len(rest),retention_coverage_proven=False,
        inserted_events=0,retroactive_fills=0)
    for row in stream_trades:
        key=identity(row)
        if key is None or not rest or key[0] in ambiguous: result['not_comparable']+=1
        elif key[0] not in rest: result['potentially_missing']+=1
        elif rest[key[0]]==key: result['verified']+=1
        else: result['identity_conflicts']+=1
    return result
