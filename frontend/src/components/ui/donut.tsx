import { cn } from "@/utils/cn";

export interface DonutSlice {
  label: string;
  value: number;
  /** A token-backed stroke class, e.g. "stroke-primary". */
  className: string;
}

interface DonutProps {
  slices: DonutSlice[];
  /** Big number in the middle. Defaults to the total of the slices. */
  centerValue?: string;
  centerLabel?: string;
  size?: number;
  className?: string;
}

const STROKE = 22;

/**
 * The "Data Distribution" donut: crimson and amber arcs with the total in
 * the middle.
 *
 * Hand-drawn with two `stroke-dasharray` arcs rather than pulling in a chart
 * library for one figure. The figures beside it are the real legend - the
 * donut is the picture of them, and the component renders nothing it has not
 * been given.
 *
 * It is `aria-hidden`: the legend next to it states every label, value and
 * percentage as text, so announcing the SVG as well would read the same
 * numbers twice.
 */
export function Donut({
  slices,
  centerValue,
  centerLabel,
  size = 184,
  className,
}: DonutProps) {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const radius = (size - STROKE) / 2;
  const circumference = 2 * Math.PI * radius;

  let offset = 0;
  const arcs = slices.map((slice) => {
    const fraction = total > 0 ? slice.value / total : 0;
    const arc = { ...slice, dash: fraction * circumference, offset };
    offset += fraction * circumference;
    return arc;
  });

  return (
    <div
      className={cn("relative shrink-0", className)}
      style={{ width: size, height: size }}
    >
      <svg viewBox={`0 0 ${size} ${size}`} className="size-full -rotate-90" aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={STROKE}
          className="stroke-secondary"
        />
        {arcs.map((arc) => (
          <circle
            key={arc.label}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={STROKE}
            strokeDasharray={`${arc.dash} ${circumference - arc.dash}`}
            strokeDashoffset={-arc.offset}
            className={arc.className}
          />
        ))}
      </svg>
      <div
        className="absolute inset-0 flex flex-col items-center justify-center text-center"
        aria-hidden="true"
      >
        <span className="text-xl font-extrabold tracking-tight text-heading">
          {centerValue ?? total.toLocaleString()}
        </span>
        {centerLabel ? (
          <span className="text-2xs font-medium uppercase tracking-wide text-muted-foreground">
            {centerLabel}
          </span>
        ) : null}
      </div>
    </div>
  );
}
