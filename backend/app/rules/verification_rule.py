"""BR-06 - Combined verification status (Master AG).

The reference formula's innermost IF has no else-branch:
  =IF(AND(T="NOT VERIFIED",U="NOT VERIFIED"),"NOT VERIFIED",
      IF(...,"MOBILE VERIFIED", IF(...,"EMAIL VERIFIED",
         IF(AND(T="VERIFIED",U="VERIFIED"),"BOTH VERIFIED"))))
so an unrecognised pair evaluates to the boolean FALSE in Excel rather than
to a blank. Every row in the reference uses VERIFIED / NOT VERIFIED, so that
branch never fires there and the behaviour is unverifiable against it - hence
``excel_compat.verification_fallthrough_false`` defaults to off and the engine
returns blank plus W008 instead. See docs/regression_findings.md, decision 5.
"""
from __future__ import annotations

from .helpers import su, quirk

FALLTHROUGH_KEY = "verification_fallthrough_false"


def resolve_verification(email_status, mobile_status, cfg: dict):
    """Return (verification, warning_or_None)."""
    verified = su(cfg.get("verified_value", "VERIFIED"))
    not_ver = su(cfg.get("not_verified_value", "NOT VERIFIED"))
    e, m = su(email_status), su(mobile_status)

    allowed = {verified, not_ver}
    if e not in allowed or m not in allowed:
        warn = "W008" if cfg.get("flag_unknown", True) else None
        if quirk(cfg, FALLTHROUGH_KEY, False):
            return False, warn  # Excel's bare IF() with no else-branch
        return None, warn

    if e == verified and m == verified:
        return cfg.get("both", "BOTH VERIFIED"), None
    if e == verified:
        return cfg.get("email_only", "EMAIL VERIFIED"), None
    if m == verified:
        return cfg.get("mobile_only", "MOBILE VERIFIED"), None
    return cfg.get("neither", "NOT VERIFIED"), None
