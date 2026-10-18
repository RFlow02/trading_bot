"""Opt-in, bounded temporal evidence. Diagnostics never decide market usability.

Producer snapshots contain scalars only. JSON encoding and disk writes run in one
worker; any loss invalidates diagnostics, never the observer's native decisions.
"""
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import threading
import time
from uuid import uuid4

from market_data.market_files.book_integrity import raw_book_consumable
from market_data.market_files.mexc_client import REQUIRED_READY_FIELDS

SCHEMA = "STARK_ATTEMPT_TELEMETRY_V1"
REASONS = ("TICKER_STALE", "DEPTH_STALE", "FLOW_STALE", "CLOCK_MISSING", "CLOCK_FUTURE",
           "BOOK_NONCONSUMABLE", "NOT_READY", "RECORD_REJECTED", "CLOCK_INVALID")
CLOCK_FIELDS = ("ticker_received_ms", "depth_received_ms", "flow_updated_ms", "trade_received_ms",
                "ticker_timestamp_ms", "depth_timestamp_ms", "trade_timestamp_ms")
UPDATE_FIELDS = ("ticker_returns", "depth_returns", "trade_returns", "trade_events", "flow_recomputes")
TIMING_FIELDS = ("sleep_before_ns", "sleep_after_ns", "requested_sleep_ns", "ideal_deadline_ns",
                 "stream_checks_ns", "loop_before_dispatch_ns", "evaluation_start_ns", "evaluation_end_ns",
                 "record_start_ns", "record_end_ns", "callback_start_ns", "callback_end_ns")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")+b"\n"


def process_memory():
    """Whole-process Windows working set; None means unavailable, never zero."""
    if os.name != "nt":
        return None
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
            (n, ctypes.c_size_t) for n in ("peak", "rss", "pool_peak", "pool", "nonpaged_peak",
                                          "nonpaged", "pagefile", "pagefile_peak")]
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong)
    value = Counters()
    value.cb = ctypes.sizeof(value)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(value), value.cb):
        return None
    return dict(rss_bytes=value.rss, peak_rss_bytes=value.peak, scope="WHOLE_PROCESS_INCLUDING_IMPORTS")


