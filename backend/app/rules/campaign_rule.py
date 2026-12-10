"""BR-02 - Source / Medium / Campaign extraction (Master Z, AA, AB)."""
from __future__ import annotations

from .helpers import s

PARTS = ("source", "medium", "campaign")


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


def resolve_campaign(lead: dict, cfg: dict) -> tuple:
    """Pick the pre-split columns when usable, else split the campaign string.

    ``__presplit__`` is attached by the reader, either from the aliases in
    input_columns.json ``optional_split_fields`` or - for the reference
    workbook, whose 2nd and 3rd campaign columns are HEADERLESS - by position
    (campaign.positional_presplit). It is accepted only when every part named
    in ``require_nonempty`` actually carries a value, so a lead file with no
    pre-split columns still falls back to BR-02's slash split.
    """
    presplit = lead.get("__presplit__")
    if presplit is not None and cfg.get("prefer_presplit_columns", True):
        values = dict(zip(PARTS, presplit))
        required = cfg.get("positional_presplit", {}).get("require_nonempty", [])
        if all(s(values.get(part)) != "" for part in required):
            return tuple(values.get(part) for part in PARTS)
    return extract_campaign(lead.get("primary_registration_campaign"), cfg)
