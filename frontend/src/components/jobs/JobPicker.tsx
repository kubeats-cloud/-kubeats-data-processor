import { FolderOpen } from "lucide-react";
import { Link } from "react-router-dom";

import { JobStateBadge } from "@/components/jobs/JobStateBadge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { useJobList } from "@/hooks/useJobs";
import type { JobOut, JobState } from "@/types/api";
import { formatNumber, formatRelative } from "@/utils/format";

interface JobPickerProps {
  /** Only offer jobs in these states (e.g. downloadable ones for preview). */
  states?: readonly JobState[];
  /** Where to send the user, given a job id. */
  hrefFor: (jobId: string) => string;
  emptyTitle: string;
  emptyDescription: string;
}

/** Shown when a page that needs a job was opened without one in the URL. */
export function JobPicker({
  states,
  hrefFor,
  emptyTitle,
  emptyDescription,
}: JobPickerProps) {
  const jobs = useJobList(25);

  if (jobs.isPending) {
    return (
      <div className="space-y-2">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    );
  }

  const candidates = (jobs.data?.jobs ?? []).filter(
    (job: JobOut) => !states || states.includes(job.state),
  );

  if (candidates.length === 0) {
    return (
      <EmptyState
        icon={FolderOpen}
        title={emptyTitle}
        description={emptyDescription}
        action={
          <Button asChild variant="accent">
            <Link to="/new">Start a new job</Link>
          </Button>
        }
      />
    );
  }

  return (
    <ul className="space-y-2">
      {candidates.map((job) => (
        <li key={job.job_id}>
          <Link
            to={hrefFor(job.job_id)}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card p-4 transition-colors hover:border-accent/40 hover:bg-secondary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div className="flex min-w-0 items-center gap-3">
              <JobStateBadge state={job.state} />
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">
                  {formatNumber(job.counts?.master_records ?? null)} records ·{" "}
                  {job.rule_mode}
                </p>
                <p className="text-xs text-muted-foreground">
                  updated {formatRelative(job.updated_at)}
                </p>
              </div>
            </div>
            <span className="text-xs text-muted-foreground">Open</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
