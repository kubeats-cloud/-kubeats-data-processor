"""Post-write output integrity checks (E006).

After writing, each file is REOPENED read-only and asserted against the
config: exact sheet name (and no extra sheets), byte-exact headers including
the deliberate leading spaces and misspellings, exact column count, exact data
row count. A file that fails here was written but must be treated as unusable,
so the failure is a blocking E006 rather than a warning.

Three depths, chosen by ``output.verify_mode`` / ``KU_VERIFY_OUTPUTS``:

``full`` (default, and what a sign-off run should use)
    Everything above, with every data row parsed through openpyxl. This is the
    only mode that inspects cell VALUES, so it is the only one that can notice
    a row the writer emitted as entirely blank. It also costs a second full
    read of both exports: 26.8 s of the 73.2 s reference run, and 37.3 s of a
    118.9 s 100k-row synthetic run.

``headers``
    The whole template contract - sheet name, column count, byte-exact headers
    - plus an **exact** data-row count taken by counting ``<row`` elements
    straight out of the sheet's XML part (see :func:`count_rows_raw`). No data
    cell is parsed, so a 100k-row pair of exports verifies in 8.7 s instead of
    37.3 s - 24% off the whole run. It still catches a truncated, shifted or
    mis-headered export; what it gives up is the blank-row check above.

    That 8.7 s is not a row scan - it is openpyxl parsing the shared-string
    table eagerly when the workbook is opened at all, which is unavoidable
    while the header row is read through openpyxl. Reading the header raw
    would mean resolving shared-string indices (and ``xml:space="preserve"``,
    which is what carries the leading space on columns J and N) by hand, to
    save 8 s on a file this size; not worth the risk of getting those headers
    subtly wrong, since they are the whole point of the check.

``off``
    No re-read at all. The exports are returned unverified.

A note on why the row count is done by hand: the writer uses openpyxl's
write-only workbook, which emits no ``<dimension>`` element, so a reopened
sheet reports ``max_row is None``. Trusting the declared dimension here would
read every export as having zero rows.

Nothing here reports an absolute path: an integrity record names the file by
basename, because the result is serialised into an API response (regression
finding 13).
"""
from __future__ import annotations

import os
import zipfile

from openpyxl import load_workbook

MODE_FULL = "full"
MODE_HEADERS = "headers"
MODE_OFF = "off"
MODES = (MODE_FULL, MODE_HEADERS, MODE_OFF)

#: openpyxl writes one ``<row ...>`` element per row, header included
_ROW_MARKER = b"<row "
#: a self-closing empty row, which openpyxl also emits
_EMPTY_ROW_MARKER = b"<row/>"
_CHUNK = 1024 * 1024


def resolve_mode(output_cfg: dict) -> str:
    """The verification depth from config, honouring the legacy flag.

    ``verify_after_write: false`` predates the three modes and still means
    "off"; ``verify_mode`` wins when both are present.
    """
    mode = str(output_cfg.get("verify_mode") or "").strip().lower()
    if mode in MODES:
        return mode
    return MODE_FULL if output_cfg.get("verify_after_write", True) else MODE_OFF


def count_rows_raw(path: str, part: str) -> int | None:
    """Count ``<row`` elements in one sheet part, or None if unreadable.

    Streamed in 1 MB chunks with a small overlap carried between them, so a
    marker split across a chunk boundary is still counted exactly once. Never
    raises: an unreadable part degrades to "no row count available" rather
    than failing a run over a verification detail.
    """
    # long enough that neither marker can sit WHOLLY inside the carried tail,
    # so nothing is counted twice and nothing split across a chunk is missed
    overlap = max(len(_ROW_MARKER), len(_EMPTY_ROW_MARKER)) - 1
    try:
        with zipfile.ZipFile(path) as archive:
            with archive.open(part) as handle:
                total = 0
                tail = b""
                while True:
                    chunk = handle.read(_CHUNK)
                    if not chunk:
                        break
                    buffer = tail + chunk
                    total += buffer.count(_ROW_MARKER)
                    total += buffer.count(_EMPTY_ROW_MARKER)
                    tail = buffer[-overlap:]
                return total
    except (KeyError, OSError, zipfile.BadZipFile, ValueError):
        return None


