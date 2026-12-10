"""The two shipped templates: generate them from config, read them back.

``templates/`` holds the shapes the client signed off on, as real workbooks
rather than as prose:

* ``master_template.xlsx`` - the 36-column Master, sheet
  ``Raw data processing sheet``
* ``ku_beats_upload_template.xlsx`` - the 14-column CRM upload, sheet
  ``Format``

Both are **header-only**: one row, no student data, nothing to redact, safe to
commit (``.gitignore`` blocks ``*.xlsx`` with an explicit exception for this
directory). Both are generated from ``config/master_columns.json`` and
``config/crm_upload_columns.json`` - the config stays the single source of
truth, and the template is its committed artifact. Regenerate after any header
change:

    cd backend && python tools/make_templates.py

Headers are written byte-exactly, which matters: column J is
``' L1 User Called at'`` and column N ``' L3 User Called at'`` - both with a
LEADING SPACE - and the CRM sheet carries the reference's own spellings
(``'Registation date'``, lower-case ``'verification status'``). A template
that silently trimmed those would make the E005 check pass on a Master the
CRM cannot ingest.

:func:`master_expectations` is what the E005 template-match check calls. It
prefers the committed template and falls back to config when the file is
absent (a source checkout before anyone ran the generator), reporting which
one it used so an E005 message can say what the file was compared against.
``tests/test_templates.py`` asserts the two agree, so the fallback can never
quietly change the verdict.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook

#: repo_root/templates
TEMPLATES_DIR = Path(__file__).resolve().parents[3] / "templates"

MASTER_TEMPLATE = "master_template.xlsx"
UPLOAD_TEMPLATE = "ku_beats_upload_template.xlsx"

SOURCE_TEMPLATE = "template"
SOURCE_CONFIG = "config"


def master_template_path() -> Path:
    return TEMPLATES_DIR / MASTER_TEMPLATE


def upload_template_path() -> Path:
    return TEMPLATES_DIR / UPLOAD_TEMPLATE


# ------------------------------------------------------------- generating


def _write_header_only(path: Path, sheet_name: str, headers: list[str]) -> Path:
    """Write a one-row workbook: the headers and nothing else.

    ``ws.append`` is used rather than per-cell assignment because a header
    beginning with ``=`` would otherwise become a formula cell; none of these
    do today, and append keeps it that way if one ever starts with one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    try:
        wb.save(path)
    finally:
        wb.close()
    return path


def build_master_template(cfg, path: Path | None = None) -> Path:
    return _write_header_only(path or master_template_path(),
                              cfg.master["worksheet_name"],
                              cfg.master_headers())


def build_upload_template(cfg, path: Path | None = None) -> Path:
    return _write_header_only(path or upload_template_path(),
                              cfg.crm["worksheet_name"],
                              cfg.crm_headers())


def build_all(cfg, directory: Path | None = None) -> dict[str, Path]:
    """Generate both templates. Returns {logical name: path written}."""
    directory = Path(directory) if directory else TEMPLATES_DIR
    return {
        "master": build_master_template(cfg, directory / MASTER_TEMPLATE),
        "upload": build_upload_template(cfg, directory / UPLOAD_TEMPLATE),
    }


# ---------------------------------------------------------------- reading


def read_headers(path: Path, sheet_name: str | None = None) -> list | None:
    """The first row of a template, or None when it cannot be read.

    Never raises: a missing or corrupt template must degrade to the config
    path, not break a run that has nothing to do with templates.
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception:
        return None
    try:
        if sheet_name is not None and sheet_name not in wb.sheetnames:
            return None
        ws = wb[sheet_name] if sheet_name is not None else wb[wb.sheetnames[0]]
        row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        return list(row) if row else None
    except Exception:
        return None
    finally:
        wb.close()


def master_expectations(cfg) -> tuple[list, str]:
    """(expected 36 headers, where they came from) for the E005 check."""
    headers = read_headers(master_template_path(), cfg.master["worksheet_name"])
    if headers and len(headers) == len(cfg.master["columns"]):
        return headers, SOURCE_TEMPLATE
    return cfg.master_headers(), SOURCE_CONFIG


def upload_expectations(cfg) -> tuple[list, str]:
    """(expected 14 headers, where they came from)."""
    headers = read_headers(upload_template_path(), cfg.crm["worksheet_name"])
    if headers and len(headers) == len(cfg.crm["columns"]):
        return headers, SOURCE_TEMPLATE
    return cfg.crm_headers(), SOURCE_CONFIG


def drift(cfg) -> list[str]:
    """Where a committed template disagrees with config. Empty is correct.

    Called by the test suite and by ``tools/make_templates.py --check``, so a
    stale template is a CI failure rather than a surprise at sign-off.
    """
    problems: list[str] = []
    for label, path, sheet, expected in (
            ("master", master_template_path(), cfg.master["worksheet_name"],
             cfg.master_headers()),
            ("upload", upload_template_path(), cfg.crm["worksheet_name"],
             cfg.crm_headers())):
        if not path.is_file():
            problems.append(f"{label}: {path.name} is missing")
            continue
        found = read_headers(path, sheet)
        if found is None:
            problems.append(
                f"{label}: {path.name} has no sheet {sheet!r} or no header row")
            continue
        if len(found) != len(expected):
            problems.append(f"{label}: {path.name} has {len(found)} columns, "
                            f"config declares {len(expected)}")
        for i, want in enumerate(expected):
            got = found[i] if i < len(found) else None
            if got != want:
                problems.append(f"{label}: column {i + 1} is {got!r}, "
                                f"config declares {want!r}")
    return problems
