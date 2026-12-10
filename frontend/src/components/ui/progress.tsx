import * as React from "react";

import { cn } from "@/utils/cn";

export interface ProgressProps extends React.HTMLAttributes<HTMLDivElement> {
  /** 0-100. Ignored when `indeterminate` is set. */
  value?: number;
  /**
   * The work is real but the TOTAL is not known yet (the backend's
   * `rows_total_is_estimate`). Renders a sweeping bar instead of a
   * fabricated percentage.
   */
  indeterminate?: boolean;
  label?: string;
  tone?: "accent" | "info" | "warning" | "danger";
}

const TONES: Record<NonNullable<ProgressProps["tone"]>, string> = {
  accent: "bg-primary",
  info: "bg-info",
  warning: "bg-warning",
  danger: "bg-destructive",
};

/**
 * Deliberately not Radix Progress: an indeterminate bar needs a different
 * ARIA shape (no aria-valuenow) and Radix always supplies one.
 */
const Progress = React.forwardRef<HTMLDivElement, ProgressProps>(
  ({ className, value = 0, indeterminate = false, label, tone = "accent", ...props }, ref) => {
    const clamped = Math.max(0, Math.min(100, value));
    return (
      <div
        ref={ref}
        role="progressbar"
        aria-label={label}
        aria-valuemin={indeterminate ? undefined : 0}
        aria-valuemax={indeterminate ? undefined : 100}
        aria-valuenow={indeterminate ? undefined : Math.round(clamped)}
        aria-valuetext={
          indeterminate ? "In progress, total not yet known" : `${Math.round(clamped)}%`
        }
        className={cn(
          "relative h-2.5 w-full overflow-hidden rounded-full bg-primary-soft",
          className,
        )}
        {...props}
      >
        {indeterminate ? (
          <div
            className={cn(
              "absolute inset-y-0 w-2/5 rounded-full animate-indeterminate-sweep",
              TONES[tone],
            )}
          />
        ) : (
          <div
            className={cn("h-full rounded-full transition-all duration-150", TONES[tone])}
            style={{ width: `${clamped}%` }}
          />
        )}
      </div>
    );
  },
);
Progress.displayName = "Progress";

export { Progress };
