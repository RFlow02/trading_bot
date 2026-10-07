"""Standalone feedback has the same interruption boundary as the closed loop."""

from decimal import Decimal
from unittest.mock import patch

import pytest

from integration.integration_files import paper_feedback_cycle as feedback
from integration.integration_tests import test_paper_feedback_cycle as fixtures
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.oms_paper_adapter import route_prepared_command


def test_standalone_feedback_interrupt_after_oms_fill_invalidates_runtime():
    for interruption in (KeyboardInterrupt("accounting interrupted"), SystemExit("accounting interrupted")):
        clock, queue, exchange, store, ids, audit, guard = fixtures.make_context()
        prepared = fixtures.route_bid_place(exchange, store, ids, audit, guard)
        fixtures.schedule_bid_fill(clock, queue, quantity=0.4)
        accounting = fixtures.make_accounting_state()
        before_audit = len(audit.entries())
        with patch.object(feedback, "apply_execution_result", side_effect=interruption), \
                pytest.raises(type(interruption)) as caught:
            feedback.run_paper_feedback_cycle(
                exchange, 1070, 5001, guard, store, frozenset(), audit,
                accounting, fixtures.make_fee_schedule())
        assert caught.value is interruption
        assert clock.now_ms() == 1070
        order = store.get_by_client_id(prepared.order.client_order_id)
        assert order.status is OrderStatus.PARTIAL
        assert order.filled_quantity == 0.4
        assert exchange.get_order(order.client_order_id).filled_quantity == 0.4
        assert len(audit.entries()) == before_audit + 2
        assert accounting.base_quantity == Decimal("0")
        assert accounting.quote_quantity == Decimal("1000")
        assert exchange.failed is True
        with pytest.raises(RuntimeError, match="run is invalid"):
            exchange.advance_to(1080)
        with pytest.raises(RuntimeError, match="run is invalid"):
            route_prepared_command(prepared, exchange, fixtures.LATENCY)
