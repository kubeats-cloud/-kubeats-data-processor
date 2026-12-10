"""Every rule (BR-01..BR-10) asserted under BOTH modes.

``tests/test_rules.py`` holds the original sign-off cases; this file is the
systematic both-mode sweep - including the mode-INDEPENDENT rules, pinned so
that a future mode split cannot change them silently.
"""
import pytest

from app.core.config import load_config
from app.engines.email_matcher import (
    build_application_index, normalize_email, select_application,
)
from app.rules import (
    campaign_rule, campus_rule, date_rule, disposition_rule, form_status_rule,
    owner_rule, program_rule, source_rule, verification_rule,
)
from app.rules.helpers import NA_SENTINEL

REF = load_config()
CLEAN = load_config()
CLEAN.set_mode("clean")
MISS = REF.rules.missing_markers
BOTH = [("reference_exact", REF), ("clean", CLEAN)]
ALL_RULES = ("campaign", "source", "disposition", "registration_date",
             "verification", "form_status", "lead_owner", "program", "campus")


def _rule(cfg, name):
    return cfg.rules.rule(name)


# ------------------------------------------------------------ mode plumbing


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_every_rule_resolves_in_both_modes(mode, cfg):
    for name in ALL_RULES:
        resolved = _rule(cfg, name)
        assert resolved["_active_mode"] == mode, name
        assert isinstance(resolved["_excel_compat"], bool), name


def test_mode_specific_keys_do_not_leak_between_modes():
    assert _rule(REF, "form_status")["source"] == "original_form_initiated+disposition"
    assert _rule(CLEAN, "form_status")["source"] == "application_id+payment_status"
    assert _rule(REF, "lead_owner")["remove_email"] is False
    assert _rule(CLEAN, "lead_owner")["remove_email"] is True
    assert _rule(REF, "registration_date")["method"] == "left_n"
    assert _rule(CLEAN, "registration_date")["method"] == "regex_date"
    assert _rule(REF, "disposition")["fallback_scope"] == "untouched_only"
    assert _rule(CLEAN, "disposition")["fallback_scope"] == "all_non_special"
    assert _rule(REF, "program")["empty_test"] == "excel"
    assert _rule(CLEAN, "program")["empty_test"] == "available"


def test_documentation_keys_are_stripped_from_resolved_configs():
    for name in ALL_RULES:
        resolved = _rule(REF, name)
        assert not [k for k in resolved if k.startswith("_help")], name
        assert not [k for k in resolved if k.startswith("_logic")], name


def test_a_single_rule_can_override_the_global_mode():
    cfg = load_config()
    cfg.rules.raw["lead_owner"]["mode"] = "clean"
    assert cfg.mode == "reference_exact"
    assert _rule(cfg, "lead_owner")["remove_email"] is True
    assert _rule(cfg, "program")["empty_test"] == "excel"   # others unaffected


# -------------------------------------------------------- BR-01 email match


def test_normalize_email_trims_and_lowercases():
    assert normalize_email("  MiXeD@X.CoM  ") == "mixed@x.com"
    assert normalize_email("") is None
    assert normalize_email("   ") is None
    assert normalize_email(None) is None


def test_application_index_groups_duplicates_in_sheet_order():
    records = [{"e": "a@x.com", "n": 1}, {"e": "A@X.COM", "n": 2},
               {"e": "b@x.com", "n": 3}, {"e": None, "n": 4}]
    index = build_application_index(records, "e")
    assert [r["n"] for r in index["a@x.com"]] == [1, 2]
    assert [r["n"] for r in index["b@x.com"]] == [3]
    assert None not in index


def test_unknown_duplicate_policy_falls_back_to_first_match():
    first, second = {"n": 1}, {"n": 2}
    assert select_application([first, second], "nonsense") == (first, True)


