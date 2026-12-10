"""BR-10 — Final Campus (Master AC).

The reference formula is '=S' — the final campus is a straight copy of the
matched application Campus. No inference from program or city. The exact
transformation is unconfirmed, so copy only.
"""
from __future__ import annotations


def resolve_campus(campus_value, cfg: dict):
    """Return (campus, warning_or_None)."""
    return campus_value, None
