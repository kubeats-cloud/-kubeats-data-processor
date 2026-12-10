import { AlertTriangle, Info, WifiOff } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { ErrorBody } from "@/types/api";
import { isDiagnosticCode, toErrorBody } from "@/utils/errors";

interface ErrorCalloutProps {
  error: unknown;
  className?: string;
}

/**
 * Renders a diagnostics body as-is: code, title, message and hint all come
 * from the backend catalog, so the UI never invents its own explanation of
 * an engine rejection.
 */
export function ErrorCallout({ error, className }: ErrorCalloutProps) {
  const body = toErrorBody(error);
  const isDiagnostic = isDiagnosticCode(body.code);
  const isNetwork = body.code === "network_error";

  return (
    <Alert
      variant={isDiagnostic || isNetwork ? "destructive" : "warning"}
      className={className}
    >
      {isNetwork ? (
        <WifiOff aria-hidden="true" />
      ) : isDiagnostic ? (
        <AlertTriangle aria-hidden="true" />
      ) : (
        <Info aria-hidden="true" />
      )}
      <AlertTitle className="flex flex-wrap items-center gap-2">
        {isDiagnostic ? <Badge variant="danger">{body.code}</Badge> : null}
        <span>{body.title || "Request failed"}</span>
      </AlertTitle>
      <AlertDescription className="space-y-1.5">
        <p className="break-words">{body.message}</p>
        {body.hint ? (
          <p className="text-muted-foreground">
            <span className="font-medium">Hint: </span>
            {body.hint}
          </p>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}

/** A compact inline variant for a list of validation errors. */
export function DiagnosticRow({ body }: { body: ErrorBody }) {
  return (
    <li className="flex flex-col gap-1 rounded-md border border-destructive/30 bg-destructive/5 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="danger">{body.code}</Badge>
        <span className="text-sm font-semibold">{body.title}</span>
      </div>
      <p className="break-words text-sm">{body.message}</p>
      {body.hint ? (
        <p className="text-xs text-muted-foreground">Hint: {body.hint}</p>
      ) : null}
    </li>
  );
}
