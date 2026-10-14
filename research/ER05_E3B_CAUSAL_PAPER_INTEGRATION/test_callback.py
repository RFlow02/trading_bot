"""Regressions for the only production extension: exact observation after each event."""
import pytest

from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType
from .fixtures import make_driver, SYMBOL


def test_callback_default_result_and_economic_owner_state_unchanged():
    plain, observed = make_driver(), make_driver()
    captured = []
    for driver in (plain, observed):
        driver.paper.event_queue.schedule(10, PaperEventType.MARKET_TRADE, None, 0,
            trade=AggressiveTradeEvent(SYMBOL, 'SELL', 96., .1, 10, 'id'))
        driver.paper.submit_place('order', SYMBOL, 'BID', 97., .1, 5, 5)
    a = plain.paper.advance_to(20)
    b = observed.paper.advance_to(20, on_event=lambda event, responses: captured.append((event, responses)))
    assert a == b
    assert plain.paper.orders_snapshot() == observed.paper.orders_snapshot()
    assert plain.paper.execution_responses_snapshot() == observed.paper.execution_responses_snapshot()
    assert [e for e, _ in captured] == list(b.processed_events)
    assert tuple(r for _, batch in captured for r in batch) == b.execution_responses


def test_same_ms_trade_causes_are_attributed_without_reconstructing_matching():
    driver = make_driver()
    driver.paper.submit_place('order', SYMBOL, 'BID', 97., 1., 5, 5)
    for identity, qty in (('first', .1), ('second', .2)):
        driver.paper.event_queue.schedule(10, PaperEventType.MARKET_TRADE, None, 0,
            trade=AggressiveTradeEvent(SYMBOL, 'SELL', 96., qty, 10, identity))
    causes = []
    driver.paper.advance_to(20, on_event=lambda e, rs: causes.extend((e.trade.trade_id, r.fill_quantity)
        for r in rs if r.fill_id is not None))
    assert causes == [('first', .1), ('second', .2)]


def test_callback_exception_is_existing_fail_stop_after_owner_mutation():
    driver = make_driver()
    driver.paper.submit_place('order', SYMBOL, 'BID', 97., 1., 5, 5)
    def fail(event, responses):
        raise RuntimeError('observer failed')
    with pytest.raises(RuntimeError, match='observer failed'):
        driver.paper.advance_to(20, on_event=fail)
    assert driver.paper.failed and driver.paper.get_order('order').arrival_at_ms == 5
    with pytest.raises(RuntimeError):
        driver.paper.advance_to(20)


def test_noncallable_observer_is_pure_preflight_failure():
    driver = make_driver()
    with pytest.raises(ValueError, match='callable'):
        driver.paper.advance_to(20, on_event=1)
    assert driver.paper.current_time_ms == 0 and not driver.paper.failed
