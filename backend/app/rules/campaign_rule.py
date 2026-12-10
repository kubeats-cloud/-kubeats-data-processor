"""BR-02 - Source / Medium / Campaign extraction (Master Z, AA, AB).

Two input shapes exist in the wild and the rule AUTO-DETECTS which one it is
looking at, per row:

  combined   one column carrying "Source / Medium / Campaign"
             ("Google / CPC / Admission2027"). This is what the real CRM
             exports deliver, and it is split on the slash.
  pre-split  the trio already sits in three separate columns. The reference
             workbook ships this shape: 'Primary Registration Campaign' holds
             the Source alone and the two columns to its right - both
             HEADERLESS - hold Medium and Campaign. 0 of its 69,566 campaign
             values contain a slash.

Detection is driven by the campaign value itself: a slash means combined, and
the combined string is then the ONLY input - any adjacent column is ignored.
Reading the adjacent columns whenever they merely exist is what used to push
whole combined strings into the final Source column.
"""
from __future__ import annotations

from .helpers import s

PARTS = ("source", "medium", "campaign")


def is_combined(raw_value, cfg: dict) -> bool:
    """True when the campaign value is a combined 'A / B / C' string."""
    return cfg.get("split_char", "/") in s(raw_value)


def extract_campaign(raw_value, cfg: dict) -> tuple:
    """Split 'Source / Medium / Campaign' on the first two slashes.

    Returns (source, medium, campaign); missing parts are None. A single
    token with no slash becomes the source only. Never invents a medium.
    """
    if raw_value is None:
        return None, None, None
    text = str(raw_value)
    split_char = cfg.get("split_char", "/")
    max_parts = cfg.get("max_parts", 3)
    parts = text.split(split_char, max_parts - 1)
    source = parts[0].strip() if len(parts) > 0 and parts[0].strip() != "" else None
    medium = parts[1].strip() if len(parts) > 1 and parts[1].strip() != "" else None
    campaign = parts[2].strip() if len(parts) > 2 and parts[2].strip() != "" else None
    return source, medium, campaign


def _usable_presplit(lead: dict, cfg: dict) -> tuple | None:
    """The pre-split trio for this row, or None when it is not usable.

    ``__presplit__`` is attached by the reader, either from the aliases in
    input_columns.json ``optional_split_fields`` or - for the reference
    workbook, whose 2nd and 3rd campaign columns are HEADERLESS - by position
    (campaign.positional_presplit, which only accepts trailing columns whose
    headers really are blank). It is accepted only when every part named in
    ``require_nonempty`` actually carries a value in THIS row.
    """
    presplit = lead.get("__presplit__")
    if presplit is None or not cfg.get("prefer_presplit_columns", True):
        return None
    values = dict(zip(PARTS, presplit))
    required = cfg.get("positional_presplit", {}).get("require_nonempty", [])
    if not all(s(values.get(part)) != "" for part in required):
        return None
    return tuple(values.get(part) for part in PARTS)


def resolve_campaign(lead: dict, cfg: dict) -> tuple:
    """Derive (source, medium, campaign) for one lead row, shape-agnostic.

    1. a combined campaign value (contains the split char) is split, and the
       adjacent columns are ignored - the single column holds everything;
    2. otherwise genuine pre-split columns are used when the row has them;
    3. otherwise the lone value is the Source and Medium / Campaign are empty.
    """
    raw = lead.get("primary_registration_campaign")
    if is_combined(raw, cfg):
        return extract_campaign(raw, cfg)
    presplit = _usable_presplit(lead, cfg)
    if presplit is not None:
        return presplit
    return extract_campaign(raw, cfg)
