"""Decision calendar: no burst, no replayed slot, no time before due; relative drift is visible."""
import unittest

from integration.integration_files.decision_schedule import DecisionSchedule

MS = 1_000_000


class DecisionScheduleTests(unittest.TestCase):
    def test_absolute_slots_do_not_accumulate_lateness(self):
        schedule = DecisionSchedule(origin_ns=0, cadence_ms=200, mode="ABSOLUTE")
        starts = []
        for _ in range(10):
            due = schedule.due_ns
            evidence = schedule.start(due + 7 * MS)  # always 7 ms late, ends 40 ms later
            starts.append(evidence["started_ns"])
            schedule.next_due(evidence["started_ns"] + 40 * MS)
        self.assertEqual(starts, [(200 * (k + 1) + 7) * MS for k in range(10)])
        self.assertEqual(schedule.skipped_slots, 0)

    def test_relative_calendar_accumulates_lateness(self):
        schedule = DecisionSchedule(origin_ns=0, cadence_ms=200, mode="RELATIVE")
        for _ in range(10):
            evidence = schedule.start(schedule.due_ns + 7 * MS)
            schedule.next_due(evidence["started_ns"] + 40 * MS)
        self.assertEqual(schedule.due_ns, (200 * 11 + 70) * MS)

    def test_stall_skips_slots_without_burst_or_replay(self):
        schedule = DecisionSchedule(origin_ns=0, cadence_ms=200, mode="ABSOLUTE")
        schedule.start(200 * MS)
        due = schedule.next_due(650 * MS)  # the cycle overran slots 2 and 3
        self.assertEqual((due, schedule.skipped_slots), (800 * MS, 2))
        evidence = schedule.start(800 * MS)
        self.assertEqual(evidence["slot"], 4)

    def test_minimum_spacing_skips_a_slot_closer_than_half_cadence(self):
        schedule = DecisionSchedule(origin_ns=0, cadence_ms=200, mode="ABSOLUTE")
        schedule.start(375 * MS)  # slot 1 started 175 ms late
        self.assertEqual(schedule.next_due(380 * MS), 600 * MS)  # slot 2 at 400 would be 25 ms later: skipped
        self.assertEqual(schedule.skipped_slots, 1)
        relaxed = DecisionSchedule(origin_ns=0, cadence_ms=200, mode="ABSOLUTE", min_spacing_ms=0)
        relaxed.start(375 * MS)
        self.assertEqual(relaxed.next_due(380 * MS), 400 * MS)

    def test_start_before_due_or_backwards_is_refused(self):
        schedule = DecisionSchedule(origin_ns=1000 * MS, cadence_ms=200, mode="ABSOLUTE")
        with self.assertRaises(ValueError):
            schedule.start(1199 * MS)
        schedule.start(1200 * MS)
        with self.assertRaises(ValueError):
            schedule.next_due(1100 * MS)
        for bad in (dict(mode="BURST"), dict(cadence_ms=0), dict(min_spacing_ms=300), dict(origin_ns=-1)):
            with self.subTest(bad), self.assertRaises(ValueError):
                DecisionSchedule(**(dict(origin_ns=0, cadence_ms=200, mode="ABSOLUTE") | bad))


if __name__ == "__main__":
    unittest.main()
