"""Hyperliquid Spot Paper pipeline: real Quote/Risk/OMS/Paper/Accounting components on official-format feed data.

Clock domains: exchange time t (Paper, feed timestamps) and local time at(t) = t + 3900 ms (receipt, decisions)."""
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.hyperliquid_paper import (
    HyperliquidPaperConfig, HyperliquidPaperJournal, HyperliquidPaperSession, VenueTermsError,
)
from integration.integration_files.risk_session_state import start_risk_session
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from oms.oms_files.execution_event_ledger import Admission, EventConflict, ExecutionEventLedger
from oms.oms_files.execution_response import ExecutionResponseType as T
from oms.oms_files.hyperliquid_order_terms import is_valid_price
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskAction, RiskLatch
from risk.risk_tests.helpers import config as risk_fixture

D = Decimal
HYPE = HyperliquidSpotInstrument('mainnet', '@107', 107, 'HYPE', 'USDC', '0x0d01dc56dcaaca66ad901c959b4011ec',
                                 '0x6d1e7cde53ba9467b783cb7c530ce054', 2)


def with_tmp(test):
    """Run the test with a fresh temporary directory; no pytest fixture (the project runner calls tests bare)."""
    def run():
        with tempfile.TemporaryDirectory() as folder:
            test(Path(folder))
    run.__name__, run.__qualname__, run.__module__, run.__doc__ = test.__name__, test.__qualname__, test.__module__, test.__doc__
    return run


def at(t):
    return t + 3900


def book(t, bids, asks):
    return dict(coin='@107', time=t, levels=[[dict(px=p, sz=s, n=1) for p, s in bids],
                                             [dict(px=p, sz=s, n=1) for p, s in asks]])


def trade(t, side, px, sz, tid):
    return dict(coin='@107', side=side, px=px, sz=sz, time=t, tid=tid, hash='0x' + '0'*64, users=['0x1', '0x2'])


def risk_config():
    cfg = risk_fixture()
    return replace(cfg,
                   max_inventory=replace(cfg.max_inventory, max_base_notional=D('600'), hard_max_base_ratio=D('.9')),
                   min_inventory=replace(cfg.min_inventory, limit=D('0')),
                   max_order_notional=replace(cfg.max_order_notional, limit=D('150')),
                   capital_limit=replace(cfg.capital_limit, limit=D('2000')))


def session(tmp_path, base='0', quote='1000', session_cls=HyperliquidPaperSession):
    config = HyperliquidPaperConfig(HYPE, 'hlp', QuoteConfig(1, 1., 1., .5, .5, 100., 100., 1., 1., 0.),
                                    InventoryConfig(.5, .2, 0., .95), PaperLatencyConfig(40, 70, 30, 60))
    accounting = AccountingState('@107', D(base), D(quote), D('78') if D(base) else None, D(0), D(0))
    s = session_cls(config, accounting, None, tmp_path/'journal.jsonl', start_exchange_ms=900)
    for k, t in enumerate(range(950, 1001, 10)):         # six snapshots: the sampled sigma needs 5 returns
        bid = ('77.9', '77.89', '77.91', '77.9', '77.88', '77.9')[k]
        s.on_l2(book(t, [(bid, '40'), ('77.8', '50')], [('78.1', '30'), ('78.2', '60')]), at(t))
    s.risk_session = start_risk_session(accounting, s.market_state(at(1000)), risk_config(),
                                        RiskLatch(LatchPhase.NORMAL, None, (), None))
    return s


def step(s, t, target=None):
    return s.step(decision_ms=at(t), feedback_ms=at(t) + 1, target_exchange_ms=target or t + 100,
                  risk_control=ControlInputs(False))


