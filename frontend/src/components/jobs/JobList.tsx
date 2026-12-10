import { ArrowRight, Loader2, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";

import { JobStateBadge } from "@/components/jobs/JobStateBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useDeleteJob } from "@/hooks/useJobs";
import type { JobOut } from "@/types/api";
import { formatNumber, formatRelative } from "@/utils/format";
import { MODE_META } from "@/utils/jobState";
import type { JobMode } from "@/types/api";
import { FileSpreadsheet } from "lucide-react";

export function JobList({ jobs }: { jobs: JobOut[] }) {
  const remove = useDeleteJob();

  if (jobs.length === 0) {
    return (
      <EmptyState
        icon={FileSpreadsheet}
        title="No jobs yet"
        description="Pick a processing mode above to create your first job."
      />
    );
  }

  return (
    <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
      <Table>
        <TableHeader className="bg-muted/60">
          <TableRow className="hover:bg-transparent">
            <TableHead className="min-w-[150px]">State</TableHead>
            <TableHead className="min-w-[190px]">Mode</TableHead>
            <TableHead className="min-w-[110px]">Leads</TableHead>
            <TableHead className="min-w-[110px]">Matched</TableHead>
            <TableHead className="min-w-[110px]">Warnings</TableHead>
            <TableHead className="min-w-[110px]">Rule mode</TableHead>
            <TableHead className="min-w-[120px]">Updated</TableHead>
            <TableHead className="w-28" />
          </TableRow>
        </TableHeader>
        <TableBody>
          {jobs.map((job) => (
            <TableRow key={job.job_id} data-testid={`job-row-${job.job_id}`}>
              <TableCell>
                <JobStateBadge state={job.state} />
              </TableCell>
              <TableCell className="text-sm">
                {MODE_META[job.mode as JobMode]?.label ?? job.mode}
              </TableCell>
              <TableCell className="font-mono text-xs tabular-nums">
                {formatNumber(job.counts?.total_leads ?? null)}
              </TableCell>
              <TableCell className="font-mono text-xs tabular-nums">
                {formatNumber(job.counts?.matched_leads ?? null)}
              </TableCell>
              <TableCell>
                {job.warning_totals?.total ? (
                  <Badge variant="warning">
                    {formatNumber(job.warning_totals.total)}
                  </Badge>
                ) : (
                  <span className="text-xs text-muted-foreground">—</span>
                )}
              </TableCell>
              <TableCell className="text-xs text-muted-foreground">
                {job.rule_mode}
              </TableCell>
              <TableCell className="text-xs text-muted-foreground">
                {formatRelative(job.updated_at)}
              </TableCell>
              <TableCell>
                <div className="flex justify-end gap-1">
                  <Button asChild variant="ghost" size="sm">
                    <Link to={`/jobs/${job.job_id}`} aria-label="Open job">
                      Open
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Delete job and its temporary files"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(job.job_id)}
                  >
                    {remove.isPending && remove.variables === job.job_id ? (
                      <Loader2 className="animate-spin" aria-hidden="true" />
                    ) : (
                      <Trash2 aria-hidden="true" />
                    )}
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
