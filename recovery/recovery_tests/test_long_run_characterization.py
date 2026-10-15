"""Long-run Phase A characterization: pin CURRENT semantics a bounded design must keep.

Read-only with respect to production code. Each test documents a property that
the long-run bounded-memory proposal relies on or must preserve:

- Risk REJECT_BURST depends only on reject timestamps inside its configured
  window (B6: a windowed reject snapshot can keep the RiskDecision identical,
  while RiskInputs bytes would differ).
- OMS fill deduplication is global across orders and an unknown client ID is
  refused (B1/B6: physical retirement needs a cold lookup that keeps global
  fill-ID membership, never a per-order or sequential shortcut).
- Only a late fill can change a terminal OMS order; every other late response
  is a no-op or an error, but each still needs the order present (B1 REOPEN).
- Terminal Paper orders never take part in matching again but stay retained
  (B1/B2: Paper retirement does not change matching, only evidence).
"""
from dataclasses import replace
import random
import unittest

from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperOrderStatus
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_tests.helpers import A, changed, config

T = ExecutionResponseType


def _order(client_id, status, *, exchange_id="x-1", filled=0.0, cancel_pending=False, original=1.0):
    return OrderState(client_order_id=client_id, exchange_order_id=exchange_id, symbol="ETH/USDT", side="BID",
                      price=100.0, original_quantity=original, filled_quantity=filled, status=status,
                      cancel_pending=cancel_pending, created_at_ms=1000, updated_at_ms=1000)


def _response(kind, client_id="c-1", exchange_id="x-1", fill_id=None, quantity=None):
    return ExecutionResponse(kind, client_id, exchange_id, 2000, exchange_timestamp_ms=1500, fill_id=fill_id,
                             fill_quantity=quantity, fill_price=None if quantity is None else 100.0)


class RejectWindowCharacterization(unittest.TestCase):
    def test_reject_burst_decision_depends_only_on_timestamps_inside_the_window(self):
        rng = random.Random(20261015)
        sensitive = 0
        for _ in range(400):
            window, count = rng.randint(1, 500), rng.randint(1, 6)
            cfg = config()
            cfg = replace(cfg, reject_burst=replace(cfg.reject_burst, reject_window_ms=window, reject_burst_count=count))
            now = 10_000
            stamps = tuple(rng.randint(now - 3 * window, now) for _ in range(rng.randint(0, 12)))
            inside = tuple(ts for ts in stamps if ts >= now - window)  # order and duplicates kept
            full = evaluate_risk(replace(changed('orders', recent_reject_timestamps_ms=A(stamps)), evaluated_at_ms=now), cfg)
            windowed = evaluate_risk(replace(changed('orders', recent_reject_timestamps_ms=A(inside)), evaluated_at_ms=now), cfg)
            self.assertEqual(full, windowed)
            # Negative control: dropping the boundary timestamp must be able to change the verdict.
            narrower = tuple(ts for ts in stamps if ts > now - window)
            if evaluate_risk(replace(changed('orders', recent_reject_timestamps_ms=A(narrower)), evaluated_at_ms=now), cfg) != full:
                sensitive += 1
        self.assertGreater(sensitive, 0)


class OmsRetirementCharacterization(unittest.TestCase):
    def test_fill_id_dedup_is_global_across_orders(self):
        store = OrderStore()
        store.add(_order("c-1", OrderStatus.OPEN, exchange_id="x-1", original=2.0))
        store.add(_order("c-2", OrderStatus.OPEN, exchange_id="x-2", original=2.0))
        first = apply_execution_response(_response(T.FILL_RECEIVED, "c-1", "x-1", "f-1", 1.0), store, frozenset())
        self.assertEqual(first.processed_fill_ids, frozenset({"f-1"}))
        # The same fill ID reported for ANOTHER order is silently a duplicate today:
        # membership must stay global even after c-1 leaves the working set.
        second = apply_execution_response(_response(T.FILL_RECEIVED, "c-2", "x-2", "f-1", 1.0), store,
                                          first.processed_fill_ids)
        self.assertIsNone(second.applied_fill)
        self.assertEqual(store.get_by_client_id("c-2").filled_quantity, 0.0)

    def test_response_for_an_unknown_client_id_is_refused(self):
        with self.assertRaisesRegex(ValueError, "does not exist in store"):
            apply_execution_response(_response(T.ORDER_ACCEPTED, "missing"), OrderStore(), frozenset())

    def test_only_a_late_fill_can_change_a_terminal_order(self):
        cases = {
            "accept_same_id": lambda: _response(T.ORDER_ACCEPTED),
            "accept_other_id": lambda: _response(T.ORDER_ACCEPTED, exchange_id="x-9"),
            "reject": lambda: _response(T.ORDER_REJECTED),
            "cancel_confirmed": lambda: _response(T.CANCEL_CONFIRMED),
            "cancel_rejected": lambda: _response(T.CANCEL_REJECTED),
            "new_fill": lambda: _response(T.FILL_RECEIVED, fill_id="f-new", quantity=0.5),
        }
        observed = {}
        for status in (OrderStatus.CANCELLED, OrderStatus.FILLED, OrderStatus.REJECTED):
            for name, response in cases.items():
                exchange_id = None if status is OrderStatus.REJECTED else "x-1"
                filled = 1.0 if status is OrderStatus.FILLED else 0.0
                store = OrderStore()
                before = _order("c-1", status, exchange_id=exchange_id, filled=filled)
                store.add(before)
                try:
                    result = apply_execution_response(response(), store, frozenset())
                    outcome = "noop" if result.order == before else "changed:" + result.order.status.value
                except ValueError:
                    outcome = "error"
                observed[status.value, name] = outcome
        changed_cases = {key: value for key, value in observed.items() if value.startswith("changed")}
        self.assertEqual(changed_cases, {("CANCELLED", "new_fill"): "changed:CANCELLED"})
        self.assertEqual(observed["CANCELLED", "accept_same_id"], "noop")
        self.assertEqual(observed["FILLED", "cancel_confirmed"], "noop")
        self.assertEqual(observed["FILLED", "new_fill"], "error")
        self.assertEqual(observed["REJECTED", "new_fill"], "error")


class PaperRetentionCharacterization(unittest.TestCase):
    def test_terminal_paper_order_never_matches_again_but_is_retained(self):
        exchange = PaperExchange(SimulatedClock(start_time_ms=1000), EventQueue(), amount_steps={"ETH/USDT": 0.1})
        exchange.submit_place("c-1", "ETH/USDT", "BID", 100.0, 1.0, 40, 70)
        exchange.advance_to(1100)
        exchange.submit_cancel("c-1", 40, 50)
        exchange.advance_to(1200)
        removed = exchange.get_order("c-1")
        self.assertIs(removed.status, PaperOrderStatus.REMOVED)
        responses = exchange.process_aggressive_trade(AggressiveTradeEvent("ETH/USDT", "SELL", 99.0, 5.0, 1200, "t-1"))
        self.assertEqual(responses, ())
        self.assertEqual(exchange.get_order("c-1"), removed)
        self.assertEqual(exchange.orders_snapshot(), (removed,))
        self.assertEqual(exchange._market_orders(), [])


if __name__ == "__main__":
    unittest.main()
