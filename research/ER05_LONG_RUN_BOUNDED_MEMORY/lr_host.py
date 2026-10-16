"""Concurrent host activity sampler (Windows, stdlib only) for timed qualification runs.

Every second: whole-host CPU busy fraction (GetSystemTimes) and physical memory load
(GlobalMemoryStatusEx). Every --process-every seconds: the processes with the largest
CPU-seconds increase since the previous listing (PowerShell Get-Process). One NDJSON
line per sample; stops when --stop-file appears. The sampler itself is visible in the
listing; its own cost is part of the recorded host activity.
"""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import time


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD), ("total_phys", ctypes.c_ulonglong),
                ("avail_phys", ctypes.c_ulonglong), ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                ("avail_extended", ctypes.c_ulonglong)]


def _system_times():
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        raise OSError("GetSystemTimes failed")
    return tuple(value.dwHighDateTime << 32 | value.dwLowDateTime for value in (idle, kernel, user))


def _memory():
    status = _MemoryStatus()
    status.length = ctypes.sizeof(status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.load, status.avail_phys / 2**20


def _processes():
    raw = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-Process | Select-Object Name,Id,CPU | ConvertTo-Json -Compress"],
                         capture_output=True, text=True, timeout=60).stdout
    return {(p["Name"], p["Id"]): p["CPU"] or 0. for p in json.loads(raw or "[]")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--stop-file", required=True)
    parser.add_argument("--process-every", type=int, default=60)
    args = parser.parse_args()
    stop, previous, listing = Path(args.stop_file), _system_times(), _processes()
    last_listing = time.time()
    with open(args.output, "a", encoding="utf-8") as out:
        while not stop.exists():
            time.sleep(1)
            current = _system_times()
            idle, kernel, user = (b - a for a, b in zip(previous, current))
            previous = current
            load, available = _memory()
            row = dict(wall_s=time.time(), cpu_busy=1 - idle / (kernel + user) if kernel + user else None,
                       memory_load_pct=load, available_mib=available)
            if time.time() - last_listing >= args.process_every:
                now = _processes()
                deltas = sorted(((value - listing.get(key, 0.), key) for key, value in now.items()), reverse=True)[:15]
                row["top_processes"] = [dict(name=key[0], id=key[1], cpu_s=round(delta, 3)) for delta, key in deltas]
                listing, last_listing = now, time.time()
            out.write(json.dumps(row) + "\n")
            out.flush()


if __name__ == "__main__":
    main()
