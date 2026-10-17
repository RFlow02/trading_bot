import asyncio
import ast
from copy import deepcopy
from pathlib import Path
import platform
from types import SimpleNamespace
import tempfile
import time

import ccxt
from ccxt.async_support.base.ws.client import Client
import pytest

from research.mexc_book_coverage_fidelity import find_bracket
from research.mexc_book_coverage_models import native_relation
from research.mexc_reconnect_lifecycle import (LifecycleEvidence,ReconnectMexc,NATIVE_COLUMNS,STRUCTURE_COLUMNS,
    abort_public_transport,band_snapshot,compare_actual_state,stale_provenance)
from research.research_tests.test_mexc_book_coverage_models import seed,update
from research.run_mexc_reconnect_integrity import load_config,main,run_trial,validate_config


def environment():
    config=load_config(); evidence=LifecycleEvidence(config); exchange=ReconnectMexc(config,evidence,'runtime1')
    market=dict(symbol='BTC/USDT',id='BTCUSDT',spot=True,type='spot')
    exchange.markets={'BTC/USDT':market}; exchange.markets_by_id={'BTCUSDT':[market]}
    exchange.orderbooks['BTC/USDT']=exchange.order_book()
    evidence.observe_book(exchange.orderbooks['BTC/USDT'],exchange.runtime_id)
    return config,evidence,exchange


def seeded():
    config,evidence,exchange=environment()
    delta=update(bids=[(99.9,7)])
    exchange._observe(delta,'BTC/USDT',receive_ns=time.monotonic_ns(),phase='BUFFERED')
    assert exchange.get_cache_index(seed(),[delta])==0
    exchange.orderbooks['BTC/USDT'].reset(seed())
    exchange.handle_delta(exchange.orderbooks['BTC/USDT'],delta)
    evidence.anchor(exchange.orderbooks['BTC/USDT'],True)
    return config,evidence,exchange


def push(exchange,start=1017,tail=1020,**sides):
    data=update(start,tail,**sides)
    exchange._observe(data,'BTC/USDT',receive_ns=time.monotonic_ns(),phase='LIVE')
    exchange.handle_delta(exchange.orderbooks['BTC/USDT'],data)


def example(kind,side='bids',price=99.8,model_quantity=2,rest_quantity=None):
    return dict(kind=kind,side=side,price=price,model_quantity=model_quantity,rest_quantity=rest_quantity,label='UNEXPLAINED')


def test_initial_deep_seed_uses_validated_tail_and_records_authority():
    config,evidence,exchange=seeded()
    assert exchange.orderbooks['BTC/USDT']['nonce']==1016
    assert evidence.seeds[0]['first_applied']['resulting_nonce']==1016
    assert evidence.seeds[0]['selected_delta']['fromVersion']=='1010'
    assert evidence.lineages[0]['authoritative_seed_count']==1


def test_normal_contiguous_delta_recorded_independently():
    _,evidence,exchange=seeded(); push(exchange,bids=[(99.99,9)])
    assert evidence.native[-1][4]=='CONTIGUOUS' and exchange.orderbooks['BTC/USDT']['nonce']==1020


def test_transport_client_replaced_while_same_book_survives():
    _,evidence,exchange=seeded(); book=exchange.orderbooks['BTC/USDT']; lineage=evidence.lineage
    a,b=SimpleNamespace(),SimpleNamespace()
    evidence.observe_client(a,'runtime1'); evidence.observe_client(b,'runtime1')
    evidence.observe_book(book,'runtime1')
    assert len(evidence.transports)==2 and evidence.lineage==lineage and evidence.book is book


def test_same_book_post_outage_jump_is_real_gap_not_generation_boundary():
    _,evidence,exchange=seeded(); old=evidence.lineage
    evidence.observe_client(SimpleNamespace(),'runtime1'); evidence.observe_client(SimpleNamespace(),'runtime1')
    push(exchange,1030,1040,bids=[(99.99,11)])
    assert evidence.native[-1][4:6]==['GAP',13] and evidence.native[-1][-1]==old