# ----------------------------------------------- BR-02 campaign (both modes)


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_campaign_two_parts(mode, cfg):
    assert campaign_rule.extract_campaign(
        "GOOGLE / CPC", _rule(cfg, "campaign")) == ("GOOGLE", "CPC", None)


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_campaign_blank_and_none(mode, cfg):
    c = _rule(cfg, "campaign")
    assert campaign_rule.extract_campaign(None, c) == (None, None, None)
    assert campaign_rule.extract_campaign("", c) == (None, None, None)
    assert campaign_rule.extract_campaign("   ", c) == (None, None, None)


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_campaign_keeps_extra_slashes_in_the_campaign_part(mode, cfg):
    assert campaign_rule.extract_campaign(
        "A / B / C / D", _rule(cfg, "campaign")) == ("A", "B", "C / D")


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_campaign_resolve_prefers_presplit_columns(mode, cfg):
    record = {"__presplit__": ("SRKU", "GSN", "CAMP"),
              "primary_registration_campaign": "IGNORED"}
    assert campaign_rule.resolve_campaign(record, _rule(cfg, "campaign")) == \
        ("SRKU", "GSN", "CAMP")


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_campaign_resolve_falls_back_when_presplit_incomplete(mode, cfg):
    record = {"__presplit__": ("A / B / C", None, None),
              "primary_registration_campaign": "A / B / C"}
    assert campaign_rule.resolve_campaign(record, _rule(cfg, "campaign")) == \
        ("A", "B", "C")


# --------------------------------------------------------------- BR-03 source


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_source_plain_source_wins_in_both_modes(mode, cfg):
    val, _ = source_rule.resolve_source("CAREERS360", "CAREERS360", None,
                                        _rule(cfg, "source"), MISS)
    assert val == "CAREERS360"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_source_hard_copy_match_is_case_insensitive(mode, cfg):
    val, _ = source_rule.resolve_source("Hard Copy", "SCHOOL X", None,
                                        _rule(cfg, "source"), MISS)
    assert val == "SCHOOL X"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_source_priority_claim_overrides_in_both_modes(mode, cfg):
    val, _ = source_rule.resolve_source("HARD COPY", "SCHOOL X", "School Visit",
                                        _rule(cfg, "source"), MISS)
    assert val == "School Visit"


def test_source_reference_keeps_na_markers_verbatim():
    val, warn = source_rule.resolve_source("NA", "GSN", 0, _rule(REF, "source"), MISS)
    assert val == "NA" and warn is None


def test_source_clean_treats_na_markers_as_missing():
    val, warn = source_rule.resolve_source("NA", "GSN", 0,
                                           _rule(CLEAN, "source"), MISS)
    assert val is None and warn == "W004"


@pytest.mark.parametrize("claim", [None, "", 0, "0"])
def test_source_non_claims_fall_through_to_the_source(claim):
    val, _ = source_rule.resolve_source("SRKU", "GSN", claim,
                                        _rule(REF, "source"), MISS)
    assert val == "SRKU"


# ---------------------------------------------------------- BR-04 disposition


@pytest.mark.parametrize("mode,cfg", BOTH)
@pytest.mark.parametrize("stage", ["APPL BY L1", "APPL BY L3", "APPL BY L1 & L3",
                                   "APPL DIRECTLY"])
def test_disp_every_application_stage_in_both_modes(mode, cfg, stage):
    val, _ = disposition_rule.resolve_disposition(
        stage, "INTERESTED", "CONNECTED", _rule(cfg, "disposition"), MISS)
    assert val == "APPLICATION FORM FILLED"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_disp_application_stage_is_case_insensitive(mode, cfg):
    val, _ = disposition_rule.resolve_disposition(
        "appl directly", "X", "Y", _rule(cfg, "disposition"), MISS)
    assert val == "APPLICATION FORM FILLED"


def test_disp_reference_untouched_underscore_marker():
    val, _ = disposition_rule.resolve_disposition(
        "UNTOUCHED_", "INTERESTED", "X", _rule(REF, "disposition"), MISS)
    assert val == "INTERESTED"


