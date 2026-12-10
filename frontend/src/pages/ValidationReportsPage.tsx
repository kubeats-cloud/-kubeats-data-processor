import { Download, Loader2 } from "lucide-react";
import * as React from "react";
import { useParams } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobPicker } from "@/components/jobs/JobPicker";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  OpenDecisionsFootnote,
  OpenDecisionsList,
} from "@/components/reports/OpenDecisionsList";
import { ReviewBanner } from "@/components/reports/ReviewBanner";
import { SummaryStats } from "@/components/reports/SummaryStats";
import { WarningsTable } from "@/components/reports/WarningsTable";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useDiagnostics, useJob, useSummary, useWarnings } from "@/hooks/useJobs";
import { api } from "@/services/api";
import { TERMINAL_STATES, canDownload } from "@/utils/jobState";
import { saveFile } from "@/utils/download";

export function ValidationReportsPage() {
  const { jobId } = useParams<{ jobId: string }>();

  if (!jobId) {
    return (
      <>
        <PageHeader
          title="Validation Center"
          description="Warnings raised during processing, and the unresolved reconciliation decisions each run assumed."
        />
        <JobPicker
          states={TERMINAL_STATES}
          hrefFor={(id) => `/jobs/${id}/reports`}
          emptyTitle="No finished jobs"
          emptyDescription="Reports appear once a job has run."
        />
      </>
    );
  }

  return <ReportsForJob jobId={jobId} />;
}

function ReportsForJob({ jobId }: { jobId: string }) {
  const job = useJob(jobId);
  const summary = useSummary(jobId);
  const diagnostics = useDiagnostics();

  const [page, setPage] = React.useState(1);
  const [code, setCode] = React.useState("");
  const [severity, setSeverity] = React.useState("");
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);

  const warnings = useWarnings(jobId, {
    page,
    page_size: 50,
    code: code || undefined,
    severity: severity || undefined,
  });

  const availableCodes = (job.data?.warning_totals?.by_code ?? []).map((entry) => ({
    code: entry.code,
    count: entry.count,
    title: entry.title,
  }));

  // the job's own list is authoritative for this run; fall back to the catalog
  const decisions =
    summary.data?.open_decisions ?? diagnostics.data?.open_decisions ?? [];

  const downloadReport = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      saveFile(await api.download(jobId, "report"));
    } catch (caught) {
      setDownloadError(caught);
    } finally {
      setDownloading(false);
    }
  };

  if (job.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (job.isError || !job.data) {
    return (
      <>
        <PageHeader title="Validation Center" />
        <ErrorCallout error={job.error} />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Validation Center"
        description="Warnings never change the output files and are never added as a column to the CRM upload — they live in this separate report."
        actions={
          canDownload(job.data.state) ? (
            <Button variant="outline" onClick={() => void downloadReport()} disabled={downloading}>
              {downloading ? (
                <Loader2 className="animate-spin" aria-hidden="true" />
              ) : (
                <Download aria-hidden="true" />
              )}
              Download report
            </Button>
          ) : undefined
        }
      />

      <div className="space-y-6">
        {downloadError ? <ErrorCallout error={downloadError} /> : null}
        <ReviewBanner job={job.data} />

        {summary.data ? (
          <Card>
            <CardHeader>
              <CardTitle>Run summary</CardTitle>
              <CardDescription>
                Counts and distributions as reported by the engine, in{" "}
                {summary.data.rule_mode} mode (rule config v
                {summary.data.rule_version}).
              </CardDescription>
            </CardHeader>
            <CardContent>
              <SummaryStats summary={summary.data} />
            </CardContent>
          </Card>
        ) : summary.isPending ? (
          <Skeleton className="h-48 w-full" />
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Warnings (W001–W011)</CardTitle>
            <CardDescription>
              Paginated server-side. Filter by code or severity.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {warnings.isError ? (
              <ErrorCallout error={warnings.error} />
            ) : (
              <WarningsTable
                data={warnings.data}
                isFetching={warnings.isFetching}
                page={page}
                onPageChange={setPage}
                code={code}
                onCodeChange={(value) => {
                  setCode(value);
                  setPage(1);
                }}
                severity={severity}
                onSeverityChange={(value) => {
                  setSeverity(value);
                  setPage(1);
                }}
                availableCodes={availableCodes}
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Open decisions</CardTitle>
            <CardDescription>
              Unresolved reconciliation items from the regression findings, each
              shown with the value this run actually used.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {diagnostics.isError && !summary.data ? (
              <ErrorCallout error={diagnostics.error} />
            ) : (
              <OpenDecisionsList decisions={decisions} />
            )}
            <OpenDecisionsFootnote />
          </CardContent>
        </Card>
      </div>
    </>
  );
}
