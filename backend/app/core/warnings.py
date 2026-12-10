"""Structured warning collection (W001-W011).

Warnings never change an output file and are never added as columns to the
Master or the 14-column CRM upload file. They are accumulated here and emitted
as one JSON report alongside the exports.

Counts are always exact. Only the per-row item list is capped
(output.max_retained_warnings) so a 70k-row file with a warning on every row
cannot exhaust memory; `truncated` records that the list was clipped.
"""
from __future__ import annotations

from collections import Counter


class WarningCollector:
    def __init__(self, catalog: dict | None = None, max_items: int = 5000):
        self.catalog = catalog or {}
        self.max_items = max_items
        self.counts: Counter = Counter()
        self.items: list[dict] = []
        self.truncated = False

    def add(self, code: str | None, row: int | None = None, field: str | None = None,
            scope: str = "lead", context: dict | None = None) -> None:
        """Record one warning. A None code is ignored so rules can return
        (value, None) unconditionally."""
        if not code:
            return
        self.counts[code] += 1
        if len(self.items) >= self.max_items:
            self.truncated = True
            return
        item = {"code": code, "scope": scope}
        if row is not None:
            item["row"] = row
        if field is not None:
            item["field"] = field
        if context:
            item["context"] = context
        self.items.append(item)

    def extend_from(self, other: "WarningCollector") -> None:
        self.counts.update(other.counts)
        for item in other.items:
            if len(self.items) >= self.max_items:
                self.truncated = True
                break
            self.items.append(item)

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def report(self) -> dict:
        """The structured warnings report written next to the exports."""
        by_code = []
        for code, count in sorted(self.counts.items()):
            entry = self.catalog.get(code, {})
            by_code.append({
                "code": code,
                "count": count,
                "title": entry.get("title", code),
                "severity": entry.get("severity", "unknown"),
                "scope": entry.get("scope", ""),
                "message": entry.get("message", ""),
            })
        return {
            "total": self.total,
            "distinct_codes": len(self.counts),
            "by_code": by_code,
            "items": self.items,
            "items_truncated": self.truncated,
            "items_retained": len(self.items),
            "max_retained": self.max_items,
        }

    # legacy shape used by the CLI summary and the existing tests
    def as_list(self) -> list[dict]:
        out = []
        for item in self.items:
            entry = self.catalog.get(item["code"], {})
            out.append({"row": item.get("row"), "code": item["code"],
                        "field": item.get("field"),
                        "reason": entry.get("title", item["code"])})
        return out
