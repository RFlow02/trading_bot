"""Market-agnostic contract fixtures; no claim of live validation of these tokens."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json

import pytest

from market_data.market_files.mexc_d1_decoder import MexcDecodeError, DecodeLimits
from market_data.market_files.validated_mexc import ValidatedMexc, CCXT_VERSION, SOURCE_PINS
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import SOURCE_FILES
from .markets import MarketUniverse, SourceLimits, SourceError
from .native_decoder import NativeDecoder
from .source import NativeSource, iter_frames, REPO
from .books import OwnedL2, AuditIndex, load_seeds
from .fixtures import market, metadata, fixture_universe
from .test_native import raw, rows, seal_fixture, deal, depth, ticker
from .qualify import qualify, offline_only, count_gate

SYMBOLS = ('SYNTHX/BTC', 'RENAMED/DAI')


def universe():
    records = {SYMBOLS[0]: market(SYMBOLS[0]), SYMBOLS[1]: market(SYMBOLS[1], base_id='TOKENOLD')}
    return MarketUniverse(dict(symbols=list(SYMBOLS)), metadata(SYMBOLS, rows=records))


def depth_raw(native_id, version):
    return raw('depth', symbol=native_id, body=depth(head=str(version), tail=str(version),
        bids=(('2483','2'),), asks=(('2484','2'),)))


@pytest.mark.parametrize('kind', ('deals','depth','bookTicker'))
@pytest.mark.parametrize('symbol', SYMBOLS)
def test_non_cohort_symbols_and_quote_currencies_resolve_from_metadata(kind, symbol):
    scope = universe()
    decoder = NativeDecoder(scope)
    data = raw(kind, symbol=scope.symbol_ids[symbol])
    decoded = decoder.decode(data, receive_wall_ms=0, receive_monotonic_ns=0)
    assert scope.resolve(decoded.symbol) == symbol
    assert decoded.raw_sha256 == hashlib.sha256(data).hexdigest()
    assert scope.symbol_ids['RENAMED/DAI'] == 'TOKENOLDDAI'
    assert 'TOKENOLDDAI' != 'RENAMED/DAI'.replace('/','')


def test_universe_is_explicit_not_a_cohort_default():
    with pytest.raises(TypeError): NativeDecoder()
    with pytest.raises(MexcDecodeError): NativeDecoder(None)
    scope = universe()
    assert not scope.markets[SYMBOLS[0]]['active']
    assert not scope.markets[SYMBOLS[0]]['info']['isSpotTradingAllowed']
    # These are operational flags; valid archived public Spot data is still readable.
    with pytest.raises(MexcDecodeError):
        NativeDecoder(scope).decode(raw(symbol='ETHUSDT'), receive_wall_ms=0, receive_monotonic_ns=0)


@pytest.mark.parametrize('fault', ('venue','type','precision_mode','spot','contract','alias','native_id',
    'base_id','symbol','price_precision','amount_precision','extra','missing','duplicate','delimiter','subscriptions'))
def test_incoherent_metadata_and_plans_are_rejected(fault):
    config = dict(symbols=['NEWCOIN/BTC'])
    meta = metadata(config['symbols'])
    row = meta['markets'][config['symbols'][0]]
    if fault == 'venue': meta['venue'] = 'OTHER'
    if fault == 'type': meta['market_type'] = 'swap'
    if fault == 'precision_mode': meta['precision_mode'] = 2
    if fault == 'spot': row['spot'] = False
    if fault == 'contract': row['contract'] = True
    if fault == 'alias': row['info']['symbol'] = 'INCOHERENT'
    if fault == 'native_id': row['id'] = 'NOT_THE_RAW_PAIR'
    if fault == 'base_id': row['baseId'] = 'OTHER'
    if fault == 'symbol': row['symbol'] = 'WRONG/BTC'
    if fault == 'price_precision': row['precision']['price'] = float('nan')
    if fault == 'amount_precision': row['precision']['amount'] = True
    if fault == 'extra': meta['markets']['EXTRA/DAI'] = market('EXTRA/DAI')
    if fault == 'missing': del meta['markets']['NEWCOIN/BTC']
    if fault == 'duplicate': config['symbols'].append(config['symbols'][0])
    if fault == 'delimiter': row['base'] = 'NEW@COIN'
    if fault == 'subscriptions': config['subscriptions'] = ['spot@private.account']
    with pytest.raises(SourceError): MarketUniverse(config,meta)


def test_native_id_collision_is_not_resolved_by_guessing():
    symbols = ('AB/C','A/BC')
    with pytest.raises(SourceError, match='ambiguous'):
        MarketUniverse(dict(symbols=list(symbols)), metadata(symbols))


def test_namespace_copies_metadata_and_is_read_only():
    config = dict(symbols=['NEWCOIN/BTC'])
    meta = metadata(config['symbols'])
    scope = MarketUniverse(config,meta)
    meta['markets']['NEWCOIN/BTC']['id'] = 'CHANGED'
    config['symbols'][0] = 'CHANGED/BTC'
    detached = scope.markets
    detached['NEWCOIN/BTC']['info']['symbol'] = 'CHANGED'
    assert scope.symbol_ids['NEWCOIN/BTC'] == 'NEWCOINBTC'
    assert scope.markets['NEWCOIN/BTC']['info']['symbol'] == 'NEWCOINBTC'
    with pytest.raises(TypeError): scope.wire_symbols['EVIL'] = 'NEWCOIN/BTC'


def test_market_and_subscription_capacity_are_explicit_independent_bounds():
    symbols = tuple(f'COIN{i}/BTC' for i in range(11))
    with pytest.raises(SourceError, match='market capacity'):
        fixture_universe(symbols)
    with pytest.raises(SourceError, match='subscription capacity'):
        fixture_universe(symbols, limits=SourceLimits(max_markets=11, max_subscriptions=30))
    scope = fixture_universe(symbols, limits=SourceLimits(max_markets=11,max_subscriptions=33))
    assert len(scope.symbols) == 11 and len(scope.subscriptions) == 33
    assert all('public.aggre' in topic and '100ms' in topic for topic in scope.subscriptions)
    with pytest.raises(SourceError): SourceLimits(max_markets=True)
    with pytest.raises(SourceError): SourceLimits(max_subscriptions=0)
    with pytest.raises(MexcDecodeError): NativeDecoder(scope, limits=DecodeLimits(max_frame_bytes=2097152))


def owned(tmp_path, scope=None, *, limits=None):
    scope = scope or universe()
    if limits is not None:
        scope = fixture_universe(SYMBOLS, limits=limits)
    seed = dict(snapshot=dict(nonce=100,bids=[[2483.,2.]],asks=[[2484.,2.]]), finished_ns=0)
    index = AuditIndex(tmp_path/'audit.sqlite', scope)
    books = OwnedL2({s:deepcopy(seed) for s in scope.symbols}, index)
    return books,index,scope


def frames(path, scope, symbol, versions, *, source='shared', generation=1):
    rows(path,[depth_raw(scope.symbol_ids[symbol], version) for version in versions],source=source,generation=generation)
    return list(iter_frames(path,NativeDecoder(scope)))


def test_multisymbol_local_sequences_and_gap_do_not_corrupt_peer(tmp_path):
    books,index,scope = owned(tmp_path)
    a,b = SYMBOLS
    payloads = [depth_raw(scope.symbol_ids[s],v) for s,v in ((a,101),(b,101),(a,102),(b,102),(a,104),(b,103))]
    rows(tmp_path/'frames',payloads)
    data = list(iter_frames(tmp_path/'frames',NativeDecoder(scope)))
    assert [f.symbol_sequence for f in data] == [1,1,2,2,3,3]
    assert [f.receipt.sequence for f in data] == list(range(1,7))
    for frame in data: books.push_frame(frame)
    assert books.view(a)['state'] == 'FAIL_STOP' and books.view(a)['nonce'] == 102
    assert books.view(b)['state'] == 'ACTIVE' and books.view(b)['nonce'] == 103
    assert index.result()['identity'][a]['unique_ids'] == 0
    index.close()


@pytest.mark.parametrize('replacement_source,replacement_generation', (('replacement-A',1),('source-A',2)))
def test_independent_source_lineages_are_scoped_to_symbol(tmp_path,replacement_source,replacement_generation):
    books,index,scope = owned(tmp_path)
    a,b = SYMBOLS
    fa = frames(tmp_path/'a',scope,a,(101,102),source='source-A')
    fb = frames(tmp_path/'b',scope,b,(101,102,103),source='source-B',generation=7)
    for frame in (fa[0],fb[0],fa[1],fb[1]): books.push_frame(frame)
    assert books.view(a)['usable'] and books.view(b)['usable']
    replacement = frames(tmp_path/'replacement',scope,a,(103,),source=replacement_source,generation=replacement_generation)[0]
    books.push_frame(replacement)
    assert books.view(a)['state'] == 'FAIL_STOP'
    assert books.view(b)['state'] == 'ACTIVE'
    books.push_frame(fb[2])
    assert books.view(b)['nonce'] == 103
    assert index.lineages[a][1] == 'source-A' and index.lineages[b][1] == 'source-B'
    assert index.lineages[b][2] == 7
    with pytest.raises(SourceError, match='LINEAGE_CHANGED'):
        index.trade(a,NativeDecoder(scope).decode(raw(symbol=scope.symbol_ids[a]),receive_wall_ms=0,receive_monotonic_ns=0).trades[0])
    index.close()


def test_trade_id_collisions_between_symbols_do_not_deduplicate_each_other(tmp_path):
    scope = universe()
    index = AuditIndex(tmp_path/'ids.sqlite',scope)
    for symbol in SYMBOLS:
        trade = NativeDecoder(scope).decode(raw(symbol=scope.symbol_ids[symbol],body=deal(trade_id='SAME-ID')),
                                            receive_wall_ms=0,receive_monotonic_ns=0).trades[0]
        assert index.trade(symbol,trade) == 'NEW'
        assert index.trade(symbol,trade) == 'DUPLICATE_ID'
    assert all(row['unique_ids'] == 1 and row['observations'] == 2 for row in index.result()['identity'].values())
    index.close()


def test_unknown_symbols_cannot_allocate_an_owner_or_audit_scope(tmp_path):
    books,index,scope = owned(tmp_path)
    existing = set(books.exchange.book_supervisor.books)
    with pytest.raises(SourceError): books.view('UNDECLARED/BTC')
    assert set(books.exchange.book_supervisor.books) == existing
    trade = NativeDecoder(scope).decode(raw(symbol=scope.symbol_ids[SYMBOLS[0]]),receive_wall_ms=0,receive_monotonic_ns=0).trades[0]
    with pytest.raises(SourceError): index.trade('UNDECLARED/BTC',trade)
    assert index.db.execute('SELECT COUNT(*) FROM ids').fetchone()[0] == 0
    index.close()


def test_source_sequence_failure_and_capacity_failure_are_local(tmp_path):
    books,index,scope = owned(tmp_path)
    a,b = SYMBOLS
    fa = frames(tmp_path/'a',scope,a,(101,102))
    fb = frames(tmp_path/'b',scope,b,(101,102))
    books.push_frame(fa[0])
    books.push_frame(replace(fa[1],symbol_sequence=3))
    for frame in fb: books.push_frame(frame)
    assert books.view(a)['state'] == 'FAIL_STOP' and books.view(b)['usable']
    index.close()
    capacity_dir = tmp_path/'capacity'
    capacity_dir.mkdir()
    constrained = fixture_universe(SYMBOLS,limits=SourceLimits(max_bootstrap_bytes_per_symbol=1))
    books,index,scope = owned(capacity_dir,constrained)
    books.push_frame(frames(capacity_dir/'a',scope,a,(101,))[0])
    assert books.result()['symbols'][a]['status'] == 'NOT_EVALUABLE'
    assert books.buffer_bytes[a] == 0
    index.close()


def test_shared_transport_failure_remains_shared_in_existing_owner(tmp_path):
    books,index,scope = owned(tmp_path)
    for s in SYMBOLS:
        for f in frames(tmp_path/s.replace('/','_'),scope,s,(101,102)): books.push_frame(f)
    books.invalidate_transport('physical shared transport failure')
    assert all(books.view(s)['state'] == 'FAIL_STOP' for s in SYMBOLS)
    index.close()


def bundle(path):
    path.mkdir()
    scope = universe()
    config = dict(symbols=list(scope.symbols))
    intent = dict(required_ccxt_version=CCXT_VERSION,installed_versions={'ccxt':CCXT_VERSION},
        required_installed_source_pins=SOURCE_PINS,git_head='SYNTHETIC_FIXTURE_NOT_A_LIVE_CAPTURE',
        source_sha256={name:hashlib.sha256((REPO/name).read_bytes()).hexdigest() for name in SOURCE_FILES})
    schema_dir = REPO/'market_data/market_files/mexc_schema'
    for name,data in (('config.json',config),('market_metadata.json',metadata(SYMBOLS,rows=scope.markets)),
                       ('intent.json',intent),('SUMMARY.json',dict(raw_frame_rows_persisted=8,native_trade_observations=2))):
        (path/name).write_text(json.dumps(data),encoding='utf-8')
    (path/'reference_descriptor.pb').write_bytes((schema_dir/'descriptor.pb').read_bytes())
    (path/'reference_schema_manifest.json').write_bytes((schema_dir/'manifest.json').read_bytes())
    payloads,rest = [],[]
    for symbol in scope.symbols:
        native = scope.symbol_ids[symbol]
        payloads.extend([depth_raw(native,101),depth_raw(native,102),
            raw('bookTicker',symbol=native,body=ticker(version='102')),raw(symbol=native)])
        rest.append(dict(url=f'https://api.mexc.com/api/v3/depth?symbol={native}&limit=2000',method='GET',outcome='RECEIVED',
            started=dict(wall_ns=10,monotonic_before_ns=0,monotonic_after_ns=1),
            finished=dict(wall_ns=20,monotonic_before_ns=2,monotonic_after_ns=3),
            response=dict(lastUpdateId=100,timestamp=1000,bids=[['2483','2']],asks=[['2484','2']])))
    rows(path/'frames.ndjson',payloads)
    (path/'public_rest.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in rest),encoding='utf-8')
    seal_fixture(path)
    return scope


def test_full_synthetic_bundle_pipeline_dynamic_metadata_no_live(tmp_path):
    scope = bundle(tmp_path/'input')
    with offline_only():
        result = qualify(tmp_path/'input',tmp_path/'output')
    assert result['e3b_1'] == 'PASS'
    assert tuple(result['provenance']['symbols']) == scope.symbols
    assert result['counts']['raw_frames'] == 8 and result['counts']['trade_observations'] == 2
    assert result['audit']['counts']['top_equal'] == 2
    context = json.loads((tmp_path/'output/SOURCE_CONTEXT.json').read_text(encoding='utf-8'))
    assert context['native_ids']['RENAMED/DAI'] == 'TOKENOLDDAI'
    assert context['subscriptions_started'] == 0 and not context['pair_selector_filters_applied']
    assert 'NOT_TESTED' in context['qualification_scope']


def test_seed_unknown_ambiguous_and_capacity_are_rejected(tmp_path):
    scope = bundle(tmp_path/'input')
    exchange = ValidatedMexc()
    exchange.set_markets(list(scope.markets.values()))
    assert set(load_seeds(tmp_path/'input',exchange,scope)) == set(SYMBOLS)
    path = tmp_path/'input/public_rest.ndjson'
    original = path.read_text(encoding='utf-8')
    path.write_text(original+original.splitlines()[0]+'\n',encoding='utf-8')
    with pytest.raises(SourceError,match='multiple seeds'): load_seeds(tmp_path/'input',exchange,scope)
    path.write_text(original.replace(scope.symbol_ids[SYMBOLS[0]],'UNKNOWNBTC'),encoding='utf-8')
    with pytest.raises(SourceError,match='native id'): load_seeds(tmp_path/'input',exchange,scope)


def test_count_acceptance_is_from_manifest_bound_acquisition_not_a_fixed_cohort():
    assert count_gate('rows',8,8)['status'] == 'PASS'
    assert count_gate('rows',8,9)['status'] == 'FAIL'
    assert count_gate('rows',8,None)['status'] == 'NOT_EVALUABLE'


def test_native_id_is_authoritative_metadata_not_an_asset_concatenation():
    config = dict(symbols=['RENAMED/BTC'])
    meta = metadata(config['symbols'])
    meta['markets']['RENAMED/BTC']['id'] = 'NATIVE_SPOT_ID_7'
    meta['markets']['RENAMED/BTC']['info']['symbol'] = 'NATIVE_SPOT_ID_7'
    scope = MarketUniverse(config,meta)
    result = NativeDecoder(scope).decode(raw(symbol='NATIVE_SPOT_ID_7'),receive_wall_ms=0,receive_monotonic_ns=0)
    assert scope.resolve(result.symbol) == 'RENAMED/BTC'


def test_identifier_and_metadata_byte_budgets_are_configurable(tmp_path):
    with pytest.raises(SourceError,match='identifier'):
        fixture_universe(SYMBOLS,limits=SourceLimits(max_identifier_bytes=3))
    scope = fixture_universe(SYMBOLS,limits=SourceLimits(max_identifier_bytes=64))
    assert len(scope.symbols) == 2
    bundle(tmp_path/'input')
    with pytest.raises(SourceError,match='manifest resource cap'):
        NativeSource(tmp_path/'input',limits=SourceLimits(max_metadata_bytes=64))


def test_decoder_item_and_owned_level_capacity_fail_closed(tmp_path):
    scope = fixture_universe(SYMBOLS,limits=SourceLimits(max_decoder_items=1))
    with pytest.raises(MexcDecodeError,match='batch'):
        NativeDecoder(scope).decode(raw(symbol=scope.symbol_ids[SYMBOLS[0]],body=deal()+deal(trade_id='other')),
                                    receive_wall_ms=0,receive_monotonic_ns=0)
    scope = fixture_universe(SYMBOLS,limits=SourceLimits(max_owned_levels_per_side=1))
    books,index,scope = owned(tmp_path,scope)
    initial = frames(tmp_path/'a',scope,SYMBOLS[0],(101,102))
    for frame in initial: books.push_frame(frame)
    extra = NativeDecoder(scope).decode(raw('depth',symbol=scope.symbol_ids[SYMBOLS[0]],
        body=depth(head='103',tail='103',asks=(('2484','2'),),bids=(('2482','1'),))),receive_wall_ms=0,receive_monotonic_ns=0).depth
    books.push(SYMBOLS[0],extra,3000000,3)
    assert books.result()['symbols'][SYMBOLS[0]]['status'] == 'NOT_EVALUABLE'
    assert books.view(SYMBOLS[0])['state'] == 'FAIL_STOP'
    index.close()


@pytest.mark.parametrize('override', (dict(max_unknown_fields=4161),dict(max_unknown_fields_per_message=65)))
def test_opaque_field_overrides_cannot_exceed_namespace_memory_budget(override):
    with pytest.raises(MexcDecodeError,match='declared source capacity'):
        NativeDecoder(universe(),limits=DecodeLimits(**override))