def test_disp_reference_na_lead_stage_passes_through():
    """An unmatched lead has Lead Stage=#N/A; the reference returns it as-is."""
    val, _ = disposition_rule.resolve_disposition(
        NA_SENTINEL, "INTERESTED", "X", _rule(REF, "disposition"), MISS)
    assert val == NA_SENTINEL


def test_disp_clean_na_lead_stage_uses_l3():
    val, _ = disposition_rule.resolve_disposition(
        NA_SENTINEL, "INTERESTED", "X", _rule(CLEAN, "disposition"), MISS)
    assert val == "INTERESTED"


def test_disp_clean_all_na_uses_the_default():
    val, _ = disposition_rule.resolve_disposition(
        "WHATEVER", "NA", "NA", _rule(CLEAN, "disposition"), MISS)
    assert val == "UNTOUCHED"


def test_disp_clean_falls_back_to_l1_when_l3_missing():
    val, _ = disposition_rule.resolve_disposition(
        "WHATEVER", None, "FOLLOW UP", _rule(CLEAN, "disposition"), MISS)
    assert val == "FOLLOW UP"


# ----------------------------------------------------- BR-05 registration date


def test_date_reference_left10_is_pure_text_truncation():
    c = _rule(REF, "registration_date")
    assert date_rule.extract_registration_date("2026-12-09T10:13:48Z", c)[0] == \
        "2026-12-09"
    assert date_rule.extract_registration_date("short", c)[0] == "short"
    assert date_rule.extract_registration_date(None, c)[0] is None


def test_date_clean_extracts_the_date_portion():
    c = _rule(CLEAN, "registration_date")
    assert date_rule.extract_registration_date("09/12/2026, 10:13:48 AM", c)[0] == \
        "09/12/2026"
    assert date_rule.extract_registration_date("2026-12-09 10:13", c)[0] == \
        "2026-12-09"


def test_date_clean_handles_native_date_objects():
    from datetime import date, datetime
    c = _rule(CLEAN, "registration_date")
    assert date_rule.extract_registration_date(
        datetime(2026, 12, 9, 10, 1), c)[0] == date(2026, 12, 9)
    assert date_rule.extract_registration_date(date(2026, 12, 9), c)[0] == \
        date(2026, 12, 9)


def test_date_clean_flags_an_unparseable_value_without_destroying_it():
    val, warn = date_rule.extract_registration_date(
        "not a date", _rule(CLEAN, "registration_date"))
    assert val == "not a date" and warn == "W005"


# ---------------------------------------------------------- BR-06 verification


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_verif_all_four_combinations_in_both_modes(mode, cfg):
    c = _rule(cfg, "verification")
    expected = {("VERIFIED", "VERIFIED"): "BOTH VERIFIED",
                ("VERIFIED", "NOT VERIFIED"): "EMAIL VERIFIED",
                ("NOT VERIFIED", "VERIFIED"): "MOBILE VERIFIED",
                ("NOT VERIFIED", "NOT VERIFIED"): "NOT VERIFIED"}
    for (email, mobile), want in expected.items():
        assert verification_rule.resolve_verification(email, mobile, c)[0] == want


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_verif_is_case_insensitive(mode, cfg):
    assert verification_rule.resolve_verification(
        "verified", "Verified", _rule(cfg, "verification"))[0] == "BOTH VERIFIED"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_verif_blank_inputs_flag_rather_than_guess(mode, cfg):
    val, warn = verification_rule.resolve_verification(
        None, None, _rule(cfg, "verification"))
    assert val is None and warn == "W008"


# ---------------------------------------------------------- BR-07 form status


def test_form_reference_unrecognised_value_is_blank():
    """'KU APPLICATION FORM 2027' is not an application_form_value."""
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "KU APPLICATION FORM 2027",
         "disposition": "UNTOUCHED"}, _rule(REF, "form_status"), MISS)
    assert val == ""


