import { Info } from "lucide-react";
import * as React from "react";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { DropZone } from "@/components/upload/DropZone";
import { FileCard } from "@/components/upload/FileCard";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { useSheets, useUploadFile } from "@/hooks/useJobs";
import type { JobOut, UploadSlot } from "@/types/api";
import { SLOT_META, canEditInputs, requiredSlots } from "@/utils/jobState";

interface UploadPanelProps {
  job: JobOut;
  /** Column counts per slot, when the mapping step has them. */
  columnCounts?: Partial<Record<string, number>>;
  onSheetChange?: (slot: UploadSlot, sheet: string) => void;
}

/**
 * Per-slot upload. Which slots exist is decided by the job's mode, and the
 * backend's `required_slots` / `missing_slots` are the source of truth.
 */
export function UploadPanel({
  job,
  columnCounts,
  onSheetChange,
}: UploadPanelProps) {
  const slots = (job.required_slots as UploadSlot[] | undefined) ?? requiredSlots(job.mode);
  const upload = useUploadFile(job.job_id);
  const sheets = useSheets(job.job_id, (job.files?.length ?? 0) > 0);
  const editable = canEditInputs(job.state);

  const [replacing, setReplacing] = React.useState<Set<string>>(new Set());
  const [activeSlot, setActiveSlot] = React.useState<UploadSlot | null>(null);

  const bySlot = React.useMemo(
    () => new Map((job.files ?? []).map((file) => [file.slot, file])),
    [job.files],
  );
  const sheetBySlot = React.useMemo(
    () => new Map((sheets.data?.files ?? []).map((info) => [info.slot, info])),
    [sheets.data],
  );

  const handleFile = (slot: UploadSlot, file: File) => {
    setActiveSlot(slot);
    upload.mutate(
      { slot, file },
      {
        onSuccess: () => {
          setReplacing((previous) => {
            const next = new Set(previous);
            next.delete(slot);
            return next;
          });
        },
        onSettled: () => setActiveSlot(null),
      },
    );
  };

  const selectedSheetFor = (slot: UploadSlot): string | null => {
    const keys: Record<string, string> = {
      leads: "lead_sheet",
      applications: "application_sheet",
      workbook: "lead_sheet",
      master: "master_sheet",
    };
    return job.sheet_selection?.[keys[slot] ?? ""] ?? null;
  };

  return (
    <div className="space-y-4">
      <Alert variant="info">
        <Info aria-hidden="true" />
        <AlertTitle>Files are checked by the engine, not the browser</AlertTitle>
        <AlertDescription>
          Each upload is streamed to an isolated job directory and checked
          server-side: zip signature, workbook structure, macros and external
          links. Anything rejected comes back as <strong>E001</strong> with the
          specific reason. Your source file is never modified.
        </AlertDescription>
      </Alert>

      {upload.isError ? <ErrorCallout error={upload.error} /> : null}

      <div className="grid gap-4 xl:grid-cols-2">
        {slots.map((slot) => {
          const file = bySlot.get(slot);
          const meta = SLOT_META[slot];
          const showDropZone = !file || replacing.has(slot);

          return (
            <div key={slot} className="space-y-3">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-sm font-semibold">{meta.label}</h3>
                {job.missing_slots?.includes(slot) ? (
                  <span className="text-xs font-medium text-warning-ink">Required</span>
                ) : null}
              </div>

              {file && !replacing.has(slot) ? (
                <FileCard
                  file={file}
                  sheetInfo={sheetBySlot.get(slot)}
                  columnCount={columnCounts?.[slot]}
                  selectedSheet={selectedSheetFor(slot)}
                  onSelectSheet={
                    onSheetChange ? (sheet) => onSheetChange(slot, sheet) : undefined
                  }
                  onReplace={() =>
                    setReplacing((previous) => new Set(previous).add(slot))
                  }
                  canReplace={editable}
                  slotLabel={meta.label}
                />
              ) : null}

              {showDropZone ? (
                <DropZone
                  inputId={`upload-${slot}`}
                  label={file ? `Replace ${meta.label}` : `Upload ${meta.label}`}
                  hint={meta.hint}
                  disabled={!editable}
                  busy={upload.isPending && activeSlot === slot}
                  onFile={(selected) => handleFile(slot, selected)}
                />
              ) : null}
            </div>
          );
        })}
      </div>

      {!editable ? (
        <p className="text-xs text-muted-foreground">
          This job is {job.state.replace("_", " ")} — uploads are closed. Start a
          new job to process different files.
        </p>
      ) : null}
    </div>
  );
}