class TelemetryClock:
    scope = "REAL_LOCAL_CLOCKS"
    monotonic_ns = staticmethod(time.monotonic_ns)
    cost_ns = staticmethod(time.perf_counter_ns)
    wall_ms = staticmethod(lambda: time.time_ns()//1_000_000)
    process_ns = staticmethod(time.process_time_ns)
    thread_ns = staticmethod(time.thread_time_ns)
    memory = staticmethod(process_memory)


def safe(telemetry, method, *args, **kwargs):
    """Even an unexpected diagnostic bug must not alter native exceptions or samples."""
    if telemetry is None:
        return None
    try:
        return getattr(telemetry, method)(*args, **kwargs)
    except Exception as error:
        try:
            telemetry.fail("INSTRUMENTATION_ERROR", type(error).__name__)
        except Exception:
            pass
        return None


def classify(raw, now_ms, limits, ready, fresh):
    """Describe all applicable native vetoes, including overlapping reasons.

    A negative original clock is retained. Native comparisons use age, not the
    sign of that clock. Trade age is separate and is not a freshness veto.
    """
    ages, missing, future, invalid, mask = [], 0, 0, 0, 0
    evaluated = ready is not None and fresh is not None
    for i, name in enumerate(CLOCK_FIELDS[:4]):
        stamp = raw.get(name)
        age = None if stamp is None else now_ms-stamp
        if age is not None and (type(age) not in (int, float) or not math.isfinite(age)):
            invalid |= 1 << i
            age = None
        ages.append(age)
        if i >= 3 or not evaluated:
            continue
        if stamp is None:
            missing |= 1 << i
            mask |= 1 << REASONS.index("CLOCK_MISSING")
        elif invalid & (1 << i):
            mask |= 1 << REASONS.index("CLOCK_INVALID")
        elif age < 0:
            future |= 1 << i
            mask |= 1 << REASONS.index("CLOCK_FUTURE")
        elif age > limits[i]:
            mask |= 1 << i
    if evaluated and not raw_book_consumable(raw):
        mask |= 1 << REASONS.index("BOOK_NONCONSUMABLE")
    if ready is False:
        mask |= 1 << REASONS.index("NOT_READY")
    return dict(ages=ages, reasons=mask, missing_clock_mask=missing,
                future_clock_mask=future, invalid_clock_mask=invalid)


class AttemptTelemetry:
    def __init__(self, output, *, session_id=None, clock=None, max_bytes=16*1024**2,
                 queue_rows=128, max_row_bytes=2048, threaded=True, sink_factory=None):
        if type(max_bytes) is not int or max_bytes < 32768 or type(queue_rows) is not int or queue_rows < 1:
            raise ValueError("positive queue and evidence budget >=32 KiB required")
        if type(max_row_bytes) is not int or not 256 <= max_row_bytes <= 4096:
            raise ValueError("row bound must be in [256,4096]")
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=False)
        self.clock = clock or TelemetryClock()
        self.session_id = session_id or uuid4().hex
        self.max_bytes, self.max_row_bytes = max_bytes, max_row_bytes
        self.reserve_bytes = 16384
        self.queue = queue.Queue(maxsize=queue_rows)
        self.stop = threading.Event()
        self.errors, self.produced, self.written, self.queue_dropped = {}, 0, 0, 0
        self.bytes_written = self.serialization_ns = self.writer_cpu_ns = self.dispatch_ns = 0
        self.queue_peak, self.cycle_id = 0, 0
        self.origins, self.pending, self.last_values, self.phases = {}, {}, {}, {}
        self.raw_states = {}
        self.current_phase = self.current_cycle = None
        self.stage_marks, self.stage_costs = {}, {}
        self.start_ns, self.start_cpu = self.clock.monotonic_ns(), self.clock.process_ns()
        self.memory_start = self.clock.memory()
        self.closed, self.worker_failed = False, False
        self.digest = hashlib.sha256()
        # An interrupted process leaves OPEN, which an offline reader rejects.
        (self.output/"manifest.json").write_bytes(encoded(self._manifest("OPEN")))
        self.sink = (sink_factory or (lambda p: p.open("xb", buffering=65536)))(self.output/"attempts.ndjson")
        self.worker = threading.Thread(target=self._drain, name="stark-attempt-evidence", daemon=True) if threaded else None
        if self.worker:
            self.worker.start()

    def fail(self, reason, detail=None):
        # Bounded labels/details; errors are visible in the final manifest and runner report.
        if reason not in self.errors and len(self.errors) < 12:
            self.errors[reason] = str(detail)[:160] if detail is not None else True

    def attach(self, streams):
        if len(streams) > 16:
            self.fail("SYMBOL_CAPACITY", "maximum 16 telemetry symbols; observer unchanged")
            return
        for stream in streams.values():
            stream["raw_state"]["_attempt_update_counts"] = {name: 0 for name in UPDATE_FIELDS}
        self.raw_states = {symbol:stream["raw_state"] for symbol, stream in streams.items()}

    def phase(self, name):
        now, cpu = self.clock.monotonic_ns(), self.clock.process_ns()
        if self.current_phase:
            label, before, cpu_before, cost_before = self.current_phase
            self.phases[label] = dict(monotonic_span_ns=now-before, wall_cost_ns=self.clock.cost_ns()-cost_before,
                                      process_cpu_ns=cpu-cpu_before)
        self.current_phase = (name, now, cpu, self.clock.cost_ns()) if name else None

    def begin_cycle(self, phase, index, interval):
        now = self.clock.monotonic_ns()
        origin = self.origins.setdefault(phase, now)
        self.cycle_id += 1
        cycle = dict(id=self.cycle_id, phase=phase, index=index, before=now,
                     after=None, interval=round(interval*1e9), deadline=origin+(index+1)*round(interval*1e9),
                     stream_ns=0, rows=[])
        self.current_cycle = cycle
        return cycle

    def woke(self, cycle):
        if cycle is not None:
            cycle["after"] = self.clock.monotonic_ns()

    def stream_start(self, cycle):
        if cycle is not None:
            cycle["stream_before"] = self.clock.monotonic_ns()

    def stream_end(self, cycle):
        if cycle is not None:
            cycle["stream_ns"] += self.clock.monotonic_ns()-cycle["stream_before"]

    def evaluation_start(self, symbol):
        self.stage_marks[("evaluation", symbol)] = self.clock.monotonic_ns()

    def capture(self, cycle, symbol, raw, now_ms, limits, ready, fresh, count):
        if cycle is None or len(cycle["rows"]) >= 16:
            self.fail("ATTEMPT_NOT_CAPTURED")
            return
        clocks = [raw.get(name) for name in CLOCK_FIELDS]
        if raw.get("_attempt_update_error"):
            self.fail("FEED_COUNTER_ERROR")
        status = raw.get("_book_status")
        row = dict(sid=self.session_id, symbol=symbol, phase=cycle["phase"], attempt=cycle["index"]+1,
            cycle=cycle["id"], policy_now_ms=now_ms, capture_wall_ms=self.clock.wall_ms(),
            clocks=clocks, ready=ready, fresh=fresh, **classify(raw, now_ms, limits, ready, fresh),
            missing_ready_mask=sum(1 << i for i, field in enumerate(REQUIRED_READY_FIELDS) if raw.get(field) is None),
            updates=[raw.get("_attempt_update_counts", {}).get(k) for k in UPDATE_FIELDS],
            book_nonce=getattr(status, "nonce", None), book_state=getattr(getattr(status, "state", None), "value", None),
            before_count=count, after_count=count, identical=None,
            eval_start=self.stage_marks.pop(("evaluation", symbol), self.clock.monotonic_ns()),
            record_start=None, record_end=None, callback_start=None, callback_end=None)
        self.pending[symbol] = row

    def record_boundary(self, symbol, boundary):
        if symbol in self.pending:
            self.pending[symbol][boundary] = self.clock.monotonic_ns()

    def failed_attempt(self, cycle, symbol, now_ms, limits, buffer):
        self.evaluation_start(symbol)
        self.capture(cycle, symbol, self.raw_states[symbol], now_ms, limits, None, None, len(buffer["mid_samples"]))
        self.finish_attempt(cycle, symbol, buffer, "STREAM_FAILED_NOT_EVALUATED")

    def finish_attempt(self, cycle, symbol, buffer, outcome):
        row = self.pending.pop(symbol, None)
        if row is None or cycle is None:
            self.fail("ATTEMPT_NOT_CAPTURED")
            return
        row["eval_end"] = self.clock.monotonic_ns()
        count = len(buffer["mid_samples"])
        row["after_count"], row["outcome"] = count, outcome
        if outcome == "EVALUATED":
            if count > row["before_count"]:
                row["outcome"] = "ACCEPTED"
                values = tuple(buffer[n][-1][1] for n in ("spread_samples", "bid_depth_samples", "ask_depth_samples", "mid_samples"))
                row["identical"] = values == self.last_values[symbol] if symbol in self.last_values else None
                self.last_values[symbol] = values
            else:
                row["outcome"] = "RECORD_REJECTED"
                row["reasons"] |= 1 << REASONS.index("RECORD_REJECTED")
        cycle["rows"].append(row)

    def end_cycle(self, cycle):
        if cycle is None:
            return
        end = self.clock.monotonic_ns()
        before_dispatch = self.clock.cost_ns()
        for row in cycle["rows"]:
            row["timing"] = [cycle["before"], cycle["after"], cycle["interval"], cycle["deadline"],
                cycle["stream_ns"], end, row.pop("eval_start"), row.pop("eval_end"),
                row.pop("record_start"), row.pop("record_end"), row.pop("callback_start"), row.pop("callback_end")]
            self.offer(row)
        self.dispatch_ns += self.clock.cost_ns()-before_dispatch
        self.current_cycle = None

    def offer(self, row):
        self.produced += 1
        if self.worker_failed or self.closed:
            self.queue_dropped += 1
            self.fail("WRITER_STOPPED")
            return
        try:
            self.queue.put_nowait(row)
            self.queue_peak = max(self.queue_peak, self.queue.qsize())
        except queue.Full:
            self.queue_dropped += 1
            self.fail("QUEUE_FULL")

    def mark_start(self, name):
        self.stage_marks[name] = (self.clock.cost_ns(), self.clock.process_ns())

    def mark_end(self, name):
        before, cpu = self.stage_marks.pop(name)
        self.stage_costs[name] = dict(wall_ns=self.clock.cost_ns()-before,
                                     process_cpu_ns=self.clock.process_ns()-cpu)

    def _drain(self):
        cpu_before = self.clock.thread_ns()
        try:
            while not self.stop.is_set() or not self.queue.empty():
                try:
                    row = self.queue.get(timeout=.05)
                except queue.Empty:
                    continue
                serial_before = self.clock.cost_ns()
                payload = encoded(row)
                self.serialization_ns += self.clock.cost_ns()-serial_before
                if len(payload) > self.max_row_bytes:
                    self.fail("ROW_TOO_LARGE")
                    continue
                if self.bytes_written+len(payload) > self.max_bytes-self.reserve_bytes:
                    self.fail("DISK_BUDGET")
                    self.worker_failed = True
                    break
                if self.sink.write(payload) != len(payload):
                    raise OSError("partial diagnostic write")
                self.digest.update(payload)
                self.bytes_written += len(payload)
                self.written += 1
        except BaseException as error:
            self.worker_failed = True
            self.fail("WRITER_ERROR", type(error).__name__)
        finally:
            try:
                self.sink.close()
            except BaseException as error:
                self.worker_failed = True
                self.fail("WRITER_CLOSE_ERROR", type(error).__name__)
            self.writer_cpu_ns = self.clock.thread_ns()-cpu_before

    def _manifest(self, status):
        return dict(schema=SCHEMA, status=status, session_id=self.session_id,
            timing_fields=TIMING_FIELDS, clock_fields=CLOCK_FIELDS, update_fields=UPDATE_FIELDS, reasons=REASONS,
            required_ready_fields=REQUIRED_READY_FIELDS, clock_units="wall milliseconds; monotonic/process nanoseconds",
            update_semantics="watch returns and processed trade events since attach; flow recomputes are local heartbeats",
            processing_scope="after sleep through before dispatch; producer dispatch reported separately; relative sleeps unchanged",
            limits=dict(total_bytes=self.max_bytes, reserved_manifest_bytes=self.reserve_bytes,
                max_row_bytes=self.max_row_bytes, queue_rows=self.queue.maxsize, file_buffer_bytes=65536, cycle_rows=16),
            produced_rows=self.produced, written_rows=self.written, lost_rows=self.produced-self.written,
            queue_dropped=self.queue_dropped, queue_peak=self.queue_peak, errors=dict(self.errors))

    def close(self, *, completed=True, timeout=3.):
        if self.closed:
            return self.summary
        if self.pending or self.current_cycle is not None:
            self.fail("UNFINISHED_ATTEMPT", len(self.pending))
        if not completed:
            self.fail("OBSERVATION_INCOMPLETE")
        if not self.produced:
            self.fail("NO_ATTEMPTS")
        self.phase(None)
        self.stop.set()
        if self.worker:
            self.worker.join(timeout)
            if self.worker.is_alive():
                self.fail("WRITER_TIMEOUT")
        else:
            self._drain()
        self.closed = True
        if self.produced != self.written:
            self.fail("ROWS_LOST")
        alive = bool(self.worker and self.worker.is_alive())
        if not alive:
            path = self.output/"attempts.ndjson"
            try:
                if path.stat().st_size != self.bytes_written or hashlib.sha256(path.read_bytes()).hexdigest() != self.digest.hexdigest():
                    self.fail("DATAFILE_INTEGRITY")
            except OSError as error:
                self.fail("DATAFILE_INTEGRITY", type(error).__name__)
        result = self._manifest("UNAVAILABLE" if self.errors else "COMPLETE")
        result.update(phases=self.phases, stage_costs=self.stage_costs,
            measurements=dict(clock_scope=self.clock.scope, process_cpu_ns=self.clock.process_ns()-self.start_cpu,
                elapsed_monotonic_ns=self.clock.monotonic_ns()-self.start_ns,
                writer_thread_cpu_ns=self.writer_cpu_ns, serialization_ns=self.serialization_ns,
                producer_dispatch_ns=self.dispatch_ns, memory_start=self.memory_start, memory_end=self.clock.memory()),
            evidence_sha256=None if alive else self.digest.hexdigest(),
            evidence_bytes=self.bytes_written)
        try:
            payload = encoded(result)
            if len(payload) > self.reserve_bytes:
                raise ValueError("manifest bound exceeded")
            # Replacing our own OPEN marker is explicit finalization, never reuse a session directory.
            (self.output/"manifest.json").write_bytes(payload)
        except Exception as error:
            self.fail("MANIFEST_ERROR", type(error).__name__)
            result.update(status="UNAVAILABLE", errors=dict(self.errors))
        result["manifest_sha256"] = hashlib.sha256((self.output/"manifest.json").read_bytes()).hexdigest()
        self.summary = result
        return result
