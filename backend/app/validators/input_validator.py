"""Blocking input validation (E001-E006).

Every check raises ``ProcessingError`` with a catalog code and a message that
names the offending file, sheet, field and what was actually found - so the
CLI today and the API tomorrow can show the same actionable text.

  E001  workbook cannot be opened as .xlsx
  E002  required student-email column missing
  E003  required sheet missing
  E004  ambiguous column mapping
  E005  template / schema mismatch (Mode 3 Master)
  E006  export failed its post-write verification (raised by output_verifier)
"""
from __future__ import annotations

import os

from ..core.errors import ProcessingError
from ..engines import template_store
from ..engines.excel_reader import WorkbookSession, ColumnMapping

MAX_HEADERS_IN_MESSAGE = 30


def _fmt(values) -> str:
    items = [str(v) for v in values if v is not None and str(v).strip() != ""]
    shown = items[:MAX_HEADERS_IN_MESSAGE]
    text = ", ".join(repr(s) for s in shown)
    if len(items) > len(shown):
        text += f", ... (+{len(items) - len(shown)} more)"
    return text or "(none)"


# ------------------------------------------------------------------- E001


def open_workbook(path: str, cfg, display_name: str | None = None
                  ) -> WorkbookSession:
    """Open a workbook read-only, or raise E001.

    ``display_name`` is the name every diagnostic from this session will use.
    The API passes the client's own filename so an absolute server path never
    reaches a response (regression finding 13); the CLI omits it and keeps the
    full path, which is what an operator on that machine wants to read.
    """
    shown = display_name or path
    if not os.path.isfile(path):
        cfg.errors.raise_("E001", path=shown, detail="file does not exist")
    try:
        return WorkbookSession(path, display_name=display_name)
    except ProcessingError:
        raise
    except Exception as exc:  # openpyxl raises a wide variety here
        cfg.errors.raise_("E001", path=shown,
                          detail=f"{type(exc).__name__}: {exc}".strip()[:200])


# ------------------------------------------------------------------- E003


def resolve_sheet_for(session: WorkbookSession, spec: dict, kind: str, cfg,
                      explicit: str | None = None) -> tuple:
    """Resolve one input sheet. Returns (sheet_name_or_None, how).

    Four ways in, in order of authority:

      ``explicit``       the operator's own pick from the mapping step;
      ``name``           a tab name matching ``sheet_name_aliases`` - the fast
                         hint, and what keeps the reference workbook (which has
                         two application-ish tabs) resolving exactly as before;
      ``content``        the header row matched against the canonical field set,
                         so a tab called "Sheet1" is identified by what is in
                         it rather than what it is called;
      ``single_sheet``   a workbook with exactly one non-empty sheet uses that
                         sheet whatever its name - unless content detection
                         assigned it to the OTHER kind, which is what stops a
                         combined workbook reading applications as leads.

    ``how`` is None only when every route came up empty; that, and nothing
    else, is an E003.
    """
    if explicit:
        return (explicit if explicit in session.sheetnames else None), "explicit"

    name = session.resolve(spec["sheet_name_aliases"])
    if name:
        return name, "name"

    settings = cfg.rules.section("sheet_detection")
    if not settings.get("enabled", True):
        return None, None

    detection = session.detection(cfg)
    name = detection.sheet_for(kind)
    if name:
        return name, "content"

    single = detection.single_non_empty
    if (single and settings.get("single_sheet_fallback", True)
            and not detection.claimed_by_other(kind, single)):
        return single, "single_sheet"
    return None, None


def require_sheet(session: WorkbookSession, spec: dict, kind: str, cfg,
                  explicit: str | None = None) -> str:
    """Resolve a sheet by explicit name, tab name or CONTENT, or raise E003."""
    name, how = resolve_sheet_for(session, spec, kind, cfg, explicit)
    if name:
        return name
    looked_for = ([explicit] if how == "explicit"
                  else list(spec["sheet_name_aliases"]))
    cfg.errors.raise_("E003", path=session.display_name, kind=kind,
                      aliases=_fmt(looked_for), sheets=_fmt(session.sheetnames))


# --------------------------------------------------------------- E002/E004


def validate_mapping(mapping: ColumnMapping, spec: dict, sheet: str, kind: str,
                     cfg) -> ColumnMapping:
    """Check a resolved mapping for ambiguity (E004) and required fields (E002).

    Ambiguity is checked first: a sheet whose headers cannot be resolved
    unambiguously should be reported as such rather than as a missing column.
    """
    policy = cfg.column_mapping
    if mapping.ambiguous and policy.get("on_ambiguous", "error") == "error":
        field, cands = next(iter(mapping.ambiguous.items()))
        detail = ", ".join(
            f"column {c['index'] + 1} {c['header']!r}" for c in cands)
        cfg.errors.raise_("E004", kind=kind, sheet=sheet, field=field,
                          candidates=detail)

    if mapping.invalid_overrides:
        bad = mapping.invalid_overrides[0]
        cfg.errors.raise_(
            "E004", kind=kind, sheet=sheet, field=bad["field"],
            candidates=f"column index {bad['index'] + 1} was requested but the "
                       f"sheet has {bad['columns']} columns")

    alias_by_field = {f["id"]: f["aliases"] for f in spec.get("fields", [])}
    for field_id in spec.get("required", []):
        if field_id in mapping.by_field:
            continue
        cfg.errors.raise_("E002", kind=kind, sheet=sheet, field=field_id,
                          aliases=_fmt(alias_by_field.get(field_id, [field_id])),
                          headers=_fmt(mapping.headers))
    return mapping


# ------------------------------------------------------------------- E005


def validate_master_schema(session: WorkbookSession, sheet: str, cfg) -> None:
    """Mode 3: the existing Master must match the 36-column template exactly.

    Mode 3 reads by column POSITION (the Master has duplicate headers by
    design), so a shifted or trimmed sheet would silently produce a wrong
    upload file. Headers are compared byte-exactly, including the leading
    spaces on ' L1 User Called at' / ' L3 User Called at'.

    The expected headers come from the committed
    ``templates/master_template.xlsx``, falling back to
    ``config/master_columns.json`` when that file is absent. The template is
    generated from the config (``tools/make_templates.py``) and
    ``tests/test_templates.py`` asserts the two agree, so the two sources
    cannot give different verdicts; the E005 message names whichever was used.
    """
    columns = cfg.master["columns"]
    expected, source = template_store.master_expectations(cfg)
    header = session.header_row(sheet)
    problems: list[str] = []

    if len(header) < len(expected):
        problems.append(f"sheet has {len(header)} columns, expected {len(expected)}")
    for col in columns:
        idx = col["pos"] - 1
        want = expected[idx] if idx < len(expected) else col["header"]
        got = header[idx] if idx < len(header) else None
        if got != want:
            problems.append(
                f"column {col['letter']}: expected {want!r}, found {got!r}")
        if len(problems) >= 6:
            break
    if problems:
        problems.append(f"compared against the {source}")
        cfg.errors.raise_("E005", path=session.display_name, kind="Master",
                          expected_count=len(expected), detail="; ".join(problems))
