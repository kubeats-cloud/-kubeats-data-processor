/**
 * Fixtures copied from REAL /api/v1 responses (captured against a running
 * backend), so a contract drift shows up as a failing test rather than as a
 * runtime surprise.
 */
import type {
  ColumnsOut,
  JobOut,
  PreviewOut,
  SheetsOut,
  SummaryOut,
  ValidationOut,
  WarningsOut,
} from "@/types/api";

export const JOB_ID = "4dda658ee6af4aca82472664ad76fb51";

export function makeJob(overrides: Partial<JobOut> = {}): JobOut {
  return {
    job_id: JOB_ID,
    mode: "combined",
    state: "review_required",
    created_at: "2026-12-10T00:00:00+00:00",
    updated_at: "2026-12-10T00:00:05+00:00",
    started_at: "2026-12-10T00:00:01+00:00",
    finished_at: "2026-12-10T00:00:04+00:00",
    rule_mode: "reference_exact",
    rule_version: "1.1.0",
    excel_compat: true,
    diagnostics_version: "1.1.0",
    input_fingerprint: "a".repeat(64),
    files: [
      {
        slot: "workbook",
        original_name: "probe.xlsx",
        stored_name: "input_workbook.xlsx",
        size_bytes: 7331,
        fingerprint: "b".repeat(64),
        uploaded_at: "2026-12-10T00:00:01+00:00",
      },
    ],
    required_slots: ["workbook"],
    missing_slots: [],
    sheet_selection: {
      lead_sheet: "Lead data dump",
      application_sheet: "Application Data Dump",
    },
    progress: {
      stage: null,
      stage_label: "Finished",
      stage_index: 5,
      stage_count: 5,
      completed_stages: [
        "validating_files",
        "mapping_columns",
        "building_email_index",
        "processing_rows",
        "verifying_outputs",
      ],
      fused_substages: [],
      rows_done: 6,
      rows_total: 6,
      rows_total_is_estimate: false,
      percent: 100,
      cancel_requested: false,
    },
    counts: {
      total_leads: 6,
      total_applications: 5,
      matched_leads: 4,
      unmatched_leads: 2,
      duplicate_application_matches: 2,
      duplicate_lead_emails: 1,
      missing_emails: 1,
      unmatched_applications: 1,
      master_records: 6,
      distinct_matched_emails: 3,
      upload_records: 6,
      master_columns: 36,
      upload_columns: 14,
      mode: "reference_exact",
      excel_compat: true,
    },
    warning_totals: {
      total: 7,
      distinct_codes: 6,
      by_code: [
        { code: "W001", count: 1, title: "Missing student email", severity: "high", scope: "lead" },
        { code: "W002", count: 1, title: "Duplicate lead email", severity: "low", scope: "lead" },
        { code: "W003", count: 2, title: "Multiple matching applications", severity: "medium", scope: "lead" },
        { code: "W008", count: 1, title: "Unrecognised verification status", severity: "medium", scope: "lead" },
        { code: "W009", count: 1, title: "Application without a lead", severity: "medium", scope: "application" },
        { code: "W010", count: 1, title: "Combined Form Initiated value", severity: "low", scope: "lead" },
      ],
    },
    available_downloads: ["master", "upload", "report"],
    cancel_requested: false,
    error: null,
    notes: ["high-severity warnings present; review before CRM upload"],
    ...overrides,
  };
}

/** Mid-run status with an ESTIMATED row total - the case the UI must not fake. */
export function makeProcessingJob(): JobOut {
  return makeJob({
    state: "processing",
    finished_at: null,
    available_downloads: [],
    notes: [],
    warning_totals: { total: 0, distinct_codes: 0, by_code: [] },
    counts: {},
    progress: {
      stage: "processing_rows",
      stage_label: "Matching, applying rules, generating Master + Upload",
      stage_index: 4,
      stage_count: 5,
      completed_stages: [
        "validating_files",
        "mapping_columns",
        "building_email_index",
      ],
      fused_substages: [
        "matching",
        "applying_rules",
        "generating_master",
        "generating_upload",
      ],
      rows_done: 1250,
      rows_total: 4000,
      rows_total_is_estimate: true,
      percent: 41.9,
      cancel_requested: false,
    },
  });
}

export const SHEETS: SheetsOut = {
  job_id: JOB_ID,
  mode: "combined",
  files: [
    {
      slot: "workbook",
      sheets: ["Lead data dump", "Application Data Dump"],
      declared_data_rows: { "Lead data dump": 6, "Application Data Dump": 5 },
      detected: {
        leads: "Lead data dump",
        applications: "Application Data Dump",
        master: null,
      },
      selected: null,
    },
  ],
};

export const COLUMNS: ColumnsOut = {
  job_id: JOB_ID,
  mode: "combined",
  on_ambiguous: "error",
  sheets: [
    {
      kind: "lead",
      slot: "workbook",
      sheet: "Lead data dump",
      headers: [
        "Registered Name",
        "Registered Mobile",
        "Registered Email",
        "Program",
        null,
      ],
      mapped: {
        registered_name: { index: 0, header: "Registered Name", match: "exact" },
        registered_mobile: { index: 1, header: "Registered Mobile", match: "exact" },
        registered_email: { index: 2, header: "Registered Email", match: "exact" },
        program: { index: 3, header: "Program", match: "normalized" },
      },
      ambiguous: {},
      unmapped_headers: [],
      missing_required: [],
      presplit_columns: { source: 19, medium: 20, campaign: 21 },
      overrides: {},
      known_fields: [
        "registered_name",
        "registered_mobile",
        "registered_email",
        "program",
      ],
    },
  ],
};

