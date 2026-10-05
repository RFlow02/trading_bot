"""Passive observation of adopted books, with bounded off-path REST bracketing."""
import asyncio
from collections import Counter, deque
import hashlib
from pathlib import Path
import time

from common.mexc_book_protocol import apply_tail_delta
from market_data.market_files.book_integrity import BookValidity, structure_reason
from market_data.market_files.validated_mexc import ValidatedMexc, native_version, SOURCE_PINS, CCXT_VERSION
from pair_selection.selector_files.pair_metrics_updated import percentile
from research.mexc_book_coverage_fidelity import find_bracket, _comparison_side
from research.mexc_book_coverage_models import frozen_bands, delta_prices

FORMAT='MEXC_BOOK_ADOPTION_SOAK_V1'
SAMPLE_CAP=200000


def distribution(values):
    values=list(values)
    return dict(count=len(values),p50=percentile(values,.5),p95=percentile(values,.95),p99=percentile(values,.99),
                minimum=min(values) if values else None,maximum=max(values) if values else None)


def source_provenance():
    root=Path(__file__).resolve().parents[1]
    names=('common/mexc_book_protocol.py','market_data/market_files/validated_mexc.py',
           'market_data/market_files/book_integrity.py','market_data/market_files/mexc_stream_supervisor.py',
           'replay/replay_files/validated_market_models.py','replay/replay_files/validated_market_recorder.py',
           'research/mexc_adoption_probe.py','research/run_mexc_book_adoption_soak.py',
           'research/analyze_mexc_book_adoption_soak.py')
    return dict(ccxt_version=CCXT_VERSION,installed_source_sha256=SOURCE_PINS,
                repository_source_sha256={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names})


