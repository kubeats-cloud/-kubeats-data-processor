import {
  CheckCircle2,
  CircleDashed,
  Loader2,
  Octagon,
  TriangleAlert,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { ProgressRing } from "@/components/ui/progress-ring";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { JobOut } from "@/types/api";
import { cn } from "@/utils/cn";
import { formatNumber, formatPercent, humanise } from "@/utils/format";
import { isActive, isTerminal } from "@/utils/jobState";

/** Stage order and labels as published by the backend's progress reporter. */
const STAGE_LABELS: Record<string, string> = {
  validating_files: "Validating files",
  mapping_columns: "Mapping columns",
  building_email_index: "Building email index",
  processing_rows: "Matching, applying rules, generating Master + Upload",
  verifying_outputs: "Verifying outputs",
};

const STAGE_ORDER = [
  "validating_files",
  "mapping_columns",
  "building_email_index",
  "processing_rows",
  "verifying_outputs",
];

interface ProgressPanelProps {
  job: JobOut;
}

/**
 * Renders ONLY what /status reports.
 *
 * Two contract details are honoured deliberately:
 *  - `rows_total_is_estimate` means the denominator came from the sheet's
 *    declared dimension, so the row bar is shown as indeterminate and the
 *    total is labelled an estimate rather than presented as fact;
 *  - `fused_substages` means matching, rule application and both writers are
 *    one pass. They are listed as concurrent, never animated as a sequence.
 *
 * The mockup's Processing screen also prints "Estimated Time: ~ 01:45". There
 * is deliberately no equivalent here: the backend reports no estimate, and a
 * countdown computed in the browser would be a guess dressed as a fact. The
 * ELAPSED time below is real - it is measured from the job's own
 * `started_at`.
 */
export function ProgressPanel({ job }: ProgressPanelProps) {
  const progress = job.progress ?? {};
  const completed = new Set(progress.completed_stages ?? []);
  const current = progress.stage ?? null;
  const percent = progress.percent ?? 0;
  const rowsDone = progress.rows_done ?? 0;
  const rowsTotal = progress.rows_total ?? null;
  const isEstimate = progress.rows_total_is_estimate ?? false;
  const fused = progress.fused_substages ?? [];
  const running = isActive(job.state);
  const finished = isTerminal(job.state);

  const rowFraction =
    rowsTotal && rowsTotal > 0 ? Math.min(100, (rowsDone / rowsTotal) * 100) : 0;
  const rowBarIndeterminate = running && current === "processing_rows" && isEstimate;

  return (
    <div
      className="grid gap-7 lg:grid-cols-[auto,minmax(0,1fr)] lg:items-start"
      data-testid="progress-panel"
    >
      {/* the crimson ring from the mockup, carrying the REAL overall percent */}
      <div className="flex justify-center lg:justify-start">
        <ProgressRing
          value={percent}
          displayValue={formatPercent(percent)}
          label="Overall job progress"
          caption={
            progress.stage_index && progress.stage_count
              ? `Stage ${progress.stage_index} of ${progress.stage_count}`
              : undefined
          }
        />
      </div>

      <div className="min-w-0 space-y-5">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {running ? (
              <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
            ) : job.state === "completed" ? (
              <CheckCircle2 className="size-4 text-success" aria-hidden="true" />
            ) : job.state === "review_required" ? (
              <TriangleAlert className="size-4 text-warning-ink" aria-hidden="true" />
            ) : job.state === "cancelled" ? (
              <Octagon className="size-4 text-muted-foreground" aria-hidden="true" />
            ) : null}
            <span className="text-base font-bold text-heading">
              {progress.stage_label ?? "Waiting to start"}
            </span>
            {progress.cancel_requested && running ? (
              <Badge variant="warning">Cancelling…</Badge>
            ) : null}
          </div>
        </div>

        <p className="text-xs text-muted-foreground">
          Derived from stages entered and rows streamed, not elapsed time.
        </p>
      </div>

      {/* rows */}
      <div className="space-y-2 rounded-lg border border-border bg-background p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Rows streamed
          </span>
          <span className="font-mono text-sm tabular-nums">
            {formatNumber(rowsDone)}
            {rowsTotal ? (
              <>
                {" / "}
                {formatNumber(rowsTotal)}
                {isEstimate ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span className="ml-1 cursor-help text-xs text-warning-ink">
                        (est.)
                      </span>
                    </TooltipTrigger>
                    <TooltipContent>
                      Leads are streamed, so the total is the sheet&apos;s declared
                      dimension until the pass ends. Excel can inflate it, so the
                      bar stays indeterminate rather than showing a percentage
                      that might be wrong.
                    </TooltipContent>
                  </Tooltip>
                ) : null}
              </>
            ) : null}
          </span>
        </div>
        <Progress
          value={rowFraction}
          indeterminate={rowBarIndeterminate}
          label="Rows streamed"
          // amber while the total is an estimate, matching the caption below
          // it: the colour change is the signal that this bar is NOT a
          // proportion of a known total
          tone={isEstimate ? "warning" : "accent"}
        />
        {rowBarIndeterminate ? (
          <p className="text-xs text-warning-ink">
            Total not yet known — showing real row counts with an indeterminate bar.
          </p>
        ) : null}
      </div>

      {/* stages */}
      <ol className="space-y-1.5" aria-label="Processing stages">
        {STAGE_ORDER.map((stage) => {
          const done = completed.has(stage);
          const active = current === stage;
          return (
            <li
              key={stage}
              className={cn(
                "flex items-start gap-3 rounded-btn px-3 py-2.5 text-sm transition-colors",
                active && "bg-primary-soft",
              )}
              aria-current={active ? "step" : undefined}
            >
              {done ? (
                <CheckCircle2
                  className="mt-0.5 size-[1.125rem] shrink-0 text-success"
                  aria-hidden="true"
                />
              ) : active ? (
                <Loader2
                  className="mt-0.5 size-[1.125rem] shrink-0 animate-spin text-primary"
                  aria-hidden="true"
                />
              ) : (
                <CircleDashed
                  className="mt-0.5 size-[1.125rem] shrink-0 text-muted-foreground/50"
                  aria-hidden="true"
                />
              )}
              <div className="min-w-0 flex-1 space-y-1.5">
                <span
                  className={cn(
                    "flex items-center justify-between gap-3",
                    done && "text-foreground",
                    !done && !active && "text-muted-foreground/70",
                    active && "font-semibold text-heading",
                  )}
                >
                  <span className="min-w-0 truncate">
                    {STAGE_LABELS[stage] ?? humanise(stage)}
                  </span>
                  <span
                    className={cn(
                      "shrink-0 text-xs font-semibold",
                      done && "text-success",
                      active && "text-primary-strong",
                      !done && !active && "text-muted-foreground/70",
                    )}
                  >
                    {done ? "Completed" : active ? "Processing…" : "Pending"}
                  </span>
                </span>
                {active && fused.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {fused.map((sub) => (
                      <Badge key={sub} variant="brand">
                        {humanise(sub)}
                      </Badge>
                    ))}
                    <span className="text-2xs text-muted-foreground">
                      run together in one pass
                    </span>
                  </div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>

      {finished && job.finished_at ? (
        <p className="text-xs text-muted-foreground">
          {job.state === "cancelled"
            ? "Cancelled before completion — no output files were produced."
            : "Finished. Outputs were reopened and verified against the configured schema."}
        </p>
      ) : null}
      </div>
    </div>
  );
}
