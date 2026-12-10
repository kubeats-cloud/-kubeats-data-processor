/**
 * Types mirroring the Phase 2 contract at /openapi.json.
 *
 * Fields the backend declares as loose objects (`progress`, `counts`,
 * `mapped`, `open_decisions`, ...) are typed here from their observed runtime
 * shape, with index signatures where the backend sets
 * `additionalProperties: true` - so a new engine stat appears in the UI
 * without a type error, and nothing is silently dropped.
 */

// ---------------------------------------------------------------- job basics

export const JOB_MODES = ["two", "combined", "convert"] as const;
export type JobMode = (typeof JOB_MODES)[number];

export const JOB_STATES = [
  "created",
  "uploaded",
  "mapped",
  "validated",
  "queued",
  "processing",
  "completed",
  "review_required",
  "failed",
  "cancelled",
] as const;
export type JobState = (typeof JOB_STATES)[number];

/** Logical upload slots, by mode. */
export const MODE_SLOTS: Record<JobMode, readonly UploadSlot[]> = {
  two: ["leads", "applications"],
  combined: ["workbook"],
  convert: ["master"],
};
export type UploadSlot = "leads" | "applications" | "workbook" | "master";

/** Download targets as URL segments. */
export type DownloadKind = "master" | "upload" | "report";

/**
 * `available_downloads` entries are URL segments, so each maps to itself.
 *
 * Phase 4 aligned the API on the segments (regression finding 14); Phase 3
 * shipped against a backend that sent the internal output key instead, where
 * the report was `warnings_report` but its route was `/download/report`. The
 * legacy key stays mapped so an older backend still works, and so an unknown
 * value still resolves to `undefined` and is dropped rather than becoming a
 * 404 download button.
 */
export const DOWNLOAD_KEY_TO_KIND: Record<string, DownloadKind> = {
  master: "master",
  upload: "upload",
  report: "report",
  warnings_report: "report",
};

// ------------------------------------------------------------------- errors

/** The single error body every non-2xx response uses. */
export interface ErrorBody {
  code: string;
  title?: string;
  message: string;
  hint?: string;
  context?: Record<string, unknown>;
}

export type DiagnosticSeverity = "low" | "medium" | "high";

// -------------------------------------------------------------------- jobs

export interface UploadedFileOut {
  slot: string;
  original_name: string;
  stored_name: string;
  size_bytes: number;
  fingerprint: string;
  uploaded_at: string;
}

export interface WarningCount {
  code: string;
  count: number;
  title?: string;
  severity?: string;
  scope?: string;
  [extra: string]: unknown;
}

export interface WarningTotals {
  total?: number;
  distinct_codes?: number;
  by_code?: WarningCount[];
}

/**
 * Real progress, as produced by the backend's ProgressReporter.
 *
 * `rows_total` is an ESTIMATE from the sheet's declared dimension until the
 * pass ends - `rows_total_is_estimate` says which. `fused_substages` is
 * non-empty only during `processing_rows`, where matching, rule application
 * and both writers advance together rather than as separate stages.
 */
export interface JobProgress {
  stage?: string | null;
  stage_label?: string;
  stage_index?: number;
  stage_count?: number;
  completed_stages?: string[];
  fused_substages?: string[];
  rows_done?: number;
  rows_total?: number | null;
  rows_total_is_estimate?: boolean;
  percent?: number;
  cancel_requested?: boolean;
}

/** Engine counts. Distribution maps arrive alongside the scalar counts. */
export interface JobCounts {
  total_leads?: number;
  total_applications?: number;
  matched_leads?: number;
  unmatched_leads?: number;
  duplicate_application_matches?: number;
  duplicate_lead_emails?: number;
  missing_emails?: number;
  unmatched_applications?: number;
  master_records?: number;
  distinct_matched_emails?: number;
  upload_records?: number;
  master_columns?: number;
  upload_columns?: number;
  mode?: string;
  excel_compat?: boolean;
  verification_distribution?: Record<string, number>;
  form_status_distribution?: Record<string, number>;
  [extra: string]: unknown;
}

export interface JobOut {
  job_id: string;
  mode: string;
  state: JobState;
  created_at: string;
  updated_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  rule_mode: string;
  rule_version?: string;
  excel_compat?: boolean;
  diagnostics_version?: string;
  input_fingerprint?: string;
  files?: UploadedFileOut[];
  required_slots?: string[];
  missing_slots?: string[];
  sheet_selection?: Record<string, string>;
  progress?: JobProgress;
  counts?: JobCounts;
  warning_totals?: WarningTotals;
  available_downloads?: string[];
  cancel_requested?: boolean;
  error?: ErrorBody | null;
  notes?: string[];
  [extra: string]: unknown;
}

