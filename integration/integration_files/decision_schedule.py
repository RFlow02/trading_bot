"""Monotonic decision calendar for a Clock-owned trial; it only says WHEN to try a cycle.

The session still samples D, derives target_frontier <= lower(D) - P and owns every
deadline. A calendar never replays a missed slot, never fires a backlog of slots,
and never moves the frontier: under ABSOLUTE a late start only consumes slack;
slots that passed (or would be closer than min_spacing to the previous start)
are skipped and counted. RELATIVE reproduces the historical `previous start +
cadence` loop, whose lateness accumulates into the calendar.
"""
NS_PER_MS = 1_000_000
MODES = ("RELATIVE", "ABSOLUTE")


class DecisionSchedule:
    def __init__(self, *, origin_ns, cadence_ms, mode, min_spacing_ms=None):
        if mode not in MODES:
            raise ValueError("explicit RELATIVE or ABSOLUTE schedule required")
        if type(origin_ns) is not int or origin_ns < 0 or type(cadence_ms) is not int or cadence_ms < 1:
            raise ValueError("original monotonic origin and positive cadence required")
        spacing = cadence_ms // 2 if min_spacing_ms is None else min_spacing_ms
        if type(spacing) is not int or not 0 <= spacing <= cadence_ms:
            raise ValueError("minimum spacing must lie within one cadence")
        self.origin_ns, self.cadence_ns, self.mode = origin_ns, cadence_ms * NS_PER_MS, mode
        self.min_spacing_ns = spacing * NS_PER_MS
        self.slot, self.due_ns, self.last_start_ns = 0, origin_ns + self.cadence_ns, None
        self.skipped_slots = self.started = 0

    def start(self, now_ns):
        """Record the original monotonic start of the attempt that was due; return slot evidence."""
        if type(now_ns) is not int or now_ns < self.due_ns or (self.last_start_ns is not None and now_ns <= self.last_start_ns):
            raise ValueError("a cycle cannot start before it is due or before the previous start")
        evidence = dict(slot=self.slot + 1 if self.mode == "ABSOLUTE" else None, due_ns=self.due_ns,
                        started_ns=now_ns, lateness_ns=now_ns - self.due_ns)
        if self.mode == "ABSOLUTE":
            self.slot += 1
        self.last_start_ns, self.started = now_ns, self.started + 1
        return evidence

    def next_due(self, now_ns):
        """Due time of the next attempt after the current one ended at now_ns. Never in the past."""
        if self.last_start_ns is None or type(now_ns) is not int or now_ns < self.last_start_ns:
            raise ValueError("next attempt requires a recorded start and a monotonic end")
        if self.mode == "RELATIVE":
            self.due_ns = max(now_ns, self.last_start_ns + self.cadence_ns)
            return self.due_ns
        earliest = max(now_ns, self.last_start_ns + self.min_spacing_ns)
        slot = max(self.slot + 1, -(-(earliest - self.origin_ns) // self.cadence_ns))
        self.skipped_slots += slot - self.slot - 1
        self.slot = slot - 1  # start() advances to this slot
        self.due_ns = self.origin_ns + slot * self.cadence_ns
        return self.due_ns
