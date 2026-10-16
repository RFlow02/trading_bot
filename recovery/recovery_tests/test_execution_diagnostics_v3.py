"""Long-run D-LR-1a / D-LR-1: cached V2 digest and opt-in diagnostics V3 (Paper order delta chain).

V2 stays the default and byte-identical. V3 commits each cycle's exact value delta of the
Paper orders in a session-bound chain; the native replay recomputes it. In qualification
mode (full_order_digest=True) V3 rows also carry the original full digest, so both are
checked against the same independent replay. The chain is never presented as that digest.
"""
from dataclasses import replace
import json
import random
import unittest
from unittest import mock

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType, TopOfBookUpdate
from recovery.recovery_files.execution_evidence import (
    DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3, OrdersDigestCache, order_json, orders_chain_start, orders_chain_step,
    orders_delta, orders_digest)
from recovery.recovery_files.supervised_trial import TrialContractError
from recovery.recovery_files.trial_evidence import read_evidence
from recovery.recovery_tests import test_evidence_integrity as integrity
from recovery.recovery_tests import test_execution_observability as observability

V3 = dict(diagnostics=DIAGNOSTICS_SCHEMA_V3, full_order_digest=True)


def _exchange():
    return PaperExchange(SimulatedClock(start_time_ms=1000), EventQueue(), amount_steps={"ETH/USDT": 0.1},
                         execution_session_id="session-a")


def _random_paper_run(seed, steps=120):
    """Random native Paper activity; yields after every advance with the exchange."""
    rng = random.Random(seed)
    exchange = _exchange()
    exchange.enable_evidence_tracking()
    placed, now = [], 1000
    for step in range(steps):
        action = rng.random()
        if action < 0.35:
            client = f"c-{step:04d}"
            side = rng.choice(("BID", "ASK"))
            price = (99.5 if side == "BID" else 100.1) + rng.randint(0, 40) / 100 + step / 100000  # one order per price
            exchange.submit_place(client, "ETH/USDT", side, price, rng.choice((0.1, 0.5, 1.0)), rng.randint(5, 60),
                                  rng.randint(60, 120))
            placed.append(client)
        elif action < 0.55 and placed:
            client = rng.choice(placed)
            order = exchange.get_order(client)
            if order.status.value in ("RESTING",) and order.acknowledged_at_ms is not None:
                exchange.submit_cancel(client, rng.randint(5, 40), rng.randint(40, 80))
        target = now + rng.randint(20, 150)
        bid = rng.choice((99.8, 99.9, 100.0))
        exchange.event_queue.schedule(now + 1, PaperEventType.TOP_OF_BOOK_UPDATE, None, now,
                                      top_of_book=TopOfBookUpdate("ETH/USDT", bid, bid + 0.2, now + 1))
        if rng.random() < 0.4:
            side = rng.choice(("BUY", "SELL"))
            exchange.event_queue.schedule(now + 2, PaperEventType.MARKET_TRADE, None, now,
                trade=AggressiveTradeEvent("ETH/USDT", side, rng.choice((99.45, 99.7, 100.05, 100.4, 100.6)),
                                           rng.choice((0.1, 0.3, 2.0)), now + 2, f"t-{step}"))
        exchange.advance_to(target)
        now = target
        yield exchange