def test_new_book_is_proven_generation_boundary():
    _,evidence,exchange=seeded(); old=evidence.lineage
    exchange.orderbooks['BTC/USDT']=exchange.order_book(seed())
    evidence.observe_book(exchange.orderbooks['BTC/USDT'],'runtime1')
    assert evidence.lineage==old+1 and evidence.timeline[-1]['kind']=='BOOK_GENERATION_BOUNDARY'


def test_authoritative_reseed_same_object_resets_lineage_not_transport():
    _,evidence,exchange=seeded(); old=evidence.lineage; book=exchange.orderbooks['BTC/USDT']; transport=evidence.transport
    data=update(1100,1110); snapshot=seed(); snapshot['nonce']=1102
    assert exchange.get_cache_index(snapshot,[data])==0
    assert evidence.lineage==old+1 and evidence.book is book and evidence.transport==transport


def test_pre_disconnect_state_preserved_without_aliasing():
    config,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    push(exchange,bids=[(99.99,0)])
    assert dict(before['band_levels']['bids'])[99.99]==5 and 99.99 not in dict(evidence.book['bids'])


def test_stale_ws_only_requires_untouched_price_and_identical_pre_quantity():
    _,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    assert stale_provenance(example('WS_ONLY'),before,[])['stale_survival_candidate']
    assert not stale_provenance(example('WS_ONLY',model_quantity=9),before,[])['stale_survival_candidate']


def test_rest_only_absent_before_blackout_is_candidate_not_exact_time_claim():
    _,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    result=stale_provenance(example('REST_ONLY',price=99.7,model_quantity=None,rest_quantity=4),before,[])
    assert result['blackout_appearance_candidate'] and 'exact blackout' in result['claim_limit']


def test_missed_zero_quantity_deletion_survives_old_book_and_rest_detects_ws_only():
    config,evidence,exchange=seeded(); reference=seed(); reference['bids']=[r for r in reference['bids'] if r[0]!=99.8]
    reference['nonce']=1016
    bracket=dict(aligned=True,straddles=False,next_event_index=None)
    result=compare_actual_state(evidence.book,reference,bracket,[],evidence.bands,config)
    assert result['sides']['bids']['counts']['UNEXPLAINED']['WS_ONLY']==1


def test_missed_quantity_update_is_material_and_has_stale_provenance():
    config,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    reference=deepcopy(before); result=stale_provenance(example('QUANTITY_MISMATCH',rest_quantity=20),before,[])
    assert result['missed_quantity_update_candidate'] and result['rest_says_quantity_changed']


def test_post_reconnect_delta_applies_to_surviving_stale_book_without_repair():
    _,evidence,exchange=seeded(); book=evidence.book
    push(exchange,1050,1060,asks=[(100.01,10)])
    assert evidence.book is book and book['nonce']==1060 and dict(book['bids'])[99.8]==2
    assert evidence.native[-1][4]=='GAP' and len(evidence.seeds)==1


def test_explicit_invalidation_new_seed_discards_cancelled_old_level():
    _,evidence,exchange=seeded(); old=evidence.book
    snapshot=seed(); snapshot['nonce']=1102; snapshot['bids']=[r for r in snapshot['bids'] if r[0]!=99.8]
    exchange.orderbooks['BTC/USDT']=exchange.order_book()
    data=update(1100,1110,bids=[(99.9,8)])
    assert exchange.get_cache_index(snapshot,[data])==0
    exchange.orderbooks['BTC/USDT'].reset(snapshot); exchange.handle_delta(exchange.orderbooks['BTC/USDT'],data)
    assert evidence.book is not old and evidence.book['nonce']==1110 and 99.8 not in dict(evidence.book['bids'])


