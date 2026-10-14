"""Declared synthetic fixtures: no claims about real instruments or optimal sizing."""
from dataclasses import replace
from decimal import Decimal as D

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from market_data.market_files.market_state import MarketState
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.fixtures import fixture_universe
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import ClockScenario, LatencyScenario
from .driver import AgentView, CausalPaperDriver, ReplayScenario, VenueObservation, NS

SYMBOL = 'SYNTHX/BTC'
LINEAGE = (SYMBOL, 'synthetic-source', 7)


def scenario(*, outbound_ms=10, feedback_ms=40, processing_ns=0, expires_ms=10000,
             anchor_exchange_ns=0, drift_ppm=0, anchor_upper_ns=None):
    clock = ClockScenario(0, anchor_exchange_ns, anchor_exchange_ns if anchor_upper_ns is None else anchor_upper_ns,
                          drift_ppm, expires_ms * NS, 0, 'SYNTHETIC_CLOCK_TRUTH')
    latency = LatencyScenario(outbound_ms * NS, outbound_ms * NS, feedback_ms * NS,
                              0, 0, 'SYNTHETIC_LATENCY_NOT_ESTIMATED')
    return ReplayScenario(clock, latency, 20 * NS, processing_ns, 'SYNTHETIC_PROTOCOL',
                          10000, 2000, 1000, 1000)


def observation(event, *, publication_ms=None, sequence=1, item=0, lineage=LINEAGE):
    return VenueObservation(event, (event.exchange_timestamp_ms if publication_ms is None else publication_ms) * NS,
                            sequence, item, lineage, 'SYNTHETIC_INPUT')


def initial_events(*, levels=True):
    result = [observation(TopOfBookUpdate(SYMBOL, 98., 102., 0))]
    if levels:
        for i, (side, price, quantity) in enumerate((('BID', 96., .05), ('BID', 92., .02),
                ('BID', 88., .01), ('ASK', 104., .01), ('ASK', 108., .01), ('ASK', 112., .01)), 2):
            result.append(observation(BookLevelUpdate(SYMBOL, side, price, quantity, 0), sequence=i))
    return result


def trade(time_ms, identity, quantity, *, price=96., side='SELL', publication_ms=None, sequence=20):
    return observation(AggressiveTradeEvent(SYMBOL, side, price, quantity, time_ms, identity),
                       publication_ms=publication_ms, sequence=sequence)


def make_driver(events=(), *, protocol=None, quote=None, inventory=None, capital='1000',
                fees='0.001', constraints=None):
    return CausalPaperDriver(fixture_universe((SYMBOL, 'PEER/DAI')), SYMBOL, LINEAGE,
        protocol or scenario(), iter(sorted(events, key=lambda v: v.key)),
        execution_constraints=constraints or ExecutionConstraints(InstrumentConstraints(.01, 1.), .01, .01),
        quote_config=quote or QuoteConfig(3, 2., 2., 2., 2., 300., 300., 1., 1., 0.),
        inventory_config=inventory or InventoryConfig(.5, 0., 0., .9),
        fee_schedule=FeeSchedule(D(fees), D('0.002')),
        initial_accounting=AccountingState(SYMBOL, D(0), D(capital), None, D(0), D(0)),
        risk_config=risk_config(), execution_session_id='synthetic')


def view(cutoff_ms, *, bid=98., ask=102., received_ms=None, lineage=LINEAGE, available_ns=None):
    receive = cutoff_ms if received_ms is None else received_ms
    market = MarketState(SYMBOL, cutoff_ms, receive, receive, receive, receive, None, None,
                         bid, ask, 1., 1., None, None, None, None)
    return AgentView(market, cutoff_ms * NS,
                     receive * NS if available_ns is None else available_ns, lineage, 'synthetic-prefix')


def recycling_fixture():
    events = initial_events() + [trade(30, 'buy-partial-1', .07), trade(35, 'buy-partial-2', .1),
        trade(100, 'sell-partial', .02, price=104., side='BUY'), trade(170, 'buy-again', .1, price=92.)]
    driver = make_driver(events)
    for cutoff in (10, 40, 80, 150, 220):
        driver.decide(cutoff * NS, view(cutoff))
    driver.advance(260 * NS)
    return driver
