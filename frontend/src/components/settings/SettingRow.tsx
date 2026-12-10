import type { LucideIcon } from "lucide-react";
import type * as React from "react";

import { Switch } from "@/components/ui/switch";

interface SettingRowProps {
  icon: LucideIcon;
  label: string;
  description?: React.ReactNode;
  /** The value, rendered to the right. Omit when `checked` is used. */
  children?: React.ReactNode;
  /**
   * Render the value as the mockup's toggle. **Read-only on purpose**: this
   * screen reports what the engine is running, and a rule changes by a
   * reviewed edit to config/business_rules.json plus a regression run, never
   * by a click in a browser. The control is `disabled` and marked
   * `aria-readonly`, and the state is ALSO given as text beside it so the
   * value does not depend on reading a switch position.
   */
  checked?: boolean;
}

/**
 * One reported setting, shaped like the Settings mockup's rows: an icon in a
 * tinted well, a bold label, a muted explanation, and the value on the right.
 */
export function SettingRow({
  icon: Icon,
  label,
  description,
  children,
  checked,
}: SettingRowProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-background p-4">
      <div className="flex min-w-0 items-start gap-3.5">
        <span
          className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-btn bg-secondary text-muted-foreground"
          aria-hidden="true"
        >
          <Icon className="size-[1.125rem]" />
        </span>
        <div className="min-w-0 space-y-0.5">
          <p className="text-sm font-bold text-heading">{label}</p>
          {description ? (
            <p className="text-xs leading-relaxed text-muted-foreground">
              {description}
            </p>
          ) : null}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-2.5">
        {checked === undefined ? (
          children
        ) : (
          <>
            <span className="font-mono text-xs text-muted-foreground">
              {String(checked)}
            </span>
            <Switch
              checked={checked}
              disabled
              aria-readonly="true"
              aria-label={`${label} (reported by the server, read-only)`}
              className="disabled:cursor-default disabled:opacity-100"
            />
          </>
        )}
      </div>
    </div>
  );
}
