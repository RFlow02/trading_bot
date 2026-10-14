"""Independent synthetic wire fixtures and offline owner falsification."""
import base64
from dataclasses import replace
import hashlib
import json

import pytest

from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, MexcDecodeError, DecodeLimits
from market_data.market_tests.test_mexc_d1_decoder import wrapper, deal, depth, ticker, field
from .fixtures import fixture_decoder, fixture_universe, metadata, COHORT_SYMBOLS as SYMBOLS
from .source import NativeSource, SourceError, iter_frames, verify_inputs
from .books import AuditIndex, OwnedL2


def raw(kind='deals', *, symbol='ETHUSDT', body=None, send=2000):
    body = body if body is not None else {'deals': deal(), 'depth': depth(), 'bookTicker': ticker()}[kind]
    return wrapper(body, kind, symbol=symbol, send=send,
                   channel=f'spot@public.aggre.{kind}.v3.api.pb@100ms@{symbol}')


def rows(path, payloads, *, source='fixture', generation=1, times=None):
    recent = []
    records = []
    for i, payload in enumerate(payloads, 1):
        timestamp = times[i-1] if times is not None else i * 1000000
        sha = hashlib.sha256(payload).hexdigest()
        records.append(dict(frame_base64=base64.b64encode(payload).decode(), payload_sha256=sha,
            duplicate_payload_within_last_1024=sha in recent[-1024:],
            receipt=dict(frame=None, source_id=source, provenance='CCXT_SHARED_CLIENT',
                transport_generation=generation, sequence=i,
                clock=dict(wall_ns=10**18+timestamp, monotonic_before_ns=timestamp,
                           monotonic_after_ns=timestamp+1))))
        recent.append(sha)
    path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
    return records


@pytest.mark.parametrize('symbol', SYMBOLS)
@pytest.mark.parametrize('kind', ('deals', 'depth', 'bookTicker'))
def test_four_symbol_native_scope_and_original_sha(symbol, kind):
    payload = raw(kind, symbol=symbol.replace('/', ''))
    decoded = fixture_decoder().decode(payload, receive_wall_ms=2100, receive_monotonic_ns=5000)
    assert decoded.symbol == symbol.replace('/', '')
    assert decoded.raw_sha256 == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize('kind', ('deals', 'depth', 'bookTicker'))
def test_eth_differential_equals_frozen_decode(kind):
    payload = raw(kind)
    args = dict(receive_wall_ms=2100, receive_monotonic_ns=5000)
    assert fixture_decoder().decode(payload, **args) == MexcD1Decoder().decode(payload, **args)


@pytest.mark.parametrize('payload', (
    raw(symbol='BTCUSDT'), raw(body=deal(trade_id=None)), raw(body=deal(time=2001)),
    raw(body=deal(side=3)), raw(send=None), raw(body=deal(price='NaN')),
    raw('depth', body=depth(head='102', tail='100')), raw('bookTicker', body=ticker(bid='2485')),
    raw(body=deal(extra=field(1, 7))), b'\x80',
))
def test_scoped_decoder_retains_strict_rejections(payload):
    with pytest.raises(MexcDecodeError):
        fixture_decoder().decode(payload, receive_wall_ms=0, receive_monotonic_ns=0)


def test_frozen_scope_still_rejects_apr():
    with pytest.raises(MexcDecodeError):
        MexcD1Decoder().decode(raw(symbol='APRUSDT'), receive_wall_ms=0, receive_monotonic_ns=0)


def test_descriptor_tamper_rejected(tmp_path):
    from market_data.market_files import mexc_d1_decoder as frozen
    directory = __import__('pathlib').Path(frozen.__file__).with_name('mexc_schema')
    (tmp_path / 'descriptor.pb').write_bytes((directory / 'descriptor.pb').read_bytes() + b'broken')
    (tmp_path / 'manifest.json').write_bytes((directory / 'manifest.json').read_bytes())
    with pytest.raises(MexcDecodeError):
        fixture_decoder(schema_directory=tmp_path)


def test_reader_preserves_repeated_payload_and_trade_identity(tmp_path):
    path = tmp_path / 'frames.ndjson'
    rows(path, [raw(), raw()])
    frames = list(iter_frames(path, fixture_decoder()))
    assert len(frames) == 2
    assert frames[0].envelope.trades == frames[1].envelope.trades
    assert frames[0].prefix_sha256 != frames[1].prefix_sha256
    assert frames[0].receipt.frame == frames[1].receipt.frame
    with pytest.raises(SourceError, match='bounded NDJSON line rejected'):
        list(iter_frames(path, fixture_decoder(limits=DecodeLimits(max_frame_bytes=8))))


