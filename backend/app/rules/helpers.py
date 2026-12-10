"""Shared helpers for business rules.

NA_SENTINEL is the string the reference workbook's VLOOKUPs leave in
unmatched cells (Excel #N/A, read back by openpyxl as the text "#N/A").
Rules must treat it as "no application" without confusing it for a real
value.
"""
from __future__ import annotations

NA_SENTINEL = "#N/A"


def s(value) -> str:
    """Normalize to a trimmed string (never None)."""
    if value is None:
        return ""
    return str(value).strip()


def su(value) -> str:
    """Trimmed, upper-cased string for case-insensitive comparisons."""
    return s(value).upper()


def is_na(value) -> bool:
    """True for the reference #N/A sentinel (unmatched application cell)."""
    return su(value) == NA_SENTINEL


def is_available(value, missing_markers: set[str]) -> bool:
    """True when the value is a real value, not blank / NA / #N/A."""
    if value is None:
        return False
    return su(value) not in missing_markers


def quirk(cfg: dict, name: str, default=None):
    """Read an excel_compat quirk from a resolved rule config.

    ``_excel_quirks`` is empty whenever the excel_compat gate is closed (flag
    off, or the active mode not opted in), so this returns ``default`` and the
    rule keeps its mode-correct behaviour.
    """
    return cfg.get("_excel_quirks", {}).get(name, default)


def is_nan(value) -> bool:
    """True for a float NaN (pandas / Excel empty-cell artefact).

    ``str(float('nan'))`` is the text "nan", so a NaN sails straight through
    the ordinary string checks unless it is caught explicitly.
    """
    return isinstance(value, float) and value != value


def clean_value(value):
    """Return the value's trimmed text, or None when it is not a real value.

    "Not a real value" is every shape the lead / application dumps use for
    "nothing here": None, an empty or whitespace-only cell, a float NaN, and
    the reference workbook's "no application" placeholder 0 / "0" (its
    IFERROR'd VLOOKUPs write a literal 0).

    The trimmed TEXT is for testing and comparison only - callers that have
    to emit the value keep the original cell object so capitalization,
    spelling and numeric type survive untouched.
    """
    if value is None or is_nan(value):
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)) and value == 0:
        return None
    text = str(value).strip()
    if text == "" or text == "0":
        return None
    return text
