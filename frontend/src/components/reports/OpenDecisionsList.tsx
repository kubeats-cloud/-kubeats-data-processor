import { ExternalLink, GitBranch } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { OpenDecision } from "@/types/api";
import { formatConfigValue } from "@/utils/format";

interface OpenDecisionsListProps {
  decisions: OpenDecision[];
  /** Compact table instead of cards. */
  dense?: boolean;
}

/**
 * The unresolved reconciliation items, each with the value the run actually
 * assumed. This is reporting only: nothing here can change a setting, which
 * is why there is no edit control anywhere in this component.
 */
export function OpenDecisionsList({ decisions, dense = false }: OpenDecisionsListProps) {
  if (decisions.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No open decisions reported by the API.
      </p>
    );
  }

  if (dense) {
    return (
      <div className="scroll-thin overflow-x-auto rounded-lg border border-border">
        <Table>
          <TableHeader className="bg-muted/60">
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-20">ID</TableHead>
              <TableHead className="min-w-[260px]">Decision</TableHead>
              <TableHead className="min-w-[220px]">Setting</TableHead>
              <TableHead className="min-w-[120px]">Active value</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {decisions.map((decision) => (
              <TableRow key={decision.id}>
                <TableCell>
                  <Badge variant="outline">{decision.id}</Badge>
                </TableCell>
                <TableCell className="text-sm">{decision.title}</TableCell>
                <TableCell>
                  {decision.setting === "-" ? (
                    <span className="text-xs text-muted-foreground">informational</span>
                  ) : (
                    <code className="font-mono text-xs">{decision.setting}</code>
                  )}
                </TableCell>
                <TableCell>
                  <code className="font-mono text-xs font-semibold">
                    {formatConfigValue(decision.current_value)}
                  </code>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    );
  }

  return (
    <ul className="space-y-3">
      {decisions.map((decision) => (
        <li
          key={decision.id}
          className="space-y-2 rounded-lg border border-border bg-card p-4"
          data-testid={`decision-${decision.id}`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">{decision.id}</Badge>
            <h4 className="text-sm font-semibold">{decision.title}</h4>
          </div>
          <p className="text-sm text-muted-foreground">{decision.summary}</p>
          <dl className="flex flex-wrap items-center gap-x-6 gap-y-1.5 text-xs">
            <div className="flex items-center gap-1.5">
              <dt className="text-muted-foreground">Setting:</dt>
              <dd>
                {decision.setting === "-" ? (
                  <span className="text-muted-foreground">informational</span>
                ) : (
                  <code className="font-mono">{decision.setting}</code>
                )}
              </dd>
            </div>
            <div className="flex items-center gap-1.5">
              <dt className="text-muted-foreground">Active value:</dt>
              <dd>
                <code className="rounded bg-secondary px-1.5 py-0.5 font-mono font-semibold">
                  {formatConfigValue(decision.current_value)}
                </code>
              </dd>
            </div>
            <div className="flex items-center gap-1.5">
              <dt className="sr-only">Reference</dt>
              <dd className="flex items-center gap-1 text-muted-foreground">
                <GitBranch className="size-3" aria-hidden="true" />
                docs/{decision.doc_ref}
              </dd>
            </div>
          </dl>
        </li>
      ))}
    </ul>
  );
}

export function OpenDecisionsFootnote() {
  return (
    <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
      <ExternalLink className="mt-0.5 size-3 shrink-0" aria-hidden="true" />
      <span>
        These items are reported, never resolved. Changing one is an approved
        config change in <code className="font-mono">config/business_rules.json</code>,
        documented in <code className="font-mono">docs/regression_findings.md</code>.
        This UI cannot alter them.
      </span>
    </p>
  );
}
