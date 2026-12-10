import {
  ArrowRight,
  Ban,
  Check,
  Loader2,
  Play,
  ShieldCheck,
  Table2,
} from "lucide-react";
import * as React from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobStateBadge } from "@/components/jobs/JobStateBadge";
import { ProgressPanel } from "@/components/jobs/ProgressPanel";
import { PageHeader } from "@/components/layout/PageHeader";
import { ColumnMappingTable } from "@/components/mapping/ColumnMappingTable";
import { MappingNotices } from "@/components/mapping/MappingNotices";
import { MasterSchemaPanel } from "@/components/mapping/MasterSchemaPanel";
import { ValidationPanel } from "@/components/mapping/ValidationPanel";
import { ExportPanel } from "@/components/reports/ExportPanel";
import { ReviewBanner } from "@/components/reports/ReviewBanner";
import { UploadPanel } from "@/components/upload/UploadPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useCancelJob,
  useColumns,
  useJobStatus,
  useProcessJob,
  useSetMapping,
  useValidateJob,
} from "@/hooks/useJobs";
import type {
  JobMode,
  MappingRequest,
  SheetSelection,
  UploadSlot,
  ValidationOut,
} from "@/types/api";
import { cn } from "@/utils/cn";
import {
  MODE_META,
  WIZARD_STEPS,
  canEditInputs,
  canProcess,
  isActive,
  isTerminal,
  wizardStepFor,
  type WizardStep,
} from "@/utils/jobState";

/** Which sheet-selection key a slot writes to. */
const SLOT_SHEET_KEY: Record<UploadSlot, keyof SheetSelection> = {
  leads: "lead_sheet",
  applications: "application_sheet",
  workbook: "lead_sheet",
  master: "master_sheet",
};

/**
 * The upload → mapping → processing → results wizard.
 *
 * The job id is in the URL, so a refresh resumes at the step the job's own
 * state implies - no client-side progress is kept anywhere.
 */
