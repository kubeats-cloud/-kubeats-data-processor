import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { formatNumber } from "@/utils/format";

interface PreviewPaginationProps {
  page: number;
  totalPages: number;
  totalIsExact: boolean;
  canNext: boolean;
  onPageChange: (page: number) => void;
  disabled?: boolean;
}

export function PreviewPagination({
  page,
  totalPages,
  totalIsExact,
  canNext,
  onPageChange,
  disabled = false,
}: PreviewPaginationProps) {
  const hasPrevious = page > 1;

  return (
    <nav
      className="flex flex-wrap items-center justify-between gap-3"
      aria-label="Preview pagination"
    >
      <p className="text-xs text-muted-foreground" aria-live="polite">
        Page <span className="font-medium text-foreground">{formatNumber(page)}</span>
        {totalPages > 0 ? (
          <>
            {" of "}
            {totalIsExact ? "" : "≥"}
            <span className="font-medium text-foreground">{formatNumber(totalPages)}</span>
          </>
        ) : null}
      </p>
      <div className="flex items-center gap-1">
        <Button
          variant="outline"
          size="icon-sm"
          onClick={() => onPageChange(1)}
          disabled={disabled || !hasPrevious}
          aria-label="First page"
        >
          <ChevronsLeft aria-hidden="true" />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          onClick={() => onPageChange(page - 1)}
          disabled={disabled || !hasPrevious}
          aria-label="Previous page"
        >
          <ChevronLeft aria-hidden="true" />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          onClick={() => onPageChange(page + 1)}
          disabled={disabled || !canNext}
          aria-label="Next page"
        >
          <ChevronRight aria-hidden="true" />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          onClick={() => onPageChange(totalPages)}
          disabled={disabled || !totalIsExact || totalPages === 0 || page >= totalPages}
          aria-label="Last page"
        >
          <ChevronsRight aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}