/** A lead sheet whose email column is missing and whose mobile is ambiguous. */
export const COLUMNS_WITH_PROBLEMS: ColumnsOut = {
  ...COLUMNS,
  sheets: [
    {
      ...COLUMNS.sheets[0]!,
      headers: ["Registered Name", "Mobile Number", "Mobile Number", "Program"],
      mapped: {
        registered_name: { index: 0, header: "Registered Name", match: "exact" },
        registered_mobile: { index: 1, header: "Mobile Number", match: "normalized" },
      },
      ambiguous: {
        registered_mobile: [
          { index: 1, header: "Mobile Number", alias: "Mobile Number", rank: 1, exact: true },
          { index: 2, header: "Mobile Number", alias: "Mobile Number", rank: 1, exact: true },
        ],
      },
      missing_required: ["registered_email"],
      presplit_columns: null,
    },
  ],
};

export const VALIDATION_OK: ValidationOut = {
  job_id: JOB_ID,
  mode: "combined",
  ok: true,
  errors: [],
  checks: [
    {
      kind: "lead",
      slot: "workbook",
      sheet: "Lead data dump",
      ok: true,
      declared_data_rows: 6,
      mapped_fields: ["registered_email", "registered_name"],
      unmapped_headers: [],
    },
  ],
  rule_mode: "reference_exact",
  excel_compat: true,
  diagnostics_version: "1.1.0",
  warning_catalog: [
    { code: "W001", title: "Missing student email", severity: "high", scope: "lead" },
  ],
  open_decisions: [
    {
      id: "OD-01",
      title: "Keep the Excel-fidelity quirks on for sign-off?",
      setting: "excel_compat.enabled",
      doc_ref: "regression_findings.md#1",
      summary: "On reproduces the reference byte-for-byte.",
      current_value: true,
    },
  ],
};

export const VALIDATION_E002: ValidationOut = {
  ...VALIDATION_OK,
  ok: false,
  errors: [
    {
      code: "E002",
      title: "Required email column not found",
      message:
        "The lead sheet 'Lead data dump' has no student email column. " +
        "Looked for: 'Registered Email', 'Email', 'Email ID'. " +
        "Found headers: 'Student Contact'.",
      hint: "Email is the only join key (BR-01); processing cannot continue without it.",
      context: { kind: "lead" },
    },
  ],
  checks: [{ kind: "lead", slot: "workbook", ok: false, code: "E002" }],
};

export function makePreview(overrides: Partial<PreviewOut> = {}): PreviewOut {
  return {
    job_id: JOB_ID,
    target: "master",
    sheet: "Raw data processing sheet",
    headers: ["Registered Name", "Mobile Number", "Email ID"],
    rows: [
      { row: 1, values: ["ALPHA", "`+91-9000000000", "a@example.com"] },
      { row: 2, values: ["NOEMAIL", "`+91-9000000001", null] },
      { row: 3, values: ["GAMMA", "`+91-9000000002", "c@example.com"] },
    ],
    page: 1,
    page_size: 50,
    total: 6,
    total_is_exact: true,
    total_pages: 1,
    returned: 3,
    filtered: false,
    warnings_only: false,
    search: null,
    warned_rows_truncated: false,
    ...overrides,
  };
}

export const WARNINGS: WarningsOut = {
  job_id: JOB_ID,
  page: 1,
  page_size: 50,
  total: 3,
  total_pages: 1,
  returned: 3,
  items: [
    {
      code: "W001",
      scope: "lead",
      row: 3,
      field: "registered_email",
      title: "Missing student email",
      severity: "high",
      context: null,
    },
    {
      code: "W003",
      scope: "lead",
      row: 5,
      field: "registered_email",
      title: "Multiple matching applications",
      severity: "medium",
      context: null,
    },
    {
      code: "W009",
      scope: "application",
      row: 6,
      field: "app_registered_email",
      title: "Application without a lead",
      severity: "medium",
      context: null,
    },
  ],
  by_code: [],
  items_truncated: false,
  items_retained: 3,
  max_retained: 5000,
};

export const SUMMARY: SummaryOut = {
  job_id: JOB_ID,
  mode: "combined",
  state: "review_required",
  rule_mode: "reference_exact",
  rule_version: "1.1.0",
  excel_compat: true,
  diagnostics_version: "1.1.0",
  input_fingerprint: "a".repeat(64),
  counts: {
    total_leads: 6,
    matched_leads: 4,
    unmatched_leads: 2,
    distinct_matched_emails: 3,
    duplicate_lead_emails: 1,
    duplicate_application_matches: 2,
    applications_without_lead: 1,
    missing_emails: 1,
    master_records: 6,
    upload_records: 6,
    master_columns: 36,
    upload_columns: 14,
  },
  distributions: {
    verification: { "BOTH VERIFIED": 5, "(blank)": 1 },
    form_status: { "FORM NOT INITIATED": 4, "ONLY FORM INITIATED": 1, "(blank)": 1 },
  },
  warnings: [],
  warning_total: 7,
  integrity: {
    master: {
      // the API returns an absolute server path here; the UI must not show it
      path: "C:\\Users\\someone\\storage\\job_x\\output\\Master_Working_File.xlsx",
      sheet: "Raw data processing sheet",
      columns: 36,
      rows: 6,
      verified: true,
    },
  },
  benchmark: {
    seconds: 0.12,
    rows: 6,
    rows_per_second: 50,
    peak_process_mb: 42.5,
    phases: { read_applications: 0.01 },
  },
  open_decisions: VALIDATION_OK.open_decisions,
};
