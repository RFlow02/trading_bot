"""Actual pinned MEXC driver with synthetic public wire, no network authority."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

from integration.integration_tests.test_causal_clock import observation
from integration.integration_tests.test_risk_paper_closed_loop import runtime as legacy_runtime, fill_events as legacy_events
from market_data.market_tests.test_mexc_causal_driver import driver, send_depth, drain
from recovery.recovery_files.health_evidence import TimedHealthPolicy
from recovery.recovery_tests.test_supervised_session import initialize as legacy_initialize
from risk.risk_files.risk_models import UnavailablePolicy

POLICY = TimedHealthPolicy(1000, 1_000_000)  # artificial Clock domains: not a live skew limit


def runtime():
    values = legacy_runtime()
    values['market_state'] = replace(values['market_state'], symbol='ETH/USDT')
    values['accounting_state'] = replace(values['accounting_state'], symbol='ETH/USDT')
    session = values['risk_session']
    config = session.risk_config
    changes = {name: replace(getattr(config, name), unavailable_policy=UnavailablePolicy.VETO_NEW_ORDERS)
               for name in ('stream_failure', 'reconciliation_mismatch', 'exchange_clock_anomaly')}
    values['risk_session'] = replace(session, risk_config=replace(config, **changes))
    return values


def fill_events(*args, **kwargs):
    return tuple(replace(event, symbol='ETH/USDT') for event in legacy_events(*args, **kwargs))


class FeedFixture:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.driver, self.client = self.loop.run_until_complete(self.create())

    async def create(self):
        tick = 35
        def clock():
            nonlocal tick
            tick += 1
            return observation(tick)
        source, client = driver(clock_sampler=clock)
        client.connection = SimpleNamespace(closed=False)
        source.fetch_order_book = AsyncMock(return_value=dict(symbol='ETH/USDT', bids=[[99.95,10.0]],
            asks=[[100.05,10.0]], timestamp=1800, datetime=None, nonce=100))
        send_depth(source, client, bids=(('99.95','10'),))
        send_depth(source, client, 103, 105, bids=(('99.95','10'),))
        await source.load_order_book(client, 'orderbook:ETH/USDT', 'ETH/USDT')
        source._fixture_capture_prefix = tuple(drain(source))
        return source, client

    def close(self):
        self.loop.run_until_complete(self.driver.close())
        self.loop.close()


def initialize(owner, root, *, timed_profile=None, **changes):
    if timed_profile is None:
        return legacy_initialize(owner, root, **changes)
    values = runtime()
    names = ('market_state', 'accounting_state', 'risk_session', 'risk_control')
    defaults = {name: values[name] for name in names}
    defaults.update(changes)
    return legacy_initialize(owner, root, timed_profile=timed_profile, **defaults)
