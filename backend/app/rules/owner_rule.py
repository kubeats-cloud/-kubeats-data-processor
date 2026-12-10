"""BR-08 — Lead Owner name (Master AI).

reference_exact: the reference formula is '=V' — it copies Lead Owner
verbatim, with NO email stripping.

clean: strip the email address and empty brackets/separators, preserving the
employee name's spelling and capitalization.
"""
from __future__ import annotations

import re

from .helpers import is_available

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMPTY_WRAP_RE = re.compile(r"\(\s*\)|<\s*>")


def resolve_owner(value, cfg: dict, missing: set):
    """Return (owner, warning_or_None)."""
    if not cfg.get("remove_email", False):
        return value, None  # reference: verbatim

    if not is_available(value, missing):
        return value, None
    name = str(value)
    name = _EMAIL_RE.sub("", name)
    name = _EMPTY_WRAP_RE.sub("", name)
    name = name.strip(" \t-(),;|<>")
    if name == "":
        warn = "W007" if cfg.get("warn_if_only_email", True) else None
        return None, warn
    return name, None
