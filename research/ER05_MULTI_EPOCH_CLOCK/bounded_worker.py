"""Run one fixture module inside an 8 GiB Windows job object, with the on-disk evidence reader.

Bounds the long soak so the user's other applications keep their memory; a MemoryError is
reported as FAILED_VERIFIER_MEMORY_LIMIT and re-raised (no retry, no capacity increase).
Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.bounded_worker <module> [module arguments]
"""
import ctypes
from ctypes import wintypes
import json
import runpy
import sys
import time
from contextlib import nullcontext as _nothing
from unittest.mock import patch

LIMIT_GIB = 8


class _Basic(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong), ("flags", wintypes.DWORD),
                ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("active", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _IO(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in
                ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]


class _Extended(ctypes.Structure):
    _fields_ = [("basic", _Basic), ("io", _IO), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


def bound_memory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    limits = _Extended()
    limits.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limits.process_memory = LIMIT_GIB * 1024 ** 3
    if (not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise OSError(ctypes.get_last_error(), "benchmark process memory bound unavailable")


def main():
    bound_memory()
    arguments = sys.argv[1:]
    capacity = None
    if arguments[:1] == ["--capture-capacity"]:
        # Declared, verification-only: a single capture larger than the offline verifier's default capacity
        # (D-LR-10 will segment captures instead). The verification logic itself is unchanged.
        capacity = (int(arguments[1]), int(arguments[2]))
        arguments = arguments[3:]
    module, *arguments = arguments
    sys.argv = [module, *arguments]
    started = time.time()
    from recovery.recovery_files import epoch_trial, execution_evidence
    from research.ER05_MULTI_EPOCH_CLOCK.disk_evidence import DiskEvidenceRows
    limits = {} if capacity is None else dict(CAPTURE_MAX_BYTES=capacity[0], CAPTURE_MAX_FRAMES=capacity[1])
    if limits:
        print(json.dumps(dict(declared_verifier_capacity=limits, default=dict(
            CAPTURE_MAX_BYTES=execution_evidence.CAPTURE_MAX_BYTES, CAPTURE_MAX_FRAMES=execution_evidence.CAPTURE_MAX_FRAMES))),
            flush=True)
    try:
        with patch.object(epoch_trial, "read_epoch_evidence", DiskEvidenceRows), \
                patch.multiple(execution_evidence, **limits) if limits else _nothing():
            runpy.run_module(module, run_name="__main__")
    except MemoryError:
        print(json.dumps(dict(status="FAILED_VERIFIER_MEMORY_LIMIT", limit_gib=LIMIT_GIB, elapsed_s=time.time() - started,
                              original_evidence="preserved; no retry/replacement or capacity increase")), flush=True)
        raise


if __name__ == "__main__":
    main()
