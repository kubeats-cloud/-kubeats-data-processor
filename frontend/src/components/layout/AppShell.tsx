import * as React from "react";
import { Outlet } from "react-router-dom";

import { Sidebar } from "@/components/layout/Sidebar";
import { StatusBar } from "@/components/layout/StatusBar";
import { Topbar } from "@/components/layout/Topbar";
import { TooltipProvider } from "@/components/ui/tooltip";

const STORAGE_KEY = "ku-beats-sidebar-collapsed";

export function AppShell() {
  const [collapsed, setCollapsed] = React.useState(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });

  const toggle = React.useCallback(() => {
    setCollapsed((previous) => {
      const next = !previous;
      try {
        window.localStorage.setItem(STORAGE_KEY, String(next));
      } catch {
        // non-fatal: the sidebar still toggles for this session
      }
      return next;
    });
  }, []);

  return (
    <TooltipProvider delayDuration={300}>
      <div className="flex h-screen overflow-hidden bg-background">
        <Sidebar collapsed={collapsed} onToggle={toggle} />
        <div className="relative flex min-w-0 flex-1 flex-col">
          {/*
            The signature wash. Fixed to the content column and painted behind
            everything in it, so it survives scrolling the way it does in the
            mockups instead of sliding away with the first screenful. Two
            static radial gradients (see .brand-wash) - no animation, no image
            request, and out of both the hit-testing and the a11y tree.
          */}
          <div
            className="brand-wash pointer-events-none absolute inset-x-0 top-0 h-[26rem]"
            aria-hidden="true"
          />
          <Topbar />
          <main
            id="main"
            className="scroll-thin relative min-w-0 flex-1 overflow-y-auto px-6 py-7"
          >
            <div className="mx-auto max-w-[1600px]">
              <Outlet />
            </div>
          </main>
          <StatusBar />
        </div>
      </div>
    </TooltipProvider>
  );
}