@pytest.mark.parametrize('mutation', ('hash', 'sequence', 'lineage', 'regression', 'duplicate_flag'))
def test_source_faults_fail_closed(tmp_path, mutation):
    path = tmp_path / 'frames.ndjson'
    records = rows(path, [raw(), raw(send=2001)])
    if mutation == 'hash': records[1]['payload_sha256'] = '0' * 64
    if mutation == 'sequence': records[1]['receipt']['sequence'] = 4
    if mutation == 'lineage': records[1]['receipt']['transport_generation'] = 2
    if mutation == 'regression': records[1]['receipt']['clock']['monotonic_before_ns'] = 0
    if mutation == 'duplicate_flag': records[1]['duplicate_payload_within_last_1024'] = True
    path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
    with pytest.raises(SourceError): list(iter_frames(path, fixture_decoder()))


def test_exchange_reordered_publications_keep_local_sequence(tmp_path):
    path = tmp_path / 'frames.ndjson'
    rows(path, [raw(send=2100), raw(send=2000)])
    result = list(iter_frames(path, fixture_decoder()))
    assert [f.envelope.send_time_ms for f in result] == [2100, 2000]
    assert [f.receipt.sequence for f in result] == [1, 2]


@pytest.mark.parametrize('fault', ('json', 'clock'))
def test_peek_metadata_failure_is_terminal_even_after_parser_exhaustion(tmp_path, fault):
    path = tmp_path / 'frames.ndjson'
    records = rows(path, [raw()])
    if fault == 'json':
        with path.open('ab') as stream: stream.write(b'{broken-json}\n')
    else:
        records.append(dict(receipt=dict(clock={})))
        path.write_text(''.join(json.dumps(r)+'\n' for r in records), encoding='utf-8')
    reader = iter_frames(path, fixture_decoder())
    assert next(reader).receipt.sequence == 1
    with pytest.raises((ValueError, KeyError, TypeError)): next(reader)
    assert reader.failure
    with pytest.raises(SourceError): next(reader)


def test_identity_multiplicity_and_same_fingerprint_distinct_ids(tmp_path):
    index = AuditIndex(tmp_path / 'new.sqlite', fixture_universe())
    decoder = fixture_decoder()
    def trade(identity, quantity='1'):
        return decoder.decode(raw(body=deal(trade_id=identity, quantity=quantity)), receive_wall_ms=0, receive_monotonic_ns=0).trades[0]
    assert index.trade('ETH/USDT', trade('a')) == 'NEW'
    assert index.trade('ETH/USDT', trade('b')) == 'NEW'
    assert index.trade('ETH/USDT', trade('a')) == 'DUPLICATE_ID'
    assert index.trade('ETH/USDT', trade('a', '2')) == 'CONFLICTING_ID'
    result = index.result()['identity']['ETH/USDT']
    assert result == dict(unique_ids=2, observations=4, fingerprints=2)
    index.close()


def test_identity_decimal_formatting_does_not_invent_conflict(tmp_path):
    index = AuditIndex(tmp_path / 'new.sqlite', fixture_universe())
    decoder = fixture_decoder()
    a = decoder.decode(raw(body=deal(trade_id='a', quantity='1.00')), receive_wall_ms=0, receive_monotonic_ns=0).trades[0]
    b = decoder.decode(raw(body=deal(trade_id='a', quantity='1')), receive_wall_ms=0, receive_monotonic_ns=0).trades[0]
    assert index.trade('ETH/USDT', a) == 'NEW'
    assert index.trade('ETH/USDT', b) == 'DUPLICATE_ID'
    assert a.quantity.text != b.quantity.text  # original text remains evidence
    index.close()


def owner(tmp_path, *, finish=0, max_buffer=256, seed_nonce=100):
    seed = dict(snapshot=dict(bids=[[2483., 2.]], asks=[[2484., 2.]], nonce=seed_nonce), finished_ns=finish)
    index = AuditIndex(tmp_path / 'audit.sqlite', fixture_universe())
    return OwnedL2({'ETH/USDT': seed}, index, max_buffer=max_buffer), index


