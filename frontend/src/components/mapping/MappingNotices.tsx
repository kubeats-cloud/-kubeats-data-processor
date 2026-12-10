import { Info, ShieldCheck, TriangleAlert } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { ColumnSheetOut } from "@/types/api";

/**
 * The notices that sit above a mapping table: ambiguities, missing required
 * fields, unmapped headers, the positional pre-split, and the standing
 * reassurance that normalisation is display-only.
 */
export function MappingNotices({ sheet }: { sheet: ColumnSheetOut }) {
  const ambiguous = Object.entries(sheet.ambiguous ?? {});
  const missing = sheet.missing_required ?? [];
  const unmapped = sheet.unmapped_headers ?? [];
  const presplit = sheet.presplit_columns ?? null;

  return (
    <div className="space-y-3">
      {missing.length > 0 ? (
        <Alert variant="destructive">
          <TriangleAlert aria-hidden="true" />
          <AlertTitle>Required field not detected</AlertTitle>
          <AlertDescription>
            <p>
              {missing.map((field) => (
                <code key={field} className="mr-2 font-mono text-xs">
                  {field}
                </code>
              ))}
            </p>
            <p className="mt-1 text-muted-foreground">
              Pick the right column in the Override list below. Email is the only
              join key (BR-01), so processing cannot start without it.
            </p>
          </AlertDescription>
        </Alert>
      ) : null}

      {ambiguous.length > 0 ? (
        <Alert variant="warning">
          <TriangleAlert aria-hidden="true" />
          <AlertTitle>
            Ambiguous mapping — {ambiguous.length} field
            {ambiguous.length === 1 ? "" : "s"} need a decision
          </AlertTitle>
          <AlertDescription className="space-y-2">
            {ambiguous.map(([field, candidates]) => (
              <div key={field}>
                <code className="font-mono text-xs">{field}</code>
                <span className="text-muted-foreground"> is claimed by </span>
                {candidates.map((candidate) => (
                  <Badge key={candidate.index} variant="outline" className="ml-1">
                    col {candidate.index + 1}: {candidate.header || "(blank)"}
                  </Badge>
                ))}
              </div>
            ))}
            <p className="text-muted-foreground">
              Choosing a column below settles it — an explicit override clears the
              ambiguity for that field.
            </p>
          </AlertDescription>
        </Alert>
      ) : null}

      {presplit ? (
        <Alert variant="info">
          <Info aria-hidden="true" />
          <AlertTitle>Pre-split campaign columns found by position</AlertTitle>
          <AlertDescription>
            Source, Medium and Campaign were read from columns{" "}
            {Object.values(presplit)
              .map((index) => index + 1)
              .join(", ")}
            . In the reference export the 2nd and 3rd of those headers are empty,
            so they cannot be found by name. See open decision OD-03.
          </AlertDescription>
        </Alert>
      ) : null}

      <Alert>
        <ShieldCheck aria-hidden="true" />
        <AlertTitle>Header matching never changes your data</AlertTitle>
        <AlertDescription>
          Headers are trimmed and lower-cased only to <em>identify</em> a column.
          The original header text, every cell value, number formats and blanks
          are written through unchanged.
        </AlertDescription>
      </Alert>

      {unmapped.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          <span className="font-medium">Ignored columns ({unmapped.length}): </span>
          {unmapped.map((header) => header.header).join(", ")}
        </p>
      ) : null}
    </div>
  );
}
