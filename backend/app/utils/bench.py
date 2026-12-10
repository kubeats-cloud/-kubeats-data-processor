"""Dependency-free run benchmark: wall clock, phase timings, peak memory.

``peak_process_mb`` - the OS peak working set (Windows via ctypes, POSIX via
resource.getrusage) - is always reported and costs nothing.

``peak_python_mb`` (tracemalloc's peak of live Python allocations) is OPT-IN
and off by default: tracemalloc hooks every allocation and inflated the wall
clock of a 69.5k-row reference run from ~17s to ~88s, which would make the
timings in the same benchmark meaningless. Enable it only when you want the
allocation figure and are ignoring the seconds.
"""
from __future__ import annotations

import os
import sys
import time
import tracemalloc


def _peak_process_mb() -> float | None:
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD),
                            ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)

            # restype MUST be set: the default int return truncates a 64-bit
            # HANDLE and GetProcessMemoryInfo then fails silently.
            get_process = ctypes.windll.kernel32.GetCurrentProcess
            get_process.restype = ctypes.c_void_p
            get_process.argtypes = []
            info = ctypes.windll.psapi.GetProcessMemoryInfo
            info.restype = wintypes.BOOL
            info.argtypes = [ctypes.c_void_p,
                             ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                             wintypes.DWORD]

            if not info(get_process(), ctypes.byref(counters), counters.cb):
                return None
            return counters.PeakWorkingSetSize / (1024 * 1024)
        except Exception:
            return None
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KiB, macOS bytes
        return peak / 1024 if sys.platform.startswith("linux") else peak / (1024 * 1024)
    except Exception:
        return None


class Benchmark:
    """Collects phase timings and peak memory for one processing run.

    ``trace_python_allocations`` turns on tracemalloc; see the module
    docstring for why it is not the default.
    """

    def __init__(self, trace_python_allocations: bool = False):
        self.track_memory = trace_python_allocations
        self._started_tracemalloc = False
        if self.track_memory and not tracemalloc.is_tracing():
            tracemalloc.start()
            self._started_tracemalloc = True
        self.t0 = time.perf_counter()
        self._marks: list[tuple[str, float]] = []
        self.counters: dict[str, int] = {}

    def mark(self, name: str) -> None:
        self._marks.append((name, time.perf_counter()))

    def count(self, name: str, value: int) -> None:
        self.counters[name] = value

    def result(self) -> dict:
        total = time.perf_counter() - self.t0
        phases, prev = {}, self.t0
        for name, stamp in self._marks:
            phases[name] = round(stamp - prev, 3)
            prev = stamp

        out: dict = {"seconds": round(total, 3), "phases": phases,
                     **{k: v for k, v in self.counters.items()}}
        rows = self.counters.get("rows")
        if rows and total > 0:
            out["rows_per_second"] = int(rows / total)
        if self.track_memory and tracemalloc.is_tracing():
            _, peak = tracemalloc.get_traced_memory()
            out["peak_python_mb"] = round(peak / (1024 * 1024), 1)
            out["timings_inflated_by_tracemalloc"] = True
            if self._started_tracemalloc:
                tracemalloc.stop()
        proc = _peak_process_mb()
        if proc is not None:
            out["peak_process_mb"] = round(proc, 1)
        out["pid"] = os.getpid()
        return out


def format_benchmark(bench: dict) -> str:
    """One-screen benchmark block for the CLI / regression output."""
    lines = ["benchmark:"]
    order = ["rows", "applications", "seconds", "rows_per_second",
             "peak_process_mb", "peak_python_mb"]
    for key in order:
        if key in bench:
            lines.append(f"  {key:<16} {bench[key]}")
    if bench.get("timings_inflated_by_tracemalloc"):
        lines.append("  NOTE  tracemalloc was active; seconds are inflated")
    if bench.get("phases"):
        lines.append("  phases (s):")
        for name, secs in bench["phases"].items():
            lines.append(f"    {name:<22} {secs}")
    return "\n".join(lines)