@with_tmp
def test_full_cycle_quote_risk_oms_alo_paper_fill_accounting_and_journal(tmp_path):
    s = session(tmp_path)
    decision, _ = step(s, 1000)
    assert decision.risk_result.risk_decision.action is RiskAction.ALLOW
    assert len(decision.routed_orders) == 1
    order = s.store.active_orders('@107')[0]
    assert order.status is OrderStatus.OPEN and order.side == 'BID'
    assert is_valid_price(repr(order.price), HYPE.sz_decimals)
    wire = s.wire_actions[0]['orders'][0]
    assert wire['t'] == {'limit': {'tif': 'Alo'}} and wire['a'] == 10107 and wire['r'] is False
    assert D(wire['p']) == D(repr(order.price)) and D(wire['s']) == D(repr(order.original_quantity))
    s.on_l2(book(1140, [('77.9', '10')], [('78.1', '30')]), at(1140))
    s.on_trade(trade(1150, 'A', '77.8', '5', 991), at(1150))       # a seller trades through our bid
    step(s, 1150, 1200)
    filled = s.store.get_by_client_id(order.client_order_id)
    assert filled.filled_quantity == order.original_quantity
    qty, px = D(repr(order.original_quantity)), D(repr(order.price))
    assert s.accounting.base_quantity == qty
    assert s.fill_ledger.balances['HYPE'] == qty*(1 - D('0.0004'))           # the venue charges the received HYPE
    assert s.accounting.fees_paid_quote == px*qty*D('0.0004')               # Paper charges its quote value
    kinds = [r['record']['kind'] for r in HyperliquidPaperJournal.verify(tmp_path/'journal.jsonl')]
    assert {'snapshot', 'wire_action_unsigned', 'decision', 'ledger', 'trade', 'fill', 'cycle'} <= set(kinds)


@with_tmp
def test_journal_tampering_is_detected(tmp_path):
    s = session(tmp_path)
    step(s, 1000)
    path = tmp_path/'journal.jsonl'
    lines = path.read_text().splitlines()
    lines[3] = lines[3].replace('77.9', '77.8')
    path.write_text('\n'.join(lines) + '\n')
    with pytest.raises(ValueError, match='chain'):
        HyperliquidPaperJournal.verify(path)


@with_tmp
def test_invalid_snapshot_stops_new_decisions_but_not_feedback(tmp_path):
    s = session(tmp_path)
    step(s, 1000)
    assert not s.on_l2(book(1200, [('78.2', '1')], [('78.1', '1')]), at(1200))   # crossed: refused, book invalid
    decision, outcomes = step(s, 1200, 1300)
    assert decision is None
    kinds = [json.loads(l)['record']['kind'] for l in (tmp_path/'journal.jsonl').read_text().splitlines()]
    assert 'snapshot_invalid' in kinds and 'decision_skipped' in kinds
    assert s.market_state(at(1300)) is None


@with_tmp
def test_vanished_levels_are_zeroed_in_paper(tmp_path):
    s = session(tmp_path)
    scheduled = []
    original = s.paper.event_queue.schedule

    def record(**kwargs):
        scheduled.append(kwargs)
        return original(**kwargs)
    s.paper.event_queue.schedule = record
    s.on_l2(book(1050, [('77.9', '40')], [('78.1', '30')]), at(1050))             # 77.8 and 78.2 disappear
    zeros = {(k['book_update'].side, k['book_update'].price) for k in scheduled
             if k.get('book_update') is not None and k['book_update'].displayed_quantity == 0.}
    assert zeros == {('BID', 77.8), ('ASK', 78.2)}


@with_tmp
def test_off_grid_terms_fail_stop_before_paper(tmp_path):
    from integration.integration_files import hyperliquid_paper as module
    s = session(tmp_path)
    original = module.canonicalize

    def drifted(**kwargs):                      # a serializer that would move the bid one tick up
        return original(**dict(kwargs, intent_price=kwargs['intent_price'] + .01))
    with patch.object(module, 'canonicalize', drifted), pytest.raises(VenueTermsError):
        step(s, 1000)
    assert s.paper.failed and s.paper.orders_snapshot() == ()