class PrimitiveTests(unittest.TestCase):
    def test_cached_digest_is_byte_identical_to_orders_digest(self):
        for seed in range(6):
            cache = OrdersDigestCache()
            for exchange in _random_paper_run(seed):
                orders = exchange.orders_snapshot()
                self.assertEqual(cache.digest(orders), orders_digest(orders))
                exchange.drain_evidence_changes()
        cache = OrdersDigestCache()
        self.assertEqual(cache.digest(()), orders_digest(()))

    def test_cache_follows_value_not_identity_of_a_reused_client_id(self):
        exchange = _exchange()
        order = exchange.submit_place("c-1", "ETH/USDT", "BID", 100.0, 1.0, 10, 20)
        cache = OrdersDigestCache()
        self.assertEqual(cache.digest((order,)), orders_digest((order,)))
        negative = replace(order, queue_ahead_quantity=-0.0)  # equal to 0.0 but a different canonical text
        self.assertEqual(cache.digest((negative,)), orders_digest((negative,)))
        self.assertNotEqual(orders_digest((negative,)), orders_digest((order,)))

    def test_tracked_delta_equals_the_brute_force_value_delta_and_folds_to_the_full_state(self):
        for seed in range(8):
            previous_full, folded = {}, {}
            for exchange in _random_paper_run(100 + seed):
                current_full = {o.client_order_id: order_json(o) for o in exchange.orders_snapshot()}
                texts, status_changed = orders_delta(exchange.drain_evidence_changes())
                brute = [text for key, text in sorted(current_full.items()) if previous_full.get(key) != text]
                self.assertEqual(texts, brute)
                for text in texts:
                    folded[json.loads(text)["client_order_id"]] = text
                self.assertEqual(folded, current_full)
                # The fold reproduces the ORIGINAL full digest: equivalence E3, not byte equality of fields.
                self.assertEqual(orders_digest(exchange.orders_snapshot()),
                                 __import__("hashlib").sha256(("[" + ",".join(folded[k] for k in sorted(folded)) + "]").encode()).hexdigest())
                previous_full = current_full

    def test_identical_rewrite_is_not_a_change_and_new_orders_always_are(self):
        exchange = _exchange()
        exchange.enable_evidence_tracking()
        order = exchange.submit_place("c-1", "ETH/USDT", "BID", 100.0, 1.0, 10, 20)
        texts, changed = orders_delta(exchange.drain_evidence_changes())
        self.assertEqual((texts, changed), ([order_json(order)], {"c-1"}))
        exchange._retain_order(order)  # same value written again
        self.assertEqual(orders_delta(exchange.drain_evidence_changes()), ([], set()))

    def test_tracking_is_opt_in_once_and_before_any_order(self):
        exchange = _exchange()
        with self.assertRaisesRegex(ValueError, "not enabled"):
            exchange.drain_evidence_changes()
        exchange.submit_place("c-1", "ETH/USDT", "BID", 100.0, 1.0, 10, 20)
        with self.assertRaisesRegex(ValueError, "before any order"):
            exchange.enable_evidence_tracking()
        exchange = _exchange()
        exchange.enable_evidence_tracking()
        with self.assertRaisesRegex(ValueError, "once"):
            exchange.enable_evidence_tracking()

    def test_chain_is_session_bound_ordered_and_distinct_from_the_full_digest(self):
        a, b = orders_chain_start("session-a"), orders_chain_start("session-b")
        self.assertNotEqual(a, b)
        texts = ['{"client_order_id":"c-1"}']
        self.assertNotEqual(orders_chain_step(a, 1, texts), orders_chain_step(a, 2, texts))
        self.assertNotEqual(orders_chain_step(a, 1, texts), orders_chain_step(b, 1, texts))
        self.assertNotEqual(orders_chain_step(a, 1, []), orders_chain_step(a, 1, texts))
        self.assertNotEqual(orders_chain_step(a, 1, texts), orders_digest(()))


