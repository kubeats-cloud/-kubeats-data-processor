"""One upload policy, applied identically by the API and the CLI.

Phase 2 hardened uploads in the API only, which left two problems that this
module pins down:

1. **The API and the CLI disagreed.** ``run_cli.py`` opened whatever path it
   was handed, so a workbook the UI refused could still be processed - and the
   reverse, a file the operator trusted that only the API rejected. The policy
   now comes from the same KU_* settings in both paths, and
   ``test_the_cli_and_the_api_agree_*`` asserts the verdicts match file by
   file.

2. **The Phase 2 caps rejected the real reference workbook.** It is 497 MB on
   disk and declares 4.97 GB uncompressed, over the hard-coded 4 GiB ceiling,
   so ``POST /upload`` refused the one file the whole project is validated
   against. The caps are now tunable with headroom measured against that file
   (regression finding 15).

What must NOT change: macros are still refused, external links are still
refused by default, and both guards are still E001.

Every hostile workbook here is built from a real one by injecting zip entries,
so the checks run against genuine archives rather than mocks.
"""
from __future__ import annotations

import dataclasses
import io
import json
import shutil
import zipfile

import pytest

from api_helpers import create, two_sheet_book, upload, upload_bytes
from app.services import upload_guard as guard

POLICY = guard.DEFAULT_POLICY


# ------------------------------------------------------------- workbook forging


def _rewrite(source: str, dest, *, add=None, replace=None, drop=()):
    """Copy an .xlsx, adding/replacing/dropping zip entries. Returns dest."""
    add = add or {}
    replace = replace or {}
    with zipfile.ZipFile(source) as src:
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as out:
            for item in src.infolist():
                if item.filename in drop:
                    continue
                data = replace.get(item.filename, src.read(item.filename))
                out.writestr(item.filename, data)
            for name, data in add.items():
                out.writestr(name, data)
    return str(dest)


@pytest.fixture
def good_book(tmp_path):
    return two_sheet_book(tmp_path / "src", "good.xlsx", 4)


@pytest.fixture
def macro_book(good_book, tmp_path):
    return _rewrite(good_book, tmp_path / "macro.xlsx",
                    add={"xl/vbaProject.bin": b"\x00fake macro project"})


@pytest.fixture
def external_link_book(good_book, tmp_path):
    return _rewrite(
        good_book, tmp_path / "external.xlsx",
        add={"xl/externalLinks/externalLink1.xml":
             b'<externalLink xmlns="x"><externalBook r:id="rId1"/></externalLink>'})


@pytest.fixture
def dde_book(good_book, tmp_path):
    """No externalLinks/ directory - only a relationship naming a ddeLink."""
    return _rewrite(
        good_book, tmp_path / "dde.xlsx",
        add={"xl/_rels/sheet9.xml.rels":
             b'<Relationships><Relationship Target="ddeLink" '
             b'Id="rId9"/></Relationships>'})


@pytest.fixture
def zip_bomb(good_book, tmp_path):
    """One entry that expands far past the ratio limit.

    8 MB of a single repeated byte deflates to ~8 KB: about 1027:1, which is
    all DEFLATE can do and the reason the limit must sit below that ceiling.
    Big enough, too, to clear the small-entry exemption.
    """
    return _rewrite(good_book, tmp_path / "bomb.xlsx",
                    add={"xl/worksheets/sheet99.xml": b"A" * (8 * 1024 * 1024)})


@pytest.fixture
def huge_dimension_book(good_book, tmp_path):
    """A sheet declaring the whole Excel grid: 16,384 x 1,048,576 cells."""
    sheet = (b'<worksheet xmlns="http://schemas.openxmlformats.org/'
             b'spreadsheetml/2006/main"><dimension ref="A1:XFD1048576"/>'
             b'<sheetData/></worksheet>')
    return _rewrite(good_book, tmp_path / "huge.xlsx",
                    add={"xl/worksheets/sheet98.xml": sheet})


# ------------------------------------------------------------- macro rejection


def test_a_macro_project_is_rejected(macro_book):
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(macro_book, POLICY)
    assert "macro" in excinfo.value.detail


@pytest.mark.parametrize("name", ["book.xlsm", "book.xlsb", "book.xltm",
                                  "book.xls", "BOOK.XLSM"])
