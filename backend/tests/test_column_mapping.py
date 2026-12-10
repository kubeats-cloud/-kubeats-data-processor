"""Column alias auto-detection (goal 5).

The load-bearing rule: header normalization exists ONLY to identify a column.
It must never reach the data - not the cell values, not the headers written to
an output file.
"""
from openpyxl import Workbook, load_workbook

from app.core.config import load_config
from app.engines.excel_reader import (
    ColumnMapping, WorkbookSession, map_columns, resolve_presplit_indices,
)
from app.services import pipeline

from conftest import APP_HEADERS, LEAD_HEADERS, application, build_workbook, lead

FIELDS = [
    {"id": "registered_email", "aliases": ["Registered Email", "Email", "Email ID"]},
    {"id": "registered_mobile", "aliases": ["Registered Mobile", "Mobile Number", "Mobile"]},
    {"id": "program", "aliases": ["Program"]},
]
POLICY = {"prefer_exact_header_match": True, "alias_priority": True,
          "collapse_internal_whitespace": True}


# ------------------------------------------------------------ normalization


def test_matches_regardless_of_case_and_padding():
    m = map_columns(["  REGISTERED EMAIL  ", "mobile number", "ProGram"],
                    FIELDS, POLICY)
    assert m.by_index == {0: "registered_email", 1: "registered_mobile",
                          2: "program"}


def test_collapses_internal_whitespace():
    m = map_columns(["Registered    Email"], FIELDS, POLICY)
    assert m.by_field["registered_email"] == 0


def test_leading_space_alias_still_resolves():
    """The reference lead dump really ships ' L1 User Called at'."""
    fields = [{"id": "l1_user_called_at",
               "aliases": ["L1 User Called at", " L1 User Called at"]}]
    assert map_columns([" L1 User Called at"], fields, POLICY).by_field == {
        "l1_user_called_at": 0}
    assert map_columns(["L1 User Called at"], fields, POLICY).by_field == {
        "l1_user_called_at": 0}


def test_unmapped_headers_are_reported_not_dropped_silently():
    m = map_columns(["Registered Email", "Mystery Column", None, "   "],
                    FIELDS, POLICY)
    assert [h["header"] for h in m.unmapped_headers] == ["Mystery Column"]


# -------------------------------------------------------------- resolution


def test_exact_header_match_beats_a_normalized_one():
    m = map_columns(["registered email", "Registered Email"], FIELDS, POLICY)
    assert m.by_field["registered_email"] == 1
    assert m.resolved["registered_email"]["match"] == "exact"
    assert not m.ambiguous


def test_alias_priority_breaks_a_tie():
    """'Registered Mobile' is alias rank 0, so it wins over 'Mobile'."""
    m = map_columns(["Mobile", "Registered Mobile"], FIELDS, POLICY)
    assert m.by_field["registered_mobile"] == 1
    assert not m.ambiguous


def test_alias_priority_is_respected_across_three_candidates():
    m = map_columns(["Mobile", "Mobile Number", "Registered Mobile"],
                    FIELDS, POLICY)
    assert m.by_field["registered_mobile"] == 2


def test_identical_headers_are_genuinely_ambiguous():
    m = map_columns(["Email ID", "Email ID"], FIELDS, POLICY)
    assert "registered_email" in m.ambiguous
    assert m.by_field["registered_email"] == 0   # left-most still chosen
    assert len(m.ambiguous["registered_email"]) == 2


def test_one_column_maps_to_one_field():
    m = map_columns(["Registered Email", "Registered Mobile", "Program"],
                    FIELDS, POLICY)
    assert len(m.by_index) == len(m.by_field) == 3
    assert sorted(m.by_index) == [0, 1, 2]


def test_mapping_report_is_serializable():
    m = map_columns(["Registered Email", "Mystery"], FIELDS, POLICY)
    report = m.to_dict()
    assert report["mapped"]["registered_email"]["header"] == "Registered Email"
    assert report["mapped"]["registered_email"]["match"] == "exact"
    assert report["unmapped_headers"][0]["header"] == "Mystery"


def test_empty_mapping_is_safe():
    m = ColumnMapping()
    assert m.field_index("anything") is None
    assert m.to_dict()["mapped"] == {}


# ----------------------------------------------- never alters original data


