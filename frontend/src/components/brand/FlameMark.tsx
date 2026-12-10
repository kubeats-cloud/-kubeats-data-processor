/**
 * The KU LeadOps flame.
 *
 * Inline SVG rather than a file: it is two paths, it has to pick up the
 * current theme, and a sidebar logo should not cost a network round trip.
 *
 * The gradient ids are suffixed with a React `useId()` because the mark
 * renders more than once on a page (sidebar, the empty-state illustration)
 * and duplicate `<linearGradient id>` values in one document make every
 * instance after the first resolve against the wrong gradient.
 */
import { useId } from "react";

import { cn } from "@/utils/cn";

interface FlameMarkProps {
  className?: string;
  /** Decorative by default; the wordmark beside it carries the name. */
  title?: string;
}

export function FlameMark({ className, title }: FlameMarkProps) {
  const uid = useId().replace(/:/g, "");
  const outer = `flame-outer-${uid}`;
  const inner = `flame-inner-${uid}`;

  return (
    <svg
      viewBox="0 0 32 32"
      className={cn("size-8", className)}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      {title ? <title>{title}</title> : null}
      <defs>
        <linearGradient id={outer} x1="50%" y1="0%" x2="50%" y2="100%">
          <stop offset="0%" stopColor="hsl(var(--blob-3))" />
          <stop offset="42%" stopColor="hsl(var(--blob-2))" />
          <stop offset="100%" stopColor="hsl(var(--primary))" />
        </linearGradient>
        <linearGradient id={inner} x1="50%" y1="100%" x2="50%" y2="0%">
          <stop offset="0%" stopColor="hsl(var(--primary-hover))" />
          <stop offset="100%" stopColor="hsl(var(--blob-2))" />
        </linearGradient>
      </defs>

      {/* outer flame */}
      <path
        fill={`url(#${outer})`}
        d="M16 2.2c.5 3.3-.8 5.3-2.6 7.2-2 2.1-4.6 4-5.8 7.2a9.9 9.9 0 0 0 2.2 10.6 8.6 8.6 0 0 1 1.3-6.6c.9-1.3 2.2-2.4 3-3.9.5 2 .1 3.6-.3 5.2-.4 1.7-.6 3.5.4 5.1a5.2 5.2 0 0 0 4.4 2.5 5.4 5.4 0 0 0 4.7-2.9c1.5-2.8.9-5.7-.4-8.4-1.4-2.9-3.4-5.4-4.2-8.6-.6-2.4-.5-4.9-2.7-7.4Z"
      />
      {/* inner tongue */}
      <path
        fill={`url(#${inner})`}
        opacity="0.95"
        d="M16.7 14.6c1.4 1.6 2.9 3.2 3.5 5.3.6 2-.2 4.3-2 5.3-1.6.9-3.8.4-4.7-1.1-.8-1.4-.4-2.9 0-4.3.5-1.8.9-3.6 1-5.4.8.1 1.6.1 2.2.2Z"
      />
    </svg>
  );
}
