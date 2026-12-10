import { Database, Loader2 } from "lucide-react";
import * as React from "react";
import { useNavigate } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobPicker } from "@/components/jobs/JobPicker";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useCreateJob } from "@/hooks/useJobs";
import { EDITABLE_STATES } from "@/utils/jobState";

export function MasterConversionPage() {
  const navigate = useNavigate();
  const create = useCreateJob();
  const [starting, setStarting] = React.useState(false);

  const start = () => {
    setStarting(true);
    create.mutate("convert", {
      onSuccess: (job) => navigate(`/jobs/${job.job_id}`),
      onSettled: () => setStarting(false),
    });
  };

  return (
    <>
      <PageHeader
        title="Master Conversion"
        description="Already have a 36-column Master Working File? Convert it straight to the 14-column CRM upload file."
      />

      <div className="space-y-6">
        <Alert variant="info">
          <Database aria-hidden="true" />
          <AlertTitle>The Master is read by column position</AlertTitle>
          <AlertDescription>
            The Master has duplicate headers by design, so conversion addresses
            columns by position rather than by name. The schema is checked
            byte-exactly first — including the deliberate leading spaces on
            &quot; L1 User Called at&quot; and &quot; L3 User Called at&quot; — and
            a mismatch is reported as <strong>E005</strong> rather than producing
            a silently wrong upload file.
          </AlertDescription>
        </Alert>

        <Card>
          <CardHeader>
            <CardTitle>Start a conversion</CardTitle>
            <CardDescription>
              Creates a job in <code className="font-mono">convert</code> mode.
              The next step asks for the Master workbook, validates its schema,
              and produces the upload file only.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {create.isError ? <ErrorCallout error={create.error} /> : null}
            <Button variant="accent" size="lg" onClick={start} disabled={starting}>
              {starting ? (
                <Loader2 className="animate-spin" aria-hidden="true" />
              ) : (
                <Database aria-hidden="true" />
              )}
              Create conversion job
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Resume a conversion</CardTitle>
          </CardHeader>
          <CardContent>
            <JobPicker
              states={EDITABLE_STATES}
              hrefFor={(id) => `/jobs/${id}`}
              emptyTitle="No conversion in progress"
              emptyDescription="Create one above to upload a Master file."
            />
          </CardContent>
        </Card>
      </div>
    </>
  );
}
