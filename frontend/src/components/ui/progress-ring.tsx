import { cn } from "@/utils/cn";

export interface ProgressRingProps {
  /** 0-100. Ignored (and never shown) when `indeterminate` is set. */
  value?: number;
  /**
   * The work is real but the TOTAL is not known yet (the backend's
   * `rows_total_is_estimate`). The ring then shows a moving arc and NO
   * percentage, because any number printed in the middle would be derived
   * from a denominator the server has told us not to trust.
   */
  indeterminate?: boolean;
  label: string;
  /** Replaces the percentage in the middle - e.g. real row counts. */
  caption?: string;
  /**
   * Exact text for the middle, when the caller has a more precise rendering
   * of the same number than `Math.round` gives. Used so the panel can print
   * the API's own "41.9%" rather than rounding it to 42% for the picture.
   */
  displayValue?: string;
  className?: string;
  size?: number;
}

const STROKE = 14;

/**
 * The crimson progress ring from the Processing mockup.
 *
 * Two SVG circles and a `stroke-dashoffset` - no chart library for one arc.
 * The ARIA shape mirrors `Progress`: an indeterminate ring deliberately
 * carries no `aria-valuenow`, so a screen reader announces "in progress"
 * rather than a percentage the server has not actually reported.
 */
export function ProgressRing({
  value = 0,
  indeterminate = false,
  label,
  caption,
  displayValue,
  className,
  size = 208,
}: ProgressRingProps) {
  const clamped = Math.max(0, Math.min(100, value));
  const radius = (size - STROKE) / 2;
  const circumference = 2 * Math.PI * radius;
  // an indeterminate ring shows a fixed quarter arc that spins, so the length
  // of the arc never implies a proportion of the work
  const dash = indeterminate ? circumference * 0.25 : (clamped / 100) * circumference;

  return (
    <div
      className={cn("relative shrink-0", className)}
      style={{ width: size, height: size }}
      role="progressbar"
      aria-label={label}
      aria-valuemin={indeterminate ? undefined : 0}
      aria-valuemax={indeterminate ? undefined : 100}
      aria-valuenow={indeterminate ? undefined : Math.round(clamped)}
      aria-valuetext={
        indeterminate ? "In progress, total not yet known" : `${Math.round(clamped)}%`
      }
    >
      <svg
        viewBox={`0 0 ${size} ${size}`}
        className={cn("size-full -rotate-90", indeterminate && "animate-spin")}
        style={indeterminate ? { animationDuration: "1.6s" } : undefined}
        aria-hidden="true"
      >
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={STROKE}
          className="stroke-primary-soft"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={STROKE}
          // a round cap on a closed ring overlaps itself and shows a seam at
          // 12 o'clock, so the last fraction of a percent squares off
          strokeLinecap={!indeterminate && clamped >= 99.5 ? "butt" : "round"}
          strokeDasharray={`${dash} ${circumference}`}
          className="stroke-primary transition-[stroke-dasharray] duration-500"
        />
      </svg>

      <div className="absolute inset-0 flex flex-col items-center justify-center gap-0.5 px-6 text-center">
        {indeterminate ? (
          <span className="text-sm font-semibold text-muted-foreground">
            Running
          </span>
        ) : (
          <span className="text-4xl font-extrabold tracking-tight text-heading">
            {displayValue ?? `${Math.round(clamped)}%`}
          </span>
        )}
        {caption ? (
          <span className="text-xs text-muted-foreground">{caption}</span>
        ) : null}
      </div>
    </div>
  );
}
