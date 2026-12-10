import { Loader2, Search, TriangleAlert, X } from "lucide-react";
import * as React from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatNumber } from "@/utils/format";

export const PAGE_SIZES = [25, 50, 100, 200] as const;

interface PreviewToolbarProps {
  search: string;
  onSearchChange: (value: string) => void;
  warningsOnly: boolean;
  onWarningsOnlyChange: (value: boolean) => void;
  pageSize: number;
  onPageSizeChange: (value: number) => void;
  total: number;
  totalIsExact: boolean;
  returned: number;
  isFetching: boolean;
  idPrefix: string;
}

export function PreviewToolbar({
  search,
  onSearchChange,
  warningsOnly,
  onWarningsOnlyChange,
  pageSize,
  onPageSizeChange,
  total,
  totalIsExact,
  returned,
  isFetching,
  idPrefix,
}: PreviewToolbarProps) {
  const [draft, setDraft] = React.useState(search);

  // keep the box in step when the page resets the query (e.g. tab change)
  React.useEffect(() => setDraft(search), [search]);

  // debounce so each keystroke does not hit the server
  React.useEffect(() => {
    if (draft === search) return;
    const timer = window.setTimeout(() => onSearchChange(draft), 300);
    return () => window.clearTimeout(timer);
  }, [draft, search, onSearchChange]);

  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1.5">
          <Label htmlFor={`${idPrefix}-search`} className="text-xs text-muted-foreground">
            Search all columns
          </Label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              id={`${idPrefix}-search`}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="e.g. a program, a city, an application ID"
              className="w-72 pl-8 pr-8"
            />
            {draft ? (
              <button
                type="button"
                onClick={() => {
                  setDraft("");
                  onSearchChange("");
                }}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-sm text-muted-foreground hover:text-foreground"
                aria-label="Clear search"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>

        <div className="flex items-center gap-2 pb-2">
          <Switch
            id={`${idPrefix}-warnings-only`}
            checked={warningsOnly}
            onCheckedChange={onWarningsOnlyChange}
            aria-labelledby={`${idPrefix}-warnings-only-label`}
          />
          <Label
            id={`${idPrefix}-warnings-only-label`}
            htmlFor={`${idPrefix}-warnings-only`}
            className="flex cursor-pointer items-center gap-1.5 text-sm"
          >
            <TriangleAlert className="size-3.5 text-warning-ink" aria-hidden="true" />
            Warning rows only
          </Label>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor={`${idPrefix}-page-size`} className="text-xs text-muted-foreground">
            Rows per page
          </Label>
          <Select
            value={String(pageSize)}
            onValueChange={(value) => onPageSizeChange(Number(value))}
          >
            <SelectTrigger id={`${idPrefix}-page-size`} className="w-24">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PAGE_SIZES.map((size) => (
                <SelectItem key={size} value={String(size)}>
                  {size}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex items-center gap-2 pb-2">
        {isFetching ? (
          <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden="true" />
        ) : null}
        <Tooltip>
          <TooltipTrigger asChild>
            <Badge variant="outline" className="cursor-help">
              {formatNumber(returned)} of {totalIsExact ? "" : "≥"}
              {formatNumber(total)} records
            </Badge>
          </TooltipTrigger>
          <TooltipContent>
            {totalIsExact
              ? "Exact record count for the current filter."
              : "A filtered scan stopped as soon as this page was full, so the total is a lower bound."}
          </TooltipContent>
        </Tooltip>
      </div>
    </div>
  );
}