def test_form_reference_both_application_values_recognised():
    c = _rule(REF, "form_status")
    for value in ("UID - APPLICATION - 2026 - 27", "UID - APPLICATION - 2027 - 28"):
        val, _ = form_status_rule.resolve_form_status(
            {"original_form_initiated": value,
             "disposition": "APPLICATION FORM FILLED"}, c, MISS)
        assert val == "FORM INITIATED & PAID", value


def test_form_clean_no_application_id_is_not_initiated():
    val, warn = form_status_rule.resolve_form_status(
        {"application_id": None, "payment_approved": "PAYMENT PENDING"},
        _rule(CLEAN, "form_status"), MISS)
    assert val == "FORM NOT INITIATED" and warn is None


def test_form_clean_pending_payment_is_only_initiated():
    val, _ = form_status_rule.resolve_form_status(
        {"application_id": "UID1", "payment_approved": "PAYMENT PENDING"},
        _rule(CLEAN, "form_status"), MISS)
    assert val == "ONLY FORM INITIATED"


def test_form_clean_ignores_the_na_sentinel_as_an_application_id():
    val, _ = form_status_rule.resolve_form_status(
        {"application_id": NA_SENTINEL, "payment_approved": NA_SENTINEL},
        _rule(CLEAN, "form_status"), MISS)
    assert val == "FORM NOT INITIATED"


# ----------------------------------------------------------- BR-08 lead owner


@pytest.mark.parametrize("value", [
    "Rahul Sharma (rahul@example.com)", "rahul@example.com", None, "",
    NA_SENTINEL,
])
def test_owner_reference_passes_everything_through(value):
    assert owner_rule.resolve_owner(value, _rule(REF, "lead_owner"), MISS)[0] == value


@pytest.mark.parametrize("raw,expected", [
    ("Rahul Sharma (rahul@example.com)", "Rahul Sharma"),
    ("Rahul Sharma <rahul@example.com>", "Rahul Sharma"),
    ("Rahul Sharma - rahul@example.com", "Rahul Sharma"),
    ("SHALINI THOMBRE (SHALINI.THOMBRE@SRVMEDIA.COM)", "SHALINI THOMBRE"),
    ("Rahul Sharma", "Rahul Sharma"),
])
def test_owner_clean_strips_the_email_and_keeps_capitalization(raw, expected):
    assert owner_rule.resolve_owner(
        raw, _rule(CLEAN, "lead_owner"), MISS)[0] == expected


def test_owner_clean_leaves_missing_values_alone():
    c = _rule(CLEAN, "lead_owner")
    assert owner_rule.resolve_owner(None, c, MISS)[0] is None
    assert owner_rule.resolve_owner(NA_SENTINEL, c, MISS)[0] == NA_SENTINEL


# -------------------------------------------------------------- BR-09 program


def test_program_reference_blank_select_falls_back_to_lead_program():
    c = _rule(REF, "program")
    assert program_rule.resolve_program("BBA", "", c, MISS)[0] == "BBA"
    assert program_rule.resolve_program("BBA", None, c, MISS)[0] == "BBA"


@pytest.mark.parametrize("mode,cfg", BOTH)
def test_program_select_program_wins_in_both_modes(mode, cfg):
    assert program_rule.resolve_program(
        "BBA", "MBA", _rule(cfg, "program"), MISS)[0] == "MBA"


# --------------------------------------------------------------- BR-10 campus


@pytest.mark.parametrize("mode,cfg", BOTH)
@pytest.mark.parametrize("value", ["BENGALURU", None, "", 0, NA_SENTINEL])
def test_campus_is_a_straight_copy_in_both_modes(mode, cfg, value):
    c = _rule(cfg, "campus")
    assert c["method"] == "copy_application_campus"
    assert campus_rule.resolve_campus(value, c) == (value, None)