def wire_depth(head, tail=None, **kwargs):
    payload = raw('depth', body=depth(head=str(head), tail=str(head if tail is None else tail),
                                  asks=kwargs.pop('asks', (('2484', '2'),)), **kwargs))
    return fixture_decoder().decode(payload, receive_wall_ms=0, receive_monotonic_ns=0).depth


def test_owner_bootstrap_active_then_missing_depth_invalid_sticky(tmp_path):
    books, index = owner(tmp_path)
    books.push('ETH/USDT', wire_depth(101), 1, 1)
    assert books.view('ETH/USDT')['state'] == 'VALIDATING'
    books.push('ETH/USDT', wire_depth(102), 2, 2)
    assert books.view('ETH/USDT')['usable']
    books.push('ETH/USDT', wire_depth(104), 3, 3)
    assert books.view('ETH/USDT')['state'] == 'FAIL_STOP'
    books.push('ETH/USDT', wire_depth(103), 4, 4)
    assert books.view('ETH/USDT')['nonce'] == 102
    assert [t['state'] for t in books.transitions] == ['VALIDATING', 'ACTIVE', 'INVALID', 'FAIL_STOP']
    index.close()


@pytest.mark.parametrize('head,tail', ((102,102), (101,101), (101,103)))
def test_owner_overlap_and_backwards_close_window(tmp_path, head, tail):
    books, index = owner(tmp_path)
    books.push('ETH/USDT', wire_depth(101), 1, 1)
    books.push('ETH/USDT', wire_depth(102), 2, 2)
    books.push('ETH/USDT', wire_depth(head, tail), 3, 3)
    assert not books.view('ETH/USDT')['usable']
    index.close()


def test_bootstrap_seed_barrier_no_backdated_availability(tmp_path):
    books, index = owner(tmp_path, finish=10)
    books.push('ETH/USDT', wire_depth(101), 1, 1)
    assert books.view('ETH/USDT')['nonce'] is None
    books.push('ETH/USDT', wire_depth(102), 10, 2)
    assert books.view('ETH/USDT')['usable']
    assert index.db.execute('SELECT available_ns FROM tops ORDER BY seq').fetchall() == [(10,), (10,)]
    index.close()


def test_bootstrap_resource_cap_unqualified_not_silent_eviction(tmp_path):
    books, index = owner(tmp_path, finish=100, max_buffer=1)
    books.push('ETH/USDT', wire_depth(101), 1, 1)
    books.push('ETH/USDT', wire_depth(102), 2, 2)
    assert books.result()['symbols']['ETH/USDT']['status'] == 'NOT_EVALUABLE'
    assert not books.view('ETH/USDT')['usable']
    index.close()


def test_missing_future_seed_does_not_leak_archive_absence_to_prefix(tmp_path):
    books, index = owner(tmp_path, finish=100)
    missing_index = AuditIndex(tmp_path / 'missing.sqlite', fixture_universe())
    missing = OwnedL2({}, missing_index)
    for seq in (1,2):
        books.push('ETH/USDT', wire_depth(100+seq), seq, seq)
        missing.push('ETH/USDT', wire_depth(100+seq), seq, seq)
    assert books.view('ETH/USDT') == missing.view('ETH/USDT')
    assert missing.result()['symbols']['ETH/USDT']['status'] == 'NOT_EVALUABLE'
    index.close()
    missing_index.close()


def test_fresh_source_and_owner_can_start_separate_lineage(tmp_path):
    original_path, new_path = tmp_path / 'old', tmp_path / 'new'
    rows(original_path, [raw()], generation=1)
    rows(new_path, [raw()], generation=2, source='fresh')
    old = next(iter_frames(original_path, fixture_decoder()))
    new = next(iter_frames(new_path, fixture_decoder()))
    assert old.receipt.source_id != new.receipt.source_id
    assert new.receipt.transport_generation == 2
    # No merging is performed; each reader has its own sequence starting at 1.
    assert old.receipt.sequence == new.receipt.sequence == 1


def test_qualification_blocks_network_calls():
    import socket
    from .qualify import offline_only
    with offline_only():
        with pytest.raises(RuntimeError, match='NETWORK_FORBIDDEN'):
            socket.getaddrinfo('api.mexc.com', 443)


