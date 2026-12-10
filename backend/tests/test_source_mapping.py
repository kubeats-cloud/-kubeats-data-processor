"""The one shared Source mapping: BR-02 shape detection + BR-03 selection.

The reference lead dump delivered the campaign PRE-SPLIT into three physical
columns (Source in 'Primary Registration Campaign', Medium and Campaign in the
two HEADERLESS columns to its right); 0 of its 69,566 values contain a slash.
Real CRM exports instead deliver ONE combined column, "Google / CPC /
Admission2027", with no separate Medium / Campaign columns. ``map_source``
auto-detects which it is looking at, so the combined string is split instead of
landing whole in the final Source column.
"""
import os
import sys

import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config
from app.engines.excel_reader import WorkbookSession, resolve_presplit_indices
from app.rules import source_rule
from app.rules.helpers import clean_value
from app.services import pipeline

from conftest import APP_HEADERS, LEAD_HEADERS, application, build_workbook, lead

REF = load_config()
CLEAN = load_config()
CLEAN.set_mode("clean")
MISS = REF.rules.missing_markers
BOTH = [("reference_exact", REF), ("clean", CLEAN)]

# Master column positions (0-based) of the Source quartet
Z, AA, AB, AD = 25, 26, 27, 29


def _map(campaign, claim=None, cfg=REF, presplit=None):
    """Run the shared mapping over one synthetic lead record."""
    record = {"primary_registration_campaign": campaign}
    if presplit is not None:
        record["__presplit__"] = presplit
    return source_rule.map_source(record, claim, cfg.rules.rule("campaign"),
                                  cfg.rules.rule("source"), MISS)


# --------------------------------------------------- the sign-off example table

EXAMPLES = [
    ("School Visit", "Google / CPC / Admission2027",          "School Visit"),
    ("Referral",     "Hard Copy / Seminar / Campaign01",      "Referral"),
    (None,           "Google / CPC / Admission2027",          "Google"),
    (None,           "Meta / Paid Social / Campaign02",       "Meta"),
    (None,           "Hard Copy / School Visit / Campaign03", "School Visit"),
    (None,           "HARD COPY / Education Fair / Camp04",   "Education Fair"),
    (None,           "SRKU / GSN / BrandCampaign",            "SRKU"),
    (None,           "SRKU",                                  "SRKU"),
    (0,              "Google / CPC / Campaign05",             "Google"),
    (None,           "Hard Copy / Walk-In / Campaign06",      "Walk-In"),
]


@pytest.mark.parametrize("mode,cfg", BOTH)
@pytest.mark.parametrize("claim,campaign,expected", EXAMPLES)
def test_source_mapping_example_table(mode, cfg, claim, campaign, expected):
    assert _map(campaign, claim, cfg).final == expected


@pytest.mark.parametrize("claim,campaign,expected", EXAMPLES)
def test_the_final_source_is_never_the_whole_combined_string(claim, campaign,
                                                             expected):
    final = _map(campaign, claim).final
    assert "/" not in str(final)
    assert str(final) != campaign or "/" not in campaign


# ------------------------------------------------- auto-detected combined input


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_combined_column_is_split_into_three_parts(mode, cfg):
    sm = _map("Google / CPC / Admission2027", cfg=cfg)
    assert (sm.source, sm.medium, sm.campaign) == ("Google", "CPC",
                                                   "Admission2027")


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_combined_column_wins_over_adjacent_columns(mode, cfg):
    """A slash means the single column holds everything; neighbours are junk.

    This is the client-reported bug: the reader hands over whatever sits in
    the two columns to the right of the campaign column, and the old rule
    accepted them, so the entire combined string became the Source.
    """
    sm = _map("Google / CPC / Admission2027", cfg=cfg,
              presplit=("Google / CPC / Admission2027", "Ahmedabad", "Gujarat"))
    assert (sm.source, sm.medium, sm.campaign) == ("Google", "CPC",
                                                   "Admission2027")
    assert sm.final == "Google"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_hard_copy_combined_column_takes_the_medium_not_the_neighbour(mode, cfg):
    sm = _map("Hard Copy / School Visit / Campaign03", cfg=cfg,
              presplit=("Hard Copy / School Visit / Campaign03", "404949", "NO"))
    assert sm.final == "School Visit"


# ------------------------------------------------ auto-detected pre-split input


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_no_slash_uses_genuine_presplit_columns(mode, cfg):
    sm = _map("HARD COPY", cfg=cfg,
              presplit=("HARD COPY", "DEEPTIS INSTITUTE", "LUDHIANA"))
    assert (sm.source, sm.medium, sm.campaign) == ("HARD COPY",
                                                   "DEEPTIS INSTITUTE",
                                                   "LUDHIANA")
    assert sm.final == "DEEPTIS INSTITUTE"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_no_slash_and_no_presplit_columns_is_source_only(mode, cfg):
    sm = _map("SRKU", cfg=cfg)
    assert (sm.source, sm.medium, sm.campaign) == ("SRKU", None, None)
    assert sm.final == "SRKU"


# --------------------------------------------------------- BR-03 edge behaviour


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_capitalization_of_the_selected_value_is_preserved(mode, cfg):
    assert _map("gOOgle / cPc / x", cfg=cfg).final == "gOOgle"
    assert _map("HARD COPY / School VISIT / x", cfg=cfg).final == "School VISIT"
    assert _map("x / y / z", "ScHooL ViSit", cfg=cfg).final == "ScHooL ViSit"


