"""OMS-owned optional side gate for new placements; no Risk dependency."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PlaceGate:
    blocked_sides: frozenset[str]
    reason: str

    def __post_init__(self) -> None:
        if type(self.blocked_sides) is not frozenset:
            raise ValueError("blocked_sides must be exactly a frozenset")
        if any(type(side) is not str or side not in ("BID", "ASK") for side in self.blocked_sides):
            raise ValueError("blocked_sides must contain only BID or ASK strings")
        if (
            type(self.reason) is not str
            or not self.reason
            or self.reason != self.reason.strip()
            or not self.reason.isascii()
            or any(character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for character in self.reason)
        ):
            raise ValueError("reason must be a non-empty ASCII code matching [A-Z0-9_]+")
