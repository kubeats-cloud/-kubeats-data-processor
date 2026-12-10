import { Database, FileSpreadsheet, Files } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import type { JobMode } from "@/types/api";
import { JOB_MODES } from "@/types/api";
import { cn } from "@/utils/cn";
import { MODE_META } from "@/utils/jobState";

const ICONS: Record<JobMode, LucideIcon> = {
  two: Files,
  combined: FileSpreadsheet,
  convert: Database,
};

interface ModePickerProps {
  value: JobMode;
  onChange: (mode: JobMode) => void;
  disabled?: boolean;
  /** Restrict the offered modes (Master Conversion offers only `convert`). */
  modes?: readonly JobMode[];
}

export function ModePicker({
  value,
  onChange,
  disabled,
  modes = JOB_MODES,
}: ModePickerProps) {
  return (
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="sr-only">Processing mode</legend>
      <div
        role="radiogroup"
        aria-label="Processing mode"
        className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3"
      >
        {modes.map((mode) => {
          const Icon = ICONS[mode];
          const selected = value === mode;
          return (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={disabled}
              onClick={() => onChange(mode)}
              className={cn(
                "flex h-full flex-col items-start gap-2.5 rounded-lg border p-5 text-left transition-colors duration-150",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
                "disabled:cursor-not-allowed disabled:opacity-60",
                selected
                  ? "border-primary/40 bg-primary-soft shadow-card"
                  : "border-border bg-card hover:border-primary/30 hover:bg-primary-soft/40",
              )}
            >
              <span
                className={cn(
                  "flex size-10 items-center justify-center rounded-full",
                  selected
                    ? "bg-primary text-primary-foreground"
                    : "bg-secondary text-muted-foreground",
                )}
              >
                <Icon className="size-4" aria-hidden="true" />
              </span>
              <span className="text-base font-bold text-heading">
                {MODE_META[mode].label}
              </span>
              <span className="text-xs leading-relaxed text-muted-foreground">
                {MODE_META[mode].description}
              </span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
