"""Format-preserving, single-open workbook reader.

A workbook is opened read-only exactly once per run (``WorkbookSession``) and
every sheet is streamed from that one handle. Records are dicts keyed by
canonical field_id, resolved through input_columns.json aliases.

Header text is used ONLY to identify columns. Normalization (trim, casefold,
internal-whitespace collapse) happens on a throw-away copy of the header
string; original cell values, original header strings and per-cell number
formats are never modified.
"""
from __future__ import annotations

import re
from typing import Iterable, Iterator

from openpyxl import load_workbook

_WS_RE = re.compile(r"\s+")


def _norm(header, collapse_ws: bool = True) -> str:
    """Identification-only normalization of a header string."""
    if header is None:
        return ""
    text = str(header).strip().lower()
    if collapse_ws:
        text = _WS_RE.sub(" ", text)
    return text


#: public name for the same throw-away normalization, for other engines
#: (``sheet_detector``) that have to compare header text the identical way
normalize_header = _norm


# ---------------------------------------------------------------- mapping


class ColumnMapping:
    """Resolved header -> field_id mapping plus everything that went wrong.

    ``by_index`` is the only thing the row reader needs; the rest is reported
    to the caller so the validators can raise E002/E004 with real detail and
    the API layer (Phase 2) can show a mapping screen.
    """

    def __init__(self):
        self.by_index: dict[int, str] = {}
        self.by_field: dict[str, int] = {}
        self.headers: list = []
        self.ambiguous: dict[str, list[dict]] = {}
        self.unmapped_headers: list[dict] = []
        self.resolved: dict[str, dict] = {}
        self.overridden: list[str] = []
        self.invalid_overrides: list[dict] = []

    def field_index(self, field_id: str) -> int | None:
        return self.by_field.get(field_id)

    def to_dict(self) -> dict:
        return {
            "mapped": {fid: {"index": idx, "header": self.resolved[fid]["header"],
                             "match": self.resolved[fid]["match"]}
                       for fid, idx in sorted(self.by_field.items())},
            "ambiguous": self.ambiguous,
            "unmapped_headers": self.unmapped_headers,
            "overridden": list(self.overridden),
            "invalid_overrides": list(self.invalid_overrides),
        }


def build_alias_map(field_defs: list[dict], collapse_ws: bool = True) -> dict:
    """Return {normalized_alias: [(field_id, alias_rank, original_alias)]}.

    A normalized alias can legitimately belong to several canonical fields
    (e.g. "Registered Email" is both the lead key and the application key in
    their own sheets), so the value is a list and the caller picks per sheet.
    """
    amap: dict[str, list[tuple]] = {}
    for fd in field_defs:
        for rank, alias in enumerate(fd["aliases"]):
            amap.setdefault(_norm(alias, collapse_ws), []).append((fd["id"], rank, alias))
    return amap


def map_columns(header_row: Iterable, field_defs: list[dict],
                policy: dict | None = None,
                overrides: dict[str, int] | None = None) -> ColumnMapping:
    """Resolve a header row against the alias table.

    Resolution order for a field claimed by several columns:
      1. an explicit ``overrides`` entry ({field_id: 0-based column index})
      2. a byte-exact header match beats a normalized-only match
      3. a lower alias rank (earlier in the aliases list) beats a higher one
      4. otherwise the collision is genuinely ambiguous and is recorded

    An override is a human decision, so it also RESOLVES any ambiguity for
    that field - that is the point of the API's mapping screen.
    """
    policy = policy or {}
    collapse_ws = policy.get("collapse_internal_whitespace", True)
    prefer_exact = policy.get("prefer_exact_header_match", True)
    use_rank = policy.get("alias_priority", True)

    amap = build_alias_map(field_defs, collapse_ws)
    mapping = ColumnMapping()
    mapping.headers = list(header_row)

    # collect every (field_id -> candidate column) claim
    candidates: dict[str, list[dict]] = {}
    for idx, raw in enumerate(mapping.headers):
        key = _norm(raw, collapse_ws)
        hits = amap.get(key)
        if not hits:
            if raw is not None and str(raw).strip() != "":
                mapping.unmapped_headers.append({"index": idx, "header": str(raw)})
            continue
        for field_id, rank, alias in hits:
            exact = (raw is not None and str(raw) == alias)
            candidates.setdefault(field_id, []).append(
                {"index": idx, "header": str(raw), "alias": alias,
                 "rank": rank, "exact": exact})

    for field_id, cands in candidates.items():
        winner, tied = _pick_candidate(cands, prefer_exact, use_rank)
        if tied:
            mapping.ambiguous[field_id] = cands
        mapping.by_index[winner["index"]] = field_id
        mapping.by_field[field_id] = winner["index"]
        mapping.resolved[field_id] = {
            "header": winner["header"],
            "match": "exact" if winner["exact"] else "normalized",
        }

    _apply_overrides(mapping, overrides, len(mapping.headers))
    return mapping


