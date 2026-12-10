/**
 * The "LeadOps" wordmark: "Lead" in heading ink, "Ops" in the brand crimson.
 *
 * One `<span>` with two coloured halves rather than an image, so it scales
 * with the type ramp and inverts correctly in dark mode. The two halves are
 * split visually only - the element reads as the single word "LeadOps" to a
 * screen reader, which is why there is no space or separator between them.
 *
 * The product UI is "KU LeadOps". The FILES it produces are still KU Beats
 * (Master_Working_File.xlsx, KU_Beats_Upload_File.xlsx) and the CRM format is
 * still the KU Beats format - this is a name for the app, not for the output.
 */
import { cn } from "@/utils/cn";

interface WordmarkProps {
  className?: string;
  /** Prefix the university short name, as the page titles do. */
  withKu?: boolean;
}

export function Wordmark({ className, withKu = false }: WordmarkProps) {
  return (
    <span
      className={cn(
        "font-sans text-xl font-extrabold leading-none tracking-tight",
        className,
      )}
    >
      {withKu ? <span className="text-heading">KU&nbsp;</span> : null}
      <span className="text-heading">Lead</span>
      <span className="text-primary">Ops</span>
    </span>
  );
}