def test_a_macro_capable_extension_is_rejected(name):
    with pytest.raises(guard.UploadRejected):
        guard.check_filename(name)


def test_a_macro_content_type_is_rejected(good_book, tmp_path):
    forged = _rewrite(
        good_book, tmp_path / "ct.xlsx",
        replace={"[Content_Types].xml":
                 b'<Types><Override ContentType="application/vnd.ms-excel.'
                 b'sheet.macroEnabled.main+xml"/></Types>'})
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(forged, POLICY)
    assert "macro" in excinfo.value.detail


def test_no_policy_can_turn_macros_back_on(macro_book):
    """There is deliberately no setting for this."""
    permissive = guard.UploadPolicy(allow_external_links=True,
                                    max_uncompressed_bytes=1 << 60,
                                    max_compression_ratio=10 ** 9,
                                    max_cells=10 ** 12)
    with pytest.raises(guard.UploadRejected):
        guard.validate_local_file(macro_book, permissive)


# ------------------------------------------------------- external links policy


def test_external_links_are_rejected_by_default(external_link_book):
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(external_link_book, POLICY)
    assert "external link" in excinfo.value.detail
    assert "KU_ALLOW_EXTERNAL_LINKS" in excinfo.value.detail


def test_a_dde_relationship_is_rejected_by_default(dde_book):
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(dde_book, POLICY)
    assert "ddeLink" in excinfo.value.detail


def test_external_links_are_accepted_when_the_policy_allows_them(
        external_link_book, dde_book):
    permissive = dataclasses.replace(POLICY, allow_external_links=True)
    assert guard.validate_local_file(external_link_book, permissive)
    assert guard.validate_local_file(dde_book, permissive)


def test_the_default_policy_from_settings_is_the_safe_one(api_settings):
    policy = guard.UploadPolicy.from_settings(api_settings)
    assert policy.allow_external_links is False


# ------------------------------------------------------------ zip-bomb guards


def test_an_implausible_compression_ratio_is_rejected(zip_bomb):
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(zip_bomb, POLICY)
    assert "expands" in excinfo.value.detail
    assert "KU_MAX_COMPRESSION_RATIO" in excinfo.value.detail


def test_the_ratio_limit_is_configurable(zip_bomb):
    lenient = dataclasses.replace(POLICY, max_compression_ratio=10 ** 7)
    assert guard.validate_local_file(zip_bomb, lenient)


def test_a_ratio_limit_above_the_deflate_ceiling_cannot_fire():
    """What made the Phase 2 default of 2000:1 dead code.

    No DEFLATE stream reaches 1032:1, so a limit at or above it passes
    everything. The policy says so out loud rather than looking like a guard.
    """
    assert guard.DEFAULT_POLICY.ratio_guard_can_fire is True
    assert not dataclasses.replace(
        POLICY, max_compression_ratio=2000).ratio_guard_can_fire
    assert not dataclasses.replace(
        POLICY, max_compression_ratio=guard.DEFLATE_CEILING_RATIO
    ).ratio_guard_can_fire


def test_this_engines_own_exports_pass_the_ratio_guard(client, tmp_path):
    """Mode 3 re-uploads a Master this engine wrote, so it must get back in.

    Measured at 12.9:1 for a 100k-row Master; the fixture here is small but
    the check is the round trip, which a too-tight ratio limit would break.
    """
    from api_helpers import master_book

    master = master_book(client, tmp_path / "seed", rows=20)
    summary = guard.validate_local_file(str(master), POLICY)
    assert summary["entries"] > 0


def test_a_declared_expansion_above_the_cap_is_rejected(good_book):
    tiny = dataclasses.replace(POLICY, max_uncompressed_bytes=1024)
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(good_book, tiny)
    assert "KU_MAX_UNCOMPRESSED_GB" in excinfo.value.detail


def test_small_entries_are_exempt_from_the_ratio_check(good_book, tmp_path):
    """A 1 KB XML stub compressing 500:1 says nothing about intent."""
    stub = _rewrite(good_book, tmp_path / "stub.xlsx",
                    add={"xl/_rels/tiny.xml.rels": b"B" * 1024})
    assert guard.validate_local_file(stub, POLICY)


# ---------------------------------------------------------- the cell budget


