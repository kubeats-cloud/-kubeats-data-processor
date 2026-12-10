"""BR-05 — Registration date, time removed (Master AF).

reference_exact: =LEFT(W,10) — first 10 characters of the text value
(the reference stores dates as text like '20/11/2026'), output is text.

clean: extract the leading date substring with a regex while preserving the
original representation; supports native datetime cells.
"""
from __future__ import annotations

import re
from datetime import datetime, date

_DATE_RE = re.compile(r"^\s*(\d{1,4}[-/]\d{1,2}[-/]\d{1,4})(?:[ ,T].*)?$")


def extract_registration_date(value, cfg: dict):
    """Return (final_date_value, warning_or_None)."""
    if value is None:
        return None, None

    method = cfg.get("method", "left_n")

    if method == "left_n":
        n = cfg.get("left_n", 10)
        return str(value)[:n], None

    # regex_date
    if isinstance(value, datetime):
        return value.date(), None
    if isinstance(value, date):
        return value, None
    m = _DATE_RE.match(str(value))
    if m:
        return m.group(1), None
    return value, "W005"  # invalid / unsupported date