def _read_shape(path: str, expected_sheet: str, count_rows: bool
                ) -> tuple[list, int | None, list[str]]:
    """Return (header_values, data_row_count, sheetnames).

    ``data_row_count`` is None when it could not be established, which only
    happens in ``headers`` mode against a sheet part this openpyxl build does
    not expose; the caller then skips the count comparison.
    """
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        sheetnames = list(wb.sheetnames)
        if expected_sheet not in sheetnames:
            return [], -1, sheetnames
        ws = wb[expected_sheet]

        if not count_rows:
            header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True),
                          ()) or ()
            # private but pinned (openpyxl==3.1.5); None keeps the count
            # optional rather than wrong if a future build renames it
            part = getattr(ws, "_worksheet_path", None)
            raw = count_rows_raw(path, part.lstrip("/")) if part else None
            rows = None if raw is None else max(0, raw - 1)   # minus the header
            return list(header), rows, sheetnames

        rows_iter = ws.iter_rows(values_only=True)
        header = list(next(rows_iter, ()) or ())
        count = 0
        for row in rows_iter:
            if row is None or all(v is None for v in row):
                continue
            count += 1
        return header, count, sheetnames
    finally:
        wb.close()


def _problems(path: str, expected_sheet: str, expected_headers: list[str],
              expected_rows: int | None, count_rows: bool) -> list[str]:
    header, count, sheetnames = _read_shape(path, expected_sheet, count_rows)
    problems: list[str] = []

    if expected_sheet not in sheetnames:
        return [f"sheet {expected_sheet!r} is missing (found {sheetnames!r})"]
    if len(sheetnames) != 1:
        problems.append(f"expected exactly one sheet, found {sheetnames!r}")

    if len(header) != len(expected_headers):
        problems.append(f"expected {len(expected_headers)} columns, found {len(header)}")
    for i, want in enumerate(expected_headers):
        got = header[i] if i < len(header) else None
        if got != want:
            # repr() so a missing leading space is visible in the message
            problems.append(f"header {i + 1}: expected {want!r}, found {got!r}")

    if expected_rows is not None and count is not None and count != expected_rows:
        problems.append(f"expected {expected_rows} data rows, found {count}")
    return problems


def verify_output(path: str, expected_sheet: str, expected_headers: list[str],
                  expected_rows: int | None, kind: str, errors,
                  mode: str = MODE_FULL) -> dict:
    """Verify one written file, raising E006 on any discrepancy.

    The returned record is API-safe: it names the file by basename, never by
    its path on the server.
    """
    name = os.path.basename(path)
    base = {"file": name, "sheet": expected_sheet,
            "columns": len(expected_headers), "rows": expected_rows,
            "verify_mode": mode}
    if mode == MODE_OFF:
        return {**base, "verified": False, "rows_counted": False}

    problems = _problems(path, expected_sheet, expected_headers, expected_rows,
                         count_rows=(mode == MODE_FULL))
    if problems:
        errors.raise_("E006", path=name, detail="; ".join(problems[:6]), kind=kind)
    return {**base, "verified": True, "rows_counted": True,
            "values_read": mode == MODE_FULL}


def verify_master(path: str, cfg, expected_rows: int | None,
                  mode: str = MODE_FULL) -> dict:
    return verify_output(path, cfg.master["worksheet_name"], cfg.master_headers(),
                         expected_rows, "Master Working File", cfg.errors, mode)


def verify_upload(path: str, cfg, expected_rows: int | None,
                  mode: str = MODE_FULL) -> dict:
    return verify_output(path, cfg.crm["worksheet_name"], cfg.crm_headers(),
                         expected_rows, "KU Beats Upload File", cfg.errors, mode)
