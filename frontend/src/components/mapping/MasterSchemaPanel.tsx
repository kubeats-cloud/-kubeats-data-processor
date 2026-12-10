import { CheckCircle2, TriangleAlert } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { ColumnSheetOut } from "@/types/api";

/**
 * Mode `convert` reads an existing Master by column POSITION (the Master has
 * duplicate headers by design), so there is no alias mapping to show - only a
 * schema verdict.
 */
export function MasterSchemaPanel({ sheet }: { sheet: ColumnSheetOut }) {
  const mismatches = sheet.schema_mismatches ?? [];
  const ok = sheet.schema_ok === true;

  return (
    <div className="space-y-4">
      {ok ? (
        <Alert variant="accent">
          <CheckCircle2 aria-hidden="true" />
          <AlertTitle>Schema matches the 36-column Master template</AlertTitle>
          <AlertDescription>
            Every header is byte-exact, including the deliberate leading spaces on
            &quot; L1 User Called at&quot; and &quot; L3 User Called at&quot;. The
            sheet will be read by column position.
          </AlertDescription>
        </Alert>
      ) : (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden="true" />
          <AlertTitle>
            Template mismatch — {mismatches.length} column
            {mismatches.length === 1 ? "" : "s"} differ
          </AlertTitle>
          <AlertDescription>
            Conversion reads the Master by position, so a shifted or renamed
            column would silently produce a wrong upload file. Validation will
            report this as <strong>E005</strong>.
          </AlertDescription>
        </Alert>
      )}

      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <div>
          <dt className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Sheet
          </dt>
          <dd className="text-sm font-medium">{sheet.sheet ?? "Not found"}</dd>
        </div>
        <div>
          <dt className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Addressed by
          </dt>
          <dd className="text-sm font-medium">{sheet.addressed_by ?? "position"}</dd>
        </div>
        <div>
          <dt className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Expected columns
          </dt>
          <dd className="text-sm font-medium">{sheet.expected_columns ?? 36}</dd>
        </div>
      </dl>

      {mismatches.length > 0 ? (
        <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
          <Table>
            <TableHeader className="bg-muted/60">
              <TableRow className="hover:bg-transparent">
                <TableHead>Position</TableHead>
                <TableHead>Expected header</TableHead>
                <TableHead>Found</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {mismatches.map((mismatch) => (
                <TableRow key={mismatch.position}>
                  <TableCell className="font-mono text-xs">{mismatch.position}</TableCell>
                  <TableCell className="font-mono text-xs">
                    {JSON.stringify(mismatch.expected)}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-destructive">
                    {JSON.stringify(mismatch.found)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : null}
    </div>
  );
}