def test_straddling_new_seed_selects_tail_not_head():
    _,evidence,exchange=seeded(); snapshot=seed(); snapshot['nonce']=1102
    data=update(1100,1110)
    assert exchange.get_cache_index(snapshot,[data])==0
    exchange.orderbooks['BTC/USDT'].reset(snapshot); exchange.handle_delta(exchange.orderbooks['BTC/USDT'],data)
    assert exchange.orderbooks['BTC/USDT']['nonce']==1110


def test_crossed_book_after_reconnect_is_observed():
    _,evidence,exchange=seeded(); push(exchange,1030,1040,bids=[(101,1)])
    row=dict(zip(STRUCTURE_COLUMNS,evidence.structures[-1]))
    assert row['crossed'] and not row['valid'] and row['book_lineage']==1


def test_positive_gap_detected_within_same_lineage():
    assert native_relation(1019,1025,1016)==('GAP',2)


def test_overlap_is_not_positive_gap():
    assert native_relation(1015,1025,1016)==('OVERLAP',0)


def test_backwards_is_not_positive_gap():
    assert native_relation(1010,1016,1016)==('BACKWARDS',0)


def test_missing_versions_unknown_and_no_false_continuity():
    assert native_relation(None,1025,1016)==('UNKNOWN',None)


def test_prior_lineage_gap_does_not_invalidate_later_local_temporal_bracket():
    config,evidence,exchange=seeded(); push(exchange,1030,1040,bids=[(99.9,8)]); evidence.anchor(evidence.book,True)
    anchor=evidence.choose_anchor(True); push(exchange,1041,1045,asks=[(100.01,7)]); push(exchange,1046,1050)
    reference=seed(); reference['nonce']=1045
    pre,bracket,_=evidence.reference_pre(anchor,reference,time.monotonic_ns(),exchange)
    assert bracket['aligned'] and pre['nonce']==1045
    assert any(row[4]=='GAP' for row in evidence.native) and evidence.lineage==1


def test_gap_inside_checkpoint_bracket_stays_unaligned():
    _,evidence,exchange=seeded(); anchor=evidence.choose_anchor(True); push(exchange,1050,1060)
    reference=seed(); reference['nonce']=1055
    _,bracket,_=evidence.reference_pre(anchor,reference,time.monotonic_ns(),exchange)
    assert not bracket['aligned'] and 'GAP' in bracket['reason']


def test_actual_client_on_close_delivers_real_exception_and_book_survives():
    async def scenario():
        config,evidence,exchange=seeded(); old=evidence.book
        client=Client('offline',lambda *x:None,lambda *x:None,exchange.on_close,lambda *x:None,
                      {'asyncio_loop':asyncio.get_running_loop()})
        exchange.clients['offline']=client
        future=client.future('orderbook:BTC/USDT')
        client.on_close(1006)
        with pytest.raises(ccxt.NetworkError): await future
        assert exchange.orderbooks['BTC/USDT'] is old and 'offline' not in exchange.clients
        await asyncio.sleep(0)
        await exchange.close()
    asyncio.run(scenario())


def test_aggregated_ack_logs_exact_unexpected_100ms_key():
    config,evidence,exchange=environment(); client=SimpleNamespace(subscriptions={'orderbook:BTC/USDT':True})
    payload=dict(id=0,code=0,msg='spot@public.aggre.depth.v3.api.pb@100ms@BTCUSDT')
    exchange.handle_order_book_subscription(client,payload)
    row=evidence.acks[-1]
    assert row['raw_decoded_payload']==payload and row['chosen_key']=='100ms' and row['unexpected_keys']==['100ms']
    assert 'BTC/USDT' in row['before'] and '100ms' not in row['before'] and '100ms' in row['after']


def test_legacy_ack_clean_symbol_path_logged():
    config,evidence,exchange=environment(); client=SimpleNamespace(subscriptions={})
    exchange.handle_order_book_subscription(client,dict(msg='spot@public.increase.depth.v3.api@BTCUSDT'))
    assert evidence.acks[-1]['chosen_key']=='BTC/USDT' and evidence.acks[-1]['unexpected_keys']==[]


