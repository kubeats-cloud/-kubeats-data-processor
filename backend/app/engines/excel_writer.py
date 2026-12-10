"""Excel writer - streaming, explicit cell types, formula-injection safe.

openpyxl write-only mode, so memory stays flat regardless of row count. Both
output files are produced in ONE pass over the row stream
(``write_master_and_upload``) so the Master rows never have to be held in
memory twice.

BR-11 format preservation:
  * per-cell number formats captured by the reader are re-applied to
    pass-through columns (lead- and application-sourced alike);
  * text stays text - mobile numbers and Application IDs keep their leading
    zeros because a string value is written as a string cell, and a string
    Excel would otherwise coerce to a number additionally gets the text
    format ("@");
  * blanks stay blank - None is written as an empty cell, never as "" or 0;
  * #N/A can be written as a real Excel error cell rather than the text.

Formula-injection safety: openpyxl turns a string starting with "=" into a
formula cell, and Excel also treats a leading + - @ as a formula trigger, so
such values are forced to an explicit text cell.
"""
from __future__ import annotations

from typing import Iterable, Iterator

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell

_FORMULA_TRIGGERS = ("=", "+", "-", "@")
NA_TEXT = "#N/A"


def _numeric_looking(value: str) -> bool:
    """True when Excel would coerce this string to a number on entry.

    These are exactly the values whose leading zeros need protecting.
    """
    text = value.strip()
    if not text:
        return False
    if text.startswith("0") and text.replace(".", "", 1).isdigit():
        return True
    return text.isdigit()


class CellFactory:
    """Builds write-only cells according to the resolved output config."""

    def __init__(self, output_cfg: dict | None = None, na_as_error: bool = False):
        cfg = output_cfg or {}
        self.preserve_formats = cfg.get("preserve_number_formats", True)
        self.text_fields = set(cfg.get("text_preserving_fields", []))
        self.text_format = cfg.get("text_format", "@")
        self.apply_text_format = cfg.get("apply_text_format", "only_if_numeric_looking")
        self.na_as_error = na_as_error

    def _text_format_for(self, field_id: str | None, value) -> str | None:
        if field_id is None or field_id not in self.text_fields:
            return None
        if self.apply_text_format == "never" or not isinstance(value, str):
            return None
        if self.apply_text_format == "always":
            return self.text_format
        return self.text_format if _numeric_looking(value) else None

    def make(self, ws, value, number_format: str | None = None,
             field_id: str | None = None):
        cell = WriteOnlyCell(ws, value=value)

        if isinstance(value, str):
            if value[:1] in _FORMULA_TRIGGERS:
                cell.data_type = "s"  # force text; never a formula
            elif self.na_as_error and value == NA_TEXT:
                cell.data_type = "e"  # real Excel error, as in the reference

        fmt = self._text_format_for(field_id, value)
        if fmt is None and self.preserve_formats:
            fmt = number_format
        if fmt and fmt != "General":
            cell.number_format = fmt
        return cell


# ------------------------------------------------------------------ writers


def write_master(master_rows: Iterable[dict], columns: list[dict], sheet_name: str,
                 path: str, output_cfg: dict | None = None,
                 na_as_error: bool = False) -> int:
    """Write the Master file. Returns the data row count."""
    factory = CellFactory(output_cfg, na_as_error)
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=sheet_name[:31])
    ws.append([c["header"] for c in columns])
    count = 0
    for row in master_rows:
        ws.append(_master_cells(ws, row, columns, factory))
        count += 1
    wb.save(path)
    wb.close()
    return count


def _master_cells(ws, row: dict, columns: list[dict], factory: CellFactory) -> list:
    nf = row.get("__nf__") or {}
    cells = []
    for col in columns:
        fid = col["field_id"]
        cells.append(factory.make(ws, row.get(fid), nf.get(fid), fid))
    return cells


def write_upload(upload_rows: Iterable[Iterable], headers: list[str], sheet_name: str,
                 path: str, output_cfg: dict | None = None,
                 na_as_error: bool = False,
                 field_ids: list[str | None] | None = None) -> int:
    """Write the 14-column CRM upload file. Returns the data row count."""
    factory = CellFactory(output_cfg, na_as_error)
    fids = field_ids or [None] * len(headers)
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=sheet_name[:31])
    ws.append(list(headers))
    count = 0
    for row in upload_rows:
        ws.append([factory.make(ws, v, None, fids[i] if i < len(fids) else None)
                   for i, v in enumerate(row)])
        count += 1
    wb.save(path)
    wb.close()
    return count


def write_master_and_upload(master_rows: Iterator[dict], columns: list[dict],
                            master_sheet: str, master_path: str,
                            crm_converter, crm_sheet: str, upload_path: str,
                            output_cfg: dict | None = None,
                            na_as_error: bool = False) -> dict:
    """Write BOTH output files in a single pass over ``master_rows``.

    The row stream is consumed once; each row is appended to the Master and
    immediately projected onto the CRM layout, so peak memory stays at one
    row rather than two full row lists.
    """
    factory = CellFactory(output_cfg, na_as_error)
    crm_headers = crm_converter.headers()
    crm_fields = crm_converter.field_ids()

    mwb = Workbook(write_only=True)
    mws = mwb.create_sheet(title=master_sheet[:31])
    mws.append([c["header"] for c in columns])

    uwb = Workbook(write_only=True)
    uws = uwb.create_sheet(title=crm_sheet[:31])
    uws.append(list(crm_headers))

    count = 0
    try:
        for row in master_rows:
            mws.append(_master_cells(mws, row, columns, factory))
            uws.append([factory.make(uws, v, None, crm_fields[i])
                        for i, v in enumerate(crm_converter.convert_row(row))])
            count += 1
        mwb.save(master_path)
        uwb.save(upload_path)
    except BaseException:
        # An abort (a cooperative cancel, or any engine error) leaves each
        # sheet's row generator suspended inside its <sheetData> element.
        # Release those BEFORE the archive goes away, or their eventual
        # garbage collection writes the closing tag to a closed stream and
        # Python reports an ignored exception from __del__.
        _abandon_sheet(mws)
        _abandon_sheet(uws)
        raise
    finally:
        mwb.close()
        uwb.close()
    return {"master_rows": count, "upload_rows": count}


def _abandon_sheet(ws) -> None:
    """Discard a half-written write-only sheet while its stream is still open."""
    rows = getattr(ws, "_rows", None)
    if rows is not None:
        try:
            rows.close()          # unwinds the suspended `with xf.element(...)`
        except Exception:
            pass
    writer = getattr(ws, "_writer", None)
    if writer is not None:
        try:
            writer.close()        # closes the sheet's temporary XML stream
        except Exception:
            pass
