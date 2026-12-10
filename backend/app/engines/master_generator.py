"""Master Working File generator (36 columns).

Consumes lead records + an application index and produces Master rows as
dicts keyed by field_id, applying the business-rule engine in dependency
order. Original lead/application values are passed through unchanged;
only the explicitly derived columns are transformed.

Leads are STREAMED: ``iter_rows`` yields one Master row at a time so the
pipeline can write both output files in a single pass without ever holding
the full row set. ``process`` materializes the same rows for tests and the
regression harness.

Excel-fidelity quirks (matched-but-blank lookups emitting 0, priority claim
0, #N/A propagation) are applied only when ``excel_compat`` is enabled for
the active mode; see config/business_rules.json.
"""
from __future__ import annotations

from typing import Iterable, Iterator

from ..core.config import AppConfig
from ..core.warnings import WarningCollector
from ..rules import (
    source_rule, disposition_rule, date_rule,
    verification_rule, form_status_rule, owner_rule, program_rule, campus_rule,
)
from ..rules.helpers import NA_SENTINEL
from .email_matcher import normalize_email, build_application_index, select_application

# Cap on the warned-output-row set the API uses for its warnings-only preview
# filter. A file with a warning on every row would otherwise grow one int per
# row; past the cap the set is marked truncated and the filter says so.
MAX_WARNED_OUTPUT_ROWS = 200_000


def _bump(counter: dict, value) -> None:
    """Count a derived value for the API summary distributions."""
    key = "(blank)" if value is None or value == "" else str(value)
    counter[key] = counter.get(key, 0) + 1


