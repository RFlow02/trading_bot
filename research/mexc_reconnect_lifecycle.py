"""Passive lifecycle evidence; transport and maintained-book lineage are separate."""
from collections import Counter,deque
from copy import deepcopy
import hashlib
import json
import time

from research.mexc_book_coverage_fidelity import _comparison_side, find_bracket
from research.mexc_book_coverage_models import delta_prices, frozen_bands, native_relation, structural_state
from research.mexc_book_instrumentation import freeze_snapshot
from research.mexc_book_patch import PatchedInstrumentedMexc

NATIVE_COLUMNS = ('from_version','to_version','previous_to_version','received_monotonic_ns','classification','gap_size','transport_generation','book_lineage')
STRUCTURE_COLUMNS = ('monotonic_ns','nonce','book_lineage','transport_generation','best_bid','best_ask','crossed','valid','bids_sorted','asks_sorted','empty_bid','empty_ask','finite_positive','rollback','duplicate_application','tail_matches')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def key_state(exchange):
    return {key:dict(object_id=id(book),nonce=book.get('nonce'),cache_length=len(getattr(book,'cache',[]))) for key,book in exchange.orderbooks.items()}


def band_snapshot(book,bands,near_bps):
    frozen=freeze_snapshot(book)
    state=structural_state(frozen)
    midpoint=(state['best_bid']+state['best_ask'])/2 if state['best_bid'] is not None and state['best_ask'] is not None else None
    levels={side:[[p,q] for p,q in frozen[side] if bands['full_lower']<=p<=bands['full_upper']] for side in ('bids','asks')}
    near={side:[[p,q] for p,q in frozen[side] if midpoint and abs((p-midpoint)/midpoint*10000)<=near_bps] for side in ('bids','asks')}
    return dict(nonce=frozen['nonce'],object_id=id(book),best_bid=state['best_bid'],best_ask=state['best_ask'],
        structurally_valid=state['valid'],band_levels=levels,near_touch_levels=near,full_state_sha256=digest(frozen))


def stale_provenance(example,before,post_events,touched_prices=None):
    side,price=example['side'],example['price']
    old=dict(before['band_levels'][side])
    touched=price in touched_prices[side] if touched_prices is not None else any(price in delta_prices(event['delta'],side) for event in post_events)
    present=price in old
    kind=example['kind']
    return dict(**example,present_before_disconnect=present,pre_disconnect_quantity=old.get(price),
        same_quantity_as_before=present and old[price]==example['model_quantity'],
        post_reconnect_price_touched=touched,rest_says_disappeared=kind=='WS_ONLY',
        rest_says_quantity_changed=kind=='QUANTITY_MISMATCH',
        stale_survival_candidate=kind=='WS_ONLY' and present and old[price]==example['model_quantity'] and not touched,
        missed_quantity_update_candidate=kind=='QUANTITY_MISMATCH' and present and old[price]==example['model_quantity'] and not touched,
        blackout_appearance_candidate=kind=='REST_ONLY' and not present and not touched,
        claim_limit='Candidate from observed pre/post state; no observation of exact blackout creation/deletion time')


def compare_actual_state(state,reference,bracket,events,bands,config):
    aligned=bracket['aligned'] and structural_state(reference)['valid']
    next_event=events[bracket['next_event_index']] if bracket['next_event_index'] is not None else None
    touched={side:set(delta_prices(next_event['delta'],side)) if next_event else set() for side in ('bids','asks')}
    midpoint=(reference['bids'][0][0]+reference['asks'][0][0])/2 if reference['bids'] and reference['asks'] else None
    width=midpoint*config['near_touch_band_bps']/10000 if midpoint else None
    near_comparable=bool(midpoint and bands['full_lower']<=midpoint-width and midpoint+width<=bands['full_upper'] and
                         reference['bids'][-1][0]<=midpoint-width and reference['asks'][-1][0]>=midpoint+width)
    return dict(aligned=aligned,bracket=bracket,near_touch_fully_comparable=near_comparable,
        reference_midpoint=midpoint,reference_valid=structural_state(reference)['valid'],
        sides={side:_comparison_side(state,reference,side,bands,touched[side],aligned,bracket['straddles'],midpoint,config) for side in ('bids','asks')})


