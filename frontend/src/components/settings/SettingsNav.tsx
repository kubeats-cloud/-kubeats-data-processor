import type { LucideIcon } from "lucide-react";
import * as React from "react";

import { cn } from "@/utils/cn";

export interface SettingsSection {
  id: string;
  label: string;
  icon: LucideIcon;
}

/**
 * The Settings sub-nav from the mockup: a sticky column of sections with the
 * current one as a soft crimson pill.
 *
 * It scrolls the page rather than swapping panels - every section stays on
 * one page, as it was, so nothing is hidden behind a tab an operator might
 * not open. "Current" is observed rather than assumed: an IntersectionObserver
 * tracks which section is actually in view, so the highlight follows a manual
 * scroll as well as a click.
 */
export function SettingsNav({ sections }: { sections: SettingsSection[] }) {
  const [current, setCurrent] = React.useState(sections[0]?.id ?? "");

  React.useEffect(() => {
    const elements = sections
      .map((section) => document.getElementById(section.id))
      .filter((element): element is HTMLElement => element !== null);
    if (elements.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setCurrent(visible[0].target.id);
      },
      // a band across the upper third: a section counts as "current" once its
      // heading is near the top, not when its last pixel leaves the viewport
      { root: null, rootMargin: "-80px 0px -65% 0px", threshold: 0 },
    );
    for (const element of elements) observer.observe(element);
    return () => observer.disconnect();
  }, [sections]);

  return (
    <nav aria-label="Settings sections" className="lg:sticky lg:top-2">
      <ul className="space-y-1">
        {sections.map((section) => {
          const active = section.id === current;
          return (
            <li key={section.id}>
              <a
                href={`#${section.id}`}
                aria-current={active ? "true" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-btn px-3 py-2.5 text-sm font-semibold transition-colors",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card",
                  active
                    ? "bg-primary-soft text-primary-strong"
                    : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                )}
              >
                <section.icon className="size-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{section.label}</span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