@with_tmp
def test_alo_order_crossing_at_arrival_is_rejected_without_a_fill(tmp_path):
    s = session(tmp_path)
    step(s, 1000, 1020)                                                       # placed, arrives at 1040
    s.on_l2(book(1030, [('77.5', '5')], [('77.7', '5')]), at(1030))           # market falls through our bid
    _, outcomes = step(s, 1030, 1100)
    rejected = [r for _, r in outcomes if r.response_type is T.ORDER_REJECTED]
    assert rejected and rejected[0].reason == 'post_only_would_cross'
    assert s.accounting.base_quantity == 0


class RedeliveringSession(HyperliquidPaperSession):
    """A venue that re-delivers every response twice and can replay an extra response."""
    replay = ()

    def _advance(self, target_exchange_ms):
        responses = super()._advance(target_exchange_ms)
        return tuple(r for r in responses for _ in range(2)) + tuple(self.replay)


@with_tmp
def test_duplicated_feedback_is_admitted_once_and_conflicts_fail_stop(tmp_path):
    s = session(tmp_path, session_cls=RedeliveringSession)
    _, outcomes = step(s, 1000)
    assert [a for a, _ in outcomes] == [Admission.APPLY, Admission.DUPLICATE]
    assert s.store.active_orders('@107')[0].status is OrderStatus.OPEN
    s.replay = (replace(outcomes[0][1], exchange_order_id='another-oid'),)
    with pytest.raises(EventConflict):
        step(s, 1100, 1200)
    assert s.paper.failed


@with_tmp
def test_cancel_attempt_identity_and_restart_rebuild(tmp_path):
    s = session(tmp_path)
    step(s, 1000)
    order = s.store.active_orders('@107')[0]
    s.on_l2(book(1150, [('76.9', '40')], [('77.1', '30')]), at(1150))         # market moves: replace -> CANCEL
    step(s, 1150, 1200)
    assert s.ledger.current_attempt(order.client_order_id) == order.client_order_id + '/cancel-1'
    step(s, 1200, 1300)
    assert s.store.get_by_client_id(order.client_order_id).status is OrderStatus.CANCELLED
    journal = HyperliquidPaperJournal(tmp_path/'journal.jsonl')
    rebuilt = ExecutionEventLedger.from_records([r['ledger'] for r in journal.records if r['kind'] == 'ledger'])
    assert rebuilt.records == s.ledger.records and rebuilt.counts == s.ledger.counts
    cancel_events = [r for r in s.ledger.records if r.get('event_id', '').startswith('cancel:')]
    assert cancel_events and cancel_events[0]['admission'] == 'APPLY'


@with_tmp
def test_risk_kill_switch_cancels_and_places_nothing(tmp_path):
    s = session(tmp_path)
    step(s, 1000)
    decision, _ = s.step(decision_ms=at(1100), feedback_ms=at(1100) + 1, target_exchange_ms=1200,
                         risk_control=ControlInputs(True))
    commands = [p.command.command_type.value for p in decision.risk_result.oms_result.prepared_commands]
    assert 'PLACE' not in commands and 'CANCEL' in commands


@with_tmp
def test_fee_reconciliation_divergence_fail_stops(tmp_path):
    from integration.integration_files import hyperliquid_paper as module
    s = session(tmp_path)
    step(s, 1000)
    original = module.apply_execution_result

    def free_fill(state, result, fees):          # an Accounting that forgot the fee
        return original(state, result, replace(fees, maker_rate=D(0)))
    s.on_l2(book(1140, [('77.9', '10')], [('78.1', '30')]), at(1140))
    s.on_trade(trade(1150, 'A', '77.8', '5', 992), at(1150))
    with patch.object(module, 'apply_execution_result', free_fill), pytest.raises(ValueError, match='fee reconciliation'):
        step(s, 1150, 1200)
    assert s.paper.failed
