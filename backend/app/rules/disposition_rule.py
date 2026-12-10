"""BR-04 — Final Disposition (Master AE).

reference_exact reproduces the manual workbook formula:
  =IF(AND(OR(Q="UNTOUCHED",Q="UNTOUCHED_"),O="NA"),
       IF(K="NA","UNTOUCHED",K),
       IF(AND(OR(Q="UNTOUCHED",Q="UNTOUCHED_"),O<>"NA"), O,
          IF(OR(Q in APPL stages),"APPLICATION FORM FILLED", Q)))
Fallback to L3(O) then L1(K) happens ONLY when Lead Stage(Q) is an
untouched marker. Every other value (including an unmatched #N/A) is
returned unchanged.

clean applies the development doc's rule: APPL stages -> output; else fall
back to L3 then L1 for ALL non-special stages; else default_value.
"""
from __future__ import annotations

from .helpers import su, is_available


def resolve_disposition(lead_stage, l3_stage, l1_stage, cfg: dict, missing: set):
    """Return (disposition, warning_or_None)."""
    q = su(lead_stage)
    appl = {su(x) for x in cfg.get("application_stages", [])}
    out = cfg.get("application_output", "APPLICATION FORM FILLED")
    scope = cfg.get("fallback_scope", "untouched_only")

    if scope == "untouched_only":
        untouched = {su(x) for x in cfg.get("untouched_markers", [])}
        na = su(cfg.get("na_marker", "NA"))
        default = cfg.get("default_value", "UNTOUCHED")
        if q in untouched:
            if su(l3_stage) == na:
                return (default if su(l1_stage) == na else l1_stage), None
            return l3_stage, None
        if q in appl:
            return out, None
        return lead_stage, None  # includes #N/A passthrough

    # clean: all_non_special
    default = cfg.get("default_value", "UNTOUCHED")
    if q in appl:
        return out, None
    if is_available(l3_stage, missing):
        return l3_stage, None
    if is_available(l1_stage, missing):
        return l1_stage, None
    return default, None