def test_fault_aborts_underlying_transport_not_client_close():
    calls=[]; transport=SimpleNamespace(abort=lambda:calls.append('abort'))
    client=SimpleNamespace(connection=SimpleNamespace(_writer=SimpleNamespace(transport=transport)),closed=lambda:False)
    exchange=SimpleNamespace(urls={'api':{'ws':{'spot':'public'}}},clients={'public':client})
    row=abort_public_transport(exchange)
    assert calls==['abort'] and row['transport_object_id']==id(transport) and row['client_object_id']==id(client)


def test_unavailable_transport_fails_explicitly():
    with pytest.raises(RuntimeError,match='no open public'):
        abort_public_transport(SimpleNamespace(urls={'api':{'ws':{'spot':'public'}}},clients={}))


def test_failed_watch_retained_no_hidden_retry_until_success():
    calls=[]
    class Failed(ReconnectMexc):
        async def load_markets(self): return {}
        def market(self,symbol): return {'spot':True}
        async def watch_order_book(self,symbol):
            calls.append('watch'); raise RuntimeError('offline lifecycle failure')
        async def close(self): calls.append('close')
    config=load_config()
    result=asyncio.run(run_trial(config,1,exchange_factory=lambda c,e,r:Failed(c,e,r)))
    assert 'offline lifecycle failure' in result['error'] and calls==['watch','close']
    assert result['watcher_exceptions'][0]['exception_type']=='RuntimeError' and not result['metrics']['natural_pass']


def test_existing_output_refused_before_network():
    with tempfile.TemporaryDirectory() as directory:
        output=Path(directory)/'existing.json'; output.write_text('{}')
        with pytest.raises(FileExistsError): main(['--mode','smoke','--output',str(output)])


def test_frozen_environment_pin_is_enforced():
    frozen=load_config(); assert frozen['os'] and frozen['python_version']
    for key,value in (('os','OTHER-HOST-'+platform.platform()),('python_version','0.'+platform.python_version())):
        config=dict(frozen,python_version=platform.python_version(),os=platform.platform()); config[key]=value
        with pytest.raises(ValueError,match='environment differs from frozen pin'): validate_config(config,False)


def test_config_rejects_changed_source_and_hidden_snapshot_retries():
    # The frozen file pins the campaign host; this behaviour test runs on this host (enforcement tested above).
    config=dict(load_config(),python_version=platform.python_version(),os=platform.platform()); config['watch_max_retries']=2
    with pytest.raises(ValueError,match='single-attempt'): validate_config(config,False)
    config['watch_max_retries']=1; config['installed_source_sha256']['client']='wrong'
    with pytest.raises(ValueError,match='lifecycle source'): validate_config(config,False)


def test_long_lived_touch_ledger_prevents_false_untouched_claim_after_journal_rolloff():
    _,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    result=stale_provenance(example('WS_ONLY'),before,[],dict(bids={99.8},asks=set()))
    assert result['post_reconnect_price_touched'] and not result['stale_survival_candidate']


def test_transport_id_counter_does_not_reuse_generation_after_old_callback():
    _,evidence,_=seeded(); clients=[SimpleNamespace() for _ in range(3)]
    evidence.observe_client(clients[0],'r'); evidence.observe_client(clients[1],'r')
    evidence.observe_client(clients[0],'r'); evidence.observe_client(clients[2],'r')
    assert [row['transport_generation'] for row in evidence.transports]==[1,2,3]


def test_no_production_order_auth_or_global_patch_paths():
    root=Path(__file__).resolve().parents[1]
    for name in ('mexc_reconnect_lifecycle.py','mexc_reconnect_analysis.py','run_mexc_reconnect_integrity.py'):
        tree=ast.parse((root/name).read_text())
        for node in ast.walk(tree):
            if isinstance(node,ast.ImportFrom): assert node.module.split('.')[0] not in {'market_data','quote_engine','accounting','simulation'}
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute): assert node.func.attr not in {'create_order','create_orders','set_api_key'}