def test_disconnect_cannot_reuse_active_lineage(tmp_path):
    books, index = owner(tmp_path)
    books.push('ETH/USDT', wire_depth(101), 1, 1)
    books.push('ETH/USDT', wire_depth(102), 2, 2)
    books.invalidate_transport('synthetic disconnect')
    books.push('ETH/USDT', wire_depth(103), 3, 3)
    assert not books.view('ETH/USDT')['usable']
    assert books.view('ETH/USDT')['nonce'] == 102
    index.close()


def test_equal_version_top_matches_exactly_and_ahead_is_pending(tmp_path):
    books, index = owner(tmp_path)
    decoded = fixture_decoder().decode(raw('bookTicker', body=ticker(version='102')), receive_wall_ms=0, receive_monotonic_ns=0)
    assert index.ticker('ETH/USDT', decoded.book_ticker, 1) is None
    books.push('ETH/USDT', wire_depth(101), 2, 2)
    books.push('ETH/USDT', wire_depth(102), 3, 3)
    assert index.counts['top_equal'] == 1
    bad = replace(decoded.book_ticker, version=101)
    assert index.ticker('ETH/USDT', bad, 4) is True
    from market_data.market_files.mexc_d1_decoder import WireLevel, WireNumber
    from decimal import Decimal
    bad = replace(bad, bid=WireLevel(bad.bid.price, WireNumber('3', Decimal('3'))))
    assert index.ticker('ETH/USDT', bad, 5) is False
    index.close()


def test_manifest_and_source_verification_fail_before_frames(tmp_path):
    # Reuse existing bundle verifier with synthetic tampering; no E2A input write.
    # Seal the fixture directly; acquisition is never invoked.
    (tmp_path / 'one').write_bytes(b'input')
    manifest = dict(format='ER05_E2A_MANIFEST_V1', files={'one': dict(bytes=5, sha256=hashlib.sha256(b'input').hexdigest())})
    encoded = json.dumps(manifest).encode()
    (tmp_path / 'manifest.json').write_bytes(encoded)
    (tmp_path / 'manifest.sha256').write_text(hashlib.sha256(encoded).hexdigest())
    (tmp_path / 'one').write_bytes(b'other')
    with pytest.raises(ValueError, match='evidence hash mismatch'):
        NativeSource(tmp_path)


def seal_fixture(path):
    names = [p for p in path.iterdir() if p.name not in ('manifest.json','manifest.sha256')]
    manifest = dict(format='ER05_E2A_MANIFEST_V1', files={p.name: dict(bytes=p.stat().st_size,
        sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in names})
    encoded = json.dumps(manifest).encode()
    (path / 'manifest.json').write_bytes(encoded)
    (path / 'manifest.sha256').write_text(hashlib.sha256(encoded).hexdigest())


@pytest.mark.parametrize('fault', ('none','source','ccxt','schema','universe'))
def test_capture_provenance_pins_are_required(tmp_path, fault):
    from pathlib import Path
    from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
    from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import SOURCE_FILES
    from .source import REPO
    schema_dir = REPO / 'market_data/market_files/mexc_schema'
    intent = dict(required_ccxt_version=CCXT_VERSION, installed_versions={'ccxt': CCXT_VERSION},
        required_installed_source_pins=SOURCE_PINS, git_head='synthetic-declaration',
        source_sha256={name: hashlib.sha256((REPO/name).read_bytes()).hexdigest() for name in SOURCE_FILES})
    schema = json.loads((schema_dir/'manifest.json').read_text(encoding='utf-8'))
    config = dict(symbols=list(SYMBOLS))
    if fault == 'source': intent['source_sha256'][SOURCE_FILES[0]] = '0'*64
    if fault == 'ccxt': intent['required_ccxt_version'] = 'unreviewed'
    if fault == 'schema': schema['commit'] = 'unreviewed'
    if fault == 'universe': config['symbols'] = ['BTC/USDT']
    for name, value in (('intent.json',intent), ('config.json',config),
                         ('reference_schema_manifest.json',schema), ('market_metadata.json',metadata(SYMBOLS))):
        (tmp_path/name).write_text(json.dumps(value), encoding='utf-8')
    (tmp_path/'reference_descriptor.pb').write_bytes((schema_dir/'descriptor.pb').read_bytes())
    seal_fixture(tmp_path)
    if fault == 'none': assert verify_inputs(tmp_path)['symbols'] == list(SYMBOLS)
    else:
        with pytest.raises(SourceError): verify_inputs(tmp_path)
