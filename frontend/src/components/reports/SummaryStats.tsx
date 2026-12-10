import {
  AtSign,
  Copy,
  CopyCheck,
  FileQuestion,
  Link2,
  MailWarning,
  Unlink,
  Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { StatTile, type StatTone } from "@/components/ui/stat-tile";
import type { SummaryOut } from "@/types/api";
import { formatDuration, formatNumber, humanise } from "@/utils/format";

/**
 * The eight headline counts, each with the icon and tone the mockup's stat
 * tiles use. The tone is decorative - a count means the same thing whatever
 * colour its circle is - but it does group the "clean" counts (brand/green)
 * apart from the ones an operator usually wants to look at (amber).
 */
const HEADLINE: {
  key: string;
  label: string;
  icon: LucideIcon;
  tone: StatTone;
}[] = [
  { key: "total_leads", label: "Lead rows", icon: Users, tone: "brand" },
  {
    key: "matched_leads",
    label: "Matched to an application",
    icon: Link2,
    tone: "green",
  },
  {
    key: "unmatched_leads",
    label: "Unmatched leads",
    icon: Unlink,
    tone: "violet",
  },
  {
    key: "distinct_matched_emails",
    label: "Distinct matched emails",
    icon: AtSign,
    tone: "brand",
  },
  {
    key: "duplicate_lead_emails",
    label: "Duplicate lead emails",
    icon: CopyCheck,
    tone: "amber",
  },
  {
    key: "duplicate_application_matches",
    label: "Duplicate application matches",
    icon: Copy,
    tone: "amber",
  },
  {
    key: "applications_without_lead",
    label: "Applications with no lead",
    icon: FileQuestion,
    tone: "amber",
  },
  {
    key: "missing_emails",
    label: "Rows with no email",
    icon: MailWarning,
    tone: "amber",
  },
];

export function SummaryStats({ summary }: { summary: SummaryOut }) {
  const counts = summary.counts ?? {};
  const distributions = summary.distributions ?? {};
  const integrity = summary.integrity ?? {};
  const benchmark = summary.benchmark ?? {};

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {HEADLINE.filter((item) => counts[item.key] !== undefined).map((item) => (
          <StatTile
            key={item.key}
            icon={item.icon}
            tone={item.tone}
            label={item.label}
            value={formatNumber(counts[item.key])}
            data-testid={`stat-${item.key}`}
          />
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {Object.entries(distributions).map(([name, buckets]) => (
          <Card key={name}>
            <CardHeader>
              <CardTitle className="text-sm">{humanise(name)} distribution</CardTitle>
              <CardDescription>
                Counted while the rows streamed; no second pass over the data.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Distribution buckets={buckets} />
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Output integrity</CardTitle>
            <CardDescription>
              Each file was reopened after writing and checked against the config.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {Object.entries(integrity).length === 0 ? (
              <p className="text-sm text-muted-foreground">Not available.</p>
            ) : (
              Object.entries(integrity).map(([name, check]) => (
                <div
                  key={name}
                  className="flex flex-wrap items-center gap-2 rounded-md border border-border px-3 py-2 text-sm"
                >
                  <Badge variant={check.verified ? "accent" : "danger"}>
                    {check.verified ? "Verified" : "Failed"}
                  </Badge>
                  <span className="font-medium capitalize">{name}</span>
                  <code className="font-mono text-xs text-muted-foreground">
                    {check.sheet}
                  </code>
                  <span className="text-xs text-muted-foreground">
                    {check.columns} cols · {formatNumber(check.rows)} rows
                  </span>
                </div>
              ))
            )}
            {/* The API also returns an absolute server path per file; it is
                deliberately not rendered. See docs/regression_findings.md. */}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Run benchmark</CardTitle>
            <CardDescription>
              Reported by the engine for this job.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <Metric label="Rows" value={formatNumber(benchmark.rows)} />
              <Metric label="Duration" value={formatDuration(benchmark.seconds)} />
              <Metric
                label="Rows / second"
                value={formatNumber(benchmark.rows_per_second)}
              />
              <Metric
                label="Peak memory"
                value={
                  benchmark.peak_process_mb != null
                    ? `${benchmark.peak_process_mb} MB`
                    : "—"
                }
              />
            </dl>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
        {label}
      </dt>
      <dd className="text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Distribution({ buckets }: { buckets: Record<string, number> }) {
  const entries = Object.entries(buckets).sort((a, b) => b[1] - a[1]);
  const max = entries.reduce((peak, [, count]) => Math.max(peak, count), 0) || 1;

  if (entries.length === 0) {
    return <p className="text-sm text-muted-foreground">No values recorded.</p>;
  }

  return (
    <ul className="space-y-2">
      {entries.map(([label, count]) => (
        <li key={label} className="space-y-1">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate" title={label}>
              {label}
            </span>
            <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">
              {formatNumber(count)}
            </span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-accent/70"
              style={{ width: `${(count / max) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
