"""Offline feasibility benchmark for an on-disk trade-ID ledger (D-LR-9 option A4). Prototype only.

Nothing here is wired into the driver. It replays the trade batches of an archived live
capture (one batch per frame, in receipt order) through a prototype SQLite ledger on top
of a synthetic prefill, and measures per-frame cost, file size and process memory.

    python -B -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_trade_store_bench OUT.json FRAMES DBDIR
"""
import ctypes
import ctypes.wintypes
import gc
import json
import os
import random
import sqlite3
import sys
import time
from decimal import Decimal

from research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_trade_id_rates import frames_of

SCHEMA = "CREATE TABLE trade_ids (trade_id TEXT PRIMARY KEY, identity TEXT NOT NULL) WITHOUT ROWID"


def memory_bytes():
    """(working set, private bytes) of this process; the call must succeed."""
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.wintypes.DWORD), ("PageFaultCount", ctypes.wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage",
                "PeakPagefileUsage", "PrivateUsage")]
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.argtypes, process.restype = [], ctypes.wintypes.HANDLE
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(Counters), ctypes.wintypes.DWORD]
    query.restype = ctypes.wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not query(process(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.WorkingSetSize, counters.PrivateUsage


def canonical_decimal(value):
    """Equal Decimals map to equal text, without any context rounding (2.50 == 2.5, -0 == 0)."""
    sign, digits, exponent = value.as_tuple()
    digits = list(digits)
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    if digits == [0]:
        return "0"
    return ("-" if sign else "") + "".join(map(str, digits)) + "e" + str(exponent)


def identity_text(price, quantity, side, ts, opaque=()):
    return json.dumps([canonical_decimal(Decimal(price)), canonical_decimal(Decimal(quantity)), side, ts,
                       [[f, w, "b", d.hex()] if type(d) is bytes else [f, w, "i", d] for f, w, d in opaque]],
                      separators=(",", ":"))


class PrototypeStore:
    def __init__(self, path, *, journal, synchronous, cache_kib=4096):
        self.connection = sqlite3.connect(path, isolation_level=None)
        c = self.connection
        assert c.execute(f"PRAGMA journal_mode = {journal}").fetchone()[0].upper() == journal
        c.execute(f"PRAGMA synchronous = {synchronous}")
        c.execute(f"PRAGMA cache_size = -{cache_kib}")
        c.execute("PRAGMA mmap_size = 0")
        c.execute("PRAGMA locking_mode = EXCLUSIVE")
        c.execute(SCHEMA)

    def lookup(self, ids):
        marks = ",".join("?" * len(ids))
        return dict(self.connection.execute(f"SELECT trade_id, identity FROM trade_ids WHERE trade_id IN ({marks})", ids))

    def insert(self, rows):
        c = self.connection
        c.execute("BEGIN IMMEDIATE")
        c.executemany("INSERT INTO trade_ids VALUES (?, ?)", rows)
        c.execute("COMMIT")

    def prefill(self, n, seed=0):
        rng = random.Random(seed)
        base = 738_000_000_000_000_000
        c = self.connection
        for start in range(0, n, 50_000):
            rows = []
            for i in range(start, min(n, start + 50_000)):
                a = base + i * 4_194_304 + rng.randrange(4_194_304)
                rows.append((f"{a}X0_{a - rng.randrange(1 << 40)}X0", identity_text("2515.1", "0.01234", 1, 1_791_966_000_000 + i)))
            c.execute("BEGIN")
            c.executemany("INSERT INTO trade_ids VALUES (?, ?)", rows)
            c.execute("COMMIT")


def batches(path):
    return [[(t[0], identity_text(t[1], t[2], t[3], t[4])) for t in trades]
            for _, trades, _ in frames_of(path) if trades]


def run(frames, dbdir, *, prefill, journal, synchronous):
    path = os.path.join(dbdir, f"bench_{prefill}_{journal}_{synchronous}.sqlite")
    for suffix in ("", "-journal"):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)
    gc.collect()
    at_open = memory_bytes()
    store = PrototypeStore(path, journal=journal, synchronous=synchronous)
    started = time.perf_counter()
    store.prefill(prefill)
    prefill_s = time.perf_counter() - started
    gc.collect()
    before = memory_bytes()
    result = {}
    for phase in ("new", "duplicate"):  # second pass: every lookup hits, nothing is inserted
        costs, conflicts = [], 0
        for batch in frames:
            t0 = time.perf_counter_ns()
            found = store.lookup([key for key, _ in batch])
            new = [(k, v) for k, v in batch if k not in found]
            conflicts += sum(found[k] != v for k, v in batch if k in found)
            if new:
                store.insert(new)
            costs.append((time.perf_counter_ns() - t0) / 1e6)
        costs.sort()
        pick = lambda q: round(costs[int(q * (len(costs) - 1))], 3)
        result[phase] = dict(frames=len(costs), p50_ms=pick(.5), p99_ms=pick(.99), p999_ms=pick(.999),
                             max_ms=round(costs[-1], 3), total_s=round(sum(costs) / 1000, 2), conflicts=conflicts)
    gc.collect()
    after = memory_bytes()
    rows = store.connection.execute("SELECT count(*) FROM trade_ids").fetchone()[0]
    store.connection.close()
    size = os.path.getsize(path)
    os.remove(path)
    return dict(prefill_rows=prefill, journal=journal, synchronous=synchronous, prefill_s=round(prefill_s, 1),
                rows=rows, file_bytes_per_row=round(size / rows, 1),
                mib=dict(open=[round(x / 2**20, 1) for x in at_open], after_prefill=[round(x / 2**20, 1) for x in before],
                         after_replay=[round(x / 2**20, 1) for x in after]),
                **result)


def main(out_path, frames_path, dbdir):
    frames = batches(frames_path)
    results = []
    for prefill, journal, synchronous in ((0, "PERSIST", "FULL"), (0, "PERSIST", "OFF"), (0, "DELETE", "FULL"),
                                          (0, "MEMORY", "OFF"), (1_000_000, "PERSIST", "OFF"),
                                          (1_000_000, "PERSIST", "FULL"), (5_000_000, "PERSIST", "OFF"),
                                          (5_000_000, "PERSIST", "FULL")):
        results.append(run(frames, dbdir, prefill=prefill, journal=journal, synchronous=synchronous))
        print(json.dumps(results[-1]), flush=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(dict(memory_mib="[working set, private bytes]", sqlite=sqlite3.sqlite_version, python=sys.version.split()[0], frames=frames_path,
                       trade_frames=len(frames), deals=sum(map(len, frames)), runs=results), f, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
