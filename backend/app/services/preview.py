"""Server-side paginated preview of a generated workbook.

Never materialises the whole sheet. The file is reopened read-only and
streamed; rows are counted and either skipped or collected, and the scan stops
as soon as the requested page is full (unless a total is needed).

Three read shapes:
  * no filter      - ``iter_rows(min_row, max_row)`` jumps straight to the
    page, so cost is O(page_size) regardless of file size, and the total row
    count comes from the job's recorded counts rather than a scan.
  * search         - a streaming scan with early exit once the page is filled;
    ``total`` is then reported as "at least this many" via ``total_is_exact``.
  * warnings only  - same, filtered by the output-row ordinals the engine
    recorded during processing (``Job.warned_output_rows``).
"""
from __future__ import annotations

from openpyxl import load_workbook

MAX_SEARCH_SCAN_ROWS = 200_000


def _matches(values: list, needle: str) -> bool:
    for value in values:
        if value is None:
            continue
        if needle in str(value).casefold():
            return True
    return False


def read_page(path: str, sheet: str, *, page: int = 1, page_size: int = 50,
              search: str | None = None,
              warnings_only: bool = False,
              warned_rows: set[int] | None = None,
              known_total: int | None = None) -> dict:
    """Return one page of a generated sheet.

    ``warned_rows`` holds 1-based DATA row ordinals (row 1 = first data row,
    i.e. sheet row 2), matching what the engine records while streaming.
    """
    page = max(1, int(page))
    page_size = max(1, int(page_size))
    offset = (page - 1) * page_size
    needle = search.casefold().strip() if search and search.strip() else None
    filtered = bool(needle) or warnings_only
    warned = warned_rows or set()

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in wb.sheetnames:
            return {"headers": [], "rows": [], "page": page, "page_size": page_size,
                    "total": 0, "total_is_exact": True, "total_pages": 0,
                    "returned": 0, "filtered": filtered,
                    "error": f"sheet {sheet!r} not found"}
        ws = wb[sheet]
        header_iter = ws.iter_rows(min_row=1, max_row=1, values_only=True)
        headers = [h for h in (next(header_iter, ()) or ())]

        if not filtered:
            rows, total, exact = _read_unfiltered(ws, offset, page_size, known_total)
        else:
            rows, total, exact = _read_filtered(
                ws, offset, page_size, needle, warnings_only, warned)
    finally:
        wb.close()

    total_pages = (total + page_size - 1) // page_size if total else 0
    return {"headers": headers, "rows": rows, "page": page, "page_size": page_size,
            "total": total, "total_is_exact": exact, "total_pages": total_pages,
            "returned": len(rows), "filtered": filtered}


def _read_unfiltered(ws, offset: int, page_size: int, known_total: int | None):
    """Jump straight to the page; O(page_size) rather than O(file)."""
    first = offset + 2           # +1 for the header row, +1 for 1-based rows
    last = first + page_size - 1
    rows = []
    for ordinal, values in enumerate(
            ws.iter_rows(min_row=first, max_row=last, values_only=True),
            start=offset + 1):
        if values is None or all(v is None for v in values):
            continue
        rows.append({"row": ordinal, "values": list(values)})

    if known_total is not None:
        return rows, int(known_total), True
    # fall back to the declared dimension; it is an estimate (Excel inflates it)
    declared = (ws.max_row or 1) - 1
    return rows, max(declared, offset + len(rows)), False


def _read_filtered(ws, offset: int, page_size: int, needle: str | None,
                   warnings_only: bool, warned: set[int]):
    """Streaming scan with early exit once the page is complete."""
    rows = []
    matched = 0
    scanned = 0
    truncated = False

    for ordinal, values in enumerate(ws.iter_rows(min_row=2, values_only=True),
                                     start=1):
        if values is None or all(v is None for v in values):
            continue
        scanned += 1
        if scanned > MAX_SEARCH_SCAN_ROWS:
            truncated = True
            break
        if warnings_only and ordinal not in warned:
            continue
        values_list = list(values)
        if needle and not _matches(values_list, needle):
            continue
        matched += 1
        if matched > offset and len(rows) < page_size:
            rows.append({"row": ordinal, "values": values_list})
        elif len(rows) >= page_size and matched > offset + page_size:
            # we have the page AND know there is at least one more match
            return rows, matched, False
    return rows, matched, not truncated