class AdoptionProbe:
    def __init__(self,symbols,settings):
        self.symbols=tuple(symbols);self.settings=settings
        self.frames={s:deque(maxlen=1500) for s in symbols};self.anchors={s:deque(maxlen=6) for s in symbols}
        self.ladders={s:dict(initial=None,final=None,maximum_bids=0,maximum_asks=0,sample_count=0) for s in symbols}
        self.last_ladder_sample={}
        self.callback_ms=deque(maxlen=SAMPLE_CAP);self.callback_count=0
        self.loop_lag_ms=deque(maxlen=SAMPLE_CAP);self.loop_sample_count=0
        self.counters=Counter(active_structural_failures=0,active_known_gap=0,invalid_depth_exposed=0,stale_lineage_exposed=0,
            rest_checks=0,rest_errors=0,rest_429_errors=0,rest_aligned=0,rest_unaligned=0,near_comparable_checks=0,
            unexplained_near_failures=0,unexplained_presence=0,unexplained_material_quantity=0)
        self.checks=deque(maxlen=100);self.errors=deque(maxlen=30)
        self.aligned_by_symbol=Counter();self.post_fault_aligned=Counter()

    def observe_delta(self,exchange,book,delta,received):
        symbol=exchange._book_symbols.get(id(book));status=exchange.book_supervisor.books.get(symbol)
        if status is None or status.state is not BookValidity.ACTIVE:return
        self.frames[symbol].append(dict(from_version=native_version(delta,['fromVersion','version','r']),
            to_version=native_version(delta,['toVersion','version','r']),received_monotonic_ns=received,delta=delta,
            book_lineage_id=status.book_lineage_id,transport_generation=status.transport_generation))
        self.observe_ladder(exchange,symbol)

    def observe_ladder(self,exchange,symbol,force=False):
        status=exchange.book_supervisor.books[symbol];book=exchange.orderbooks.get(symbol)
        if status.state is not BookValidity.ACTIVE or book is None:return
        ladder=self.ladders[symbol]
        for side in ('bids','asks'):ladder['maximum_'+side]=max(ladder['maximum_'+side],len(book[side]))
        now=time.monotonic_ns();last=self.last_ladder_sample.get(symbol)
        if not force and last and last[0]==status.book_lineage_id and now-last[1]<1000000000:return
        self.last_ladder_sample[symbol]=(status.book_lineage_id,now)
        if structure_reason(book):self.counters['active_structural_failures']+=1
        if book.get('nonce')!=status.nonce or id(book)!=status.seed_object_id:self.counters['stale_lineage_exposed']+=1
        counts={}
        for side in ('bids','asks'):
            touch=book[side][0][0] if book[side] else 0
            cutoff=touch*(1-self.settings.band_bps/10000 if side=='bids' else 1+self.settings.band_bps/10000)
            inside=sum(1 for row in book[side] if row[0]>=cutoff) if side=='bids' else sum(1 for row in book[side] if row[0]<=cutoff)
            counts[side]=dict(total=len(book[side]),inside_record_band=inside,outside_record_band=len(book[side])-inside)
        ladder['sample_count']+=1
        if ladder['initial'] is None:ladder['initial']=counts
        ladder['final']=counts
        anchors=self.anchors[symbol]
        if not anchors or anchors[-1]['book_lineage_id']!=status.book_lineage_id or now-anchors[-1]['monotonic_ns']>=1000000000:
            # Six analysis-only anchors in RAM; raw capture uses a separate direct band copy.
            anchors.append(dict(nonce=book['nonce'],bids=[list(x[:2]) for x in book['bids']],asks=[list(x[:2]) for x in book['asks']],
                book_lineage_id=status.book_lineage_id,transport_generation=status.transport_generation,monotonic_ns=now))

    async def rest_check(self,owner,symbol,phase='periodic',fault_id=None,alignment_timeout=2):
        self.counters['rest_checks']+=1;exchange=owner.exchange
        status=owner.book_supervisor.books[symbol];lineage=status.book_lineage_id;transport=status.transport_generation
        row=dict(symbol=symbol,phase=phase,fault_id=fault_id,book_lineage_id=lineage,transport_generation=transport,
                 aligned=False,near_comparable=False,near_failures=0,reason=None)
        try:
            if status.state is not BookValidity.ACTIVE:raise ValueError('BOOK_NOT_ACTIVE')
            reference=await asyncio.wait_for(exchange.fetch_order_book(symbol,2000,{}),exchange.timeout/1000)
            completed=time.monotonic_ns();nonce=reference.get('nonce');row['reference_nonce']=nonce
            if structure_reason(reference):raise ValueError('INVALID_REST_REFERENCE')
            anchors=[a for a in self.anchors[symbol] if a['book_lineage_id']==lineage and a['transport_generation']==transport and a['nonce']<=nonce]
            if not anchors:raise ValueError('NO_VALID_ANCHOR_BEFORE_REFERENCE')
            anchor=anchors[-1];bracket=None;events=[]
            until=time.monotonic()+alignment_timeout
            while True:
                if owner.exchange is not exchange or status.state is not BookValidity.ACTIVE or status.book_lineage_id!=lineage:
                    raise ValueError('LINEAGE_CHANGED_DURING_REFERENCE')
                events=[e for e in self.frames[symbol] if e['book_lineage_id']==lineage and e['transport_generation']==transport and e['to_version']>anchor['nonce']]
                bracket=find_bracket(anchor['nonce'],events,nonce,completed,alignment_timeout)
                if bracket['aligned'] or time.monotonic()>=until:break
                await asyncio.sleep(.02)
            row['bracket']={k:v for k,v in bracket.items() if k not in ('pre_event_indices','next_event_index')}
            if not bracket['aligned']:raise ValueError(bracket['reason'])
            model=exchange.order_book(anchor)
            for index in bracket['pre_event_indices']:apply_tail_delta(exchange,model,events[index]['delta'])
            if model['nonce']!=bracket['pre_version']:raise ValueError('RECONSTRUCTION_NONCE_MISMATCH')
            next_event=events[bracket['next_event_index']]
            # Frozen for THIS check at its authoritative REST midpoint; does not drift within a check.
            bands=frozen_bands(reference,1,.5);mid=bands['midpoint'];width=mid*10/10000
            near=reference['bids'][-1][0]<=mid-width and reference['asks'][-1][0]>=mid+width
            config=dict(quantity_relative_tolerance=.01,near_touch_band_bps=10,mismatch_example_limit=3)
            sides={side:_comparison_side(model,reference,side,bands,set(delta_prices(next_event['delta'],side)),
                       True,bracket['straddles'],mid,config) for side in ('bids','asks')}
            eligible_near={}
            for side in ('bids','asks'):
                touched=set(delta_prices(next_event['delta'],side)) if bracket['straddles'] else set()
                prices={level[0] for source in (model,reference) for level in source[side] if abs(level[0]-mid)<=width}
                eligible_near[side]=len(prices-touched)
            near=near and all(eligible_near.values())
            row.update(aligned=True,near_comparable=near,reference_midpoint=mid,
                comparison_band='REST_MIDPOINT_50_BPS_FROZEN_PER_CHECK',near_touch_band_bps=10,
                quantity_relative_tolerance=.01,eligible_near_levels=eligible_near,sides=sides)
            row['near_failures']=sum(x['unexplained_near_touch'][k] for x in sides.values() for k in ('WS_ONLY','REST_ONLY','MATERIAL_QUANTITY_MISMATCH'))
            self.counters['rest_aligned']+=1;self.aligned_by_symbol[symbol]+=1
            if near:
                self.counters['near_comparable_checks']+=1;self.counters['unexplained_near_failures']+=row['near_failures']
                if fault_id is not None:self.post_fault_aligned[str(fault_id)+'|'+symbol]+=1
            for side in sides.values():
                self.counters['unexplained_presence']+=side['counts']['UNEXPLAINED']['WS_ONLY']+side['counts']['UNEXPLAINED']['REST_ONLY']
                self.counters['unexplained_material_quantity']+=side['counts']['UNEXPLAINED']['MATERIAL_QUANTITY_MISMATCH']
        except ValueError as error:row['reason']=str(error)
        except Exception as error:
            row['reason']=f'{type(error).__name__}: {error}';self.counters['rest_errors']+=1;self.errors.append(row['reason'])
            if '429' in str(error):self.counters['rest_429_errors']+=1
        if not row['aligned']:self.counters['rest_unaligned']+=1
        self.checks.append(row);return row


