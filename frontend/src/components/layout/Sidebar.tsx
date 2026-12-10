import {
  ChevronLeft,
  Database,
  FileSpreadsheet,
  LayoutDashboard,
  PanelLeftOpen,
  Settings,
  ShieldCheck,
  Table2,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { NavLink } from "react-router-dom";

import { FlameMark } from "@/components/brand/FlameMark";
import { KarnavatiFooter } from "@/components/brand/KarnavatiFooter";
import { Wordmark } from "@/components/brand/Wordmark";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/utils/cn";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

/**
 * The nav is exactly the routes this app has.
 *
 * The mockups also show "Export Center" and "History" entries. Exports live
 * on the job's own results step (and on the validation page), and there is no
 * history route - so adding those two would be two links to nowhere. The
 * styling follows the mockup; the information architecture stays the one the
 * app actually implements.
 */
const NAV: NavItem[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/new", label: "New Processing", icon: FileSpreadsheet },
  { to: "/convert", label: "Master Conversion", icon: Database },
  { to: "/preview", label: "Data Preview", icon: Table2 },
  { to: "/reports", label: "Validation", icon: ShieldCheck },
  { to: "/settings", label: "Settings", icon: Settings },
];

interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
}

export function Sidebar({ collapsed, onToggle }: SidebarProps) {
  return (
    <aside
      data-collapsed={collapsed}
      className={cn(
        "flex shrink-0 flex-col border-r border-border bg-card transition-[width] duration-150",
        collapsed ? "w-[4.5rem]" : "w-64",
      )}
    >
      <div
        className={cn(
          "flex flex-col items-center gap-2 px-4 pb-6 pt-7",
          collapsed && "px-0 pb-5 pt-6",
        )}
      >
        <FlameMark className={collapsed ? "size-9" : "size-11"} />
        {collapsed ? (
          <span className="sr-only">KU LeadOps</span>
        ) : (
          <Wordmark className="text-[1.375rem]" />
        )}
      </div>

      <nav
        className={cn("flex-1 space-y-1", collapsed ? "px-2" : "px-3")}
        aria-label="Main"
      >
        {NAV.map((item) => {
          const link = (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-btn px-3 py-2.5 text-sm font-medium transition-colors duration-150",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card",
                  isActive
                    ? // the mockup's solid crimson block
                      "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:bg-primary-soft hover:text-primary-strong",
                  collapsed && "justify-center px-0",
                )
              }
            >
              <item.icon className="size-[1.125rem] shrink-0" aria-hidden="true" />
              {collapsed ? (
                <span className="sr-only">{item.label}</span>
              ) : (
                <span className="truncate">{item.label}</span>
              )}
            </NavLink>
          );
          return collapsed ? (
            <Tooltip key={item.to}>
              <TooltipTrigger asChild>{link}</TooltipTrigger>
              <TooltipContent side="right">{item.label}</TooltipContent>
            </Tooltip>
          ) : (
            link
          );
        })}
      </nav>

      {collapsed ? null : <KarnavatiFooter />}

      <div className={cn("p-2", collapsed ? "pb-3" : "px-3 pb-3")}>
        <Button
          variant="ghost"
          size="sm"
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "w-full justify-start gap-3 text-muted-foreground",
            collapsed && "justify-center",
          )}
        >
          {collapsed ? (
            <PanelLeftOpen className="size-4" aria-hidden="true" />
          ) : (
            <>
              <ChevronLeft className="size-4" aria-hidden="true" />
              <span>Collapse</span>
            </>
          )}
        </Button>
      </div>
    </aside>
  );
}
