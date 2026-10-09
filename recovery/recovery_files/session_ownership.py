"""A lifetime Windows byte-range lease for one configured Paper session domain."""

import os
from pathlib import Path


class SessionOwnershipError(RuntimeError):
    """Ownership cannot be acquired or is no longer held; never permission to run."""


class SessionLease:
    """Hold an OS lock until close; no caller token, process registry or DB lock.

    The canonical root denotes ONE supervised Paper domain and must be retained
    across all its sessions. A different root denotes a different domain, not a
    way to resolve the first domain's exposure. Trusted local filesystem and
    cooperative serial callers are required; direct legacy/private mutation is
    outside this contract. Windows only; other platforms fail closed.
    """

    def __init__(self, root):
        if hasattr(self, "_descriptor"):
            raise SessionOwnershipError("lease is already initialized")
        self._descriptor = None
        if os.name != "nt":
            raise SessionOwnershipError("Windows session ownership is required")
        import msvcrt
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._path = self.root / ".ownership.lock"
        descriptor = os.open(self._path, os.O_CREAT | os.O_RDWR | os.O_BINARY)
        try:
            os.set_inheritable(descriptor, False)
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
                os.fsync(descriptor)
            stat = os.fstat(descriptor)
            self._identity = (stat.st_dev, stat.st_ino)
            self._descriptor = descriptor
        except BaseException as error:
            os.close(descriptor)
            if isinstance(error, OSError):
                raise SessionOwnershipError("Paper domain is owned or unavailable") from error
            raise

    def require_owned(self):
        """Check the retained descriptor and path, rather than a stored bool.

        The lock is never voluntarily unlocked while this descriptor is live.
        Peers cannot revoke it. Private descriptor manipulation is unsupported;
        process death releases the lock but leaves session evidence for quarantine.
        """
        if self._descriptor is None:
            raise SessionOwnershipError("session ownership was released")
        try:
            held, named = os.fstat(self._descriptor), self._path.stat()
            if ((held.st_dev, held.st_ino) != self._identity
                    or (named.st_dev, named.st_ino) != self._identity):
                raise SessionOwnershipError("session ownership identity changed")
        except OSError as error:
            raise SessionOwnershipError("session ownership was lost") from error

    def close(self):
        descriptor, self._descriptor = self._descriptor, None
        if descriptor is not None:
            os.close(descriptor)