def test_a_workbook_declaring_too_many_cells_is_rejected(huge_dimension_book):
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(huge_dimension_book, POLICY)
    assert "cells" in excinfo.value.detail
    assert "KU_MAX_CELLS" in excinfo.value.detail


def test_the_cell_limit_is_configurable(huge_dimension_book):
    lenient = dataclasses.replace(POLICY, max_cells=10 ** 12)
    assert guard.validate_local_file(huge_dimension_book, lenient)


def test_an_ordinary_workbook_is_well_inside_the_cell_budget(good_book):
    summary = guard.validate_local_file(good_book, POLICY)
    assert 0 < summary["declared_cells"] < 10_000


@pytest.mark.parametrize("ref, cells", [
    ("A1", 1),
    ("A1:A1", 1),
    ("A1:AJ36", 36 * 36),
    ("A1:AJ1048576", 36 * 1048576),
    ("A1:XFD1048576", 16384 * 1048576),
    ("A1:Y69567", 25 * 69567),
    ("$A$1:$N$10", 14 * 10),
    ("", 0),
    ("garbage", 0),
])
def test_cells_in_ref(ref, cells):
    assert guard.cells_in_ref(ref) == cells


def test_the_reference_workbooks_own_shape_is_inside_every_limit():
    """The real reference declares 54.2 M cells over 1.7 GB of sheet XML.

    Written as a unit test on the numbers rather than on the 497 MB file,
    which is not in the repo. These are the values measured from it; the
    defaults must leave all of them room (regression finding 15).
    """
    reference_cells = (36 * 1048576       # Raw data processing sheet
                       + 14 * 1048576     # Format
                       + 25 * 69567       # Lead data dump
                       + 10 * 6213        # Application Data Dump
                       + 1)               # an empty helper sheet
    assert reference_cells == 54_230_106
    assert reference_cells < POLICY.max_cells

    reference_uncompressed = 4_973_754_108
    assert reference_uncompressed < POLICY.max_uncompressed_bytes
    assert 4_294_967_296 < reference_uncompressed, \
        "the Phase 2 4 GiB cap was below this, which is the bug being fixed"

    assert reference_uncompressed / 497_196_015 < POLICY.max_compression_ratio


# --------------------------------------------------------- plain structure


def test_a_non_zip_is_rejected(tmp_path):
    path = tmp_path / "nope.xlsx"
    path.write_bytes(b"this is not a zip file")
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(str(path), POLICY)
    assert "signature" in excinfo.value.detail


def test_a_zip_without_a_workbook_part_is_rejected(tmp_path):
    path = tmp_path / "plain.xlsx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("hello.txt", b"hi")
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(str(path), POLICY)
    assert "xl/workbook.xml" in excinfo.value.detail


def test_an_entry_escaping_the_root_is_rejected(good_book, tmp_path):
    forged = _rewrite(good_book, tmp_path / "traverse.xlsx",
                      add={"../../evil.xml": b"<x/>"})
    with pytest.raises(guard.UploadRejected) as excinfo:
        guard.validate_local_file(forged, POLICY)
    assert "unsafe entry path" in excinfo.value.detail


def test_a_missing_file_is_rejected_rather_than_crashing(tmp_path):
    with pytest.raises(guard.UploadRejected):
        guard.validate_local_file(str(tmp_path / "absent.xlsx"), POLICY)


# ---------------------------------------------- the API applies the policy


@pytest.mark.parametrize("fixture_name, marker", [
    ("macro_book", "macro"),
    ("external_link_book", "external link"),
    ("zip_bomb", "expands"),
    ("huge_dimension_book", "cells"),
])
def test_the_api_rejects_each_hostile_workbook_as_e001(
        client, request, fixture_name, marker):
    path = request.getfixturevalue(fixture_name)
    job_id = create(client)
    response = upload(client, job_id, "workbook", path, filename="hostile.xlsx")

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "E001"
    assert marker in body["message"]
    # and the rejection still names the client's own file, not the staging path
    assert "hostile.xlsx" in body["message"]


def test_the_api_accepts_external_links_when_configured(
        make_client, external_link_book):
    client = make_client(allow_external_links=True)
    job_id = create(client)
    response = upload(client, job_id, "workbook", external_link_book)
    assert response.status_code == 200, response.text


def test_the_api_cell_limit_is_configurable(make_client, huge_dimension_book):
    client = make_client(max_cells=10 ** 12)
    job_id = create(client)
    assert upload(client, job_id, "workbook",
                  huge_dimension_book).status_code == 200


