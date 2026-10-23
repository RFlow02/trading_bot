"""Venue-neutral local receive observations: one wall reading bracketed by two monotonic readings.

Receipt is an application callback/dequeue observation, not kernel receive time.
Shared by the MEXC tap, the Hyperliquid feed and the public Clock stack.
"""
from dataclasses import dataclass
import time


class FeedEvidenceError(ValueError):
    """The captured prefix can no longer certify a usable receive sequence."""


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise FeedEvidenceError(f"invalid {name}")


@dataclass(frozen=True)
class ReceiveClock:
    wall_ns: int
    monotonic_before_ns: int
    monotonic_after_ns: int

    def __post_init__(self):
        for name in ("wall_ns", "monotonic_before_ns", "monotonic_after_ns"):
            _integer(getattr(self, name), name)
        if self.monotonic_after_ns < self.monotonic_before_ns:
            raise FeedEvidenceError("monotonic receive bracket is reversed")

    @property
    def wall_ms(self):
        return self.wall_ns // 1_000_000


def sample_receive_clock(*, wall_clock=time.time_ns, monotonic_clock=time.monotonic_ns):
    before = monotonic_clock()
    wall = wall_clock()
    after = monotonic_clock()
    return ReceiveClock(wall, before, after)


def clock_anomalies(previous: ReceiveClock, current: ReceiveClock, *, tolerance_ns: int):
    """Observed disagreement with a declared tolerance, not a timing guarantee."""
    _integer(tolerance_ns, "wall/monotonic tolerance")
    previous.__post_init__()
    current.__post_init__()
    issues = []
    if current.monotonic_before_ns < previous.monotonic_after_ns:
        issues.append("MONOTONIC_RECEIPT_REGRESSION")
    if current.wall_ns < previous.wall_ns:
        issues.append("WALL_RECEIPT_REGRESSION")
    wall_delta = current.wall_ns - previous.wall_ns
    lower = wall_delta - (current.monotonic_after_ns - previous.monotonic_before_ns)
    upper = wall_delta - (current.monotonic_before_ns - previous.monotonic_after_ns)
    if lower > tolerance_ns or upper < -tolerance_ns:
        issues.append("WALL_MONOTONIC_DISAGREEMENT")
    return tuple(issues)
