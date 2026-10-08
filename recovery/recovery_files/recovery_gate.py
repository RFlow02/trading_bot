"""Deterministic Restart Gate; authoritative Recovery authorization is unavailable."""

from enum import Enum


class RecoveryState(str, Enum):
    BOOT_SAFE = "BOOT_SAFE"
    RESTORING = "RESTORING"
    RECONCILING = "RECONCILING"
    READY_BLOCKED = "READY_BLOCKED"
    RUNNING = "RUNNING"
    HALTED = "HALTED"


class RecoveryGateError(RuntimeError):
    """Base error for a refused Recovery operation."""


class RecoveryTransitionError(RecoveryGateError):
    """The requested phase transition is invalid; the state is unchanged."""


class RecoveryAuthorizationUnavailableError(RecoveryTransitionError):
    """Authoritative restore, reconciliation and ownership sources are missing."""


class RecoveryGateClosedError(RecoveryGateError):
    """An operational call was refused before accessing execution owners."""


class RecoveryGate:
    """Own an in-memory phase marker, initially BOOT_SAFE and currently closed.

    Closed phase transitions record supervision progress only. They do not
    assert that restoration or reconciliation has actually been performed.
    There is no public constructor, flag, reset or transition that opens this
    gate without authoritative Recovery sources. HALTED is terminal for this
    instance. Risk ALLOW, RECORD_ONLY policies and caller-built DTOs do not
    establish Recovery authorization.
    """

    __slots__ = ("__state",)

    def __init__(self) -> None:
        if hasattr(self, "_RecoveryGate__state"):
            raise RecoveryTransitionError("RecoveryGate is already initialized")
        self.__state = RecoveryState.BOOT_SAFE

    @property
    def state(self) -> RecoveryState:
        return self.__state

    @property
    def is_open(self) -> bool:
        return self.__state is RecoveryState.RUNNING

    def transition_to(self, target: RecoveryState) -> None:
        """Move between closed phases; reject invalid input before any mutation."""
        if not isinstance(target, RecoveryState):
            raise RecoveryTransitionError("target must be RecoveryState")
        current = self.__state
        if current is RecoveryState.HALTED:
            raise RecoveryTransitionError("HALTED is terminal")
        if target is RecoveryState.RUNNING:
            raise RecoveryAuthorizationUnavailableError(
                "authoritative Recovery authorization is unavailable"
            )
        next_phase = {
            RecoveryState.BOOT_SAFE: RecoveryState.RESTORING,
            RecoveryState.RESTORING: RecoveryState.RECONCILING,
            RecoveryState.RECONCILING: RecoveryState.READY_BLOCKED,
        }.get(current)
        if target is not RecoveryState.HALTED and target is not next_phase:
            raise RecoveryTransitionError(
                f"illegal Recovery transition: {current.value} -> {target.value}"
            )
        self.__state = target

    def require_running(self) -> None:
        """Refuse all closed states without mutating the gate or execution owners."""
        if not self.is_open:
            raise RecoveryGateClosedError(
                f"Restart Gate is closed: {self.__state.value}"
            )