def classify_all_provenance(state,reference,comparison,events,bands,config,before,touched_prices):
    """Classify every unexplained difference, persist uncapped counts/bounded examples."""
    bracket=comparison['bracket']
    next_event=events[bracket['next_event_index']] if bracket['next_event_index'] is not None else None
    counts={}; examples=[]
    for side in ('bids','asks'):
        local=dict(config,mismatch_example_limit=len(state[side])+len(reference[side]))
        next_touched=set(delta_prices(next_event['delta'],side)) if next_event else set()
        full=_comparison_side(state,reference,side,bands,next_touched,comparison['aligned'],bracket['straddles'],
                              comparison['reference_midpoint'],local)
        matrix=Counter(); classes=Counter(); classified=Counter()
        for difference in full['examples']:
            if difference['label']!='UNEXPLAINED': continue
            result=stale_provenance(difference,before,[],touched_prices)
            classified[result['kind']]+=1
            pattern=f"{result['kind']}|before={result['present_before_disconnect']}|same={result['same_quantity_as_before']}|post_touched={result['post_reconnect_price_touched']}"
            matrix[pattern]+=1
            for key in ('stale_survival_candidate','missed_quantity_update_candidate','blackout_appearance_candidate'):
                classes[key]+=int(result[key])
            if len(examples)<config['stale_example_limit']: examples.append(result)
        counts[side]=dict(classified_difference_counts=dict(classified),provenance_patterns=dict(matrix),candidate_counts=dict(classes))
        for kind in ('WS_ONLY','REST_ONLY','QUANTITY_MISMATCH'):
            if classified[kind]!=comparison['sides'][side]['counts']['UNEXPLAINED'][kind]:
                raise ValueError('uncapped provenance classification differs from fidelity counts')
    return counts,examples


