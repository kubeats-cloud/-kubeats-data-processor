"""Content-based sheet detection: which tab is Leads, which is Applications.

Tab names are a hint, not the contract. A real CRM export may well arrive with
its tab called "Sheet1", so the sheet's identity is decided by its HEADER ROW
matched against the canonical field sets in input_columns.json - the same
aliases the column mapper already uses. Nothing here reads a data row, and
nothing here changes a column mapping: detection only answers "which sheet".

How a sheet is scored
---------------------
Both field sets share aliases ("Registered Email", "Registered Name"), so a
shared header proves nothing. Scoring therefore counts only DISCRIMINATING
fields - those whose aliases appear in exactly one of the two sets:

  lead        Registered Mobile, City, State, L1/L3 stages, Form Initiated,
              Lead Owner, User Registration Date, Primary Registration Campaign
  application Form Name, Application No, Select Program, Lead Stage, Campus,
              Payment Status, Priority Claim Source, User Id

A sheet is a candidate for the side it matches MORE of, provided it clears
``min_field_matches``. The top scorer wins; a tie is reported as ambiguous so
the API can offer the operator a manual pick instead of guessing.
"""
from __future__ import annotations

from typing import NamedTuple

from .excel_reader import build_alias_map, normalize_header

#: detector kind -> the input_columns.json section it describes
SPEC_KEY = {"lead": "leads", "application": "applications"}
KINDS = tuple(SPEC_KEY)

#: a sheet must match at least this many discriminating fields to be a
#: candidate at all; two is enough to separate the real export shapes while
#: still rejecting an unrelated tab that happens to carry a "City" column.
DEFAULT_MIN_FIELD_MATCHES = 2


def other_kind(kind: str) -> str:
    return "application" if kind == "lead" else "lead"


class SheetScore(NamedTuple):
    """How well one sheet's headers fit one canonical field set."""
    sheet: str
    matched: int           # discriminating fields found
    total: int             # all canonical fields found, shared ones included
    required_ok: bool      # the set's ``required`` fields are all present
    fields: tuple          # the discriminating field_ids that matched

    def as_dict(self) -> dict:
        return {"sheet": self.sheet, "matched_fields": self.matched,
                "total_fields": self.total, "required_ok": self.required_ok,
                "matched_field_ids": list(self.fields)}


class SheetDetection:
    """One workbook's detection verdict, for every kind at once.

    ``by_kind`` is the content-detected sheet per kind (None when nothing
    matched), ``candidates`` the ranked alternatives behind it, and
    ``ambiguous`` True when the top two candidates tie - the signal the API
    uses to ask the operator rather than guess.
    """

    def __init__(self, non_empty: list[str], candidates: dict[str, list[SheetScore]]):
        self.non_empty = non_empty
        self.candidates = candidates
        self.by_kind = {kind: (scores[0].sheet if scores else None)
                        for kind, scores in candidates.items()}
        self.ambiguous = {
            kind: (len(scores) > 1 and scores[0].matched == scores[1].matched)
            for kind, scores in candidates.items()
        }

    # -- queries

    @property
    def single_non_empty(self) -> str | None:
        """The only sheet with content, when there is exactly one."""
        return self.non_empty[0] if len(self.non_empty) == 1 else None

    def sheet_for(self, kind: str) -> str | None:
        return self.by_kind.get(kind)

    def claimed_by_other(self, kind: str, sheet: str) -> bool:
        """True when ``sheet`` was content-detected as the OTHER kind.

        Guards the single-sheet fallback: a lone application sheet must not be
        handed back as the lead sheet just because it is the only one there.
        """
        return self.by_kind.get(other_kind(kind)) == sheet

    def report(self, kind: str) -> dict:
        scores = self.candidates.get(kind, [])
        return {"sheet": self.sheet_for(kind),
                "ambiguous": bool(self.ambiguous.get(kind)),
                "candidates": [s.as_dict() for s in scores]}


# ----------------------------------------------------------------- scoring


def discriminating_fields(input_cfg: dict) -> dict[str, set[str]]:
    """{kind: field_ids whose aliases belong to that kind ALONE}.

    Derived from input_columns.json rather than hard-coded, so adding an alias
    to a field automatically keeps the two signatures disjoint.
    """
    aliases_by_kind = {
        kind: build_alias_map(input_cfg[SPEC_KEY[kind]]["fields"])
        for kind in KINDS
    }
    out: dict[str, set[str]] = {}
    for kind, amap in aliases_by_kind.items():
        foreign = set(aliases_by_kind[other_kind(kind)])
        exclusive: set[str] = set()
        shared: set[str] = set()
        for alias, hits in amap.items():
            for field_id, _rank, _raw in hits:
                (shared if alias in foreign else exclusive).add(field_id)
        # a field with even one shared alias cannot discriminate on its own
        out[kind] = exclusive - shared
    return out


def score_sheet(sheet: str, headers, spec: dict, discriminating: set[str],
                policy: dict | None = None) -> SheetScore:
    """Score one header row against one canonical field set."""
    collapse = (policy or {}).get("collapse_internal_whitespace", True)
    amap = build_alias_map(spec["fields"], collapse)
    found: set[str] = set()
    for raw in headers or ():
        for field_id, _rank, _alias in amap.get(normalize_header(raw, collapse), ()):
            found.add(field_id)
    matched = found & discriminating
    required = spec.get("required", [])
    return SheetScore(sheet=sheet, matched=len(matched), total=len(found),
                      required_ok=all(f in found for f in required),
                      fields=tuple(sorted(matched)))


def _has_content(headers) -> bool:
    """A sheet counts as non-empty when its header row has a real label."""
    return any(h is not None and str(h).strip() != "" for h in headers or ())


def detect(sheetnames: list[str], header_rows: dict[str, list], cfg) -> SheetDetection:
    """Rank every non-empty sheet for every kind.

    ``header_rows`` maps sheet name -> its header row; the caller reads them
    off the one open session so no workbook is opened twice.
    """
    input_cfg = cfg.input
    policy = cfg.column_mapping
    discriminating = discriminating_fields(input_cfg)
    minimum = int(cfg.rules.section("sheet_detection").get(
        "min_field_matches", DEFAULT_MIN_FIELD_MATCHES))

    non_empty = [name for name in sheetnames
                 if _has_content(header_rows.get(name))]

    scored = {
        kind: {name: score_sheet(name, header_rows.get(name),
                                 input_cfg[SPEC_KEY[kind]], discriminating[kind],
                                 policy)
               for name in non_empty}
        for kind in KINDS
    }

    candidates: dict[str, list[SheetScore]] = {}
    for kind in KINDS:
        rival = scored[other_kind(kind)]
        pool = [score for name, score in scored[kind].items()
                if score.matched >= minimum and score.matched > rival[name].matched]
        # best first: most discriminating fields, then most fields overall,
        # then a sheet that actually has the required column, then sheet order
        pool.sort(key=lambda s: (-s.matched, -s.total, not s.required_ok,
                                 sheetnames.index(s.sheet)))
        candidates[kind] = pool
    return SheetDetection(non_empty, candidates)
