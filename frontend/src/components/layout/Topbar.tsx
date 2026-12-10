import { AlertTriangle, Loader2 } from "lucide-react";

import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useHealth } from "@/hooks/useJobs";

/**
 * A slim app bar - not a fake OS title bar.
 *
 * The mockups are drawn inside a desktop window frame with minimise/maximise/
 * close buttons. This is a web app served over http, so those are left out
 * deliberately: painting non-functional window controls would be a lie about
 * what the thing is. What the mockup's top-right strip genuinely carries is
 * identity and state, and that is what is kept.
 *
 * The "KU" monogram is the university, not a signed-in person. There is no
 * user model in this product (one shared bearer secret at most - see
 * regression finding 17), so the chip reports what the server actually is:
 * its API version and the rule mode every job will run under. Inventing a
 * "KU Admin" account here would put a fictional user in the UI.
 */
export function Topbar() {
  const health = useHealth();

  return (
    <header className="relative z-10 flex h-16 shrink-0 items-center justify-end gap-3 border-b border-border bg-card/80 px-6 backdrop-blur-sm">
      {health.isPending ? (
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
          Connecting
        </span>
      ) : health.isError ? (
        <Tooltip>
          <TooltipTrigger asChild>
            <span className="flex cursor-help items-center gap-1.5 text-xs font-semibold text-destructive">
              <AlertTriangle className="size-3.5" aria-hidden="true" />
              API offline
            </span>
          </TooltipTrigger>
          <TooltipContent>
            Start the backend: <code>uvicorn app.main:app --reload</code>
          </TooltipContent>
        </Tooltip>
      ) : (
        <Tooltip>
          <TooltipTrigger asChild>
            <span className="flex cursor-help items-center gap-2.5 rounded-full border border-border bg-background py-1 pl-1 pr-3">
              <span
                className="flex size-7 items-center justify-center rounded-full bg-primary-soft text-2xs font-bold text-primary-strong"
                aria-hidden="true"
              >
                KU
              </span>
              <span className="hidden text-xs font-medium text-muted-foreground sm:inline">
                API v{health.data?.api_version}
              </span>
              <Badge variant={health.data?.rule_mode === "clean" ? "info" : "brand"}>
                {health.data?.rule_mode}
              </Badge>
            </span>
          </TooltipTrigger>
          <TooltipContent>
            Rule config v{health.data?.rule_version} &middot; diagnostics v
            {health.data?.diagnostics_version} &middot; excel_compat{" "}
            {String(health.data?.excel_compat)}
          </TooltipContent>
        </Tooltip>
      )}
      <ThemeToggle />
    </header>
  );
}
