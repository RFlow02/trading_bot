"""Minimal receive contract for the public MEXC tap and future D1.2 consumer.

Receipt is an application callback/dequeue observation, not kernel receive time.
Exchange times remain in the pinned decoder; they never order this FIFO.
"""
from collections import deque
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


@dataclass(frozen=True)
class MexcFrameReceipt:
    source_id: str
    provenance: str
    transport_generation: int
    sequence: int
    clock: ReceiveClock
    frame: bytes

    def __post_init__(self):
        if type(self.source_id) is not str or not self.source_id.strip() or len(self.source_id) > 128:
            raise FeedEvidenceError("invalid capture source identity")
        if self.provenance not in ("DIAGNOSTIC_WS", "CCXT_SHARED_CLIENT"):
            raise FeedEvidenceError("explicit MEXC capture provenance required")
        _integer(self.transport_generation, "transport generation", 1)
        _integer(self.sequence, "binary receive sequence", 1)
        if not isinstance(self.clock, ReceiveClock) or type(self.frame) is not bytes or not self.frame:
            raise FeedEvidenceError("original bytes and a receive clock are required")
        self.clock.__post_init__()


class MexcFrameBuffer:
    """Single-consumer bounded FIFO. Overflow or a clock fault is terminal.

    No ID dedup, book reducer, event-time sorting or silent eviction. Source and
    transport are fixed for this capture; reconnect needs a distinct capture.
    This is volatile evidence, not the future durable seal/journal authority.
    """
    def __init__(self, source_id, *, provenance, max_frames=512, max_bytes=8 * 1024 * 1024,
                 max_frame_bytes=1024 * 1024, wall_monotonic_tolerance_ns=5_000_000):
        for value, name in ((max_frames, "frame capacity"), (max_bytes, "byte capacity"),
                            (max_frame_bytes, "frame size")):
            _integer(value, name, 1)
        _integer(wall_monotonic_tolerance_ns, "wall/monotonic tolerance")
        if type(source_id) is not str or not source_id.strip() or len(source_id) > 128:
            raise FeedEvidenceError("invalid capture source identity")
        if provenance not in ("DIAGNOSTIC_WS", "CCXT_SHARED_CLIENT"):
            raise FeedEvidenceError("explicit MEXC capture provenance required")
        self.source_id, self.provenance = source_id, provenance
        self.max_frames, self.max_bytes, self.max_frame_bytes = max_frames, max_bytes, max_frame_bytes
        self.wall_monotonic_tolerance_ns = wall_monotonic_tolerance_ns
        self._frames = deque()
        self.buffered_bytes = self.total_frames = self.total_bytes = 0
        self.generation = self.last_clock = None
        self.failure = None

    def _fail(self, reason):
        self.failure = self.failure or reason
        raise FeedEvidenceError(self.failure)

    def capture(self, frame, *, transport_generation, clock):
        if self.failure:
            raise FeedEvidenceError(self.failure)
        try:
            receipt = MexcFrameReceipt(self.source_id, self.provenance, transport_generation,
                                       self.total_frames + 1, clock, frame)
            if self.generation is not None and transport_generation != self.generation:
                self._fail("TRANSPORT_GENERATION_CHANGED")
            if self.last_clock is not None:
                issues = clock_anomalies(self.last_clock, clock, tolerance_ns=self.wall_monotonic_tolerance_ns)
                if issues:
                    self._fail(";".join(issues))
            if len(frame) > self.max_frame_bytes:
                self._fail("FRAME_BYTES_EXCEEDED")
            if len(self._frames) >= self.max_frames or self.buffered_bytes + len(frame) > self.max_bytes:
                self._fail("RECEIVE_BUFFER_CAPACITY_EXCEEDED")
        except (ValueError, TypeError, AttributeError) as error:
            self._fail(str(error))
        self._frames.append(receipt)
        self.generation, self.last_clock = transport_generation, clock
        self.buffered_bytes += len(frame)
        self.total_bytes += len(frame)
        self.total_frames += 1
        return receipt

    def pop(self):
        """Drain evidence even after failure; this does not clear the failure."""
        receipt = self._frames.popleft()
        self.buffered_bytes -= len(receipt.frame)
        return receipt

    def __len__(self):
        return len(self._frames)
