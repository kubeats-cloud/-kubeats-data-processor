import {
  ArrowRight,
  ChevronRight,
  Database,
  FileSpreadsheet,
  Layers,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Table2,
  Users,
  Zap,
} from "lucide-react";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobList } from "@/components/jobs/JobList";
import { ModePicker } from "@/components/jobs/ModePicker";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Donut } from "@/components/ui/donut";
import { Skeleton } from "@/components/ui/skeleton";
import { StatTile } from "@/components/ui/stat-tile";
import { useCreateJob, useHealth, useJobList } from "@/hooks/useJobs";
import type { JobMode, JobOut } from "@/types/api";
import { formatNumber } from "@/utils/format";
import { canDownload } from "@/utils/jobState";

/** The newest job that actually finished - the only one with real counts. */
function latestFinished(jobs: JobOut[] | undefined): JobOut | undefined {
  return jobs?.find((job) => canDownload(job.state));
}

export function DashboardPage() {
  const navigate = useNavigate();
  const [mode, setMode] = React.useState<JobMode>("combined");
  const jobs = useJobList(25);
  const health = useHealth();
  const create = useCreateJob();

  const start = () => {
    create.mutate(mode, {
      onSuccess: (job) => navigate(`/jobs/${job.job_id}`),
    });
  };

  // The mockup's "Total Leads" / "Applications" tiles and its donut are a
  // picture of one run. Ours is the most recent FINISHED job - the same
  // numbers the Recent jobs table below already lists, captioned so they
  // cannot be mistaken for an all-time total the server does not keep.
  const recent = latestFinished(jobs.data?.jobs);
  const leads = recent?.counts?.total_leads ?? 0;
  const applications = recent?.counts?.total_applications ?? 0;
  const hasRun = Boolean(recent) && leads + applications > 0;

  return (
    <>
      <PageHeader
        title={
          <>
            Welcome to{" "}
            <span className="text-primary">KU LeadOps</span>{" "}
            <span aria-hidden="true">👋</span>
          </>
        }
        description="From Raw Data to CRM-Ready Records. Every rule runs server-side in the deterministic local engine."
        actions={
          <Button
            variant="outline"
            onClick={() => void jobs.refetch()}
            disabled={jobs.isFetching}
          >
            {jobs.isFetching ? (
              <Loader2 className="animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw aria-hidden="true" />
            )}
            Refresh
          </Button>
        }
      />

      <div className="space-y-6">
        {health.isError ? <ErrorCallout error={health.error} /> : null}

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile
            icon={Users}
            tone="brand"
            label="Total leads"
            value={hasRun ? formatNumber(leads) : "—"}
            caption={hasRun ? "Latest finished run" : "No finished run yet"}
            loading={jobs.isPending}
          />
          <StatTile
            icon={FileSpreadsheet}
            tone="amber"
            label="Applications"
            value={hasRun ? formatNumber(applications) : "—"}
            caption={hasRun ? "Latest finished run" : "No finished run yet"}
            loading={jobs.isPending}
          />
          <StatTile
            icon={Layers}
            tone="violet"
            label="Master fields"
            value={formatNumber(health.data?.master_columns)}
            caption="Fixed by config"
            loading={health.isPending}
          />
          <StatTile
            icon={Database}
            tone="green"
            label="CRM fields"
            value={formatNumber(health.data?.upload_columns)}
            caption="Exactly 14, sheet “Format”"
            loading={health.isPending}
          />
        </div>

        {/* items-start: the hero must not stretch to match the taller side rail */}
        <div className="grid gap-6 xl:grid-cols-3 xl:items-start">
          <Card className="xl:col-span-2">
            <CardHeader>
              <CardTitle className="text-2xl">Process new data</CardTitle>
              <CardDescription>
                Pick how your source data is arranged. This decides which files
                the next step asks for.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <ModePicker value={mode} onChange={setMode} disabled={create.isPending} />
              {create.isError ? <ErrorCallout error={create.error} /> : null}
              <Button onClick={start} disabled={create.isPending} size="lg">
                {create.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden="true" />
                ) : null}
                Start processing
                {create.isPending ? null : <ArrowRight aria-hidden="true" />}
              </Button>
            </CardContent>
          </Card>

          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Zap className="size-4 text-primary" aria-hidden="true" />
                  Quick actions
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1.5">
                <QuickAction to="/new" icon={FileSpreadsheet} label="New processing" />
                <QuickAction to="/convert" icon={Database} label="Master conversion" />
                <QuickAction to="/preview" icon={Table2} label="Data preview" />
                <QuickAction to="/reports" icon={ShieldCheck} label="Validation" />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Data distribution</CardTitle>
                <CardDescription>
                  {hasRun
                    ? "Leads and applications in the latest finished run."
                    : "Appears once a job has finished."}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {jobs.isPending ? (
                  <Skeleton className="mx-auto size-44 rounded-full" />
                ) : hasRun ? (
                  <div className="flex flex-col items-center gap-5">
                    <Donut
                      centerValue={formatNumber(leads + applications)}
                      centerLabel="Records"
                      slices={[
                        {
                          label: "Leads",
                          value: leads,
                          className: "stroke-primary",
                        },
                        {
                          label: "Applications",
                          value: applications,
                          className: "stroke-amber",
                        },
                      ]}
                    />
                    <ul className="w-full space-y-2.5">
                      <Legend
                        dot="bg-primary"
                        label="Leads"
                        value={leads}
                        total={leads + applications}
                      />
                      <Legend
                        dot="bg-amber"
                        label="Applications"
                        value={applications}
                        total={leads + applications}
                      />
                    </ul>
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    No finished job yet. Start one above and the split appears here.
                  </p>
                )}
              </CardContent>
            </Card>
          </div>
        </div>

        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Recent processing jobs</CardTitle>
            <CardDescription>
              {jobs.data
                ? `${formatNumber(jobs.data.total)} job(s) on the server · purged after the retention window.`
                : "Loading…"}
            </CardDescription>
          </CardHeader>
          <CardContent className="min-w-0">
            {jobs.isPending ? (
              <div className="space-y-2">
                <Skeleton className="h-11 w-full" />
                <Skeleton className="h-11 w-full" />
                <Skeleton className="h-11 w-full" />
              </div>
            ) : jobs.isError ? (
              <ErrorCallout error={jobs.error} />
            ) : (
              <JobList jobs={jobs.data?.jobs ?? []} />
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function QuickAction({
  to,
  icon: Icon,
  label,
}: {
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  label: string;
}) {
  return (
    <Link
      to={to}
      className="flex items-center gap-3 rounded-btn px-3 py-2.5 text-sm font-medium text-foreground transition-colors hover:bg-primary-soft hover:text-primary-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card"
    >
      <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="flex-1 truncate">{label}</span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    </Link>
  );
}

function Legend({
  dot,
  label,
  value,
  total,
}: {
  dot: string;
  label: string;
  value: number;
  total: number;
}) {
  const percent = total > 0 ? (value / total) * 100 : 0;
  return (
    <li className="flex items-center gap-2.5 text-sm">
      <span className={`size-2.5 shrink-0 rounded-full ${dot}`} aria-hidden="true" />
      <span className="flex-1 truncate text-muted-foreground">
        {label} ({percent.toFixed(1)}%)
      </span>
      <span className="font-semibold tabular-nums text-heading">
        {formatNumber(value)}
      </span>
    </li>
  );
}
