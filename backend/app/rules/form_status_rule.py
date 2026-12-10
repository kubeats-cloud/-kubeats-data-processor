"""BR-07 - Form initiation status (Master AH).

reference_exact reproduces:
  =IF(R="NA","FORM NOT INITIATED",
      IF(AND(OR(R in app_form_values), AE="APPLICATION FORM FILLED"),"FORM INITIATED & PAID",
         IF(AND(OR(R in app_form_values), AE<>"APPLICATION FORM FILLED"),"ONLY FORM INITIATED","")))
i.e. derived from the ORIGINAL Form Initiated field (R) + disposition (AE).

Two Excel subtleties, both gated on excel_compat:
  * Excel's AND() does NOT short-circuit, so once the R="NA" branch is passed
    an AE of #N/A (unmatched lead) errors the whole formula to #N/A. The
    R="NA" branch returns first and never touches AE, which is why only
    non-"NA" unmatched rows carry #N/A.
  * R is compared with "=", so a COMBINED value such as
    'UID - APPLICATION - 2026 - 27,\\nUID - APPLICATION - 2027 - 28' equals
    neither application_form_value and falls through to blank. Set
    form_status.combined_value_match to 'any_token' to split it instead.

clean uses the development doc's rule: Application ID + Payment Status.
"""
from __future__ import annotations

from .helpers import s, su, is_available, is_na, quirk, NA_SENTINEL

DEFAULT_SEPARATORS = (",", "\n", ";")


def split_combined(value, separators=DEFAULT_SEPARATORS) -> list[str]:
    """Split a possibly-combined field into its trimmed, non-empty tokens."""
    text = s(value)
    if text == "":
        return []
    tokens = [text]
    for sep in separators:
        nxt: list[str] = []
        for token in tokens:
            nxt.extend(token.split(sep))
        tokens = nxt
    return [t.strip() for t in tokens if t.strip() != ""]


def is_combined(value, separators=DEFAULT_SEPARATORS) -> bool:
    """True when the field carries more than one separator-joined value."""
    return len(split_combined(value, separators)) > 1


def _separators(cfg: dict) -> tuple:
    return tuple(cfg.get("combined_value_separators", DEFAULT_SEPARATORS))


def _matches_application_form(value, cfg: dict) -> bool:
    """Reference comparison of R against the application_form_values."""
    app_vals = {su(x) for x in cfg.get("application_form_values", [])}
    if su(value) in app_vals:
        return True
    if cfg.get("combined_value_match", "exact") != "any_token":
        return False
    return any(su(tok) in app_vals for tok in split_combined(value, _separators(cfg)))


def resolve_form_status_reference(original_form_initiated, disposition, cfg: dict):
    r = original_form_initiated
    na = su(cfg.get("na_marker", "NA"))
    if su(r) == na:
        # Excel returns here without ever evaluating AE, so no error propagates
        return cfg.get("not_initiated", "FORM NOT INITIATED"), None

    if quirk(cfg, "propagate_na_through_form_status", False) and is_na(disposition):
        return NA_SENTINEL, None

    if _matches_application_form(r, cfg):
        if su(disposition) == su("APPLICATION FORM FILLED"):
            return cfg.get("paid", "FORM INITIATED & PAID"), None
        return cfg.get("only_initiated", "ONLY FORM INITIATED"), None
    return cfg.get("default", ""), None


def resolve_form_status_clean(application_id, payment_status, cfg: dict, missing: set):
    warn = None
    if not is_available(application_id, missing):
        if su(payment_status) == su(cfg.get("approved_value", "PAYMENT APPROVED")) \
                and cfg.get("warn_approved_without_id", True):
            warn = "W011"
        return cfg.get("not_initiated", "FORM NOT INITIATED"), warn
    pay = su(payment_status)
    if pay == su(cfg.get("approved_value", "PAYMENT APPROVED")):
        return cfg.get("paid", "FORM INITIATED & PAID"), None
    if pay == su(cfg.get("pending_value", "PAYMENT PENDING")):
        return cfg.get("only_initiated", "ONLY FORM INITIATED"), None
    return None, ("W006" if cfg.get("flag_unknown_payment", True) else None)


def resolve_form_status(record: dict, cfg: dict, missing: set):
    """Dispatch by configured source."""
    source = cfg.get("source", "original_form_initiated+disposition")
    if source.startswith("original_form_initiated"):
        return resolve_form_status_reference(
            record.get("original_form_initiated"), record.get("disposition"), cfg)
    return resolve_form_status_clean(
        record.get("application_id"), record.get("payment_approved"), cfg, missing)
