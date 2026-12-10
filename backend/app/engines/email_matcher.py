"""BR-01 — indexed email matching.

Builds a lowercase/trimmed email index over application records once, then
matches each lead in original order. O(N + M). Blank emails never match.
Duplicate applications resolved by the configured policy (default
first_match); competing matches are flagged.
"""
from __future__ import annotations


def normalize_email(email):
    if email is None:
        return None
    value = str(email).strip().lower()
    return value or None


def build_application_index(applications: list[dict], key_field: str) -> dict[str, list[dict]]:
    index: dict[str, list[dict]] = {}
    for app in applications:
        email = normalize_email(app.get(key_field))
        if email:
            index.setdefault(email, []).append(app)
    return index


def select_application(matches: list[dict], policy: str) -> tuple[dict | None, bool]:
    """Return (chosen_application_or_None, is_duplicate)."""
    if not matches:
        return None, False
    if len(matches) == 1:
        return matches[0], False
    if policy == "first_match":
        return matches[0], True
    if policy == "last_match":
        return matches[-1], True
    return matches[0], True
