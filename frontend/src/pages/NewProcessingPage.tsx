import { Loader2, Play } from "lucide-react";
import * as React from "react";
import { useNavigate } from "react-router-dom";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { JobPicker } from "@/components/jobs/JobPicker";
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
import { Separator } from "@/components/ui/separator";
import { useCreateJob } from "@/hooks/useJobs";
import type { JobMode } from "@/types/api";
import { EDITABLE_STATES } from "@/utils/jobState";

export function NewProcessingPage() {
  const navigate = useNavigate();
  const [mode, setMode] = React.useState<JobMode>("combined");
  const create = useCreateJob();

  return (
    <>
      <PageHeader
        title="New Processing"
        description="Create a job, upload the source workbook(s), confirm the mapping, then process."
      />

      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>1. How is your data arranged?</CardTitle>
            <CardDescription>
              Leads are matched to applications by email (BR-01). The mode
              decides which files the next step asks for.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <ModePicker
              value={mode}
              onChange={setMode}
              modes={["two", "combined"]}
              disabled={create.isPending}
            />
            <p className="text-xs text-muted-foreground">
              Converting an existing 36-column Master? Use{" "}
              <button
                type="button"
                className="font-semibold text-primary-strong underline-offset-4 hover:underline"
                onClick={() => navigate("/convert")}
              >
                Master Conversion
              </button>
              .
            </p>
            {create.isError ? <ErrorCallout error={create.error} /> : null}
            <Button
              variant="accent"
              size="lg"
              disabled={create.isPending}
              onClick={() =>
                create.mutate(mode, {
                  onSuccess: (job) => navigate(`/jobs/${job.job_id}`),
                })
              }
            >
              {create.isPending ? (
                <Loader2 className="animate-spin" aria-hidden="true" />
              ) : (
                <Play aria-hidden="true" />
              )}
              Create job and upload files
            </Button>
          </CardContent>
        </Card>

        <Separator />

        <Card>
          <CardHeader>
            <CardTitle>Resume an unfinished job</CardTitle>
            <CardDescription>
              Jobs that still accept uploads or a mapping change.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <JobPicker
              states={EDITABLE_STATES}
              hrefFor={(id) => `/jobs/${id}`}
              emptyTitle="Nothing in progress"
              emptyDescription="Create a job above to get started."
            />
          </CardContent>
        </Card>
      </div>
    </>
  );
}
