"""BR-03 - Final Source (Master AD), plus the one shared Source mapping.

Reference formula:
  =IF(AND(Y<>"",Y<>0), Y, IF(Z="Hard Copy", AA, Z))
i.e. Priority Claim overrides when present and non-zero; else if Source is
HARD COPY use Medium; else use Source. The reference does NOT warn on a
blank result and does NOT treat NA/N/A as missing. 'clean' mode adds those.

``map_source`` is the single entry point for Source: BR-02's shape detection
and BR-03's selection in one call, so Master generation, the CRM Upload,
preview and the validators cannot drift apart. Nothing should compute a
Source by calling the two rules separately.
"""
from __future__ import annotations

from typing import NamedTuple

from . import campaign_rule
from .helpers import s, su, is_available, clean_value


def _claim_present(priority_claim) -> bool:
    """Reference Y<>"" AND Y<>0, widened to every "nothing here" shape.

    ``clean_value`` rejects None, blank / whitespace-only, NaN and the
    IFERROR placeholder 0 / "0"; anything else is a real claim.
    """
    return clean_value(priority_claim) is not None


def resolve_source(sou, med, priority_claim, cfg: dict, missing: set):
    """Return (final_source, warning_or_None).

    ``sou`` / ``med`` are BR-02's FIRST and SECOND components - never the
    combined string; see ``map_source``.
    """
    warn = None
    if cfg.get("priority_claim_override", True) and _claim_present(priority_claim):
        # emit the original cell, not clean_value's trimmed text, so the
        # claim's capitalization and numeric type survive untouched
        return priority_claim, None

    hard_copy = cfg.get("hard_copy_value", "HARD COPY")
    is_hard_copy = su(sou) == su(hard_copy)
    # Hard Copy -> the Medium; every other source -> itself. Medium and
    # Campaign never reach Source by any other path.
    result = med if is_hard_copy else sou

    if cfg.get("treat_markers_as_missing", False) and not is_available(result, missing):
        result = None
    if cfg.get("warn_on_missing", False) and (result is None or s(result) == ""):
        # W004 covers both shapes of empty Source: Hard Copy with no Medium
        # to fall back to, and a campaign that carried no source at all.
        warn = "W004"
    return result, warn


class SourceMapping(NamedTuple):
    """One row's resolved Source trio and final Source."""
    source: object      # Master Z  - BR-02 1st component
    medium: object      # Master AA - BR-02 2nd component
    campaign: object    # Master AB - BR-02 3rd component
    final: object       # Master AD - BR-03 selection
    warning: object     # W004 or None


def map_source(lead: dict, priority_claim, campaign_cfg: dict,
               source_cfg: dict, missing: set) -> SourceMapping:
    """THE Source mapping: BR-02 shape detection + BR-03 selection.

    ``lead`` is a reader record (``primary_registration_campaign`` and, when
    the file really has pre-split columns, ``__presplit__``). Call this rather
    than ``resolve_campaign`` + ``resolve_source`` so every consumer of Source
    - Master, CRM Upload, preview, validation, analytics - agrees by
    construction.
    """
    sou, med, camp = campaign_rule.resolve_campaign(lead, campaign_cfg)
    final, warn = resolve_source(sou, med, priority_claim, source_cfg, missing)
    return SourceMapping(sou, med, camp, final, warn)
