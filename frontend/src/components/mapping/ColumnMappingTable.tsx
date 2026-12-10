import { CircleHelp, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { ColumnSheetOut } from "@/types/api";
import { humanise } from "@/utils/format";

/**
 * A resolved mapping is a GOOD state, so it takes the green "mapped" pill from
 * the mockup rather than the brand crimson - crimson here would read as an
 * alarm on a row where nothing is wrong. Crimson stays for the one row that
 * genuinely needs attention: a required field with no column.
 */
const MATCH_META: Record<string, { label: string; variant: "success" | "info" | "warning" | "neutral"; hint: string }> = {
  exact: {
    label: "Exact",
    variant: "success",
    hint: "The header matches a configured alias byte-for-byte.",
  },
  normalized: {
    label: "Normalised",
    variant: "info",
    hint:
      "Matched after trimming, lower-casing and collapsing internal spaces. " +
      "That comparison is for IDENTIFICATION only — the original header and " +
      "every cell value are passed through unchanged.",
  },
  override: {
    label: "Your choice",
    variant: "warning",
    hint: "You picked this column explicitly; it overrides alias detection.",
  },
};

const NO_OVERRIDE = "__auto__";

interface ColumnMappingTableProps {
  sheet: ColumnSheetOut;
  /** Pending overrides for this side, keyed by field_id. */
  overrides: Record<string, number>;
  onOverride: (fieldId: string, index: number | null) => void;
  disabled?: boolean;
}

export function ColumnMappingTable({
  sheet,
  overrides,
  onOverride,
  disabled = false,
}: ColumnMappingTableProps) {
  const headers = sheet.headers ?? [];
  const mapped = sheet.mapped ?? {};
  const ambiguous = sheet.ambiguous ?? {};
  const missing = new Set(sheet.missing_required ?? []);
  const fields = sheet.known_fields ?? Object.keys(mapped);

  const rows = [...fields].sort((a, b) => {
    // problems first: missing, then ambiguous, then the rest alphabetically
    const score = (field: string) =>
      (missing.has(field) ? 0 : ambiguous[field] ? 1 : 2);
    const diff = score(a) - score(b);
    return diff !== 0 ? diff : a.localeCompare(b);
  });

  return (
    <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
      <Table>
        <TableHeader className="bg-muted/60">
          <TableRow className="hover:bg-transparent">
            <TableHead className="min-w-[200px]">Canonical field</TableHead>
            <TableHead className="min-w-[220px]">Detected column</TableHead>
            <TableHead className="min-w-[120px]">Match</TableHead>
            <TableHead className="min-w-[240px]">Override</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((field) => {
            const current = mapped[field];
            const conflict = ambiguous[field];
            const isMissing = missing.has(field);
            const pending = overrides[field];
            const selected =
              pending !== undefined ? String(pending) : NO_OVERRIDE;

            return (
              <TableRow key={field} data-testid={`map-row-${field}`}>
                <TableCell className="align-top">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-xs">{field}</span>
                    {isMissing ? (
                      <Badge variant="danger">Required</Badge>
                    ) : null}
                  </div>
                  <span className="text-xs text-muted-foreground">
                    {humanise(field)}
                  </span>
                </TableCell>

                <TableCell className="align-top">
                  {current ? (
                    <div className="space-y-0.5">
                      <span className="block truncate text-sm" title={current.header}>
                        {current.header || <em className="text-muted-foreground">(blank header)</em>}
                      </span>
                      <span className="text-2xs text-muted-foreground">
                        column {current.index + 1}
                      </span>
                    </div>
                  ) : (
                    <span className="text-sm text-muted-foreground">Not detected</span>
                  )}
                </TableCell>

                <TableCell className="align-top">
                  {current ? (
                    <MatchBadge match={current.match} />
                  ) : conflict ? (
                    <Badge variant="warning">
                      <TriangleAlert className="size-3" aria-hidden="true" />
                      Ambiguous
                    </Badge>
                  ) : (
                    <Badge variant="neutral">—</Badge>
                  )}
                  {conflict ? (
                    <p className="mt-1 text-2xs text-muted-foreground">
                      {conflict.length} columns claim this field
                    </p>
                  ) : null}
                </TableCell>

                <TableCell className="align-top">
                  <Select
                    value={selected}
                    onValueChange={(value) =>
                      onOverride(field, value === NO_OVERRIDE ? null : Number(value))
                    }
                    disabled={disabled}
                  >
                    <SelectTrigger
                      className="h-8 text-xs"
                      aria-label={`Override column for ${field}`}
                    >
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NO_OVERRIDE}>
                        Auto (alias detection)
                      </SelectItem>
                      {headers.map((header, index) => (
                        <SelectItem key={`${index}-${header ?? ""}`} value={String(index)}>
                          {index + 1}. {header ?? "(blank header)"}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

function MatchBadge({ match }: { match: string }) {
  const meta = MATCH_META[match];
  if (!meta) return <Badge variant="neutral">{match}</Badge>;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant={meta.variant} className="cursor-help">
          {meta.label}
          <CircleHelp className="size-3" aria-hidden="true" />
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{meta.hint}</TooltipContent>
    </Tooltip>
  );
}
