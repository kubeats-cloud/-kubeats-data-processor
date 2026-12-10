import {
  CheckCircle2,
  Columns3,
  FileSpreadsheet,
  Hash,
  Rows3,
  RefreshCw,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { SheetInfo, UploadedFileOut } from "@/types/api";
import { formatBytes, formatNumber, formatRelative } from "@/utils/format";

interface FileCardProps {
  file: UploadedFileOut;
  sheetInfo?: SheetInfo;
  /** Column count of the selected sheet, when the mapping step knows it. */
  columnCount?: number;
  selectedSheet?: string | null;
  onSelectSheet?: (sheet: string) => void;
  onReplace?: () => void;
  canReplace: boolean;
  slotLabel: string;
}

export function FileCard({
  file,
  sheetInfo,
  columnCount,
  selectedSheet,
  onSelectSheet,
  onReplace,
  canReplace,
  slotLabel,
}: FileCardProps) {
  const sheets = sheetInfo?.sheets ?? [];
  // Until the operator picks one, show what the engine auto-detected - that is
  // the sheet it would actually read, so the row count should reflect it.
  const detected =
    sheetInfo?.detected?.leads ??
    sheetInfo?.detected?.master ??
    sheetInfo?.detected?.applications ??
    sheets[0] ??
    null;
  const active = selectedSheet ?? sheetInfo?.selected ?? detected;
  const rows = active ? sheetInfo?.declared_data_rows?.[active] : undefined;

  return (
    <div
      className="space-y-3 rounded-lg border border-border bg-card p-4"
      data-testid={`file-card-${file.slot}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-btn bg-success-soft text-success">
            <FileSpreadsheet className="size-4" aria-hidden="true" />
          </span>
          <div className="min-w-0 space-y-0.5">
            <div className="flex flex-wrap items-center gap-2">
              <p className="truncate text-sm font-semibold" title={file.original_name}>
                {file.original_name}
              </p>
              <Badge variant="accent">
                <CheckCircle2 className="size-3" aria-hidden="true" />
                Accepted
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground">
              {slotLabel} &middot; {formatBytes(file.size_bytes)} &middot; uploaded{" "}
              {formatRelative(file.uploaded_at)}
            </p>
          </div>
        </div>
        {canReplace && onReplace ? (
          <Button variant="ghost" size="sm" onClick={onReplace}>
            <RefreshCw aria-hidden="true" />
            Replace
          </Button>
        ) : null}
      </div>

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat
          icon={Rows3}
          label="Rows (declared)"
          value={formatNumber(rows ?? null)}
          hint="From the sheet's declared dimension - an estimate until the run finishes."
        />
        <Stat
          icon={Columns3}
          label="Columns"
          value={columnCount === undefined ? "—" : formatNumber(columnCount)}
        />
        <Stat icon={Hash} label="Sheets" value={formatNumber(sheets.length)} />
        <div className="col-span-2 sm:col-span-1">
          <dt className="mb-1 text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Fingerprint
          </dt>
          <dd>
            <Tooltip>
              <TooltipTrigger asChild>
                <code className="cursor-help font-mono text-xs text-muted-foreground">
                  {file.fingerprint.slice(0, 10)}…
                </code>
              </TooltipTrigger>
              <TooltipContent>
                SHA-256 of the uploaded bytes — an identity, not the contents.
              </TooltipContent>
            </Tooltip>
          </dd>
        </div>
      </dl>

      {sheets.length > 0 && onSelectSheet ? (
        <div className="space-y-1.5">
          <label
            htmlFor={`sheet-${file.slot}`}
            className="text-xs font-medium text-muted-foreground"
          >
            Sheet to read
          </label>
          <Select
            value={active ?? undefined}
            onValueChange={onSelectSheet}
            disabled={!canReplace}
          >
            <SelectTrigger id={`sheet-${file.slot}`} className="h-8 text-xs">
              <SelectValue placeholder="Auto-detect" />
            </SelectTrigger>
            <SelectContent>
              {sheets.map((sheet) => (
                <SelectItem key={sheet} value={sheet}>
                  {sheet}
                  {sheetInfo?.declared_data_rows?.[sheet] != null
                    ? ` · ~${formatNumber(sheetInfo.declared_data_rows[sheet])} rows`
                    : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      ) : null}
    </div>
  );
}

function Stat({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: typeof Rows3;
  label: string;
  value: string;
  hint?: string;
}) {
  const body = (
    <div>
      <dt className="mb-1 flex items-center gap-1 text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
        <Icon className="size-3" aria-hidden="true" />
        {label}
      </dt>
      <dd className="text-sm font-semibold">{value}</dd>
    </div>
  );
  if (!hint) return body;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div className="cursor-help">{body}</div>
      </TooltipTrigger>
      <TooltipContent>{hint}</TooltipContent>
    </Tooltip>
  );
}
