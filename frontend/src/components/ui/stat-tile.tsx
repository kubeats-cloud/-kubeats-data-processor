import type { LucideIcon } from "lucide-react";
import type * as React from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/utils/cn";

/**
 * The dashboard stat tile from the mockups: an icon in a soft tinted circle,
 * a small label, a big bold number and a quiet caption.
 *
 * The four tones match the mockup's red / amber / purple / green run. They
 * are decorative - the tone never carries meaning on its own, so a tile is
 * still complete if you cannot tell the circles apart.
 */
const TONES = {
  brand: "bg-primary-soft text-primary-strong",
  amber: "bg-warning-soft text-warning-ink",
  violet: "bg-info-soft text-info",
  green: "bg-success-soft text-success",
} as const;

export type StatTone = keyof typeof TONES;

interface StatTileProps extends React.HTMLAttributes<HTMLDivElement> {
  label: string;
  value?: React.ReactNode;
  caption?: React.ReactNode;
  icon: LucideIcon;
  tone?: StatTone;
  /** Show a placeholder instead of the value while the query is in flight. */
  loading?: boolean;
  className?: string;
}

export function StatTile({
  label,
  value,
  caption,
  icon: Icon,
  tone = "brand",
  loading = false,
  className,
  ...props
}: StatTileProps) {
  return (
    <div
      className={cn(
        "flex items-start gap-4 rounded-lg border border-border bg-card p-5 shadow-card",
        className,
      )}
      {...props}
    >
      <span
        className={cn(
          "flex size-11 shrink-0 items-center justify-center rounded-full",
          TONES[tone],
        )}
        aria-hidden="true"
      >
        <Icon className="size-5" />
      </span>
      <div className="min-w-0 space-y-0.5">
        <p className="truncate text-xs font-medium text-muted-foreground">{label}</p>
        {loading ? (
          <Skeleton className="h-8 w-20" />
        ) : (
          <p className="truncate text-2xl font-extrabold leading-tight text-heading">
            {value}
          </p>
        )}
        {caption ? (
          <p className="truncate text-xs text-muted-foreground">{caption}</p>
        ) : null}
      </div>
    </div>
  );
}
