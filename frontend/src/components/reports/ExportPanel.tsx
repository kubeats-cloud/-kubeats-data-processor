import { Download, FileJson, FileSpreadsheet, Loader2, Lock } from "lucide-react";
import * as React from "react";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { api } from "@/services/api";
import { cn } from "@/utils/cn";
import type { DownloadKind, JobOut } from "@/types/api";
import { formatNumber } from "@/utils/format";
import { saveFile } from "@/utils/download";
import { availableDownloadKinds, canDownload } from "@/utils/jobState";

/**
 * The mockup lists each export by its FILENAME, which is also the honest
 * label: these names are the deliverable the client signed off on, and they
 * stay "KU Beats" whatever the UI is called.
 */
const KIND_META: Record<
  DownloadKind,
  {
    filename: string;
    label: string;
    description: string;
    icon: typeof FileSpreadsheet;
  }
> = {
  master: {
    filename: "Master_Working_File.xlsx",
    label: "Master Working File",
    description: "36 columns, sheet “Raw data processing sheet”.",
    icon: FileSpreadsheet,
  },
  upload: {
    filename: "KU_Beats_Upload_File.xlsx",
    label: "KU Beats Upload File",
    description: "Exactly 14 columns, sheet “Format”. Values only.",
    icon: FileSpreadsheet,
  },
  report: {
    filename: "processing_warnings.json",
    label: "Warnings report",
    description: "Structured JSON — a separate file, never a CRM column.",
    icon: FileJson,
  },
};

export function ExportPanel({ job }: { job: JobOut }) {
  const [busy, setBusy] = React.useState<DownloadKind | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const kinds = availableDownloadKinds(job);
  const unlocked = canDownload(job.state);

  const download = async (kind: DownloadKind) => {
    setBusy(kind);
    setError(null);
    try {
      saveFile(await api.download(job.job_id, kind));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Export center</CardTitle>
        <CardDescription>
          {unlocked
            ? "Both exports were verified after writing. Download them below."
            : "Downloads unlock once the job reaches completed or review required."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? <ErrorCallout error={error} /> : null}

        {!unlocked ? (
          <div className="flex items-center gap-2 rounded-lg border border-dashed border-border-strong bg-background px-4 py-6 text-sm text-muted-foreground">
            <Lock className="size-4 shrink-0" aria-hidden="true" />
            This job is {job.state.replace("_", " ")} — no output files yet.
          </div>
        ) : null}

        {kinds.map((kind) => {
          const meta = KIND_META[kind];
          const rows =
            kind === "master"
              ? job.counts?.master_records
              : kind === "upload"
                ? job.counts?.upload_records
                : undefined;
          const columns =
            kind === "master"
              ? job.counts?.master_columns
              : kind === "upload"
                ? job.counts?.upload_columns
                : undefined;

          return (
            <div
              key={kind}
              className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-background p-4"
            >
              <div className="flex min-w-0 items-center gap-4">
                <span
                  className={cn(
                    "flex size-11 shrink-0 items-center justify-center rounded-btn",
                    kind === "report"
                      ? "bg-warning-soft text-warning-ink"
                      : "bg-success-soft text-success",
                  )}
                >
                  <meta.icon className="size-5" aria-hidden="true" />
                </span>
                <div className="min-w-0 space-y-1">
                  {/* the filename IS the title in the mockup, and it is also
                      the thing an operator hands to the CRM */}
                  <p className="truncate text-sm font-bold text-heading">
                    {meta.filename}
                  </p>
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
                    <span>{meta.label}</span>
                    {columns != null ? (
                      <>
                        <span aria-hidden="true">·</span>
                        <span>{columns} cols</span>
                      </>
                    ) : null}
                    {rows != null ? (
                      <>
                        <span aria-hidden="true">·</span>
                        <span>{formatNumber(rows)} rows</span>
                      </>
                    ) : null}
                    {columns == null && rows == null ? (
                      <>
                        <span aria-hidden="true">·</span>
                        {/* the warnings report has no row/column shape, and
                            what matters about it is that it is a SEPARATE
                            file - never a column of the 14-column CRM upload */}
                        <span>{meta.description}</span>
                      </>
                    ) : null}
                  </p>
                </div>
              </div>
              <Button
                onClick={() => void download(kind)}
                disabled={busy !== null}
                variant={kind === "upload" ? "accent" : "outline"}
                aria-label={`Download ${meta.filename}`}
              >
                {busy === kind ? (
                  <Loader2 className="animate-spin" aria-hidden="true" />
                ) : (
                  <Download aria-hidden="true" />
                )}
                Download
              </Button>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}