def test_an_oversize_upload_is_413_not_422(make_client, good_book):
    client = make_client(max_upload_mb=0)     # 0 MB: everything is too big
    job_id = create(client)
    response = upload(client, job_id, "workbook", good_book)
    assert response.status_code == 413
    assert response.json()["code"] == "E001"


def test_an_empty_upload_is_rejected(client):
    job_id = create(client)
    response = upload_bytes(client, job_id, "workbook", b"")
    assert response.status_code == 422
    assert "empty" in response.json()["message"]


# ---------------------------------------------- the CLI applies the SAME policy


def _cli(argv):
    """Run run_cli.main and return its exit code, with stderr captured."""
    import contextlib

    import run_cli

    err = io.StringIO()
    out = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        code = run_cli.main(argv)
    return code, out.getvalue() + err.getvalue()


@pytest.mark.parametrize("fixture_name, marker", [
    ("macro_book", "macro"),
    ("external_link_book", "external link"),
    ("zip_bomb", "expands"),
    ("huge_dimension_book", "cells"),
])
def test_the_cli_rejects_the_same_workbooks_as_e001(
        request, tmp_path, fixture_name, marker):
    path = request.getfixturevalue(fixture_name)
    code, text = _cli(["combined", "--workbook", path,
                       "--out", str(tmp_path / "cliout")])
    assert code == 1
    assert "E001" in text
    assert marker in text


def test_the_cli_accepts_a_good_workbook(good_book, tmp_path):
    code, text = _cli(["--verify-mode", "headers", "combined",
                       "--workbook", good_book,
                       "--out", str(tmp_path / "cliout")])
    assert code == 0, text
    assert "Master_Working_File.xlsx" in text


def test_the_cli_can_opt_into_external_links(external_link_book, tmp_path):
    """The documented escape hatch, mirroring KU_ALLOW_EXTERNAL_LINKS."""
    code, text = _cli(["--allow-external-links", "combined",
                       "--workbook", external_link_book,
                       "--out", str(tmp_path / "cliout")])
    assert code == 0, text


def test_the_cli_and_the_api_agree_on_every_workbook(
        client, request, tmp_path):
    """The point of the reconciliation: one verdict per file, not two.

    A file either gets through both entry points or neither. Driven off the
    same fixtures the two suites above use, so a future divergence in either
    path fails here.
    """
    cases = ["good_book", "macro_book", "external_link_book", "zip_bomb",
             "huge_dimension_book"]
    for index, name in enumerate(cases):
        path = request.getfixturevalue(name)

        job_id = create(client)
        api_accepted = upload(client, job_id, "workbook",
                              path).status_code == 200

        copy = tmp_path / f"agree_{index}.xlsx"
        shutil.copy(path, copy)
        cli_code, _ = _cli(["--verify-mode", "off", "combined",
                            "--workbook", str(copy),
                            "--out", str(tmp_path / f"out_{index}")])
        cli_accepted = cli_code == 0

        assert api_accepted == cli_accepted, (
            f"{name}: API {'accepted' if api_accepted else 'rejected'} it but "
            f"the CLI {'accepted' if cli_accepted else 'rejected'} it")


def test_the_cli_skip_switch_is_the_only_divergence(macro_book, tmp_path):
    """--skip-input-checks exists, is opt-in, and says what it means.

    It is the one documented way to process a file the API would refuse; the
    help text says so, and no environment variable can produce it.
    """
    code, _ = _cli(["--skip-input-checks", "--verify-mode", "off", "combined",
                    "--workbook", macro_book,
                    "--out", str(tmp_path / "skipout")])
    # the guard is skipped; openpyxl itself still reads the (valid) workbook
    assert code == 0


# ------------------------------------------------------------- E001 shape


def test_every_rejection_is_e001_with_an_actionable_detail(
        client, macro_book, zip_bomb, huge_dimension_book):
    for path in (macro_book, zip_bomb, huge_dimension_book):
        job_id = create(client)
        body = upload(client, job_id, "workbook", path).json()
        assert body["code"] == "E001"
        assert body["title"]
        assert body["hint"]
        assert len(body["message"]) > 40
        assert "E001" not in json.dumps(body["context"].get("detail", ""))