class LifecycleEvidence:
    def __init__(self,config):
        self.config=config
        self.timeline=[]; self.native=[]; self.structures=[]; self.acks=[]; self.seeds=[]; self.outages=[]
        self.transports=[]; self.lineages=[]; self.watcher_errors=[]; self.callback_ms=[]
        self.journal=deque(maxlen=config['max_journal_events'])
        self.anchors=deque(maxlen=config['rolling_anchor_count'])
        self.bands=None; self.book=None; self.book_runtime=None; self.lineage=0; self.transport=0
        self.raw_tails={}; self.clients=[]; self.decoded_hash=hashlib.sha256(); self.last_raw_index=-1
        self.origin_ns=None; self.last_anchor_ns=0; self.last_application={}

    def event(self,kind,**details):
        row=dict(kind=kind,monotonic_ns=time.monotonic_ns(),**details)
        self.timeline.append(row)
        return row

    def observe_client(self,client,runtime_id):
        for row,original in zip(self.transports,self.clients):
            if original is client:
                self.transport=row['transport_generation']; return self.transport
        self.transport=len(self.transports)+1
        self.transports.append(dict(transport_generation=self.transport,client_object_id=id(client),runtime_id=runtime_id,
                                    created_monotonic_ns=time.monotonic_ns(),connected_monotonic_ns=None))
        self.clients.append(client)
        self.event('TRANSPORT_GENERATION',transport_generation=self.transport,client_object_id=id(client),runtime_id=runtime_id)
        return self.transport

    def observe_book(self,book,runtime_id,reason='OBSERVED_OBJECT_CREATION_OR_REPLACEMENT'):
        if book is None: return self.lineage
        if book is not self.book or runtime_id!=self.book_runtime:
            old=id(self.book) if self.book is not None else None
            self.book=book; self.book_runtime=runtime_id; self.lineage+=1
            self.journal.clear(); self.anchors.clear(); self.last_anchor_ns=0
            self.lineages.append(dict(book_lineage=self.lineage,book_object_id=id(book),runtime_id=runtime_id,
                                      first_nonce=book.get('nonce'),authoritative_seed_count=0))
            self.event('BOOK_GENERATION_BOUNDARY',book_lineage=self.lineage,reason=reason,old_object_id=old,
                       new_object_id=id(book),nonce=book.get('nonce'),runtime_id=runtime_id)
        return self.lineage

    def authoritative_seed(self,book,snapshot,runtime_id,attempt):
        self.observe_book(book,runtime_id)
        if self.lineages[-1]['authoritative_seed_count']:
            old=self.lineage; self.lineage+=1
            self.lineages.append(dict(book_lineage=self.lineage,book_object_id=id(book),runtime_id=runtime_id,
                                      first_nonce=snapshot['nonce'],authoritative_seed_count=0))
            self.journal.clear(); self.anchors.clear(); self.last_anchor_ns=0
            self.event('BOOK_GENERATION_BOUNDARY',book_lineage=self.lineage,previous_lineage=old,
                       reason='AUTHORITATIVE_REST_RESEED',old_object_id=id(book),new_object_id=id(book),nonce=snapshot['nonce'])
        self.lineages[-1]['authoritative_seed_count']+=1
        if self.bands is None: self.bands=frozen_bands(snapshot,100,self.config['depth_band_percent'])
        row=dict(book_lineage=self.lineage,transport_generation=self.transport,book_object_id=id(book),
            snapshot=freeze_snapshot(snapshot),snapshot_sha256=digest(freeze_snapshot(snapshot)),
            snapshot_depth={side:len(snapshot[side]) for side in ('bids','asks')},
            old_nonce=book.get('nonce'),selected_index=attempt['selected_index'],buffered_ranges=deepcopy(attempt['buffered_ranges']),
            selected_delta=deepcopy(attempt['buffered_deltas'][attempt['selected_index']]) if attempt['selected_index']<len(attempt['buffered_deltas']) else None,
            selected_monotonic_ns=attempt['selected_monotonic_ns'],first_applied=None,resulting_state=None)
        self.seeds.append(row)
        self.event('AUTHORITATIVE_DEEP_SEED',book_lineage=self.lineage,transport_generation=self.transport,
                   snapshot_nonce=snapshot['nonce'],depth=row['snapshot_depth'])

    def native_frame(self,row,delta,book,runtime_id):
        if '_lifecycle_index' in row: return
        if len(self.native)>=self.config['max_native_frames_per_trial']:
            raise RuntimeError('bounded native capacity exceeded; no silent drop')
        self.observe_book(book,runtime_id)
        previous=self.raw_tails.get(self.lineage)
        kind,gap=native_relation(row['from_version'],row['to_version'],previous)
        self.raw_tails[self.lineage]=row['to_version']
        row['_lifecycle_index']=len(self.native); row['_book_lineage']=self.lineage
        self.native.append([row['from_version'],row['to_version'],previous,row['received_monotonic_ns'],kind,gap,self.transport,self.lineage])
        frozen=deepcopy(delta)
        self.decoded_hash.update(json.dumps(frozen,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n')
        self.last_raw_index=row['_lifecycle_index']
        self.journal.append(dict(index=self.last_raw_index,from_version=row['from_version'],to_version=row['to_version'],
            received_monotonic_ns=row['received_monotonic_ns'],book_lineage=self.lineage,transport_generation=self.transport,delta=frozen))
        if self.outages:
            outage=self.outages[-1]
            if outage.get('resume_started_monotonic_ns') and self.transport!=outage['old_transport_generation'] and not outage.get('first_native_push'):
                outage['first_native_push']=dict(from_version=row['from_version'],to_version=row['to_version'],classification=kind,gap_size=gap,
                    received_monotonic_ns=row['received_monotonic_ns'],book_lineage=self.lineage,transport_generation=self.transport)
                self.event('FIRST_NATIVE_AFTER_RECONNECT',**outage['first_native_push'])
            if outage.get('resume_started_monotonic_ns') and self.transport!=outage['old_transport_generation']:
                touched=outage.setdefault('post_reconnect_touch_first_ns',dict(bids={},asks={}))
                for side in ('bids','asks'):
                    for price in delta_prices(frozen,side):
                        if self.bands and self.bands['full_lower']<=price<=self.bands['full_upper']:
                            touched[side].setdefault(str(price),row['received_monotonic_ns'])

    def anchor(self,book,force=False):
        now=time.monotonic_ns()
        if type(book.get('nonce')) is not int: return
        if force or now-self.last_anchor_ns>=self.config['rolling_anchor_interval_seconds']*1e9:
            self.anchors.append(dict(monotonic_ns=now,last_raw_index=self.last_raw_index,book_lineage=self.lineage,
                                     snapshot=freeze_snapshot(book)))
            self.last_anchor_ns=now

    def application(self,book,row,previous):
        application=row['applications'][-1]
        if not application['applied']: return
        state=structural_state(book); after=book.get('nonce'); now=time.monotonic_ns()
        identity=(self.lineage,row['_lifecycle_index'])
        duplicate=identity in self.last_application
        self.last_application[identity]=True
        rollback=type(previous) is int and type(after) is int and after<previous
        self.structures.append([now,after,self.lineage,self.transport,state['best_bid'],state['best_ask'],state['crossed'],state['valid'] and type(after) is int and after>=0,
            state['bids_sorted'],state['asks_sorted'],state['empty_bid'],state['empty_ask'],state['finite_positive'],rollback,duplicate,after==row['to_version']])
        if self.seeds and self.seeds[-1]['book_lineage']==self.lineage and self.seeds[-1]['first_applied'] is None:
            self.seeds[-1]['first_applied']=dict(from_version=row['from_version'],to_version=row['to_version'],resulting_nonce=after)
        self.anchor(book)

    def choose_anchor(self,force_current=False):
        if force_current: self.anchor(self.book,True)
        if not self.anchors: raise ValueError('no observed actual-state anchor')
        return deepcopy(self.anchors[-1] if force_current else self.anchors[0])

    def reference_pre(self,anchor,reference,completed_ns,processor):
        events=[deepcopy(event) for event in self.journal if event['book_lineage']==anchor['book_lineage'] and event['index']>anchor['last_raw_index']]
        if anchor['book_lineage']!=self.lineage:
            bracket=dict(aligned=False,reason='BOOK_LINEAGE_CHANGED_DURING_REFERENCE',pre_version=anchor['snapshot']['nonce'],
                         pre_event_indices=[],next_event_index=None,straddles=False,alignment_kind='UNALIGNED')
        else:
            bracket=find_bracket(anchor['snapshot']['nonce'],events,reference['nonce'],completed_ns,self.config['bracketing_timeout_seconds'])
        pre=processor.order_book(deepcopy(anchor['snapshot']))
        if bracket['aligned']:
            for index in bracket['pre_event_indices']: processor._apply_delta_impl(pre,events[index]['delta'])
            if pre.get('nonce')!=bracket['pre_version']: raise ValueError('observed PRE replay nonce differs from bracket')
        return freeze_snapshot(pre),bracket,events


class ReconnectMexc(PatchedInstrumentedMexc):
    def __init__(self,config,evidence,runtime_id):
        super().__init__({'newUpdates':True,'enableRateLimit':True,'timeout':int(config['request_timeout_seconds']*1000),
            'options':{'defaultType':'spot','watchOrderBook':{'frequency':config['ws_frequency'],'maxRetries':1}}})
        self.experiment=config; self.evidence=evidence; self.runtime_id=runtime_id
        self.snapshot_requests=[]; self._active_client=None; self._bootstrap=False

    def client(self,url):
        client=super().client(url)
        self.evidence.observe_client(client,self.runtime_id)
        return client

    def on_connected(self,client,message=None):
        super().on_connected(client,message)
        self.evidence.observe_client(client,self.runtime_id)
        next(row for row in self.evidence.transports if row['client_object_id']==id(client))['connected_monotonic_ns']=time.monotonic_ns()
        self.evidence.event('TRANSPORT_CONNECTED',client_object_id=id(client),connection_object_id=id(client.connection),
                            transport_generation=self.evidence.transport)

    def on_close(self,client,error):
        before=id(self.clients.get(client.url)) if self.clients.get(client.url) is not None else None
        super().on_close(client,error)
        self.evidence.event('CLIENT_CLOSE_CALLBACK',client_object_id=id(client),code=error,client_present_before=before,
                            client_present_after=id(self.clients[client.url]) if client.url in self.clients else None,book_keys=key_state(self))

    def on_error(self,client,error):
        super().on_error(client,error)
        self.evidence.event('CLIENT_ERROR_CALLBACK',client_object_id=id(client),exception_type=type(error).__name__,
                            exception_text=str(error),client_removed=client.url not in self.clients,book_keys=key_state(self))

    def handle_order_book_subscription(self,client,message):
        before=key_state(self); topic=self.safe_string(message,'msg',''); parts=topic.split('@')
        chosen=self.safe_symbol(self.safe_string(parts,2))
        super().handle_order_book_subscription(client,message)
        after=key_state(self)
        self.evidence.acks.append(dict(monotonic_ns=time.monotonic_ns(),raw_decoded_payload=deepcopy(message),raw_msg_text=topic,
            channel=topic,chosen_key=chosen,before=before,after=after,unexpected_keys=sorted(set(after)-{self.experiment['symbol']}),
            client_object_id=id(client),transport_generation=self.evidence.transport,subscription_keys=sorted(client.subscriptions)))
        self.evidence.observe_book(self.orderbooks.get(self.experiment['symbol']),self.runtime_id)

    def _finalize(self,row,delta):
        self.evidence.native_frame(row,self._frozen_delta(delta),self.orderbooks.get(self.experiment['symbol']),self.runtime_id)

    def handle_order_book(self,client,message):
        start=time.monotonic_ns(); before=len(self.version_frames); self._active_client=client
        self.evidence.observe_client(client,self.runtime_id)
        try:
            return super().handle_order_book(client,message)
        finally:
            if len(self.version_frames)>before:
                self._finalize(self.version_frames[-1],self.safe_dict_n(message,['d','data','publicAggreDepths']))
            self.evidence.callback_ms.append((time.monotonic_ns()-start)/1e6)

    def handle_delta(self,book,delta):
        row=self._frame_by_delta_id.get(id(delta))
        if row is None: row=self._observe(delta,self.experiment['symbol'],receive_ns=time.monotonic_ns(),phase='OFFLINE')
        self._finalize(row,delta)
        previous=book.get('nonce')
        super().handle_delta(book,delta)
        self.evidence.application(book,row,previous)

    def get_cache_index(self,book,cache):
        index=super().get_cache_index(book,cache)
        if index>=0:
            self.evidence.authoritative_seed(self.orderbooks[self.experiment['symbol']],book,self.runtime_id,self.bootstrap_attempts[-1])
        return index

    async def load_order_book(self,client,messageHash,symbol,limit=None,params=None):
        self._bootstrap=True
        try:
            return await super().load_order_book(client,messageHash,symbol,self.experiment['deep_rest_limit'],params)
        finally:
            self._bootstrap=False
            book=self.orderbooks.get(symbol)
            if book and self.evidence.seeds and book.get('nonce') is not None:
                self.evidence.seeds[-1]['resulting_state']=band_snapshot(book,self.evidence.bands,self.experiment['near_touch_band_bps'])
                self.evidence.anchor(book,True)

    async def fetch_order_book(self,symbol,limit=None,params=None):
        row=dict(phase='BOOTSTRAP' if self._bootstrap else 'REFERENCE',limit=limit,started_monotonic_ns=time.monotonic_ns(),error=None)
        self.snapshot_requests.append(row)
        try:
            snapshot=await super().fetch_order_book(symbol,limit,{} if params is None else params)
            row.update(nonce=snapshot.get('nonce'),bid_count=len(snapshot['bids']),ask_count=len(snapshot['asks']))
            return snapshot
        except Exception as error:
            row['error']=f'{type(error).__name__}: {error}'; raise
        finally:
            row['completed_monotonic_ns']=time.monotonic_ns()


def abort_public_transport(exchange):
    url=exchange.urls['api']['ws']['spot']; client=exchange.clients.get(url)
    if client is None or client.connection is None or client.closed(): raise RuntimeError('no open public websocket for genuine fault injection')
    transport=getattr(getattr(client.connection,'_writer',None),'transport',None)
    if transport is None or not callable(getattr(transport,'abort',None)): raise RuntimeError('pinned aiohttp writer transport abort unavailable')
    row=dict(mechanism='aiohttp websocket writer transport.abort()',client_object_id=id(client),
        connection_object_id=id(client.connection),transport_object_id=id(transport),requested_monotonic_ns=time.monotonic_ns())
    transport.abort()
    return row