export interface JobListOut {
  jobs: JobOut[];
  total: number;
}

export interface CreateJobRequest {
  mode: JobMode;
}

// ------------------------------------------------------------------ sheets

/** One sheet scored against one canonical field set. */
export interface SheetCandidate {
  sheet: string;
  matched_fields: number;
  total_fields: number;
  required_ok: boolean;
  matched_field_ids?: string[];
}

/**
 * How one kind of sheet was identified, and what else was plausible.
 *
 * `method` is "explicit" (the operator picked it), "name" (a tab name matched
 * an alias), "content" (the header row matched the field set) or
 * "single_sheet" (the workbook's only non-empty sheet); null when nothing
 * matched. `ambiguous` means two sheets scored equally on content - the cue to
 * offer a picker, answered by POST /jobs/{id}/mapping `sheets`.
 */
export interface SheetDetection {
  sheet?: string | null;
  method?: string | null;
  ambiguous?: boolean;
  selected?: string | null;
  candidates?: SheetCandidate[];
}

export interface SheetInfo {
  slot: string;
  sheets: string[];
  /** Sheets with a real header row; the only detection candidates. */
  non_empty_sheets?: string[];
  /** Row count from the sheet's DECLARED dimension - an estimate. */
  declared_data_rows?: Record<string, number | null>;
  detected?: Record<string, string | null>;
  /** Keyed "leads" / "applications"; see SheetDetection. */
  detection?: Record<string, SheetDetection>;
  selected?: string | null;
}

export interface SheetsOut {
  job_id: string;
  mode: string;
  files: SheetInfo[];
}

// ----------------------------------------------------------------- columns

export type MappingMatch = "exact" | "normalized" | "override";

export interface MappedColumn {
  index: number;
  header: string;
  match: MappingMatch | string;
}

export interface AmbiguityCandidate {
  index: number;
  header: string;
  alias: string;
  rank: number;
  exact: boolean;
}

export interface UnmappedHeader {
  index: number;
  header: string;
}

/** One side of a column mapping. `kind` is lead | application | master. */
export interface ColumnSheetOut {
  kind: string;
  slot: string;
  sheet?: string | null;
  headers?: (string | null)[];
  mapped?: Record<string, MappedColumn>;
  ambiguous?: Record<string, AmbiguityCandidate[]>;
  unmapped_headers?: UnmappedHeader[];
  missing_required?: string[];
  /** Lead side only: the pre-split Sou/Med/Camp columns found by position. */
  presplit_columns?: Record<string, number> | null;
  overrides?: Record<string, number>;
  known_fields?: string[];
  /** convert mode only */
  addressed_by?: string;
  expected_columns?: number;
  schema_mismatches?: SchemaMismatch[];
  schema_ok?: boolean;
  [extra: string]: unknown;
}

export interface SchemaMismatch {
  position: number;
  expected: string;
  found: string | null;
}

export interface ColumnsOut {
  job_id: string;
  mode: string;
  on_ambiguous: string;
  sheets: ColumnSheetOut[];
}

export interface SheetSelection {
  lead_sheet?: string | null;
  application_sheet?: string | null;
  master_sheet?: string | null;
}

export interface MappingRequest {
  sheets?: SheetSelection | null;
  /** { lead: { field_id: columnIndex }, application: { ... } } */
  columns?: Record<string, Record<string, number>> | null;
}

// -------------------------------------------------------------- validation

export interface ValidationCheck {
  kind: string;
  slot: string;
  sheet?: string | null;
  ok: boolean;
  declared_data_rows?: number | null;
  mapped_fields?: string[];
  unmapped_headers?: string[];
  addressed_by?: string;
  code?: string;
  [extra: string]: unknown;
}

export interface WarningCatalogEntry {
  code: string;
  title: string;
  severity: string;
  scope: string;
  [extra: string]: unknown;
}

/**
 * An unresolved reconciliation item from docs/regression_findings.md, carrying
 * the value the run actually assumed. The API reports these; it never
 * resolves them, and neither does this UI.
 */
export interface OpenDecision {
  id: string;
  title: string;
  setting: string;
  doc_ref: string;
  summary: string;
  current_value: unknown;
  [extra: string]: unknown;
}

