import { Columns3, GitCompareArrows, Table2 } from "lucide-react";
import * as React from "react";
import { useParams } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobPicker } from "@/components/jobs/JobPicker";
import { PageHeader } from "@/components/layout/PageHeader";
import { ComparisonView } from "@/components/preview/ComparisonView";
import { PreviewPagination } from "@/components/preview/PreviewPagination";
import { PreviewTable } from "@/components/preview/PreviewTable";
import { PreviewToolbar } from "@/components/preview/PreviewToolbar";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useJob, usePreview, useWarnings } from "@/hooks/useJobs";
import type { PreviewTarget } from "@/types/api";
import { DOWNLOADABLE_STATES, canDownload } from "@/utils/jobState";
import { DERIVED_MASTER_INDEXES } from "@/utils/derivedColumns";
import { formatNumber } from "@/utils/format";

export function DataPreviewPage() {
  const { jobId } = useParams<{ jobId: string }>();

  if (!jobId) {
    return (
      <>
        <PageHeader
          title="Data Preview"
          description="Inspect the generated Master and CRM upload files, page by page."
        />
        <JobPicker
          states={DOWNLOADABLE_STATES}
          hrefFor={(id) => `/jobs/${id}/preview`}
          emptyTitle="No finished jobs to preview"
          emptyDescription="A preview becomes available once a job reaches completed or review required."
        />
      </>
    );
  }

  return <PreviewForJob jobId={jobId} />;
}

function PreviewForJob({ jobId }: { jobId: string }) {
  const job = useJob(jobId);
  const [target, setTarget] = React.useState<PreviewTarget>("master");
  const [page, setPage] = React.useState(1);
  const [pageSize, setPageSize] = React.useState(50);
  const [search, setSearch] = React.useState("");
  const [warningsOnly, setWarningsOnly] = React.useState(false);

  const ready = Boolean(job.data) && canDownload(job.data!.state);

  const preview = usePreview(
    jobId,
    target,
    { page, page_size: pageSize, search: search || null, warnings_only: warningsOnly },
    ready,
  );

  // the warning list tells us which OUTPUT rows to flag in the table
  const warnings = useWarnings(jobId, { page: 1, page_size: 500 }, ready);
  const warnedRows = React.useMemo(() => {
    const rows = new Set<number>();
    for (const item of warnings.data?.items ?? []) {
      // a lead-scoped warning's `row` is the SOURCE sheet row (header = 1),
      // so the output ordinal is one less. Application-scoped warnings have
      // no Master row at all.
      if (item.scope === "lead" && typeof item.row === "number") {
        rows.add(item.row - 1);
      }
    }
    return rows;
  }, [warnings.data]);

  const resetPaging = () => setPage(1);

  if (job.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (job.isError || !job.data) {
    return (
      <>
        <PageHeader title="Data Preview" />
        <ErrorCallout error={job.error} />
      </>
    );
  }

  if (!ready) {
    return (
      <>
        <PageHeader
          title="Data Preview"
          description="A preview becomes available once processing finishes."
        />
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            This job is {job.data.state.replace("_", " ")}. Nothing has been
            generated yet.
          </CardContent>
        </Card>
      </>
    );
  }

  const data = preview.data;

  return (
    <>
      <PageHeader
        title="Data Preview"
        description="Rows are fetched one page at a time — searching and filtering happen on the server, so a 70k-row file costs no more to open than a small one."
        actions={
          <Badge variant="outline">
            {formatNumber(job.data.counts?.master_records ?? null)} records
          </Badge>
        }
      />

      <Tabs
        value={target}
        onValueChange={(value) => {
          setTarget(value as PreviewTarget);
          resetPaging();
        }}
      >
        <TabsList>
          <TabsTrigger value="master">
            <Table2 aria-hidden="true" />
            Master File (36 Fields)
          </TabsTrigger>
          <TabsTrigger value="upload">
            <Columns3 aria-hidden="true" />
            CRM Upload (14 Fields)
          </TabsTrigger>
        </TabsList>

        <TabsContent value={target} className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                {data?.sheet ? `Sheet “${data.sheet}”` : "Loading…"}
              </CardTitle>
              <CardDescription>
                {target === "master"
                  ? "The full 36-column working file. Derived columns (AC–AJ) are tinted."
                  : "Exactly the 14 columns the CRM accepts, in order."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <PreviewToolbar
                idPrefix={`preview-${target}`}
                search={search}
                onSearchChange={(value) => {
                  setSearch(value);
                  resetPaging();
                }}
                warningsOnly={warningsOnly}
                onWarningsOnlyChange={(value) => {
                  setWarningsOnly(value);
                  resetPaging();
                }}
                pageSize={pageSize}
                onPageSizeChange={(value) => {
                  setPageSize(value);
                  resetPaging();
                }}
                total={data?.total ?? 0}
                totalIsExact={data?.total_is_exact ?? true}
                returned={data?.returned ?? 0}
                isFetching={preview.isFetching}
              />

              {preview.isError ? (
                <ErrorCallout error={preview.error} />
              ) : preview.isPending && !data ? (
                <Skeleton className="h-80 w-full" />
              ) : (
                <>
                  <PreviewTable
                    headers={data?.headers ?? []}
                    rows={data?.rows ?? []}
                    warnedRows={warnedRows}
                    highlightColumns={
                      target === "master" ? DERIVED_MASTER_INDEXES : undefined
                    }
                    emptyMessage={
                      warningsOnly
                        ? "No rows on this page raised a warning."
                        : search
                          ? `No rows match “${search}”.`
                          : "No rows to show."
                    }
                  />
                  <PreviewPagination
                    page={data?.page ?? 1}
                    totalPages={data?.total_pages ?? 0}
                    totalIsExact={data?.total_is_exact ?? true}
                    canNext={(data?.returned ?? 0) >= (data?.page_size ?? pageSize)}
                    onPageChange={setPage}
                    disabled={preview.isFetching}
                  />
                </>
              )}
            </CardContent>
          </Card>

          {target === "master" ? (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <GitCompareArrows className="size-4" aria-hidden="true" />
                  Original vs processed
                </CardTitle>
                <CardDescription>
                  For one row at a time, the source cells beside the derived
                  column they produced.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ComparisonView
                  headers={data?.headers ?? []}
                  rows={data?.rows ?? []}
                />
              </CardContent>
            </Card>
          ) : null}
        </TabsContent>
      </Tabs>
    </>
  );
}
