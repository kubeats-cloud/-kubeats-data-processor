"""BR-03 — Final Source (Master AD).

Reference formula:
  =IF(AND(Y<>"",Y<>0), Y, IF(Z="Hard Copy", AA, Z))
i.e. Priority Claim overrides when present and non-zero; else if Source is
HARD COPY use Medium; else use Source. The reference does NOT warn on a
blank result and does NOT treat NA/N/A as missing. 'clean' mode adds those.
"""
from __future__ import annotations

from .helpers import s, su, is_available


def _claim_present(priority_claim) -> bool:
    if priority_claim is None:
        return False
    t = s(priority_claim)
    # reference: Y<>"" AND Y<>0 (IFERROR gives 0 when no application)
    return t not in ("", "0") and priority_claim != 0


def resolve_source(sou, med, priority_claim, cfg: dict, missing: set):
    """Return (final_source, warning_or_None)."""
    warn = None
    if cfg.get("priority_claim_override", True) and _claim_present(priority_claim):
        return priority_claim, None

    hard_copy = cfg.get("hard_copy_value", "HARD COPY")
    if su(sou) == su(hard_copy):
        result = med
    else:
        result = sou

    if cfg.get("treat_markers_as_missing", False) and not is_available(result, missing):
        result = None
    if cfg.get("warn_on_missing", False) and (result is None or s(result) == ""):
        if su(sou) == su(hard_copy):
            warn = "W004"  # Hard Copy source without Medium
        else:
            warn = "W004"
    return result, warn
