"""Shared fixtures: synthetic workbooks that exercise the real I/O path.

No real student data is ever committed or required. The builders below create
small workbooks in pytest's tmp_path containing exactly the shapes the
reference workbook exhibits - headerless pre-split campaign columns, text
mobile numbers with leading zeros, duplicate application emails, combined
Form-Initiated values, application-only rows - so the format-preservation and
edge-case assertions run against genuine .xlsx round trips.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook  # noqa: E402

from app.core.config import load_config  # noqa: E402

LEAD_HEADERS = [
    "Registered Name", "Registered Mobile", "Registered Email", "Program",
    "City", "State", "L1 User Called by", " L1 User Called at",
    "L1 Calling Stage", "L1 Calling Sub Stage", "L3 User Called by",
    " L3 User Called at", "L3 Calling Stage", "L3 Calling Sub Stage",
    "Form Initiated", "Email Verification Status", "Mobile Verification Status",
    "Lead Owner", "User Registration Date", "Primary Registration Campaign",
    None, None,  # headerless Med / Camp, exactly as in the reference
]

APP_HEADERS = [
    "Registered Email", "Form Name", "Registered Name", "Application No",
    "Select Program", "Lead Stage", "Campus", "Payment Status",
    "Priority Claim Source", "User Id",
]

COMBINED_FORM_VALUE = ("UID - APPLICATION - 2026 - 27,\n"
                       "UID - APPLICATION - 2027 - 28")


def lead(name, email, *, mobile="`+91-9000000000", program="BBA",
         form_initiated="NA", email_ver="VERIFIED", mobile_ver="VERIFIED",
         owner="Rahul Sharma (rahul@example.com)",
         reg_date="09/12/2026, 10:13:48 AM",
         sou="SRKU", med="GSN", camp="CAMP-1",
         l1_stage="NA", l3_stage="NA"):
    return [name, mobile, email, program, "PUNE", "MAHARASHTRA",
            "NA", "NA", l1_stage, "NA", "NA", "NA", l3_stage, "NA",
            form_initiated, email_ver, mobile_ver, owner, reg_date,
            sou, med, camp]


def application(email, *, app_no="UID200001", select_program="BBA (Hons.) Finance",
                lead_stage="UNTOUCHED", campus="BENGALURU",
                payment="PAYMENT PENDING", claim=None, user_id=1, name="X"):
    return [email, "FORM", name, app_no, select_program, lead_stage, campus,
            payment, claim, user_id]


def _force_text_cells(ws):
    """Store '='-prefixed strings as TEXT, the way a data export would.

    openpyxl's value setter turns any string starting with '=' into a formula
    cell, and reading such a workbook back with data_only=True yields the
    cached result - None, since nothing ever calculated it. A real lead or
    application export contains data, not formulas, so the fixture must store
    these payloads as text for the formula-injection tests to exercise the
    writer rather than this quirk of the fixture builder.
    """
    for row in ws.iter_rows():
        for cell in row:
            if cell.data_type == "f":
                cell.data_type = "s"


def build_workbook(path, leads, applications, *, lead_sheet="Lead data dump",
                   app_sheet="Application Data Dump", number_formats=None):
    """Write a two-sheet workbook.

    ``number_formats`` maps a cell to a format; prefix the coordinate with
    "app:" to target the application sheet (e.g. {"B2": "@", "app:D2": "@"}).
    """
    wb = Workbook()
    ws = wb.active
    ws.title = lead_sheet
    ws.append(LEAD_HEADERS)
    for row in leads:
        ws.append(row)

    ws2 = wb.create_sheet(app_sheet)
    ws2.append(APP_HEADERS)
    for row in applications:
        ws2.append(row)

    _force_text_cells(ws)
    _force_text_cells(ws2)

    for coord, fmt in (number_formats or {}).items():
        if coord.startswith("app:"):
            ws2[coord[4:]].number_format = fmt
        else:
            ws[coord].number_format = fmt
    wb.save(path)
    wb.close()
    return str(path)


# API fixtures (api_settings / job_store / client / clean_client) live in
# conftest_api.py; re-exported here so every test module can request them.
from conftest_api import (  # noqa: E402,F401
    api_settings, clean_client, client, job_store, make_client,
)


@pytest.fixture
def cfg():
    """A fresh reference_exact config (the default)."""
    return load_config()


@pytest.fixture
def clean_cfg():
    c = load_config()
    c.set_mode("clean")
    return c


@pytest.fixture
def simple_book(tmp_path):
    """One matched lead, one unmatched lead - the minimum viable workbook."""
    return build_workbook(
        tmp_path / "simple.xlsx",
        [lead("ALPHA", "a@x.com", form_initiated="UID - APPLICATION - 2027 - 28"),
         lead("BETA", "b@x.com")],
        [application("a@x.com")])


@pytest.fixture
def edge_book(tmp_path):
    """Every edge case the refinement brief calls out, in one workbook.

    row 2  matched, text mobile + text application id with leading zeros
    row 3  unmatched, Form Initiated is NOT "NA" -> AH gets #N/A in Excel
    row 4  matched but the application's Select Program / Campus are EMPTY
    row 5  combined Form-Initiated value (W010)
    row 6  duplicate application email (W003)
    row 7  same lead email as row 6 (W002)
    row 8  no email at all (W001)
    plus   an application row no lead matches (W009)
    """
    leads = [
        lead("ALPHA", "a@x.com", mobile="007890123456",
             form_initiated="UID - APPLICATION - 2027 - 28"),
        lead("BETA", "b@x.com", form_initiated="KU APPLICATION FORM 2026"),
        lead("GAMMA", "c@x.com", form_initiated="UID - APPLICATION - 2027 - 28"),
        lead("DELTA", "d@x.com", form_initiated=COMBINED_FORM_VALUE),
        lead("EPS", "dup@x.com"),
        lead("ZETA", "dup@x.com"),
        lead("ETA", None),
    ]
    apps = [
        application("a@x.com", app_no="0012345", select_program="BBA (Hons.) Finance"),
        application("c@x.com", app_no="UID3", select_program=None, campus=None,
                    lead_stage="APPL DIRECTLY", payment="PAYMENT APPROVED"),
        application("d@x.com", app_no="UID4"),
        application("dup@x.com", app_no="UID5A", user_id=5),
        application("dup@x.com", app_no="UID5B", user_id=6),
        application("orphan@x.com", app_no="UID9", user_id=9),
    ]
    return build_workbook(tmp_path / "edge.xlsx", leads, apps,
                          number_formats={"B2": "@", "app:D2": "@"})
