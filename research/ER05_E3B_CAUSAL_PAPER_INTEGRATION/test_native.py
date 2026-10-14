"""Synthetic sealed archives with non-cohort symbols, owned L2 and full paper routing."""
from dataclasses import replace
import hashlib
import json

import pytest

from market_data.market_tests.test_mexc_d1_decoder import deal, depth, ticker
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import SOURCE_FILES
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.fixtures import market, metadata
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource, REPO
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.test_native import raw, rows
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.test_market_agnostic import seal_fixture
from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
from .driver import CausalPaperDriver, NS, QualificationError, encode
from .fixtures import SYMBOL, make_driver, scenario
from .native import NativeAgent, build_catalog, catalog_events
from .cli import load_protocol

PEER = 'RENAMED/DAI'


def bundle(path, *, future_bid='98'):
    path.mkdir()
    scope = (SYMBOL, PEER)
    markets = {s: market(s) for s in scope}
    markets[PEER]['id'] = markets[PEER]['info']['symbol'] = 'OPAQUE_MEXC_42'
    for row in markets.values():
        row['limits'] = dict(cost=dict(min=1.), amount=dict(min=.01))
    intent = dict(required_ccxt_version=CCXT_VERSION, installed_versions={'ccxt': CCXT_VERSION},
        required_installed_source_pins=SOURCE_PINS, git_head='SYNTHETIC_NO_LIVE_CAPTURE',
        source_sha256={n: hashlib.sha256((REPO/n).read_bytes()).hexdigest() for n in SOURCE_FILES})
    for name, data in (('config.json', dict(symbols=list(scope))),
            ('market_metadata.json', metadata(scope, rows=markets)), ('intent.json', intent)):
        (path/name).write_text(json.dumps(data), encoding='utf-8')
    schema = REPO/'market_data/market_files/mexc_schema'
    (path/'reference_descriptor.pb').write_bytes((schema/'descriptor.pb').read_bytes())
    (path/'reference_schema_manifest.json').write_bytes((schema/'manifest.json').read_bytes())
    payloads, received = [], []
    for i, s in enumerate(scope):
        native = markets[s]['id']
        payloads.append(raw('depth', symbol=native, send=2000+i,
            body=depth(head='101', tail='101', bids=(('96', '0.05'),), asks=())))
        received.append((2001+i)*NS)
    for i, s in enumerate(scope):
        native = markets[s]['id']
        payloads.append(raw('depth', symbol=native, send=2002+i,
            body=depth(head='102', tail='102', bids=(('92', '0.02'),), asks=())))
        received.append((2003+i)*NS)
    for i, s in enumerate(scope):
        payloads.append(raw('bookTicker', symbol=markets[s]['id'], send=2004+i,
                            body=ticker(bid='98', ask='102', quantity='1', version='102')))
        received.append((2005+i)*NS)
    for i, s in enumerate(scope):
        payloads.append(raw(symbol=markets[s]['id'], send=2025+i,
            body=deal(price='96', quantity='0.1', side=2, time=2021+i, trade_id='SHARED_ID')))
        received.append((2030+i)*NS)
    payloads.append(raw('bookTicker', symbol=markets[SYMBOL]['id'], send=2100,
                       body=ticker(bid=future_bid, ask='102', quantity='1', version='102')))
    received.append(2150*NS)
    rows(path/'frames.ndjson', payloads, times=received)
    rest = []
    for s in scope:
        rest.append(dict(url=f'https://api.mexc.com/api/v3/depth?symbol={markets[s]["id"]}&limit=2000',
            method='GET', outcome='RECEIVED',
            started=dict(wall_ns=0, monotonic_before_ns=0, monotonic_after_ns=0),
            finished=dict(wall_ns=1, monotonic_before_ns=1, monotonic_after_ns=1),
            response=dict(lastUpdateId=100, timestamp=1900, bids=[['98','1']], asks=[['102','1']])))
    (path/'public_rest.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in rest), encoding='utf-8')
    seal_fixture(path)
    return NativeSource(path)


def native_driver(source, catalog, summary, symbol=SYMBOL):
    sample = make_driver()
    return CausalPaperDriver(source.universe, symbol, tuple(summary['lineages'][symbol]), scenario(),
        catalog_events(catalog, symbol, end_exchange_ms=2200), execution_constraints=sample.constraints,
        quote_config=sample.quote_config, inventory_config=sample.inventory_config,
        fee_schedule=sample.fees, initial_accounting=replace(sample.initial, symbol=symbol),
        risk_config=sample.risk_config, execution_session_id='native-synthetic')


def test_sealed_native_source_owned_l2_to_quotes_risk_oms_paper_accounting(tmp_path):
    source = bundle(tmp_path/'input')
    output = tmp_path/'output'
    output.mkdir()
    summary = build_catalog(source, output, end_exchange_ms=2200, end_receive_ns=2200*NS, max_events=1000)
    assert summary['counts']['archive_trade_ids_checked'] == 2
    assert summary['counts']['initial_active_snapshots'] == 2
    for s in source.universe.symbols:
        agent_dir = tmp_path/s.replace('/','_')
        agent_dir.mkdir()
        agent = NativeAgent(source, s, scenario(), agent_dir)
        driver = native_driver(source, output/'venue.sqlite', summary, s)
        first = driver.decide(2010*NS, agent.at(2010*NS))
        assert len(first.routed_orders) == 3 and not first.quote_decision.asks
        second = driver.decide(2040*NS, agent.at(2040*NS))
        assert driver.accounting.base_quantity == 0 and not second.quote_decision.asks
        third = driver.decide(2070*NS, agent.at(2070*NS))
        assert third.quote_decision.asks and driver.accounting.base_quantity > 0
        fill = next(r for r in driver.trace if r.get('applied_fill_id'))
        assert fill['cause']['event']['trade_id'] == 'SHARED_ID'
        assert fill['cause']['lineage'][0] == s
        assert fill['cause']['publication_exchange_ns'] > fill['generated_exchange_ns']
        assert fill['cause']['original_receive_ns'] > fill['cause']['publication_exchange_ns']
        assert fill['cause']['payload_sha256'] and fill['cause']['prefix_sha256']
        driver.check_accounting()
        agent.close()


def test_native_future_payload_changes_do_not_change_earlier_agent_view_or_decision(tmp_path):
    outcomes = []
    for i, future_bid in enumerate(('98', '97')):
        source = bundle(tmp_path/('input'+str(i)), future_bid=future_bid)
        output = tmp_path/('out'+str(i))
        output.mkdir()
        summary = build_catalog(source, output, end_exchange_ms=2200, end_receive_ns=2200*NS, max_events=1000)
        agent = NativeAgent(source, SYMBOL, scenario(), output)
        driver = native_driver(source, output/'venue.sqlite', summary)
        decision = driver.decide(2010*NS, agent.at(2010*NS))
        outcomes.append(encode(decision))
        agent.close()
    assert outcomes[0] == outcomes[1]


def test_agent_bootstrap_and_delayed_frame_availability_not_promoted_to_pass(tmp_path):
    source = bundle(tmp_path/'input')
    protocol = replace(scenario(), processing_ns=10*NS)
    agent = NativeAgent(source, SYMBOL, protocol, tmp_path)
    assert agent.at(2008*NS) is None
    assert agent.books.view(SYMBOL)['state'] == 'BOOTSTRAPPING'
    assert agent.at(2010*NS) is None
    assert agent.at(2020*NS) is not None
    assert agent.prefix.last_receive <= 2010*NS
    agent.close()


def test_out_of_order_publication_is_not_exchange_sorted_on_agent_path(tmp_path):
    source = bundle(tmp_path/'input')
    # Synthetic receive-ordered ticker newer than a later received old publication.
    from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import iter_frames
    path = tmp_path/'reordered'
    native = source.universe.symbol_ids[SYMBOL]
    rows(path, [raw('bookTicker', symbol=native, send=2100, body=ticker(bid='98', ask='102')),
                raw('bookTicker', symbol=native, send=2050, body=ticker(bid='98', ask='102'))],
         times=[2200*NS, 2300*NS])
    from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import AvailablePrefix
    prefix = AvailablePrefix(iter_frames(path, source.decoder), processing_ns=5*NS, processing_ref='SYNTHETIC')
    assert [f.envelope.send_time_ms for f in prefix.advance(2400*NS)] == [2100,2050]


def test_protocol_is_explicit_and_horizon_bounded(tmp_path):
    config_path = __import__('pathlib').Path(__file__).with_name('PROTOCOL.json')
    config, protocol = load_protocol(config_path)
    assert protocol.clock.anchor_exchange_lower_ns == protocol.clock.anchor_exchange_upper_ns
    config['windows_ms'][-1] = 400000
    path = tmp_path/'bad.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    with pytest.raises(ValueError, match='horizon'):
        load_protocol(path)
