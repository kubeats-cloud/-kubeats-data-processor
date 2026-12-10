import { type VariantProps, cva } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/utils/cn";

/**
 * Status pills, per the mockups: a soft tinted fill with the matching ink,
 * borderless, full radius, small uppercase.
 *
 * Each variant pairs a `-soft` background with the readable ink for it, not
 * with the decorative base colour - `warning` in particular renders
 * `warning-ink` (#A14A07) rather than the amber #FB923C, which is 2.26:1 on
 * white and would fail AA as text. All six pairings clear 4.5:1 in both
 * themes.
 */
const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-2xs font-bold uppercase tracking-wide transition-colors",
  {
    variants: {
      variant: {
        neutral: "bg-secondary text-secondary-foreground",
        brand: "bg-primary-soft text-primary-strong",
        info: "bg-info-soft text-info",
        accent: "bg-primary-soft text-primary-strong",
        success: "bg-success-soft text-success",
        warning: "bg-warning-soft text-warning-ink",
        danger: "bg-destructive-soft text-destructive",
        outline: "border border-border-strong bg-transparent text-foreground",
      },
    },
    defaultVariants: { variant: "neutral" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
