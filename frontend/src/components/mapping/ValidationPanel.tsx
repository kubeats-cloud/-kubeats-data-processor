import { CheckCircle2, Loader2, ShieldCheck, TriangleAlert } from "lucide-react";

import { DiagnosticRow } from "@/components/jobs/ErrorCallout";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { ValidationOut } from "@/types/api";
import { formatNumber } from "@/utils/format";

const SEVERITY_VARIANT = {
  high: "danger",
  medium: "warning",
  low: "neutral",
} as const;

interface ValidationPanelProps {
  validation: ValidationOut | undefined;
  isPending: boolean;
  onValidate: () => void;
  disabled?: boolean;
}

export function ValidationPanel({
  validation,
  isPending,
  onValidate,
  disabled = false,
}: ValidationPanelProps) {
  const errors = validation?.errors ?? [];
  const checks = validation?.checks ?? [];
  const catalog = validation?.warning_catalog ?? [];

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-3">
        <div className="space-y-1">
          <CardTitle>Input validation</CardTitle>
          <CardDescription>
            Runs the engine&apos;s blocking checks (E001–E006) against the files
            and the confirmed mapping. Processing stays locked until they pass.
          </CardDescription>
        </div>
        <Button onClick={onValidate} disabled={disabled || isPending} variant="outline">
          {isPending ? (
            <Loader2 className="animate-spin" aria-hidden="true" />
          ) : (
            <ShieldCheck aria-hidden="true" />
          )}
          {validation ? "Re-validate" : "Run validation"}
        </Button>
      </CardHeader>

      <CardContent className="space-y-4">
        {!validation && !isPending ? (
          <p className="text-sm text-muted-foreground">
            Not validated yet.
          </p>
        ) : null}

        {validation?.ok ? (
          <Alert variant="accent">
            <CheckCircle2 aria-hidden="true" />
            <AlertTitle>Inputs passed validation</AlertTitle>
            <AlertDescription>
              Running in <strong>{validation.rule_mode}</strong> mode with
              excel_compat <strong>{String(validation.excel_compat)}</strong>{" "}
              (diagnostics catalog v{validation.diagnostics_version}).
            </AlertDescription>
          </Alert>
        ) : null}

        {errors.length > 0 ? (
          <div className="space-y-2">
            <h4 className="flex items-center gap-2 text-sm font-semibold">
              <TriangleAlert className="size-4 text-destructive" aria-hidden="true" />
              {errors.length} blocking {errors.length === 1 ? "error" : "errors"}
            </h4>
            <ul className="space-y-2">
              {errors.map((error, index) => (
                <DiagnosticRow key={`${error.code}-${index}`} body={error} />
              ))}
            </ul>
          </div>
        ) : null}

        {checks.length > 0 ? (
          <div className="space-y-2">
            <h4 className="text-sm font-semibold">Per-sheet checks</h4>
            <ul className="space-y-1.5">
              {checks.map((check, index) => (
                <li
                  key={`${check.kind}-${index}`}
                  className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-card px-3 py-2 text-sm"
                >
                  {check.ok ? (
                    <CheckCircle2 className="size-4 text-success" aria-hidden="true" />
                  ) : (
                    <TriangleAlert className="size-4 text-destructive" aria-hidden="true" />
                  )}
                  <span className="font-medium capitalize">{check.kind}</span>
                  {check.sheet ? (
                    <code className="font-mono text-xs text-muted-foreground">
                      {check.sheet}
                    </code>
                  ) : null}
                  {check.declared_data_rows != null ? (
                    <span className="text-xs text-muted-foreground">
                      ~{formatNumber(check.declared_data_rows)} rows
                    </span>
                  ) : null}
                  {check.mapped_fields ? (
                    <span className="text-xs text-muted-foreground">
                      {check.mapped_fields.length} fields mapped
                    </span>
                  ) : null}
                  {check.code ? <Badge variant="danger">{check.code}</Badge> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {catalog.length > 0 ? (
          <details className="rounded-md border border-border bg-card/60 p-3">
            <summary className="cursor-pointer text-sm font-medium">
              Non-blocking warnings this run can raise ({catalog.length})
            </summary>
            <ul className="mt-3 space-y-1.5">
              {catalog.map((entry) => (
                <li key={entry.code} className="flex items-center gap-2 text-sm">
                  <Badge
                    variant={
                      SEVERITY_VARIANT[
                        entry.severity as keyof typeof SEVERITY_VARIANT
                      ] ?? "neutral"
                    }
                  >
                    {entry.code}
                  </Badge>
                  <span>{entry.title}</span>
                  <span className="text-xs text-muted-foreground">({entry.scope})</span>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-muted-foreground">
              Warnings never change the output files and are never added as a
              column to the CRM upload.
            </p>
          </details>
        ) : null}
      </CardContent>
    </Card>
  );
}
