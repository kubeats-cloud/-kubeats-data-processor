"""Unit tests for every business rule, in both modes.

Reference-mode expectations are derived from the actual reference workbook
formulas; clean-mode expectations from the development doc's test cases.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config
from app.rules import (
    campaign_rule, source_rule, disposition_rule, date_rule,
    verification_rule, form_status_rule, owner_rule, program_rule,
)
from app.rules.helpers import NA_SENTINEL

CFG = load_config()
MISS = CFG.rules.missing_markers


# ---- BR-02 campaign ----
def test_campaign_three_parts():
    c = CFG.rules.rule("campaign")
    assert campaign_rule.extract_campaign("HARD COPY / Rahul Sharma / Admission2026", c) == \
        ("HARD COPY", "Rahul Sharma", "Admission2026")

def test_campaign_source_only():
    c = CFG.rules.rule("campaign")
    assert campaign_rule.extract_campaign("CAREERS360", c) == ("CAREERS360", None, None)


# ---- BR-03 source ----
def test_source_priority_claim_override():
    c = CFG.rules.rule("source")
    val, _ = source_rule.resolve_source("HARD COPY", "Rahul", "School Visit", c, MISS)
    assert val == "School Visit"

def test_source_hard_copy_uses_medium():
    c = CFG.rules.rule("source")
    val, _ = source_rule.resolve_source("HARD COPY", "Rahul", None, c, MISS)
    assert val == "Rahul"

def test_source_claim_zero_ignored():
    # reference: Y=0 means no claim -> falls through to source
    c = CFG.rules.rule("source")
    val, _ = source_rule.resolve_source("SRKU", "GSN", 0, c, MISS)
    assert val == "SRKU"


# ---- BR-04 disposition (reference_exact) ----
def test_disp_appl_stage():
    c = CFG.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("APPL BY L1", "INTERESTED", "CONNECTED", c, MISS)
    assert val == "APPLICATION FORM FILLED"

def test_disp_reference_non_special_passthrough():
    # reference: a non-UNTOUCHED, non-APPL lead stage returns itself (NOT L3/L1)
    c = CFG.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("NOT INTERESTED", "INTERESTED", "CONNECTED", c, MISS)
    assert val == "NOT INTERESTED"

def test_disp_reference_untouched_uses_l3():
    c = CFG.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("UNTOUCHED", "INTERESTED", "CONNECTED", c, MISS)
    assert val == "INTERESTED"

def test_disp_reference_untouched_l3na_uses_l1():
    c = CFG.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("UNTOUCHED", "NA", "FOLLOW UP", c, MISS)
    assert val == "FOLLOW UP"

def test_disp_reference_untouched_all_na():
    c = CFG.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("UNTOUCHED", "NA", "NA", c, MISS)
    assert val == "UNTOUCHED"

def test_disp_clean_falls_back_for_all():
    cfg2 = load_config(); cfg2.set_mode("clean")
    c = cfg2.rules.rule("disposition")
    val, _ = disposition_rule.resolve_disposition("NOT INTERESTED", "INTERESTED", "CONNECTED", c, MISS)
    assert val == "INTERESTED"  # clean falls back to L3


# ---- BR-05 date ----
def test_date_reference_left10():
    c = CFG.rules.rule("registration_date")
    val, _ = date_rule.extract_registration_date("09/12/2026, 10:13:48 AM", c)
    assert val == "09/12/2026"


# ---- BR-06 verification ----
def test_verif_combinations():
    c = CFG.rules.rule("verification")
    assert verification_rule.resolve_verification("VERIFIED", "VERIFIED", c)[0] == "BOTH VERIFIED"
    assert verification_rule.resolve_verification("VERIFIED", "NOT VERIFIED", c)[0] == "EMAIL VERIFIED"
    assert verification_rule.resolve_verification("NOT VERIFIED", "VERIFIED", c)[0] == "MOBILE VERIFIED"
    assert verification_rule.resolve_verification("NOT VERIFIED", "NOT VERIFIED", c)[0] == "NOT VERIFIED"

def test_verif_unknown_flags():
    c = CFG.rules.rule("verification")
    val, warn = verification_rule.resolve_verification("PENDING", "VERIFIED", c)
    assert val is None and warn == "W008"


# ---- BR-07 form status ----
def test_form_reference_not_initiated():
    c = CFG.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "NA", "disposition": "NOT CONNECTED"}, c, MISS)
    assert val == "FORM NOT INITIATED"

def test_form_reference_paid():
    c = CFG.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "UID - APPLICATION - 2027 - 28",
         "disposition": "APPLICATION FORM FILLED"}, c, MISS)
    assert val == "FORM INITIATED & PAID"

def test_form_reference_only_initiated():
    c = CFG.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "UID - APPLICATION - 2027 - 28",
         "disposition": "FOLLOW UP"}, c, MISS)
    assert val == "ONLY FORM INITIATED"

def test_form_clean_from_payment():
    cfg2 = load_config(); cfg2.set_mode("clean")
    c = cfg2.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"application_id": "APP001", "payment_approved": "PAYMENT APPROVED"}, c, MISS)
    assert val == "FORM INITIATED & PAID"


# ---- BR-08 owner ----
def test_owner_reference_verbatim():
    c = CFG.rules.rule("lead_owner")
    val, _ = owner_rule.resolve_owner("Rahul Sharma (rahul@example.com)", c, MISS)
    assert val == "Rahul Sharma (rahul@example.com)"  # reference does not strip

def test_owner_clean_strips_email():
    cfg2 = load_config(); cfg2.set_mode("clean")
    c = cfg2.rules.rule("lead_owner")
    val, _ = owner_rule.resolve_owner("Rahul Sharma (rahul@example.com)", c, MISS)
    assert val == "Rahul Sharma"


# ---- BR-09 program ----
def test_program_select_wins():
    c = CFG.rules.rule("program")
    val, _ = program_rule.resolve_program("BBA", "BBA (Hons.) Finance", c, MISS)
    assert val == "BBA (Hons.) Finance"

def test_program_reference_na_propagates():
    c = CFG.rules.rule("program")
    val, _ = program_rule.resolve_program("B.Des", NA_SENTINEL, c, MISS)
    assert val == NA_SENTINEL  # unmatched -> #N/A in reference

def test_program_clean_falls_back():
    cfg2 = load_config(); cfg2.set_mode("clean")
    c = cfg2.rules.rule("program")
    val, _ = program_rule.resolve_program("B.Des", NA_SENTINEL, c, MISS)
    assert val == "B.Des"