def _apply_overrides(mapping: ColumnMapping, overrides: dict[str, int] | None,
                     width: int) -> None:
    """Force {field_id: column_index} on top of the alias resolution."""
    if not overrides:
        return
    for field_id, index in overrides.items():
        index = int(index)
        if index < 0 or index >= width:
            mapping.invalid_overrides.append(
                {"field": field_id, "index": index, "columns": width})
            continue
        # release whatever this field and this column were bound to before
        previous = mapping.by_field.pop(field_id, None)
        if previous is not None:
            mapping.by_index.pop(previous, None)
        displaced = mapping.by_index.get(index)
        if displaced and displaced != field_id:
            mapping.by_field.pop(displaced, None)
            mapping.resolved.pop(displaced, None)

        mapping.by_index[index] = field_id
        mapping.by_field[field_id] = index
        raw = mapping.headers[index]
        mapping.resolved[field_id] = {
            "header": "" if raw is None else str(raw),
            "match": "override",
        }
        mapping.ambiguous.pop(field_id, None)   # a human settled it
        mapping.overridden.append(field_id)


def _pick_candidate(cands: list[dict], prefer_exact: bool, use_rank: bool):
    """Return (winner, was_ambiguous)."""
    if len(cands) == 1:
        return cands[0], False
    pool = cands
    if prefer_exact:
        exact = [c for c in pool if c["exact"]]
        if len(exact) == 1:
            return exact[0], False
        if exact:
            pool = exact
    if use_rank:
        best = min(c["rank"] for c in pool)
        ranked = [c for c in pool if c["rank"] == best]
        if len(ranked) == 1:
            return ranked[0], False
        pool = ranked
    # still tied: keep the left-most column but tell the caller
    return min(pool, key=lambda c: c["index"]), True


def resolve_sheet(wb, aliases: list[str]) -> str | None:
    norm_targets = [_norm(a) for a in aliases]
    for name in wb.sheetnames:
        if _norm(name) in norm_targets:
            return name
    return None


PRESPLIT_PARTS = ("source", "medium", "campaign")


def resolve_presplit_indices(mapping: "ColumnMapping", split_spec: dict,
                             campaign_cfg: dict) -> dict[str, int] | None:
    """Locate the pre-split Sou / Med / Camp columns, by header then by position.

    Header aliases win. If they resolve nothing, ``campaign.positional_presplit``
    can take over: the reference workbook stores the trio in three CONSECUTIVE
    lead columns whose 2nd and 3rd headers are EMPTY, so no alias can ever
    match them. Returns {part: column_index} or None.

    That blank header is the whole signature of the pre-split layout, so with
    ``require_blank_headers`` the positional trio is claimed ONLY when the
    trailing columns really are headerless. A file whose campaign column is
    followed by named columns ('User Id', 'Merged Lead', ...) has no pre-split
    trio at all, and BR-02 splits its combined campaign string instead of
    mistaking a neighbouring column for the Medium.
    """
    headers_norm = {}
    for idx, raw in enumerate(mapping.headers):
        headers_norm.setdefault(_norm(raw), idx)

    by_alias: dict[str, int] = {}
    for part in PRESPLIT_PARTS:
        for alias in split_spec.get(part, []) or []:
            idx = headers_norm.get(_norm(alias))
            if idx is not None:
                by_alias[part] = idx
                break
    if len(by_alias) == len(PRESPLIT_PARTS):
        return by_alias

    positional = campaign_cfg.get("positional_presplit", {})
    if not positional.get("enabled", False):
        return by_alias or None

    anchor = mapping.field_index(positional.get("anchor_field", ""))
    if anchor is None:
        return by_alias or None
    offsets = positional.get("offsets", {})
    require_blank = positional.get("require_blank_headers", True)
    width = len(mapping.headers)
    resolved = {}
    for part in PRESPLIT_PARTS:
        if part not in offsets:
            continue
        offset = int(offsets[part])
        idx = anchor + offset
        if not (0 <= idx < width):
            continue
        # offset 0 is the anchor itself and keeps its own header; any trailing
        # column must be headerless to count as part of the pre-split trio
        if require_blank and offset != 0 and _norm(mapping.headers[idx]) != "":
            return by_alias or None
        resolved[part] = idx
    return resolved or None


# ---------------------------------------------------------------- reading