class V3ExecutionObservabilityTests(observability.ExecutionObservabilityTests):
    """Every native observability scenario, recorded as diagnostics V3 with the full digest beside it."""
    diagnostics = V3

    def test_unknown_queue_trades_are_recorded_and_never_filled(self):
        with mock.patch.object(observability, "DIAGNOSTICS_SCHEMA", DIAGNOSTICS_SCHEMA_V3):
            super().test_unknown_queue_trades_are_recorded_and_never_filled()

    def test_v3_rows_equal_v2_rows_except_the_declared_state_commitment(self):
        trades = lambda c, f: ((observability.sell(f"u{c}", f + 50),) if c in (9, 10) else
                               (observability.sell("x", f + 50, price="99.90", quantity="0.2"),) if c == 12 else ())
        runs = {}
        for options in (dict(), V3):
            self.setUp()
            self.diagnostics = options
            _, rows, cycles, verification = self.scenario(level=self.stale_level, trades=trades)
            runs[options.get("diagnostics", DIAGNOSTICS_SCHEMA)] = (rows, cycles, verification, self.normalized_outcome())
        v2_rows, v2, v2_verification, v2_outcome = runs[DIAGNOSTICS_SCHEMA]
        v3_rows, v3, v3_verification, v3_outcome = runs[DIAGNOSTICS_SCHEMA_V3]
        self.assertEqual(v2_verification["status"], "QUALIFIED_EVIDENCE", v2_verification["problems"])
        self.assertEqual(v3_verification["status"], "QUALIFIED_EVIDENCE", v3_verification["problems"])
        self.assertEqual(v3_rows[0]["payload"]["paper_orders_full_digest"], True)
        for key in v2_outcome:  # owners, journal, Paper, markers: identical with either schema
            self.assertEqual(v2_outcome[key], v3_outcome[key], key)
        self.assertEqual(len(v2), len(v3))
        sessions = {name: rows[0]["payload"]["session_id"] for name, (rows, *_) in runs.items()}

        def normal(name, value):  # client IDs embed the random session ID
            return json.loads(json.dumps(value).replace(sessions[name], "SESSION"))
        for left, right in zip(v2, v3):
            d2, d3 = left["execution_diagnostics"], right["execution_diagnostics"]
            self.assertNotEqual(d3["paper_orders_chain_sha256"], d3["paper_orders_sha256"])
            common = {k: v for k, v in d2.items() if k not in ("schema", "paper_orders_sha256", "inputs_sha256")}
            self.assertEqual(normal(DIAGNOSTICS_SCHEMA_V3, {k: d3[k] for k in common}), normal(DIAGNOSTICS_SCHEMA, common))
            self.assertEqual(d3["inputs_sha256"], d2["inputs_sha256"])  # same admitted market inputs
        self.assertTrue(any(c["execution_diagnostics"]["paper_orders_delta_count"] for c in v3))

    def test_v3_without_full_digest_qualifies_from_the_chain_alone(self):
        self.diagnostics = dict(diagnostics=DIAGNOSTICS_SCHEMA_V3)
        _, rows, cycles, verification = self.scenario(level=self.stale_level,
            trades=lambda c, f: (observability.sell(f"u{c}", f + 50),) if c in (9, 10) else ())
        self.assertEqual(verification["status"], "QUALIFIED_EVIDENCE", verification["problems"])
        self.assertEqual(rows[0]["payload"]["paper_orders_full_digest"], False)
        self.assertFalse(any("paper_orders_sha256" in c["execution_diagnostics"] for c in cycles))

    def test_forged_chain_count_declaration_or_schema_mix_is_unqualified(self):
        self.scenario(level=self.stale_level, trades=lambda c, f: (observability.sell(f"u{c}", f + 50),) if c in (9, 10) else ())

        def on_cycle(name, mutate):
            def change(kind, payload):
                if kind == "CYCLE" and payload["cycle_id"].endswith(":4"):
                    mutate(payload["execution_diagnostics"])
                return payload
            return change
        full = self.diagnostics.get("full_order_digest", False)
        cases = dict(
            chain=on_cycle("chain", lambda d: d.update(paper_orders_chain_sha256="0" * 64)),
            count=on_cycle("count", lambda d: d.update(paper_orders_delta_count=d["paper_orders_delta_count"] + 1)),
            dropped_chain=on_cycle("dropped", lambda d: d.pop("paper_orders_chain_sha256")),
            schema_mix=on_cycle("mix", lambda d: d.update(schema=DIAGNOSTICS_SCHEMA)),
            declaration=lambda k, p: p | dict(paper_orders_full_digest=not full) if k == "TRIAL_HEADER" else p,
            undeclared=lambda k, p: {n: v for n, v in p.items() if n != "paper_orders_full_digest"} if k == "TRIAL_HEADER" else p)
        if full:
            cases["dropped_full"] = on_cycle("full", lambda d: d.pop("paper_orders_sha256"))
        for name, change in cases.items():
            with self.subTest(name):
                self.assertEqual(self.forge(name, change)["status"], "UNQUALIFIED")
        # The chain of one cycle cannot be moved to another (index and predecessor are bound).
        rows = read_evidence(self.evidence_path)
        chains = [r["payload"]["execution_diagnostics"]["paper_orders_chain_sha256"] for r in rows if r["kind"] == "CYCLE"]
        swapped = self.forge("swap", lambda k, p: p | dict(execution_diagnostics=p["execution_diagnostics"] | dict(
            paper_orders_chain_sha256=chains[5])) if k == "CYCLE" and p["cycle_id"].endswith(":4") else p)
        self.assertEqual(swapped["status"], "UNQUALIFIED")

    def test_full_digest_requires_v3_and_unknown_schemas_are_refused(self):
        self.diagnostics = dict(full_order_digest=True)
        with self.assertRaises(TrialContractError):
            self.boot()
        self.setUp()
        self.diagnostics = dict(diagnostics="STARK_EXECUTION_DIAGNOSTICS_V9")
        with self.assertRaises(TrialContractError):
            self.boot()


class V3EvidenceIntegrityTests(integrity.EvidenceIntegrityTests):
    """The adversarial evidence suite, unchanged, against V3 rows (with the full digest)."""
    diagnostics = V3


for _name in [name for name in vars(V3ExecutionObservabilityTests) if name.startswith("test_v3") or name.startswith("test_forged_chain")
              or name.startswith("test_full_digest")]:
    setattr(V3EvidenceIntegrityTests, _name, None)  # run the V3-specific cases once


if __name__ == "__main__":
    unittest.main()
