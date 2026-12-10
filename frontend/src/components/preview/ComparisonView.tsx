import { ArrowRight, Info } from "lucide-react";
import * as React from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { Label } from "@/components/ui/label";
import type { PreviewRow } from "@/types/api";
import { cn } from "@/utils/cn";
import { DERIVED_COLUMNS } from "@/utils/derivedColumns";
import { formatCell } from "@/utils/format";

interface ComparisonViewProps {
  headers: unknown[];
  rows: PreviewRow[];
}

/**
 * Original → processed, for one row at a time. Shows which source cells fed
 * each derived column so an operator can audit a transformation without
 * opening the workbook.
 */
export function ComparisonView({ headers, rows }: ComparisonViewProps) {
  const [selected, setSelected] = React.useState<string>(
    rows[0] ? String(rows[0].row) : "",
  );

  React.useEffect(() => {
    if (rows.length === 0) return;
    const stillThere = rows.some((row) => String(row.row) === selected);
    if (!stillThere) setSelected(String(rows[0]!.row));
  }, [rows, selected]);

  const row = rows.find((candidate) => String(candidate.row) === selected);
  const header = (index: number) => formatCell(headers[index]) || `Column ${index + 1}`;

  if (rows.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-border bg-card/50 px-6 py-10 text-center text-sm text-muted-foreground">
        No rows on this page to compare. Adjust the filter or page.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <Alert variant="info">
        <Info aria-hidden="true" />
        <AlertTitle>Original values beside the engine&apos;s output</AlertTitle>
        <AlertDescription>
          Every value shown comes straight from the generated Master. The rules
          themselves run server-side — this view only lines up the inputs with
          the column they produced.
        </AlertDescription>
      </Alert>

      <div className="max-w-xs space-y-1.5">
        <Label htmlFor="comparison-row">Row on this page</Label>
        <Select value={selected} onValueChange={setSelected}>
          <SelectTrigger id="comparison-row">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {rows.map((candidate) => (
              <SelectItem key={candidate.row} value={String(candidate.row)}>
                Row {candidate.row}
                {formatCell(candidate.values[2])
                  ? ` · ${formatCell(candidate.values[2])}`
                  : ""}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
        <Table>
          <TableHeader className="bg-muted/60">
            <TableRow className="hover:bg-transparent">
              <TableHead className="min-w-[150px]">Rule</TableHead>
              <TableHead className="min-w-[280px]">Original input(s)</TableHead>
              <TableHead className="w-8" />
              <TableHead className="min-w-[220px]">Processed output</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {DERIVED_COLUMNS.map((derived) => {
              const output = row ? formatCell(row.values[derived.target]) : "";
              return (
                <TableRow key={derived.letter}>
                  <TableCell className="align-top">
                    <span className="block text-sm font-medium">{derived.rule}</span>
                    <span className="text-2xs text-muted-foreground">
                      {derived.note}
                    </span>
                  </TableCell>
                  <TableCell className="align-top">
                    <ul className="space-y-1">
                      {derived.sources.map((source) => {
                        const value = row ? formatCell(row.values[source.index]) : "";
                        return (
                          <li key={source.letter} className="flex items-baseline gap-2">
                            <Badge variant="outline">{source.letter}</Badge>
                            <span className="text-2xs text-muted-foreground">
                              {header(source.index)}
                            </span>
                            <span
                              className={cn(
                                "truncate text-sm",
                                value === "" && "text-muted-foreground",
                              )}
                              title={value}
                            >
                              {value === "" ? "—" : value}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </TableCell>
                  <TableCell className="align-middle text-muted-foreground">
                    <ArrowRight className="size-4" aria-hidden="true" />
                  </TableCell>
                  <TableCell className="align-top">
                    <div className="flex items-baseline gap-2">
                      <Badge variant="accent">{derived.letter}</Badge>
                      <span
                        className={cn(
                          "break-words text-sm font-medium",
                          output === "#N/A" && "font-mono text-warning-ink",
                          output === "" && "font-normal text-muted-foreground",
                        )}
                      >
                        {output === "" ? "—" : output}
                      </span>
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