@pytest.mark.parametrize("mode,cfg", BOTH)
@pytest.mark.parametrize("claim", [None, "", "   ", 0, "0", 0.0, float("nan")])
def test_invalid_priority_claims_fall_through_to_the_campaign(mode, cfg, claim):
    assert _map("Google / CPC / Campaign05", claim, cfg).final == "Google"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_priority_claim_containing_a_slash_is_never_split(mode, cfg):
    # 'S/BLORE' is a real reference Priority Claim Source value
    assert _map("Google / CPC / x", "S/BLORE", cfg).final == "S/BLORE"


def test_hard_copy_without_a_medium_is_blank_and_warns_in_clean_mode():
    sm = _map("Hard Copy", cfg=CLEAN)
    assert sm.final is None and sm.warning == "W004"


def test_hard_copy_without_a_medium_is_blank_in_reference_mode():
    # reference parity: AD is blank, and the reference raises no warning
    sm = _map("Hard Copy", cfg=REF)
    assert (sm.final is None or sm.final == "") and sm.warning is None


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_only_hard_copy_ever_promotes_the_medium(mode, cfg):
    sm = _map("Meta / Paid Social / Campaign02", cfg=cfg)
    assert sm.final == "Meta" and sm.medium == "Paid Social"


# ------------------------------------------------------------ clean_value()


@pytest.mark.parametrize("value", [None, "", "   ", "\t\n", 0, 0.0, "0", " 0 ",
                                   float("nan")])
def test_clean_value_rejects_every_placeholder(value):
    assert clean_value(value) is None


@pytest.mark.parametrize("value,expected", [
    ("School Visit", "School Visit"), ("  Referral  ", "Referral"),
    ("0.5", "0.5"), (5, "5"), ("HARD COPY", "HARD COPY"),
])
def test_clean_value_keeps_real_values_verbatim(value, expected):
    assert clean_value(value) == expected


# --------------------------------------------------- end to end, real file shape


def _real_export_book(path, campaign_value):
    """A lead sheet shaped like a real export: ONE combined campaign column.

    No headerless trailing columns - the campaign column is followed by the
    named 'User Id' / 'Merged Lead' columns the live CRM emits.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(list(LEAD_HEADERS[:20]) + ["User Id", "Merged Lead"])
    ws.append(lead("A", "a@x.com", sou=campaign_value, med=404949, camp="NO"))
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    wb.save(path)
    wb.close()
    return str(path)


def test_a_real_combined_export_has_no_presplit_trio(tmp_path):
    """Named trailing columns are not a pre-split trio, whatever their offset."""
    book = _real_export_book(tmp_path / "real.xlsx", "Google / CPC / Admission2027")
    cfg = load_config()
    session = WorkbookSession(book)
    try:
        mapping = session.mapping("Lead data dump", cfg.input["leads"]["fields"],
                                  cfg.column_mapping)
        indices = resolve_presplit_indices(
            mapping, cfg.input["leads"]["optional_split_fields"],
            cfg.rules.rule("campaign"))
    finally:
        session.close()
    assert indices is None


def _master_row(book, tmp_path, cfg=None):
    result = pipeline.process_combined(book, str(tmp_path / "out"),
                                       cfg or load_config())
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    try:
        return list(next(wb["Raw data processing sheet"].iter_rows(
            min_row=2, max_row=2, values_only=True)))
    finally:
        wb.close()


def test_combined_column_upload_splits_end_to_end(tmp_path):
    row = _master_row(
        _real_export_book(tmp_path / "real.xlsx", "Google / CPC / Admission2027"),
        tmp_path)
    assert (row[Z], row[AA], row[AB]) == ("Google", "CPC", "Admission2027")
    assert row[AD] == "Google"


def test_combined_hard_copy_upload_promotes_the_medium_end_to_end(tmp_path):
    row = _master_row(
        _real_export_book(tmp_path / "hc.xlsx", "Hard Copy / School Visit / C3"),
        tmp_path)
    assert (row[Z], row[AA], row[AB]) == ("Hard Copy", "School Visit", "C3")
    assert row[AD] == "School Visit"


def test_presplit_reference_shape_still_wins_end_to_end(tmp_path):
    """The reference layout (headerless trailing columns) is untouched."""
    book = build_workbook(
        tmp_path / "ref.xlsx",
        [lead("A", "a@x.com", sou="HARD COPY", med="DEEPTIS INSTITUTE",
              camp="LUDHIANA")],
        [application("a@x.com")])
    row = _master_row(book, tmp_path)
    assert (row[Z], row[AA], row[AB]) == ("HARD COPY", "DEEPTIS INSTITUTE",
                                          "LUDHIANA")
    assert row[AD] == "DEEPTIS INSTITUTE"


def test_crm_upload_source_equals_the_master_source(tmp_path):
    """Column 14 of the Upload is the same shared mapping, never the raw string."""
    book = _real_export_book(tmp_path / "crm.xlsx", "Meta / Paid Social / C2")
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    master_source = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))[AD]
    wb.close()
    wb = load_workbook(result["outputs"]["upload"], read_only=True)
    upload_row = list(next(wb[wb.sheetnames[0]].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert upload_row[13] == master_source == "Meta"
