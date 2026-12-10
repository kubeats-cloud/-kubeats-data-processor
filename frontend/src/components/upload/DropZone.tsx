import { FileUp, Loader2, Upload } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/utils/cn";

interface DropZoneProps {
  onFile: (file: File) => void;
  disabled?: boolean;
  busy?: boolean;
  /** Shown under the prompt, e.g. the slot hint. */
  hint?: string;
  label: string;
  inputId: string;
}

const ACCEPT = ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

/**
 * Drag/drop + browse. There is deliberately NO client-side validation of the
 * file beyond the picker's accept filter: the backend checks the signature,
 * the zip structure, macros and external links, and returns E001 with a
 * specific reason. Pre-judging here would only produce a second, weaker
 * opinion.
 */
export function DropZone({
  onFile,
  disabled = false,
  busy = false,
  hint,
  label,
  inputId,
}: DropZoneProps) {
  const [dragging, setDragging] = React.useState(false);
  const inputRef = React.useRef<HTMLInputElement>(null);

  const handleFiles = (files: FileList | null) => {
    const file = files?.[0];
    if (file && !disabled && !busy) onFile(file);
  };

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled && !busy) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        handleFiles(event.dataTransfer.files);
      }}
      className={cn(
        "rounded-lg border-2 border-dashed p-8 text-center transition-colors duration-150",
        dragging
          ? "border-primary bg-primary-soft"
          : "border-border-strong bg-background hover:border-primary/40 hover:bg-primary-soft/40",
        (disabled || busy) && "cursor-not-allowed opacity-60",
      )}
      data-testid={`dropzone-${inputId}`}
    >
      <input
        ref={inputRef}
        id={inputId}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        disabled={disabled || busy}
        onChange={(event) => {
          handleFiles(event.target.files);
          event.target.value = "";
        }}
      />
      <div className="flex flex-col items-center gap-3">
        <span className="flex size-14 items-center justify-center rounded-btn bg-success-soft text-success">
          {busy ? (
            <Loader2 className="size-6 animate-spin" aria-hidden="true" />
          ) : (
            <FileUp className="size-6" aria-hidden="true" />
          )}
        </span>
        <div className="space-y-1">
          <p className="text-base font-bold text-heading">
            {busy ? "Uploading and checking the workbook…" : label}
          </p>
          <p className="text-xs text-muted-foreground">
            {hint ?? "Drag an .xlsx file here, or browse."}
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          disabled={disabled || busy}
          onClick={() => inputRef.current?.click()}
        >
          <Upload aria-hidden="true" />
          Choose file
        </Button>
      </div>
    </div>
  );
}