class WorkbookSession:
    """One read-only workbook handle, reused for every sheet in a run.

    Guarantees the "never load a workbook twice" requirement: the pipeline
    opens the session once, resolves sheet names from it, and streams every
    sheet out of the same handle.
    """

    def __init__(self, path: str, data_only: bool = True,
                 display_name: str | None = None):
        self.path = path
        #: what a diagnostic should CALL this workbook. The API passes the
        #: client's own filename so no absolute server path reaches a response
        #: (regression finding 13); the CLI leaves it unset and gets the full
        #: path it was given.
        self.display_name = display_name or path
        self.wb = load_workbook(path, read_only=True, data_only=data_only)
        # style-id -> number format. Resolving ReadOnlyCell.number_format walks
        # the workbook style tables on every access; a sheet has a handful of
        # distinct styles but millions of cells, so memoize on the style id.
        self._nf_cache: dict = {}
        # memoized header rows + the content-detection verdict built from them
        self._header_rows: dict[str, list] | None = None
        self._detection = None

    def _number_format(self, cell) -> str | None:
        key = getattr(cell, "_style_id", None)
        if key is None:
            return getattr(cell, "number_format", None)
        if key not in self._nf_cache:
            try:
                self._nf_cache[key] = cell.number_format
            except Exception:
                self._nf_cache[key] = None
        return self._nf_cache[key]

    # -- sheets

    @property
    def sheetnames(self) -> list[str]:
        return list(self.wb.sheetnames)

    def resolve(self, aliases: list[str]) -> str | None:
        """Tab-NAME match: the fast hint, tried before content detection."""
        return resolve_sheet(self.wb, aliases)

    def header_rows(self) -> dict[str, list]:
        """{sheet name: header row} for every sheet, read once and memoized.

        One bounded first-row read per sheet off the already-open handle, so
        content detection never costs a second workbook open.
        """
        if self._header_rows is None:
            self._header_rows = {name: self.header_row(name)
                                 for name in self.wb.sheetnames}
        return self._header_rows

    def detection(self, cfg):
        """Content-based sheet detection for this workbook, memoized.

        Both kinds are resolved in one pass, so a combined workbook asking for
        its lead sheet and then its application sheet scores the headers once.
        """
        from . import sheet_detector
        if self._detection is None:
            self._detection = sheet_detector.detect(
                self.sheetnames, self.header_rows(), cfg)
        return self._detection

    def worksheet(self, sheet_name: str):
        return self.wb[sheet_name]

    def header_row(self, sheet_name: str) -> list:
        ws = self.wb[sheet_name]
        for row in ws.iter_rows(min_row=1, max_row=1, values_only=True):
            return list(row)
        return []

    def mapping(self, sheet_name: str, field_defs: list[dict],
                policy: dict | None = None,
                overrides: dict[str, int] | None = None) -> ColumnMapping:
        return map_columns(self.header_row(sheet_name), field_defs, policy,
                           overrides)

    def declared_data_rows(self, sheet_name: str) -> int | None:
        """Data-row count from the sheet's DECLARED dimension, or None.

        Free (no row scan), but only an estimate: Excel writes the dimension
        itself and sometimes inflates it - the reference workbook's 'Format'
        sheet declares 1,048,576 rows. Progress treats it as an estimate and
        the real total replaces it when the pass ends.
        """
        try:
            max_row = self.wb[sheet_name].max_row
        except Exception:
            return None
        if not max_row or max_row < 2:
            return None
        return int(max_row) - 1

    # -- rows

    def iter_records(self, sheet_name: str, mapping: ColumnMapping,
                     capture_formats: bool = True,
                     presplit_indices: dict[str, int] | None = None,
                     key_index: int | None = None) -> Iterator[dict]:
        """Stream {field_id: value} records, one per data row.

        ``presplit_indices`` pulls the Sou / Med / Camp columns in by position
        (the reference workbook's 2nd and 3rd ones are headerless) and attaches
        them as ``__presplit__``. ``key_index`` names the column that decides
        whether a row is real; when None a row counts as data unless every
        mapped cell is empty.

        Each record carries ``__row__`` (1-based sheet row) and, when
        ``capture_formats``, ``__nf__`` = {field_id: number_format}.
        """
        ws = self.wb[sheet_name]
        indices = sorted(mapping.by_index)
        presplit = presplit_indices or None
        rows = ws.iter_rows()
        next(rows, None)  # header

        rownum = 1
        for row in rows:
            rownum += 1
            width = len(row)
            if key_index is not None:
                if key_index >= width or row[key_index].value is None:
                    continue
            elif all(row[i].value is None for i in indices if i < width):
                continue

            rec: dict = {"__row__": rownum}
            nf: dict = {}
            for idx in indices:
                if idx >= width:
                    continue
                cell = row[idx]
                fid = mapping.by_index[idx]
                rec[fid] = cell.value
                if capture_formats:
                    fmt = self._number_format(cell)
                    if fmt and fmt != "General":
                        nf[fid] = fmt
            if presplit:
                rec["__presplit__"] = tuple(
                    row[presplit[p]].value
                    if p in presplit and presplit[p] < width else None
                    for p in PRESPLIT_PARTS)
            if capture_formats:
                rec["__nf__"] = nf
            yield rec

    def close(self) -> None:
        self.wb.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