class MasterGenerator:
    def __init__(self, cfg: AppConfig, warnings: WarningCollector | None = None):
        self.cfg = cfg
        self.missing = cfg.rules.missing_markers
        self.unmatched = cfg.rules.unmatched()
        self.master_cols = cfg.master["columns"]
        matching = cfg.rules.section("matching")
        self.match_policy = matching.get("duplicate_applications", "first_match")
        self.warn_duplicate_leads = matching.get("warn_duplicate_leads", True)
        self.warn_app_without_lead = matching.get("warn_application_without_lead", True)
        self.app_key = cfg.input["applications"]["match_key"]
        self.warnings = warnings or WarningCollector(
            cfg.warning_catalog, cfg.output.get("max_retained_warnings", 5000))

        # pre-resolve rule configs once (each carries _active_mode/_excel_compat)
        self.c_campaign = cfg.rules.rule("campaign")
        self.c_source = cfg.rules.rule("source")
        self.c_disp = cfg.rules.rule("disposition")
        self.c_date = cfg.rules.rule("registration_date")
        self.c_verif = cfg.rules.rule("verification")
        self.c_form = cfg.rules.rule("form_status")
        self.c_owner = cfg.rules.rule("lead_owner")
        self.c_program = cfg.rules.rule("program")
        self.c_campus = cfg.rules.rule("campus")

        # excel_compat quirks, already gated on the active mode
        self.xc = cfg.rules.excel_compat_enabled()
        self.xc_blank_value = cfg.rules.excel_quirk("matched_blank_lookup_value", None)
        self.xc_blank_fields = set(
            cfg.rules.excel_quirk("matched_blank_lookup_fields", []) or [])
        self.xc_claim_blank = cfg.rules.excel_quirk("priority_claim_blank_value", None)
        self.xc_passthrough_zero = bool(
            cfg.rules.excel_quirk("passthrough_blank_as_zero", False))

        # combined Form Initiated detection (W010) - independent of mode
        form_block = cfg.rules.section("form_status")
        self.form_separators = tuple(form_block.get(
            "combined_value_separators", form_status_rule.DEFAULT_SEPARATORS))
        self.warn_combined = form_block.get("warn_on_combined_value", True)

        self.max_warned_output_rows = MAX_WARNED_OUTPUT_ROWS
        self.warned_output_rows: set[int] = set()
        self.warned_output_rows_truncated = False
        self.stats = self._fresh_stats()

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _fresh_stats() -> dict:
        return {"total_leads": 0, "total_applications": 0, "matched_leads": 0,
                "unmatched_leads": 0, "duplicate_application_matches": 0,
                "duplicate_lead_emails": 0, "missing_emails": 0,
                "unmatched_applications": 0, "master_records": 0,
                "distinct_matched_emails": 0,
                "verification_distribution": {}, "form_status_distribution": {}}

    @staticmethod
    def _is_blank(value) -> bool:
        """Excel-empty: an empty cell. Whitespace text is a real value."""
        return value is None or value == ""

    def _app_value(self, app: dict | None, field: str, field_id: str, unmatched: str):
        """One application-sourced Master cell (E, F, Q, S, X, Y)."""
        if app is not None:
            value = app.get(field)
            if not self._is_blank(value):
                return value
            # matched but the looked-up cell is empty
            if field_id == "priority_claim" and self.xc_claim_blank is not None:
                return self.xc_claim_blank
            if self.xc_blank_value is not None and field_id in self.xc_blank_fields:
                return self.xc_blank_value
            return value
        if unmatched == "na":
            return NA_SENTINEL if self.unmatched.get("application_fields") == "reference_na" else None
        if unmatched == "zero":
            return self.unmatched.get("priority_claim", 0)
        return None

    def _passthrough(self, value):
        if self.xc_passthrough_zero and self._is_blank(value):
            return 0
        return value

    # --------------------------------------------------------------- public

    def process(self, leads: Iterable[dict], applications: list[dict],
                progress=None) -> dict:
        """Materialize every Master row (tests, regression, Mode-3 reuse)."""
        rows = list(self.iter_rows(leads, applications, progress))
        return {"rows": rows, "warnings": self.warnings.as_list(),
                "warnings_report": self.warnings.report(), "stats": self.stats}

    def iter_rows(self, leads: Iterable[dict], applications: list[dict],
                  progress=None, progress_interval: int = 500) -> Iterator[dict]:
        """Stream Master rows, one per lead, in the original lead order.

        The application index is built first (applications are the small
        side), then leads are consumed lazily, so a 70k-row lead sheet never
        has to be materialized.

        ``progress`` is an OPTIONAL ``callable(rows_done)`` invoked every
        ``progress_interval`` rows (and once at the end). It is the pipeline's
        only progress and cancellation point: raising from it - as
        ProgressReporter does on cancel - aborts the pass. With progress=None
        the loop is exactly what it was before.
        """
        index = build_application_index(applications, self.app_key)
        stats = self.stats = self._fresh_stats()
        stats["total_applications"] = len(applications)
        verif_dist = stats["verification_distribution"]
        form_dist = stats["form_status_distribution"]
        self.warned_output_rows = set()
        self.warned_output_rows_truncated = False

        seen_emails: set[str] = set()
        matched_app_emails: set[str] = set()

        for i, lead in enumerate(leads):
            rownum = lead.get("__row__", i + 2)
            stats["total_leads"] += 1
            warnings_before = self.warnings.total
            email = normalize_email(lead.get("registered_email"))

            if not email:
                stats["missing_emails"] += 1
                self.warnings.add("W001", rownum, "registered_email")
            elif email in seen_emails:
                stats["duplicate_lead_emails"] += 1
                if self.warn_duplicate_leads:
                    self.warnings.add("W002", rownum, "registered_email")
            if email:
                seen_emails.add(email)

            matches = index.get(email, []) if email else []
            app, is_dup = select_application(matches, self.match_policy)
            if app is not None:
                stats["matched_leads"] += 1
                matched_app_emails.add(email)
                if is_dup:
                    stats["duplicate_application_matches"] += 1
                    self.warnings.add("W003", rownum, "registered_email",
                                      context={"candidates": len(matches),
                                               "policy": self.match_policy})
            else:
                stats["unmatched_leads"] += 1

            rec = self._build_row(lead, app, rownum)

            # distributions for the API summary (cheap, one key per row)
            _bump(verif_dist, rec.get("verification_final"))
            _bump(form_dist, rec.get("form_initiated_final"))

            # Every warning for this lead has been recorded by now (the
            # matching warnings above, the rule warnings inside _build_row),
            # so the output row ordinal can be linked to them here. This is
            # what the API's warnings-only preview filter needs.
            if self.warnings.total > warnings_before:
                if len(self.warned_output_rows) < self.max_warned_output_rows:
                    self.warned_output_rows.add(stats["total_leads"])
                else:
                    self.warned_output_rows_truncated = True

            if progress is not None and stats["total_leads"] % progress_interval == 0:
                progress(stats["total_leads"])

            yield rec

        if progress is not None:
            progress(stats["total_leads"])

        stats["distinct_matched_emails"] = len(matched_app_emails)
        stats["master_records"] = stats["total_leads"]

        # application-only records (W009): present in the application sheet but
        # matching no lead, so they never appear in the Master.
        app_only = 0
        for app in applications:
            email = normalize_email(app.get(self.app_key))
            if email and email not in matched_app_emails:
                app_only += 1
                if self.warn_app_without_lead:
                    self.warnings.add("W009", app.get("__row__"),
                                      self.app_key, scope="application")
        stats["unmatched_applications"] = app_only

    # ------------------------------------------------------------- one row

    def _build_row(self, lead: dict, app: dict | None, rownum: int) -> dict:
        rec: dict = {}
        lead_nf = lead.get("__nf__") or {}
        app_nf = (app.get("__nf__") or {}) if app else {}
        rec["__nf__"] = {}

        # pass 1: direct lead / application columns
        for col in self.master_cols:
            origin = col["origin"]
            fid = col["field_id"]
            if origin["type"] == "lead":
                rec[fid] = self._passthrough(lead.get(origin["field"]))
                if origin["field"] in lead_nf:
                    rec["__nf__"][fid] = lead_nf[origin["field"]]
            elif origin["type"] == "app":
                rec[fid] = self._app_value(app, origin["field"], fid,
                                           origin.get("unmatched", ""))
                if origin["field"] in app_nf:
                    rec["__nf__"][fid] = app_nf[origin["field"]]

        def warn(code, field):
            self.warnings.add(code, rownum, field)

        # pass 2: derived columns, in dependency order
        # BR-02 + BR-03 come from the one shared Source mapping, so Master Z,
        # AA, AB and AD can never disagree with the CRM Upload's Source.
        sm = source_rule.map_source(lead, rec["priority_claim"], self.c_campaign,
                                    self.c_source, self.missing)
        rec["sou"], rec["med"], rec["camp"] = sm.source, sm.medium, sm.campaign

        rec["campus_final"], w = campus_rule.resolve_campus(
            rec.get("campus"), self.c_campus)
        warn(w, "campus_final")

        rec["source_final"] = sm.final
        warn(sm.warning, "source_final")

        rec["disposition"], w = disposition_rule.resolve_disposition(
            rec["lead_stage"], rec["l3_calling_stage"], rec["l1_calling_stage"],
            self.c_disp, self.missing)
        warn(w, "disposition")

        rec["final_registration_date"], w = date_rule.extract_registration_date(
            rec["user_registration_date"], self.c_date)
        warn(w, "final_registration_date")

        rec["verification_final"], w = verification_rule.resolve_verification(
            rec["email_verification_status"], rec["mobile_verification_status"],
            self.c_verif)
        warn(w, "verification_final")

        if self.warn_combined and form_status_rule.is_combined(
                rec["original_form_initiated"], self.form_separators):
            self.warnings.add(
                "W010", rownum, "original_form_initiated",
                context={"values": form_status_rule.split_combined(
                    rec["original_form_initiated"], self.form_separators)})

        rec["form_initiated_final"], w = form_status_rule.resolve_form_status(
            rec, self.c_form, self.missing)
        warn(w, "form_initiated_final")

        rec["lead_owner_final"], w = owner_rule.resolve_owner(
            rec["original_lead_owner"], self.c_owner, self.missing)
        warn(w, "lead_owner_final")

        rec["program_final"], w = program_rule.resolve_program(
            rec["original_program"], rec["select_program"], self.c_program,
            self.missing)
        warn(w, "program_final")

        return rec
