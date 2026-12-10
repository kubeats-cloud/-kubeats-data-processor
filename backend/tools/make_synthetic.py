#!/usr/bin/env python3
"""Generate a synthetic lead + application workbook for benchmarking.

    cd backend
    python tools/make_synthetic.py --leads 100000 --apps 50000 --out bench.xlsx
    python tools/make_synthetic.py --leads 100000 --apps 50000 --split --out ./bench

**No real student data, ever.** Every name, email and mobile number below is
composed from a row index (``LEAD 000042`` / ``lead000042@example.invalid`` /
``0900000042``). ``example.invalid`` is reserved by RFC 2606 and can never be
a real mailbox, and the generated files are ignored by ``.gitignore`` like any
other spreadsheet.

The header row is derived from ``config/input_columns.json`` - the first alias
of each field - so the file exercises the real alias mapper rather than a
hard-coded layout. It also reproduces the shapes the reference workbook
actually has, because those are what the engine spends its time on:

  * two **headerless** campaign columns right of ``Primary Registration
    Campaign``, so the positional pre-split path runs (open decision OD-03);
  * text-formatted mobile numbers with a leading zero, so the number-format
    preservation path runs (BR-11);
  * ~50% of leads matched to an application, duplicate lead emails, duplicate
    application emails, rows with no email, and applications with no lead - so
    W001/W002/W003/W009 all fire at volume;
  * a sprinkling of combined ``Form Initiated`` values (W010).

Writing is streamed through openpyxl's write-only workbook, so generating
100k rows costs a few seconds and flat memory.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook                    # noqa: E402
from openpyxl.cell import WriteOnlyCell          # noqa: E402

from app.core.config import load_config          # noqa: E402

LEAD_SHEET = "Lead data dump"
APP_SHEET = "Application Data Dump"

#: cycled so the distributions look like the reference's rather than uniform
EMAIL_VERIFICATION = ["VERIFIED", "NOT VERIFIED", "NOT VERIFIED", "VERIFIED"]
MOBILE_VERIFICATION = ["VERIFIED", "NOT VERIFIED", "VERIFIED", "NOT VERIFIED"]
PROGRAMS = ["BBA", "B.TECH CSE", "BCA", "B.COM (HONS.)", "MBA"]
SELECT_PROGRAMS = ["BBA (Hons.) Finance", "B.Tech Computer Science",
                   "BCA Data Science", "", "MBA Marketing"]
CAMPUSES = ["BENGALURU", "PUNE", "", "AHMEDABAD"]
LEAD_STAGES = ["UNTOUCHED", "APPL DIRECTLY", "FOLLOW UP", "INTERESTED"]
PAYMENTS = ["PAYMENT PENDING", "PAYMENT APPROVED", "PAYMENT PENDING", ""]
CITIES = ["PUNE", "BENGALURU", "AHMEDABAD", "INDORE", "JAIPUR"]
STATES = ["MAHARASHTRA", "KARNATAKA", "GUJARAT", "MADHYA PRADESH", "RAJASTHAN"]
SOURCES = ["SRKU", "HARD COPY", "GOOGLE", "META", "REFERRAL"]
MEDIUMS = ["GSN", "CPC", "ORGANIC", "WALK-IN"]
FORM_VALUES = ["NA", "UID - APPLICATION - 2027 - 28", "KU APPLICATION FORM 2026"]
COMBINED_FORM = ("UID - APPLICATION - 2026 - 27,\n"
                 "UID - APPLICATION - 2027 - 28")

#: every Nth lead row gets the quirk named
DUPLICATE_EMAIL_EVERY = 10     # -> W002
NO_EMAIL_EVERY = 500           # -> W001 (high severity: forces review_required)
COMBINED_FORM_EVERY = 2000     # -> W010
ORPHAN_APP_EVERY = 25          # -> W009
#: Prime, and deliberately NOT a multiple of ORPHAN_APP_EVERY: the orphan
#: branch is tested first, so a stride sharing a factor with 25 would be
#: shadowed on every hit and W003 would never fire at all.
DUPLICATE_APP_EVERY = 97       # -> W003

#: The two pre-split campaign columns are HEADERLESS in the reference export.
#: Written as "" rather than None because openpyxl's write-only writer emits
#: no cell for a None, which truncates the header row - and the positional
#: pre-split is bounded by len(headers), so the trio would silently stop
#: resolving and the benchmark would measure a run with no Med/Camp work in
#: it. An "" cell reads back as None, which is exactly the reference's shape.
HEADERLESS = ""


def _first_aliases(cfg, side: str) -> list[str]:
    return [field["aliases"][0] for field in cfg.input[side]["fields"]]


def lead_headers(cfg) -> list:
    """The lead header row, with the two headerless pre-split columns.

    ``Primary Registration Campaign`` is the anchor; the reference's export
    puts Medium and Campaign immediately right of it with NO headers at all,
    which is what ``campaign.positional_presplit`` reads by position. See
    :data:`HEADERLESS` for why they are "" and not None.
    """
    headers: list = list(_first_aliases(cfg, "leads"))
    return headers + [HEADERLESS, HEADERLESS]


def app_headers(cfg) -> list:
    return list(_first_aliases(cfg, "applications"))


def _email(index: int) -> str:
    return f"lead{index:06d}@example.invalid"


def _lead_row(index: int, matched: bool) -> list:
    """One synthetic lead. ``index`` drives every value - nothing random."""
    if index % NO_EMAIL_EVERY == 0:
        email = None
    elif index % DUPLICATE_EMAIL_EVERY == 0:
        email = _email(index - 1)          # repeat the previous row's email
    else:
        email = _email(index)

    form = (COMBINED_FORM if index % COMBINED_FORM_EVERY == 0
            else FORM_VALUES[index % len(FORM_VALUES)])
    return [
        f"LEAD {index:06d}",
        f"0{900000000 + index}",           # text mobile, leading zero (BR-11)
        email,
        PROGRAMS[index % len(PROGRAMS)],
        CITIES[index % len(CITIES)],
        STATES[index % len(STATES)],
        "NA", "NA",
        LEAD_STAGES[index % len(LEAD_STAGES)], "NA",
        "NA", "NA", "NA", "NA",
        form,
        EMAIL_VERIFICATION[index % len(EMAIL_VERIFICATION)],
        MOBILE_VERIFICATION[index % len(MOBILE_VERIFICATION)],
        f"Counsellor {index % 40:02d} (counsellor{index % 40:02d}@example.invalid)",
        f"{(index % 28) + 1:02d}/12/2026, 10:13:48 AM",
        SOURCES[index % len(SOURCES)],
        MEDIUMS[index % len(MEDIUMS)],     # headerless Med
        f"CAMP-{index % 120:03d}",         # headerless Camp
    ]


def _app_row(index: int, lead_total: int) -> list:
    """One synthetic application, mostly pointing at an existing lead email."""
    if index % ORPHAN_APP_EVERY == 0:
        email = f"orphan{index:06d}@example.invalid"   # no lead -> W009
    elif index % DUPLICATE_APP_EVERY == 0:
        email = _email(max(1, (index * 2) - 2))        # second app -> W003
    else:
        email = _email(min(lead_total, index * 2))     # ~half the leads match

    return [
        email,
        "FORM",
        f"LEAD {index:06d}",
        f"0{1200000 + index}",             # text application id, leading zero
        SELECT_PROGRAMS[index % len(SELECT_PROGRAMS)],
        LEAD_STAGES[index % len(LEAD_STAGES)],
        CAMPUSES[index % len(CAMPUSES)],
        PAYMENTS[index % len(PAYMENTS)],
        f"CLAIM-{index % 7}" if index % 3 == 0 else None,
        index,
    ]


def _append_text(ws, row: list, text_columns: tuple[int, ...]) -> None:
    """Append a row, forcing the given 0-based columns to the text format.

    A bare string of digits is stored as text by openpyxl but Excel would
    display it right-aligned and some importers coerce it; the reference
    export marks these cells '@', and so does the engine's own writer.
    """
    cells = []
    for i, value in enumerate(row):
        cell = WriteOnlyCell(ws, value=value)
        if i in text_columns and value is not None:
            cell.number_format = "@"
        cells.append(cell)
    ws.append(cells)


def write_leads(ws, cfg, count: int) -> None:
    ws.append(lead_headers(cfg))
    for index in range(1, count + 1):
        _append_text(ws, _lead_row(index, index % 2 == 0), text_columns=(1,))


def write_apps(ws, cfg, count: int, lead_total: int) -> None:
    ws.append(app_headers(cfg))
    for index in range(1, count + 1):
        _append_text(ws, _app_row(index, lead_total), text_columns=(3,))


def build_combined(path: str, cfg, leads: int, apps: int) -> str:
    wb = Workbook(write_only=True)
    try:
        write_leads(wb.create_sheet(LEAD_SHEET), cfg, leads)
        write_apps(wb.create_sheet(APP_SHEET), cfg, apps, leads)
        wb.save(path)
    finally:
        wb.close()
    return path


def build_split(directory: str, cfg, leads: int, apps: int) -> tuple[str, str]:
    """Mode 1: a leads-only workbook and an applications-only workbook."""
    os.makedirs(directory, exist_ok=True)
    leads_path = os.path.join(directory, "synthetic_leads.xlsx")
    apps_path = os.path.join(directory, "synthetic_applications.xlsx")

    wb = Workbook(write_only=True)
    try:
        write_leads(wb.create_sheet(LEAD_SHEET), cfg, leads)
        wb.save(leads_path)
    finally:
        wb.close()

    wb = Workbook(write_only=True)
    try:
        write_apps(wb.create_sheet(APP_SHEET), cfg, apps, leads)
        wb.save(apps_path)
    finally:
        wb.close()
    return leads_path, apps_path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate a synthetic benchmark workbook (no real PII)")
    parser.add_argument("--leads", type=int, default=100_000)
    parser.add_argument("--apps", type=int, default=50_000)
    parser.add_argument("--out", default="synthetic_bench.xlsx",
                        help="output .xlsx, or output DIRECTORY with --split")
    parser.add_argument("--split", action="store_true",
                        help="write two separate workbooks (mode 'two')")
    args = parser.parse_args(argv)

    cfg = load_config()
    started = time.perf_counter()
    if args.split:
        written = list(build_split(args.out, cfg, args.leads, args.apps))
    else:
        parent = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(parent, exist_ok=True)
        written = [build_combined(args.out, cfg, args.leads, args.apps)]
    elapsed = time.perf_counter() - started

    print(f"generated {args.leads:,} leads / {args.apps:,} applications "
          f"in {elapsed:.1f}s")
    for path in written:
        print(f"  {path}  {os.path.getsize(path) / (1024 * 1024):.1f} MB")
    print("synthetic data only - no real names, emails or mobile numbers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
