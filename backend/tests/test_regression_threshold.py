"""Regression threshold against the real reference workbook.

The reference workbook contains real student data and is therefore NEVER
committed. Point ``KU_REFERENCE_WORKBOOK`` at a local copy to run these; with
the variable unset they skip, so the suite stays green on a clean checkout and
in CI.

    KU_REFERENCE_WORKBOOK="/path/to/reference.xlsx" pytest -q

``KU_REGRESSION_THRESHOLD`` overrides the required match percentage
(default 99.9).
"""
import os

import pytest

from tools import regression

WORKBOOK = os.environ.get("KU_REFERENCE_WORKBOOK")
THRESHOLD = float(os.environ.get("KU_REGRESSION_THRESHOLD", "99.9"))

pytestmark = pytest.mark.skipif(
    not WORKBOOK or not os.path.isfile(WORKBOOK),
    reason="set KU_REFERENCE_WORKBOOK to a local reference workbook to run")

# The reference AJ formula is only filled down to row 5098, so the overall
# rate for that one column is a property of the reference FILE, not of the
# engine; it is judged on the rows where the formula actually exists.
UNDERFILLED = {"program_final"}


@pytest.fixture(scope="module")
def result():
    return regression.run(WORKBOOK, "reference_exact")


def test_row_and_application_counts(result):
    assert result["rows_compared"] > 0
    assert result["stats"]["master_records"] == result["rows_compared"]
    assert result["stats"]["total_applications"] > 0
    assert result["stats"]["excel_compat"] is True


def test_every_formula_complete_column_meets_the_threshold(result):
    failures = [(c["letter"], c["field"], c["overall_pct"])
                for c in result["columns"]
                if c["field"] not in UNDERFILLED and c["overall_pct"] < THRESHOLD]
    assert not failures, failures


def test_under_filled_columns_match_on_their_filled_subset(result):
    for col in result["columns"]:
        if col["field"] in UNDERFILLED:
            assert col["ref_filled_rows"] > 0, col["field"]
            assert col["filled_pct"] >= THRESHOLD, col


def test_the_excel_compat_columns_are_the_ones_that_improved(result):
    """E, F, Q, S, X, Y, AC, AH are exactly the quirk-affected columns."""
    by_letter = {c["letter"]: c for c in result["columns"]}
    for letter in ("E", "F", "Q", "S", "X", "Y", "AC", "AH", "AJ"):
        col = by_letter[letter]
        pct = col["filled_pct"] if col["field"] in UNDERFILLED else col["overall_pct"]
        assert pct >= THRESHOLD, (letter, col)


def test_the_verdict_passes(result):
    assert regression.verdict(result, THRESHOLD)["passed"] is True


def test_the_benchmark_is_reported(result):
    bench = result["benchmark"]
    assert bench["rows"] == result["rows_compared"]
    assert bench["seconds"] > 0
    assert bench["rows_per_second"] > 0
    assert bench["phases"]


def test_clean_mode_also_runs_to_completion():
    """Clean mode is not expected to match the reference - only to work."""
    clean = regression.run(WORKBOOK, "clean")
    assert clean["rows_compared"] > 0
    assert clean["stats"]["excel_compat"] is False
    assert clean["stats"]["master_records"] == clean["rows_compared"]
    # the pass-through columns still match: clean only changes derived ones
    by_letter = {c["letter"]: c for c in clean["columns"]}
    for letter in ("A", "B", "C", "D", "G", "H", "Z", "AA", "AB"):
        assert by_letter[letter]["overall_pct"] >= THRESHOLD, letter