class ProbedValidatedMexc(ValidatedMexc):
    """All live maintenance delegates to the production adapter."""
    def __init__(self,config=None,*,supervisor,probe):
        super().__init__(config,supervisor=supervisor);self.probe=probe
        self.http_request_count=0;self.http_429_count=0;self.http_throttler_error_count=0
    async def fetch(self,url,method='GET',headers=None,body=None):
        self.http_request_count+=1
        try:return await super().fetch(url,method,headers,body)
        except Exception as error:
            if '429' in str(error):self.http_429_count+=1
            if 'RateLimit' in type(error).__name__ or 'throttl' in str(error).lower():self.http_throttler_error_count+=1
            raise
    def handle_order_book(self,client,message):
        started=time.monotonic_ns()
        try:return super().handle_order_book(client,message)
        finally:
            self.probe.callback_ms.append((time.monotonic_ns()-started)/1e6);self.probe.callback_count+=1
    def handle_delta(self,book,delta):
        before=book.get('nonce');received=self._delta_received_ns.get(id(delta),time.monotonic_ns())
        try:result=super().handle_delta(book,delta)
        except Exception as error:
            symbol=self._book_symbols.get(id(book));status=self.book_supervisor.books.get(symbol)
            if status is not None and status.state is BookValidity.ACTIVE and getattr(error,'reason',None) in ('GAP','OVERLAP','BACKWARDS','UNKNOWN'):
                self.probe.counters['active_known_gap']+=1
            raise
        if book.get('nonce')!=before:self.probe.observe_delta(self,book,delta,received)
        return result
