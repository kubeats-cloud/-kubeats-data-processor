import { Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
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
import type { WarningsOut } from "@/types/api";
import { formatNumber } from "@/utils/format";

const SEVERITY_VARIANT = {
  high: "danger",
  medium: "warning",
  low: "neutral",
} as const;

const ALL = "__all__";

interface WarningsTableProps {
  data: WarningsOut | undefined;
  isFetching: boolean;
  page: number;
  onPageChange: (page: number) => void;
  code: string;
  onCodeChange: (code: string) => void;
  severity: string;
  onSeverityChange: (severity: string) => void;
  /** Codes offered in the filter, from the job's own warning totals. */
  availableCodes: { code: string; count: number; title?: string }[];
}

export function WarningsTable({
  data,
  isFetching,
  page,
  onPageChange,
  code,
  onCodeChange,
  severity,
  onSeverityChange,
  availableCodes,
}: WarningsTableProps) {
  const items = data?.items ?? [];
  const totalPages = data?.total_pages ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="warning-code" className="text-xs text-muted-foreground">
              Code
            </Label>
            <Select
              value={code || ALL}
              onValueChange={(value) => onCodeChange(value === ALL ? "" : value)}
            >
              <SelectTrigger id="warning-code" className="w-56">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All codes</SelectItem>
                {availableCodes.map((entry) => (
                  <SelectItem key={entry.code} value={entry.code}>
                    {entry.code} · {entry.title ?? ""} ({formatNumber(entry.count)})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="warning-severity" className="text-xs text-muted-foreground">
              Severity
            </Label>
            <Select
              value={severity || ALL}
              onValueChange={(value) => onSeverityChange(value === ALL ? "" : value)}
            >
              <SelectTrigger id="warning-severity" className="w-40">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All severities</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
                <SelectItem value="low">Low</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div className="flex items-center gap-2 pb-2">
          {isFetching ? (
            <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden="true" />
          ) : null}
          <Badge variant="outline">
            {formatNumber(data?.returned ?? 0)} of {formatNumber(data?.total ?? 0)}
          </Badge>
        </div>
      </div>

      {data?.items_truncated ? (
        <p className="rounded-md border border-warning/35 bg-warning/10 px-3 py-2 text-xs">
          Row-level detail is capped at {formatNumber(data.max_retained ?? 0)} items
          ({formatNumber(data.items_retained ?? 0)} retained). The per-code counts
          above remain exact.
        </p>
      ) : null}

      {items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border bg-card/50 px-6 py-10 text-center text-sm text-muted-foreground">
          No warnings match this filter.
        </div>
      ) : (
        <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
          <Table>
            <TableHeader className="bg-muted/60">
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-24">Code</TableHead>
                <TableHead className="w-24">Severity</TableHead>
                <TableHead className="min-w-[240px]">Warning</TableHead>
                <TableHead className="w-28">Scope</TableHead>
                <TableHead className="w-28">Source row</TableHead>
                <TableHead className="min-w-[180px]">Field</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item, index) => (
                <TableRow key={`${item.code}-${item.row}-${index}`}>
                  <TableCell>
                    <Badge
                      variant={
                        SEVERITY_VARIANT[item.severity as keyof typeof SEVERITY_VARIANT] ??
                        "neutral"
                      }
                    >
                      {item.code}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-xs capitalize text-muted-foreground">
                    {item.severity ?? "—"}
                  </TableCell>
                  <TableCell className="text-sm">{item.title ?? item.code}</TableCell>
                  <TableCell className="text-xs capitalize text-muted-foreground">
                    {item.scope ?? "—"}
                  </TableCell>
                  <TableCell>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span className="cursor-help font-mono text-xs">
                          {item.row ?? "—"}
                        </span>
                      </TooltipTrigger>
                      <TooltipContent>
                        Row number in the SOURCE sheet (the header counts as row 1),
                        not the output row ordinal.
                      </TooltipContent>
                    </Tooltip>
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {item.field ?? "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {totalPages > 1 ? (
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground" aria-live="polite">
            Page {formatNumber(page)} of {formatNumber(totalPages)}
          </p>
          <div className="flex gap-1">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => onPageChange(page - 1)}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => onPageChange(page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
