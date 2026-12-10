/**
 * Job lifecycle rules, mirrored from the backend so the UI can disable
 * actions that would be rejected rather than letting the user discover a 409.
 *
 * The backend remains the authority: every gate here corresponds to a check
 * in `app/services/job_service.py`, and a 409 is still handled gracefully if
 * the two ever drift.
 */
import type { JobMode, JobOut, JobState, UploadSlot } from "@/types/api";
import { DOWNLOAD_KEY_TO_KIND, MODE_SLOTS } from "@/types/api";
import type { DownloadKind } from "@/types/api";

/** Output files may be fetched in these states. */
export const DOWNLOADABLE_STATES: readonly JobState[] = [
  "completed",
  "review_required",
];

/** The job is finished, one way or another. */
export const TERMINAL_STATES: readonly JobState[] = [
  "completed",
  "review_required",
  "failed",
  "cancelled",
];

/** Processing may be started from these states. */
export const STARTABLE_STATES: readonly JobState[] = [
  "uploaded",
  "mapped",
  "validated",
];

/** Uploads and mapping changes are accepted in these states. */
export const EDITABLE_STATES: readonly JobState[] = [
  "created",
  "uploaded",
  "mapped",
  "validated",
];

/** The job is in flight. */
export const ACTIVE_STATES: readonly JobState[] = ["queued", "processing"];

export function isTerminal(state: JobState): boolean {
  return TERMINAL_STATES.includes(state);
}

export function isActive(state: JobState): boolean {
  return ACTIVE_STATES.includes(state);
}

export function canDownload(state: JobState): boolean {
  return DOWNLOADABLE_STATES.includes(state);
}

export function canEditInputs(state: JobState): boolean {
  return EDITABLE_STATES.includes(state);
}

export function canCancel(state: JobState): boolean {
  return !isTerminal(state);
}

/** Processing needs a startable state AND every required slot filled. */
export function canProcess(job: JobOut | undefined): boolean {
  if (!job) return false;
  if (!STARTABLE_STATES.includes(job.state)) return false;
  return (job.missing_slots?.length ?? 0) === 0;
}

export function requiredSlots(mode: string): readonly UploadSlot[] {
  return MODE_SLOTS[mode as JobMode] ?? [];
}

/** Which download kinds this job actually produced. */
export function availableDownloadKinds(job: JobOut | undefined): DownloadKind[] {
  if (!job || !canDownload(job.state)) return [];
  const kinds = (job.available_downloads ?? [])
    .map((key) => DOWNLOAD_KEY_TO_KIND[key])
    .filter((kind): kind is DownloadKind => Boolean(kind));
  // keep a stable, meaningful order rather than the server's key order
  const order: DownloadKind[] = ["master", "upload", "report"];
  return order.filter((kind) => kinds.includes(kind));
}

/** High-severity warnings are what put a finished job into review. */
export function highSeverityWarnings(job: JobOut | undefined) {
  return (job?.warning_totals?.by_code ?? []).filter(
    (entry) => entry.severity === "high" && entry.count > 0,
  );
}

export function needsReview(job: JobOut | undefined): boolean {
  return job?.state === "review_required";
}

// --------------------------------------------------------------- presentation

/**
 * `success` is separate from `accent` on purpose: a finished job is a GOOD
 * outcome and takes the green pill from the mockups, while the brand crimson
 * stays for actions and for the states that want attention.
 */
export type StateTone =
  | "neutral"
  | "info"
  | "accent"
  | "success"
  | "warning"
  | "danger";

interface StateMeta {
  label: string;
  tone: StateTone;
  description: string;
}

export const STATE_META: Record<JobState, StateMeta> = {
  created: {
    label: "Created",
    tone: "neutral",
    description: "Job created. Upload the input workbook(s) to continue.",
  },
  uploaded: {
    label: "Uploaded",
    tone: "info",
    description: "Files stored and structurally checked. Review the mapping next.",
  },
  mapped: {
    label: "Mapped",
    tone: "info",
    description: "Sheet and column mapping confirmed. Run validation next.",
  },
  validated: {
    label: "Validated",
    tone: "success",
    description: "Inputs passed validation. Ready to process.",
  },
  queued: {
    label: "Queued",
    tone: "info",
    description: "Waiting for a worker to pick the job up.",
  },
  processing: {
    label: "Processing",
    tone: "info",
    description: "Streaming rows through the rule engine.",
  },
  completed: {
    label: "Completed",
    tone: "success",
    description: "Both files generated and verified. Ready to download.",
  },
  review_required: {
    label: "Review required",
    tone: "warning",
    description:
      "Generated and verified, but high-severity warnings were raised. " +
      "Review them before uploading to the CRM.",
  },
  failed: {
    label: "Failed",
    tone: "danger",
    description: "Processing stopped on a blocking error.",
  },
  cancelled: {
    label: "Cancelled",
    tone: "neutral",
    description: "Cancelled before completion. No output files were produced.",
  },
};

/** The wizard step a job should resume at after a refresh. */
export type WizardStep = "upload" | "mapping" | "processing" | "results";

export function wizardStepFor(state: JobState): WizardStep {
  switch (state) {
    case "created":
      return "upload";
    case "uploaded":
    case "mapped":
    case "validated":
      return "mapping";
    case "queued":
    case "processing":
      return "processing";
    case "completed":
    case "review_required":
    case "failed":
    case "cancelled":
      return "results";
  }
}

export const WIZARD_STEPS: { id: WizardStep; label: string }[] = [
  { id: "upload", label: "Upload" },
  { id: "mapping", label: "Mapping & validation" },
  { id: "processing", label: "Processing" },
  { id: "results", label: "Results" },
];

/** Mode labels used in pickers and headers. */
export const MODE_META: Record<JobMode, { label: string; description: string }> = {
  two: {
    label: "Two separate files",
    description:
      "A Leads workbook and an Application workbook, matched on email.",
  },
  combined: {
    label: "One combined workbook",
    description: "A single workbook holding both the lead and application sheets.",
  },
  convert: {
    label: "Master → Upload only",
    description:
      "An existing 36-column Master Working File, converted to the 14-column " +
      "CRM upload file.",
  },
};

export const SLOT_META: Record<UploadSlot, { label: string; hint: string }> = {
  leads: { label: "Leads data", hint: "The lead export (one row per lead)." },
  applications: {
    label: "Application data",
    hint: "The application export, matched to leads by email.",
  },
  workbook: {
    label: "Combined workbook",
    hint: "One .xlsx holding both the lead and application sheets.",
  },
  master: {
    label: "Master Working File",
    hint: "An existing 36-column Master to convert.",
  },
};
