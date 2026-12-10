import { AlertTriangle, CheckCircle2, Octagon, XCircle } from "lucide-react";
import { Link } from "react-router-dom";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { JobOut } from "@/types/api";
import { formatNumber } from "@/utils/format";
import { highSeverityWarnings } from "@/utils/jobState";

/**
 * Explains the terminal state in the operator's terms - and for
 * `review_required`, names exactly which high-severity warnings caused it.
 */
export function ReviewBanner({ job }: { job: JobOut }) {
  const high = highSeverityWarnings(job);

  if (job.state === "review_required") {
    return (
      <Alert variant="warning" data-testid="review-banner">
        <AlertTriangle aria-hidden="true" />
        <AlertTitle>Review required before CRM upload</AlertTitle>
        <AlertDescription className="space-y-2">
          <p>
            Both files were generated and verified, but the run raised{" "}
            {high.length === 1 ? "a high-severity warning" : "high-severity warnings"}.
            Downloads are available — the flag is advisory.
          </p>
          <ul className="space-y-1">
            {high.map((entry) => (
              <li key={entry.code} className="flex flex-wrap items-center gap-2 text-sm">
                <Badge variant="danger">{entry.code}</Badge>
                <span className="font-medium">{entry.title}</span>
                <span className="text-muted-foreground">
                  — {formatNumber(entry.count)}{" "}
                  {entry.count === 1 ? "row" : "rows"}
                </span>
              </li>
            ))}
          </ul>
          <Button asChild variant="outline" size="sm">
            <Link to={`/jobs/${job.job_id}/reports`}>Open validation reports</Link>
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  if (job.state === "failed") {
    return (
      <Alert variant="destructive">
        <XCircle aria-hidden="true" />
        <AlertTitle className="flex flex-wrap items-center gap-2">
          {job.error?.code ? <Badge variant="danger">{job.error.code}</Badge> : null}
          <span>{job.error?.title ?? "Processing failed"}</span>
        </AlertTitle>
        <AlertDescription className="space-y-1">
          <p className="break-words">{job.error?.message ?? "No further detail."}</p>
          {job.error?.hint ? (
            <p className="text-muted-foreground">Hint: {job.error.hint}</p>
          ) : null}
        </AlertDescription>
      </Alert>
    );
  }

  if (job.state === "cancelled") {
    return (
      <Alert>
        <Octagon aria-hidden="true" />
        <AlertTitle>Cancelled before completion</AlertTitle>
        <AlertDescription>
          The run stopped cooperatively mid-pass, so no output files were
          produced. Start a new job to process these files again.
        </AlertDescription>
      </Alert>
    );
  }

  if (job.state === "completed") {
    return (
      <Alert variant="accent">
        <CheckCircle2 aria-hidden="true" />
        <AlertTitle>Completed with no high-severity warnings</AlertTitle>
        <AlertDescription>
          Both files were reopened after writing and verified against the
          configured schema — exact sheet names, byte-exact headers and matching
          row counts.
        </AlertDescription>
      </Alert>
    );
  }

  return null;
}
