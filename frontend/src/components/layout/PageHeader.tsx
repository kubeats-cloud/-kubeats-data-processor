import type * as React from "react";

import { cn } from "@/utils/cn";

interface PageHeaderProps {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}

/**
 * The large title + muted subtitle that opens every page in the mockups.
 *
 * `title` is a ReactNode rather than a string so a page can colour part of it
 * the way the dashboard does ("Welcome to **KU LeadOps**") without a second
 * header component.
 */
export function PageHeader({
  title,
  description,
  actions,
  children,
  className,
}: PageHeaderProps) {
  return (
    <div className={cn("mb-7 space-y-5", className)}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1.5">
          <h2 className="text-3xl font-extrabold leading-tight tracking-tight text-heading">
            {title}
          </h2>
          {description ? (
            <p className="max-w-3xl text-sm text-muted-foreground">{description}</p>
          ) : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </div>
  );
}