export interface ValidationOut {
  job_id: string;
  mode: string;
  ok: boolean;
  errors?: ErrorBody[];
  checks?: ValidationCheck[];
  rule_mode: string;
  excel_compat: boolean;
  diagnostics_version: string;
  warning_catalog?: WarningCatalogEntry[];
  open_decisions?: OpenDecision[];
  [extra: string]: unknown;
}

// ----------------------------------------------------------------- summary

export interface IntegrityCheck {
  /** Absolute server path. Never rendered - see docs/regression_findings.md. */
  path?: string;
  sheet: string;
  columns: number;
  rows: number | null;
  verified: boolean;
}

export interface Benchmark {
  seconds?: number;
  rows?: number;
  applications?: number;
  rows_per_second?: number;
  peak_process_mb?: number;
  peak_python_mb?: number;
  phases?: Record<string, number>;
  pid?: number;
  timings_inflated_by_tracemalloc?: boolean;
  [extra: string]: unknown;
}

export interface SummaryOut {
  job_id: string;
  mode: string;
  state: JobState;
  rule_mode: string;
  rule_version?: string;
  excel_compat?: boolean;
  diagnostics_version?: string;
  input_fingerprint?: string;
  counts?: Record<string, number>;
  distributions?: Record<string, Record<string, number>>;
  warnings?: WarningCount[];
  warning_total?: number;
  integrity?: Record<string, IntegrityCheck>;
  benchmark?: Benchmark;
  open_decisions?: OpenDecision[];
  [extra: string]: unknown;
}

// ---------------------------------------------------------------- warnings

export interface WarningItem {
  code: string;
  scope?: string;
  /** 1-based row in the SOURCE sheet (header included), not the output row. */
  row?: number | null;
  field?: string | null;
  title?: string;
  severity?: string;
  context?: Record<string, unknown> | null;
  [extra: string]: unknown;
}

export interface WarningsOut {
  job_id: string;
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  returned: number;
  items: WarningItem[];
  by_code?: WarningCount[];
  items_truncated?: boolean;
  items_retained?: number;
  max_retained?: number;
}

export interface WarningsQuery {
  page?: number;
  page_size?: number;
  code?: string;
  severity?: string;
}

// ----------------------------------------------------------------- preview

export type PreviewTarget = "master" | "upload";

export interface PreviewRow {
  /** 1-based ordinal among DATA rows of the generated file. */
  row: number;
  values: unknown[];
}

export interface PreviewOut {
  job_id: string;
  target: string;
  sheet: string;
  headers: unknown[];
  rows: PreviewRow[];
  page: number;
  page_size: number;
  total: number;
  /** False when `total` is a lower bound (an early-exit filtered scan). */
  total_is_exact: boolean;
  total_pages: number;
  returned: number;
  filtered: boolean;
  warnings_only?: boolean;
  search?: string | null;
  warned_rows_truncated?: boolean;
}

export interface PreviewQuery {
  page?: number;
  page_size?: number;
  search?: string | null;
  warnings_only?: boolean;
}

// ------------------------------------------------------------ misc results

export interface ProcessAcceptedOut {
  job_id: string;
  state: JobState;
  queued?: boolean;
  status_url: string;
  message?: string;
}

export interface CancelOut {
  job_id: string;
  state: JobState;
  cancel_requested: boolean;
  signalled_running_job: boolean;
}

export interface DeleteOut {
  job_id: string;
  deleted: boolean;
  directory_removed: boolean;
  /** Absolute server path. Never rendered. */
  directory: string;
}

export interface HealthSettings {
  storage_dir?: string;
  max_upload_mb?: number;
  job_retention_hours?: number;
  rule_mode?: string | null;
  cors_origins?: string[];
  auth_enabled?: boolean;
  worker_threads?: number;
  [extra: string]: unknown;
}

export interface HealthOut {
  status: "ok";
  api_version: string;
  rule_mode: string;
  rule_version: string;
  diagnostics_version: string;
  excel_compat: boolean;
  master_columns: number;
  upload_columns: number;
  jobs: number;
  settings: HealthSettings;
}

export interface DiagnosticsCatalogEntry {
  title: string;
  message: string;
  hint?: string;
  severity?: string;
  scope?: string;
}

export interface DiagnosticsOut {
  version: string;
  errors: Record<string, DiagnosticsCatalogEntry>;
  warnings: Record<string, DiagnosticsCatalogEntry>;
  open_decisions: OpenDecision[];
}
