"""Native replay cycle admission: the bisected window equals the full O(cycles x events) scan.

The admitted tuple feeds inputs_digest, so it must hold the same objects in the same
capture order as the original full-scan filter, including equal exchange times and
every boundary (previous excluded, target included, availability equal to decision).
"""
import random
import unittest

from integration.integration_files.causal_clock import MarketEventProvenance, TimedMarketEvent
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, TopOfBookUpdate
from recovery.recovery_files.execution_evidence import admitted_inputs, exchange_time_index, inputs_digest


def _brute_force(timed, previous, target, first_sequence, start):
    return tuple(i for i in timed if previous < i.event.exchange_timestamp_ms <= target
                 and i.provenance.receipt_sequence >= first_sequence
                 and i.available.monotonic_after_ns <= start["decision_clock"]["monotonic_before_ns"])


def _timed(n, timestamp, sequence, available_ns):
    event = (AggressiveTradeEvent("ETH/USDT", "BUY", 2000.0 + n, 0.5, timestamp, f"t{n}") if n % 3 else
             TopOfBookUpdate("ETH/USDT", 1999.0, 2001.0, timestamp))
    provenance = MarketEventProvenance("src", 0, sequence, "a" * 64, "b" * 64, f"item{n}",
                                       "TRADE_TIME" if n % 3 else "DEPTH_PUBLICATION_TIME", "2000", None)
    return TimedMarketEvent(event, ReceiveClock(1, available_ns - 1, available_ns),
                            ReceiveClock(1, available_ns, available_ns), provenance)


def _start(decision_ns):
    return {"decision_clock": {"monotonic_before_ns": decision_ns}}


class AdmittedInputsTest(unittest.TestCase):
    def assert_same(self, timed, previous, target, first_sequence, start):
        expected = _brute_force(timed, previous, target, first_sequence, start)
        actual = admitted_inputs(timed, exchange_time_index(timed), previous, target, first_sequence, start)
        self.assertEqual(len(actual), len(expected))
        self.assertTrue(all(a is b for a, b in zip(actual, expected)))
        self.assertEqual(inputs_digest(actual), inputs_digest(expected))
        return actual

    def test_randomized_selection_equals_the_full_scan(self):
        nonempty = 0
        for seed in range(400):
            rng = random.Random(seed)
            count = rng.randint(0, 60)
            base = 1_000 * rng.randint(1, 5)
            # Few distinct times and availabilities: many equal timestamps and boundary hits.
            timed = tuple(_timed(n, base + rng.randint(0, 15), rng.randint(1, 4), rng.randint(10, 20))
                          for n in range(count))
            times = [i.event.exchange_timestamp_ms for i in timed] or [base]
            availabilities = [i.available.monotonic_after_ns for i in timed] or [15]
            for _ in range(12):
                previous = rng.choice(times) + rng.choice((-1, 0, 0, 1))
                target = rng.choice((rng.choice(times), previous + rng.randint(1, 8), previous, previous - 1))
                decision = rng.choice(availabilities) + rng.choice((-1, 0, 0, 1))
                actual = self.assert_same(timed, previous, target, rng.randint(1, 5), _start(decision))
                nonempty += bool(actual)
        self.assertGreater(nonempty, 500)

    def test_boundaries_and_capture_order_with_equal_times(self):
        # Capture order deliberately not sorted by exchange time.
        layout = [(105, 2, 50), (101, 1, 50), (100, 2, 50), (105, 2, 51), (103, 3, 49), (101, 2, 50), (106, 2, 10)]
        timed = tuple(_timed(n, t, s, a) for n, (t, s, a) in enumerate(layout))
        actual = self.assert_same(timed, 100, 105, 2, _start(50))
        # previous (100) excluded, target (105) included, sequence == first included,
        # availability == decision included, availability above decision excluded.
        self.assertEqual(actual, (timed[0], timed[4], timed[5]))

    def test_decision_clock_is_read_only_when_a_candidate_reaches_it(self):
        timed = tuple(_timed(n, 100 + n, 1, 10) for n in range(5))
        index = exchange_time_index(timed)
        self.assertEqual(admitted_inputs(timed, index, 200, 300, 1, {}), _brute_force(timed, 200, 300, 1, {}))
        self.assertEqual(admitted_inputs(timed, index, 100, 104, 9, {}), ())
        with self.assertRaises(KeyError):
            _brute_force(timed, 100, 104, 1, {})
        with self.assertRaises(KeyError):
            admitted_inputs(timed, index, 100, 104, 1, {})


if __name__ == "__main__":
    unittest.main()
