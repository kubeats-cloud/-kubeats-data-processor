/**
 * The sidebar footer: a small red tick above "Karnavati University".
 *
 * Decorative, and deliberately quiet - it sits at the bottom of the nav and
 * should never compete with it. The tick is an inline SVG so it inherits the
 * brand colour rather than shipping a second asset.
 */
import { cn } from "@/utils/cn";

export function KarnavatiFooter({ className }: { className?: string }) {
  return (
    <div className={cn("flex flex-col items-center gap-2 px-3 py-5", className)}>
      <svg
        viewBox="0 0 24 24"
        className="size-5 text-primary"
        aria-hidden="true"
      >
        <path
          d="M3.5 12.5 9 18 20.5 6.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <p className="text-center text-xs font-medium text-muted-foreground">
        Karnavati University
      </p>
    </div>
  );
}