def test_normalization_does_not_alter_cell_values(tmp_path):
    """Values keep their original case, padding and leading characters."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append([h.upper() if isinstance(h, str) else h for h in LEAD_HEADERS])
    row = lead("  aLpHa  ", "  MiXeD@X.CoM  ", mobile="`+91-9000000000")
    ws.append(row)
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append([h.lower() for h in APP_HEADERS])
    ws2.append(application("mixed@x.com"))
    path = tmp_path / "messy.xlsx"
    wb.save(path)
    wb.close()

    cfg = load_config()
    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert result["stats"]["matched_leads"] == 1   # matching IS normalized

    wb = load_workbook(result["outputs"]["master"], read_only=True)
    master = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    # ... but the written values are byte-identical to the source cells
    assert master[0] == "  aLpHa  "
    assert master[2] == "  MiXeD@X.CoM  "
    assert master[1] == "`+91-9000000000"


def test_output_headers_are_never_the_normalized_input_headers(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append([h.upper() if isinstance(h, str) else h for h in LEAD_HEADERS])
    ws.append(lead("A", "a@x.com"))
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "upper.xlsx"
    wb.save(path)
    wb.close()

    cfg = load_config()
    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    headers = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=1, max_row=1, values_only=True)))
    wb.close()
    # output headers come from master_columns.json, not from the input sheet
    assert headers == cfg.master_headers()
    assert headers[9] == " L1 User Called at"


# ------------------------------------------------------- pre-split columns


def test_positional_presplit_finds_headerless_columns(simple_book):
    """The reference workbook's Med/Camp columns have no header at all."""
    cfg = load_config()
    session = WorkbookSession(simple_book)
    try:
        mapping = session.mapping("Lead data dump", cfg.input["leads"]["fields"],
                                  cfg.column_mapping)
        indices = resolve_presplit_indices(
            mapping, cfg.input["leads"]["optional_split_fields"],
            cfg.rules.rule("campaign"))
    finally:
        session.close()
    anchor = mapping.by_field["primary_registration_campaign"]
    assert indices == {"source": anchor, "medium": anchor + 1,
                       "campaign": anchor + 2}


def test_presplit_values_are_used_verbatim_not_slash_split(tmp_path):
    book = build_workbook(
        tmp_path / "b.xlsx",
        [lead("A", "a@x.com", sou="SRKU", med="GSN", camp="GSN-BDES-541")],
        [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert (row[25], row[26], row[27]) == ("SRKU", "GSN", "GSN-BDES-541")


def test_falls_back_to_slash_split_when_presplit_columns_are_empty(tmp_path):
    """require_nonempty keeps BR-02 working for files with no pre-split trio."""
    book = build_workbook(
        tmp_path / "b.xlsx",
        [lead("A", "a@x.com", sou="HARD COPY / Rahul Sharma / Admission2026",
              med=None, camp=None)],
        [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert (row[25], row[26], row[27]) == ("HARD COPY", "Rahul Sharma",
                                           "Admission2026")
    assert row[29] == "Rahul Sharma"   # AD: HARD COPY source falls to Medium


def test_presplit_disabled_falls_back_to_splitting(tmp_path):
    cfg = load_config()
    cfg.rules.raw["campaign"]["positional_presplit"]["enabled"] = False
    book = build_workbook(
        tmp_path / "b.xlsx",
        [lead("A", "a@x.com", sou="A / B / C", med="IGNORED", camp="IGNORED")],
        [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), cfg)
    wb = load_workbook(result["outputs"]["master"], read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert (row[25], row[26], row[27]) == ("A", "B", "C")


def test_presplit_prefers_named_alias_columns_over_position(tmp_path):
    """A lead file with real Sou/Med/Camp headers uses them, not offsets."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(list(LEAD_HEADERS[:20]) + ["Sou", "Med", "Camp"])
    ws.append(lead("A", "a@x.com", sou="S1", med="M1", camp="C1"))
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "named.xlsx"
    wb.save(path)
    wb.close()

    cfg = load_config()
    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert result["column_mapping"]["presplit_columns"] == {
        "source": 20, "medium": 21, "campaign": 22}


# ------------------------------------------------------- single-open contract


def test_workbook_session_serves_every_sheet_from_one_handle(simple_book):
    cfg = load_config()
    opened = []
    import app.engines.excel_reader as reader
    original = reader.load_workbook

    def counting(*a, **kw):
        opened.append(a[0])
        return original(*a, **kw)

    reader.load_workbook = counting
    try:
        session = WorkbookSession(simple_book)
        try:
            for sheet in ("Lead data dump", "Application Data Dump"):
                mapping = session.mapping(
                    sheet, cfg.input["leads"]["fields"], cfg.column_mapping)
                list(session.iter_records(sheet, mapping))
        finally:
            session.close()
    finally:
        reader.load_workbook = original
    assert len(opened) == 1


def test_combined_mode_opens_the_workbook_once(simple_book, tmp_path):
    cfg = load_config()
    import app.engines.excel_reader as reader
    original = reader.load_workbook
    opened = []

    def counting(*a, **kw):
        opened.append(a[0])
        return original(*a, **kw)

    reader.load_workbook = counting
    try:
        pipeline.process_combined(simple_book, str(tmp_path / "out"), cfg)
    finally:
        reader.load_workbook = original
    assert opened.count(simple_book) == 1, opened
