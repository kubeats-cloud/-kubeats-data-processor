"""BR-09 — Final Program (Master AJ).

reference_exact reproduces Excel '=IF(E="",D,E)' where E is the VLOOKUP
Select Program. An unmatched lead has E=#N/A, so the comparison errors and
the formula returns #N/A (the reference preserves that).

clean treats an unmatched/missing Select Program as empty and falls back to
the original lead Program.
"""
from __future__ import annotations

from .helpers import s, is_available, is_na, NA_SENTINEL


def resolve_program(original_program, select_program, cfg: dict, missing: set):
    """Return (program, warning_or_None)."""
    empty_test = cfg.get("empty_test", "excel")

    if empty_test == "excel":
        if is_na(select_program):
            return NA_SENTINEL, None  # #N/A propagates, as in Excel
        if s(select_program) == "":
            return original_program, None
        return select_program, None

    # clean
    if is_available(select_program, missing):
        return select_program, None
    return original_program, None
