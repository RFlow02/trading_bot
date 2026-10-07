"""Aggregate observational profiling only; no economic computation or tracing."""

import ctypes
import json
import os
from pathlib import Path
import platform
import sys
import tempfile


def peak_process_memory():
    """OS high-water mark for the entire process lifetime, never Python RAM."""
    measurement_type = "process_peak_working_set" if os.name == "nt" else "process_peak_rss"
    try:
        if os.name == "nt":
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    *[(name, ctypes.c_size_t) for name in (
                        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                        "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                        "PagefileUsage", "PeakPagefileUsage")]]
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            value = counters.PeakWorkingSetSize
        else:
            import resource
            value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            value *= 1 if sys.platform == "darwin" else 1024
        if value <= 0:
            raise ValueError("OS peak memory was unavailable/nonpositive")
        return {"measurement_type": measurement_type, "value_bytes": int(value), "unavailable_reason": None,
                "scope": "whole-process lifetime high-water mark, not an incremental analysis allocation"}
    except (ImportError, AttributeError, OSError, ValueError, OverflowError) as error:
        return {"measurement_type": measurement_type, "value_bytes": None,
                "unavailable_reason": f"{type(error).__name__}: {error}",
                "scope": "whole-process lifetime high-water mark"}


def profile_report(config, events, validation, report, raw_path, outputs, *, wall, cpu, load_wall, analysis_wall):
    distances, rearms, holdoffs = map(len, (config.distances_bps, config.rearm_delays_ms, config.requote_latencies_ms))
    ticks = dict(config.tick_sizes)
    mode_count = sum(1 + (symbol in ticks) for symbol in config.symbols)
    journal = report["journal"]
    return {"profile_schema_version": 1, "format": "R2_AGGREGATE_PROFILE_V1",
        "total_wall_seconds": wall, "process_cpu_seconds": cpu,
        "capture_load_validation_wall_seconds": load_wall, "analysis_output_wall_seconds": analysis_wall,
        "timing_scope": "after CLI parsing through completed economic outputs; profile publication excluded",
        "input_raw_bytes": Path(raw_path).stat().st_size,
        "input_event_count": sum(validation["raw_record_counts"].values()),
        "input_event_count_definition": "all canonical raw records, including boundaries/tickers/lifecycle",
        "loaded_analysis_event_count": len(events), "symbol_count": len(config.symbols),
        "grid_sizes": {"distances": distances, "rearm_delays": rearms, "decision_holdoffs": holdoffs,
                       "symbol_tick_modes": mode_count},
        "scenario_count": mode_count * distances * rearms * holdoffs,
        "scenario_count_formula": "sum_symbol(1 CONTINUOUS + 1 if supplied tick) * distances * rearms * holdoffs; BID/ASK share each scenario",
        "observed_scenario_count": len(report["stateful_queue_free_proxy"]["scenarios"]),
        "fill_event_count": journal["fill_event_count"], "persisted_journal_rows": journal["persisted_row_count"],
        "output_bytes": {"json": outputs[0].stat().st_size, "markdown": outputs[1].stat().st_size,
                         "ledger": outputs[2].stat().st_size if journal["mode"] != "none" else None},
        "journal_mode": journal["mode"], "python_version": platform.python_version(),
        "platform": platform.platform(), "memory": peak_process_memory(),
        "instrumentation": {"tracemalloc_enabled": False, "per_symbol_timing": None,
            "overhead": "four wall-clock reads, two CPU-clock reads, file stats, one OS memory query and separate JSON publication; no baseline overhead claim"},
        "observations": ["analysis/output time includes the frozen R1 reference computation and all frozen R2 scenarios",
            "the gate consumes one reference cell; reducing the frozen grid requires a separate research decision"]}


def write_profile(path, value):
    """Publish exclusively after analysis, independently of all economic outputs."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".r2-profile-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write((json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
