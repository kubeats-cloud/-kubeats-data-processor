import { Badge } from "@/components/ui/badge";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { JobState } from "@/types/api";
import { STATE_META } from "@/utils/jobState";

const TONE_TO_VARIANT = {
  neutral: "neutral",
  info: "info",
  accent: "accent",
  success: "success",
  warning: "warning",
  danger: "danger",
} as const;

export function JobStateBadge({ state }: { state: JobState }) {
  const meta = STATE_META[state];
  if (!meta) return <Badge variant="neutral">{state}</Badge>;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant={TONE_TO_VARIANT[meta.tone]} data-testid={`state-${state}`}>
          {meta.label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{meta.description}</TooltipContent>
    </Tooltip>
  );
}
