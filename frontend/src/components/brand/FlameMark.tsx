/**
 * The KU LeadOps mark: the flame with the peacock, circle removed.
 *
 * A PNG rather than inline paths - the artwork is the brand asset, not
 * something the theme recolours, so it is the same image in light and dark.
 * It is imported (not referenced from /public) so Vite fingerprints it and
 * inlines the URL at build time; the file itself is transparent-background
 * RGBA, which is what lets it sit on both the light and the dark sidebar.
 *
 * Sizing is unchanged: the box is still `size-8` unless a call site passes
 * its own `size-*`, and `object-contain` keeps the square artwork centred
 * inside whatever box it is given rather than stretching it.
 */
import { cn } from "@/utils/cn";

import markUrl from "../../leadops-favicon.png";

interface FlameMarkProps {
  className?: string;
  /** Overrides the default accessible name; pass "" to make it decorative. */
  title?: string;
}

export function FlameMark({ className, title }: FlameMarkProps) {
  return (
    <img
      src={markUrl}
      alt={title ?? "KU LeadOps"}
      className={cn("size-8 shrink-0 object-contain", className)}
      decoding="async"
    />
  );
}
