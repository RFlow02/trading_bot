"""Default-deny gate: closed historical phases and private fresh-session authorization."""

from enum import Enum


class RecoveryState(str, Enum):
    BOOT_SAFE = "BOOT_SAFE"
    INITIALIZING = "INITIALIZING"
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
    """Public/caller-created authorization is unavailable."""


class RecoveryGateClosedError(RecoveryGateError):
    """An operational call was refused before accessing execution owners."""


class RecoveryGate:
    """Initially BOOT_SAFE; only the bound Coordinator verifies fresh authority.

    Closed phase transitions record supervision progress only. They do not
    assert that restoration or reconciliation has actually been performed.
    There is no public constructor, flag, reset or transition that opens this
    gate. The private fresh path requires owned runtime evidence. HALTED is terminal for this
    instance. Risk ALLOW, RECORD_ONLY policies and caller-built DTOs do not
    establish Recovery authorization.
    """

    __slots__ = ("__state", "__fresh_owner_key")

    def __init__(self) -> None:
        if hasattr(self, "_RecoveryGate__state"):
            raise RecoveryTransitionError("RecoveryGate is already initialized")
        self.__state = RecoveryState.BOOT_SAFE
        self.__fresh_owner_key = None

    def _bind_fresh_owner(self, key):
        if self.__fresh_owner_key is not None or self.__state is not RecoveryState.BOOT_SAFE:
            raise RecoveryTransitionError("fresh owner is already bound")
        self.__fresh_owner_key = key

    def _fresh_transition(self, key, target):
        """Coordinator-private capability; caller DTOs/flags cannot mint authority.

        The Coordinator must verify its owned runtime/journal/lease before each
        step. This key is never exported; Python private-state tampering is outside
        the public-API contract, as is direct legacy execution.
        """
        if key is not self.__fresh_owner_key or key is None:
            raise RecoveryAuthorizationUnavailableError("fresh owner capability does not match")
        if self.__state is RecoveryState.HALTED:
            raise RecoveryTransitionError("HALTED is terminal")
        next_phase = {RecoveryState.BOOT_SAFE: RecoveryState.INITIALIZING,
                      RecoveryState.INITIALIZING: RecoveryState.READY_BLOCKED,
                      RecoveryState.READY_BLOCKED: RecoveryState.RUNNING}.get(self.__state)
        if target is not next_phase or target is None:
            raise RecoveryTransitionError("illegal fresh-session transition")
        self.__state = target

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
