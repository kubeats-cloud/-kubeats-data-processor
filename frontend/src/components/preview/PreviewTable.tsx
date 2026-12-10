import {
  type ColumnDef,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { TriangleAlert } from "lucide-react";
import * as React from "react";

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
import type { PreviewRow } from "@/types/api";
import { cn } from "@/utils/cn";
import { formatCell } from "@/utils/format";

export interface PreviewTableProps {
  headers: unknown[];
  rows: PreviewRow[];
  /** Output-row ordinals that carry a warning, when known. */
  warnedRows?: Set<number>;
  /** Column indexes to highlight (the derived columns). */
  highlightColumns?: Set<number>;
  emptyMessage?: string;
}

interface TableRowModel {
  ordinal: number;
  values: unknown[];
}

/**
 * A TanStack Table over ONE page of server data.
 *
 * Pagination, search and the warnings filter are all server-side - the table
 * is given exactly the rows it should display and never sees the full sheet,
 * so a 70k-row Master costs the same to render as a 6-row one.
 */
export function PreviewTable({
  headers,
  rows,
  warnedRows,
  highlightColumns,
  emptyMessage = "No rows match the current filter.",
}: PreviewTableProps) {
  const data = React.useMemo<TableRowModel[]>(
    () => rows.map((row) => ({ ordinal: row.row, values: row.values })),
    [rows],
  );

  const columns = React.useMemo<ColumnDef<TableRowModel>[]>(() => {
    const rowNumber: ColumnDef<TableRowModel> = {
      id: "__row__",
      header: "#",
      cell: ({ row }) => {
        const warned = warnedRows?.has(row.original.ordinal) ?? false;
        return (
          <div className="flex items-center gap-1.5">
            {warned ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <TriangleAlert
                    className="size-3.5 shrink-0 text-warning-ink"
                    aria-label="This row raised a warning"
                  />
                </TooltipTrigger>
                <TooltipContent>
                  This row raised at least one warning. See Validation Reports.
                </TooltipContent>
              </Tooltip>
            ) : null}
            <span className="font-mono text-xs text-muted-foreground">
              {row.original.ordinal}
            </span>
          </div>
        );
      },
    };

    const valueColumns = headers.map<ColumnDef<TableRowModel>>((header, index) => ({
      id: `col-${index}`,
      header: () => (
        <span className="flex items-center gap-1">
          {formatCell(header) || <em className="opacity-60">(blank)</em>}
        </span>
      ),
      cell: ({ row }) => {
        const value = row.original.values[index];
        const text = formatCell(value);
        const isNa = text === "#N/A";
        return (
          <span
            className={cn(
              "block max-w-[22rem] truncate",
              isNa && "font-mono text-xs text-warning-ink",
              text === "" && "text-muted-foreground",
            )}
            title={text}
          >
            {text === "" ? "—" : text}
          </span>
        );
      },
    }));

    return [rowNumber, ...valueColumns];
  }, [headers, warnedRows]);

  const table = useReactTable({
    data,
    columns,
    getCoreRowModel: getCoreRowModel(),
    // every bit of paging/filtering happens on the server
    manualPagination: true,
    manualFiltering: true,
    manualSorting: true,
  });

  if (rows.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-border bg-card/50 px-6 py-10 text-center text-sm text-muted-foreground">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div
      className="scroll-thin overflow-x-auto rounded-lg border border-border"
      data-testid="preview-table"
    >
      <Table>
        <TableHeader className="sticky top-0 z-10 bg-muted/95 backdrop-blur">
          {table.getHeaderGroups().map((headerGroup) => (
            <TableRow key={headerGroup.id} className="hover:bg-transparent">
              {headerGroup.headers.map((header, index) => (
                <TableHead
                  key={header.id}
                  className={cn(
                    index === 0 && "sticky left-0 z-20 bg-muted/95 backdrop-blur",
                    highlightColumns?.has(index - 1) && "text-primary-strong",
                  )}
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => {
            const warned = warnedRows?.has(row.original.ordinal) ?? false;
            return (
              <TableRow
                key={row.id}
                data-warned={warned}
                data-testid={`preview-row-${row.original.ordinal}`}
              >
                {row.getVisibleCells().map((cell, index) => (
                  <TableCell
                    key={cell.id}
                    className={cn(
                      "whitespace-nowrap",
                      index === 0 && "sticky left-0 z-10 bg-card",
                      highlightColumns?.has(index - 1) && "bg-accent/5",
                    )}
                  >
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