export function JobWizardPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const navigate = useNavigate();

  const status = useJobStatus(jobId);
  const job = status.data;
  const columns = useColumns(jobId, Boolean(job) && (job?.files?.length ?? 0) > 0);
  const setMapping = useSetMapping(jobId);
  const validate = useValidateJob(jobId);
  const process = useProcessJob(jobId);
  const cancel = useCancelJob(jobId);

  const [validation, setValidation] = React.useState<ValidationOut | undefined>();
  const [pendingOverrides, setPendingOverrides] = React.useState<
    Record<string, Record<string, number>>
  >({});
  const [pendingSheets, setPendingSheets] = React.useState<SheetSelection>({});
  const [manualStep, setManualStep] = React.useState<WizardStep | null>(null);

  const derivedStep = job ? wizardStepFor(job.state) : "upload";
  const step = manualStep ?? derivedStep;

  // when the job advances on its own (processing finishes), follow it
  React.useEffect(() => {
    setManualStep(null);
  }, [derivedStep]);

  if (status.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (status.isError || !job) {
    return (
      <>
        <PageHeader title="Job" />
        <ErrorCallout error={status.error} />
        <Button asChild variant="outline" className="mt-4">
          <Link to="/">Back to dashboard</Link>
        </Button>
      </>
    );
  }

  const editable = canEditInputs(job.state);
  const running = isActive(job.state);
  const finished = isTerminal(job.state);

  // In combined mode the lead and application sides share one slot, so take
  // the lead side's width rather than whichever resolved last.
  const columnCounts: Record<string, number> = {};
  for (const sheet of columns.data?.sheets ?? []) {
    const width = (sheet.headers ?? []).length;
    if (columnCounts[sheet.slot] === undefined || sheet.kind === "lead") {
      columnCounts[sheet.slot] = width;
    }
  }

  const handleSheetChange = (slot: UploadSlot, sheet: string) => {
    setPendingSheets((previous) => ({
      ...previous,
      [SLOT_SHEET_KEY[slot]]: sheet,
    }));
  };

  const handleOverride = (kind: string, fieldId: string, index: number | null) => {
    setPendingOverrides((previous) => {
      const forKind = { ...(previous[kind] ?? {}) };
      if (index === null) delete forKind[fieldId];
      else forKind[fieldId] = index;
      return { ...previous, [kind]: forKind };
    });
  };

  const hasPendingMapping =
    Object.keys(pendingSheets).length > 0 ||
    Object.values(pendingOverrides).some((entry) => Object.keys(entry).length > 0);

  const confirmMapping = () => {
    const payload: MappingRequest = {};
    if (Object.keys(pendingSheets).length > 0) payload.sheets = pendingSheets;
    const columnsPayload = Object.fromEntries(
      Object.entries(pendingOverrides).filter(
        ([, overrides]) => Object.keys(overrides).length > 0,
      ),
    );
    if (Object.keys(columnsPayload).length > 0) payload.columns = columnsPayload;

    setMapping.mutate(payload, {
      onSuccess: () => {
        setValidation(undefined);
        setPendingSheets({});
        setPendingOverrides({});
      },
    });
  };

  const runValidation = () => {
    validate.mutate(undefined, { onSuccess: (result) => setValidation(result) });
  };

  const startProcessing = () => {
    process.mutate(undefined, { onSuccess: () => setManualStep("processing") });
  };

  return (
    <>
      <PageHeader
        title={MODE_META[job.mode as JobMode]?.label ?? job.mode}
        description={MODE_META[job.mode as JobMode]?.description}
        actions={
          <div className="flex items-center gap-2">
            <JobStateBadge state={job.state} />
            {running ? (
              <Button
                variant="outline"
                onClick={() => cancel.mutate()}
                disabled={cancel.isPending || job.cancel_requested}
              >
                {cancel.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden="true" />
                ) : (
                  <Ban aria-hidden="true" />
                )}
                {job.cancel_requested ? "Cancelling…" : "Cancel"}
              </Button>
            ) : null}
            {finished && job.state !== "cancelled" && job.state !== "failed" ? (
              <Button asChild variant="accent">
                <Link to={`/jobs/${job.job_id}/preview`}>
                  <Table2 aria-hidden="true" />
                  Preview data
                </Link>
              </Button>
            ) : null}
          </div>
        }
      >
        <Stepper current={step} onSelect={setManualStep} job={job} />
      </PageHeader>

      <div className="space-y-6">
        {job.error ? <ReviewBanner job={job} /> : null}

        {step === "upload" ? (
          <UploadPanel
            job={job}
            columnCounts={columnCounts}
            onSheetChange={handleSheetChange}
          />
        ) : null}

        {step === "mapping" ? (
          <div className="space-y-6">
            <UploadPanel
              job={job}
              columnCounts={columnCounts}
              onSheetChange={handleSheetChange}
            />

            <Card>
              <CardHeader className="flex-row items-start justify-between gap-3">
                <div className="space-y-1">
                  <CardTitle>Sheet &amp; column mapping</CardTitle>
                  <CardDescription>
                    The engine proposed this mapping from the configured aliases.
                    Override anything that looks wrong, then confirm.
                  </CardDescription>
                </div>
                <Button
                  onClick={confirmMapping}
                  disabled={!editable || setMapping.isPending || !hasPendingMapping}
                  variant={hasPendingMapping ? "accent" : "outline"}
                >
                  {setMapping.isPending ? (
                    <Loader2 className="animate-spin" aria-hidden="true" />
                  ) : (
                    <ShieldCheck aria-hidden="true" />
                  )}
                  {hasPendingMapping ? "Confirm mapping" : "No changes to confirm"}
                </Button>
              </CardHeader>
              <CardContent className="space-y-6">
                {setMapping.isError ? <ErrorCallout error={setMapping.error} /> : null}
                {columns.isPending ? (
                  <Skeleton className="h-48 w-full" />
                ) : columns.isError ? (
                  <ErrorCallout error={columns.error} />
                ) : (
                  (columns.data?.sheets ?? []).map((sheet) => (
                    <section key={`${sheet.kind}-${sheet.slot}`} className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold capitalize">
                          {sheet.kind} side
                        </h3>
                        {sheet.sheet ? (
                          <Badge variant="outline">{sheet.sheet}</Badge>
                        ) : (
                          <Badge variant="danger">sheet not detected</Badge>
                        )}
                      </div>
                      {sheet.kind === "master" ? (
                        <MasterSchemaPanel sheet={sheet} />
                      ) : (
                        <>
                          <MappingNotices sheet={sheet} />
                          <ColumnMappingTable
                            sheet={sheet}
                            overrides={pendingOverrides[sheet.kind] ?? {}}
                            onOverride={(field, index) =>
                              handleOverride(sheet.kind, field, index)
                            }
                            disabled={!editable}
                          />
                        </>
                      )}
                    </section>
                  ))
                )}
              </CardContent>
            </Card>

            <ValidationPanel
              validation={validation}
              isPending={validate.isPending}
              onValidate={runValidation}
              disabled={!editable}
            />
            {validate.isError ? <ErrorCallout error={validate.error} /> : null}

            <Card>
              <CardHeader className="flex-row items-center justify-between gap-3">
                <div className="space-y-1">
                  <CardTitle>Process</CardTitle>
                  <CardDescription>
                    Runs in the background on the server. You can leave this page
                    and come back — the job id is in the URL.
                  </CardDescription>
                </div>
                <Button
                  onClick={startProcessing}
                  disabled={!canProcess(job) || process.isPending}
                  variant="accent"
                  size="lg"
                >
                  {process.isPending ? (
                    <Loader2 className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Play aria-hidden="true" />
                  )}
                  Start processing
                </Button>
              </CardHeader>
              {process.isError ? (
                <CardContent>
                  <ErrorCallout error={process.error} />
                </CardContent>
              ) : null}
              {!canProcess(job) ? (
                <CardContent>
                  <p className="text-sm text-muted-foreground">
                    {(job.missing_slots?.length ?? 0) > 0
                      ? `Upload the missing file(s) first: ${job.missing_slots?.join(", ")}.`
                      : `Processing is not available while the job is ${job.state.replace("_", " ")}.`}
                  </p>
                </CardContent>
              ) : null}
            </Card>
          </div>
        ) : null}

        {step === "processing" ? (
          <Card>
            <CardHeader>
              <CardTitle>Processing</CardTitle>
              <CardDescription>
                Progress below is real: stages the engine has entered and rows it
                has actually streamed.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {cancel.isError ? <ErrorCallout error={cancel.error} className="mb-4" /> : null}
              <ProgressPanel job={job} />
            </CardContent>
          </Card>
        ) : null}

        {step === "results" ? (
          <div className="space-y-6">
            <ReviewBanner job={job} />
            <Card>
              <CardHeader>
                <CardTitle>Run</CardTitle>
                <CardDescription>What the engine did for this job.</CardDescription>
              </CardHeader>
              <CardContent>
                <ProgressPanel job={job} />
              </CardContent>
            </Card>
            <ExportPanel job={job} />
            <div className="flex flex-wrap gap-2">
              <Button asChild variant="outline">
                <Link to={`/jobs/${job.job_id}/preview`}>
                  <Table2 aria-hidden="true" />
                  Data preview
                </Link>
              </Button>
              <Button asChild variant="outline">
                <Link to={`/jobs/${job.job_id}/reports`}>
                  <ShieldCheck aria-hidden="true" />
                  Validation reports
                </Link>
              </Button>
              <Button variant="ghost" onClick={() => navigate("/")}>
                Back to dashboard
                <ArrowRight aria-hidden="true" />
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </>
  );
}

function Stepper({
  current,
  onSelect,
  job,
}: {
  current: WizardStep;
  onSelect: (step: WizardStep) => void;
  job: { state: import("@/types/api").JobState; files?: unknown[] };
}) {
  const reachable = (step: WizardStep): boolean => {
    if (step === "upload") return true;
    if (step === "mapping") return (job.files?.length ?? 0) > 0;
    if (step === "processing") return !["created", "uploaded"].includes(job.state);
    return isTerminal(job.state);
  };

  const currentIndex = WIZARD_STEPS.findIndex((entry) => entry.id === current);

  return (
    <ol className="flex flex-wrap items-center gap-x-3 gap-y-2" aria-label="Steps">
      {WIZARD_STEPS.map((entry, index) => {
        const active = entry.id === current;
        // "done" is a position in the wizard, not a claim about the engine -
        // the real stage progress is the ProgressPanel's job
        const done = index < currentIndex && reachable(entry.id);
        const enabled = reachable(entry.id);
        return (
          <li key={entry.id} className="flex items-center gap-3">
            {index > 0 ? (
              <span className="h-px w-6 bg-border-strong" aria-hidden="true" />
            ) : null}
            <button
              type="button"
              onClick={() => onSelect(entry.id)}
              disabled={!enabled}
              aria-current={active ? "step" : undefined}
              className={cn(
                "flex items-center gap-2 rounded-full py-1 pl-1 pr-3 text-sm font-semibold transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
                active
                  ? "text-primary-strong"
                  : enabled
                    ? "text-foreground hover:text-primary-strong"
                    : "cursor-not-allowed text-muted-foreground",
              )}
            >
              <span
                className={cn(
                  "flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                  done
                    ? "bg-success text-success-foreground"
                    : active
                      ? "bg-primary text-primary-foreground"
                      : "bg-secondary text-muted-foreground",
                )}
                aria-hidden="true"
              >
                {done ? <Check className="size-4" /> : index + 1}
              </span>
              {entry.label}
            </button>
          </li>
        );
      })}
    </ol>
  );
}
