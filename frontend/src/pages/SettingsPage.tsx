import {
  Clock,
  Columns3,
  Database,
  FileCog,
  Info,
  KeyRound,
  ListChecks,
  Lock,
  Monitor,
  ScrollText,
  Settings2,
  SlidersHorizontal,
  Tag,
  Upload,
} from "lucide-react";

import { ErrorCallout } from "@/components/jobs/ErrorCallout";
import { AccessTokenCard } from "@/components/layout/AccessTokenCard";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  OpenDecisionsFootnote,
  OpenDecisionsList,
} from "@/components/reports/OpenDecisionsList";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { SettingRow } from "@/components/settings/SettingRow";
import {
  SettingsNav,
  type SettingsSection,
} from "@/components/settings/SettingsNav";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useDiagnostics, useHealth } from "@/hooks/useJobs";
import { useTheme } from "@/hooks/useTheme";
import { API_BASE_URL } from "@/services/api";

/** The sub-nav from the mockup, pointing at the sections already on the page. */
const SECTIONS: SettingsSection[] = [
  { id: "settings-general", label: "General", icon: Settings2 },
  { id: "settings-rules", label: "Business rules", icon: SlidersHorizontal },
  { id: "settings-decisions", label: "Open decisions", icon: ListChecks },
  { id: "settings-diagnostics", label: "Diagnostics", icon: ScrollText },
  { id: "settings-browser", label: "This browser", icon: Monitor },
];

export function SettingsPage() {
  const health = useHealth();
  const diagnostics = useDiagnostics();
  const { resolved, toggle } = useTheme();
  const settings = health.data?.settings;

  return (
    <>
      <PageHeader
        title="Settings"
        description="Manage your processing preferences and business rules. The rule configuration is read-only here — it lives in config/*.json on the server."
      />

      <div className="grid gap-6 lg:grid-cols-[14rem,minmax(0,1fr)] lg:items-start">
        <SettingsNav sections={SECTIONS} />

        <div className="min-w-0 space-y-6">
        <Alert variant="info">
          <Lock aria-hidden="true" />
          <AlertTitle>Approved changes only</AlertTitle>
          <AlertDescription>
            This screen reports what the engine is running. It deliberately has
            no controls that mutate a rule: a change to the rule set is a
            reviewed edit to <code className="font-mono">config/business_rules.json</code>{" "}
            plus a regression run, not a click in a browser.
          </AlertDescription>
        </Alert>

        {health.isError ? <ErrorCallout error={health.error} /> : null}

        <div id="settings-general" className="scroll-mt-4">
          <AccessTokenCard />
        </div>

        <Card id="settings-rules" className="scroll-mt-4">
          <CardHeader>
            <CardTitle>Engine &amp; rule configuration</CardTitle>
            <CardDescription>
              Reported by <code className="font-mono">GET /health</code>. Shown
              as controls to match the design, but deliberately read-only.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {health.isPending ? (
              <Skeleton className="h-40 w-full" />
            ) : (
              <div className="space-y-3">
                <SettingRow
                  icon={FileCog}
                  label="Rule mode"
                  description="reference_exact reproduces the reference workbook; clean applies the newer rules."
                >
                  <Badge
                    variant={health.data?.rule_mode === "clean" ? "info" : "accent"}
                  >
                    {health.data?.rule_mode}
                  </Badge>
                </SettingRow>
                <SettingRow
                  icon={Tag}
                  label="Excel-fidelity (excel_compat)"
                  description="Reproduces Excel evaluation quirks; gated to reference_exact."
                  checked={health.data?.excel_compat ?? false}
                />
                <SettingRow
                  icon={Tag}
                  label="Rule config version"
                  description="The version of config/business_rules.json this build is running."
                >
                  <code className="font-mono text-xs">{health.data?.rule_version}</code>
                </SettingRow>
                <SettingRow
                  icon={ScrollText}
                  label="Diagnostics catalog version"
                  description="The E001–E006 / W001–W011 catalog version."
                >
                  <code className="font-mono text-xs">
                    {health.data?.diagnostics_version}
                  </code>
                </SettingRow>
                <SettingRow
                  icon={KeyRound}
                  label="API version"
                  description="The backend build this UI is talking to."
                >
                  <code className="font-mono text-xs">{health.data?.api_version}</code>
                </SettingRow>
                <SettingRow
                  icon={Columns3}
                  label="Master columns"
                  description="Fixed by config/master_columns.json."
                >
                  <span className="font-mono text-xs">{health.data?.master_columns}</span>
                </SettingRow>
                <SettingRow
                  icon={Database}
                  label="CRM upload columns"
                  description="Exactly 14, sheet “Format”."
                >
                  <span className="font-mono text-xs">{health.data?.upload_columns}</span>
                </SettingRow>
                <SettingRow
                  icon={Upload}
                  label="Max upload size"
                  description="Enforced on the upload stream, not a declared Content-Length."
                >
                  <span className="font-mono text-xs">
                    {settings?.max_upload_mb} MB
                  </span>
                </SettingRow>
                <SettingRow
                  icon={Clock}
                  label="Job retention"
                  description="Jobs and their files are purged after this window."
                >
                  <span className="font-mono text-xs">
                    {settings?.job_retention_hours} hours
                  </span>
                </SettingRow>
                <SettingRow
                  icon={SlidersHorizontal}
                  label="Worker threads"
                  description="How many jobs may run at once."
                >
                  <span className="font-mono text-xs">
                    {settings?.worker_threads}
                  </span>
                </SettingRow>
              </div>
            )}
          </CardContent>
        </Card>

        <Card id="settings-decisions" className="scroll-mt-4">
          <CardHeader>
            <CardTitle>Open decisions (reported, not resolved)</CardTitle>
            <CardDescription>
              Each item&apos;s currently active config value, straight from the
              diagnostics catalog.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {diagnostics.isPending ? (
              <Skeleton className="h-40 w-full" />
            ) : diagnostics.isError ? (
              <ErrorCallout error={diagnostics.error} />
            ) : (
              <OpenDecisionsList
                decisions={diagnostics.data?.open_decisions ?? []}
                dense
              />
            )}
            <OpenDecisionsFootnote />
          </CardContent>
        </Card>

        <Card id="settings-diagnostics" className="scroll-mt-4">
          <CardHeader>
            <CardTitle>Diagnostics catalog</CardTitle>
            <CardDescription>
              The blocking errors and non-blocking warnings this build can report.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {diagnostics.data ? (
              <>
                <CatalogBlock
                  title="Blocking errors"
                  entries={Object.entries(diagnostics.data.errors)}
                  tone="danger"
                />
                <CatalogBlock
                  title="Warnings"
                  entries={Object.entries(diagnostics.data.warnings)}
                  tone="warning"
                />
              </>
            ) : null}
          </CardContent>
        </Card>

        <Card id="settings-browser" className="scroll-mt-4">
          <CardHeader>
            <CardTitle>This browser</CardTitle>
            <CardDescription>
              Local display preferences. Nothing here reaches the engine.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {/* the one genuinely interactive control on this page */}
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-background p-4">
              <div className="flex min-w-0 items-start gap-3.5">
                <span
                  className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-btn bg-secondary text-muted-foreground"
                  aria-hidden="true"
                >
                  <Monitor className="size-[1.125rem]" />
                </span>
                <div className="min-w-0 space-y-0.5">
                  <Label
                    id="dark-mode-label"
                    htmlFor="dark-mode"
                    className="text-sm font-bold text-heading"
                  >
                    Dark mode
                  </Label>
                  <p className="text-xs text-muted-foreground">
                    Follows your system setting until you choose here.
                  </p>
                </div>
              </div>
              <Switch
                id="dark-mode"
                checked={resolved === "dark"}
                onCheckedChange={toggle}
                aria-labelledby="dark-mode-label"
              />
            </div>
            <div className="rounded-lg border border-border bg-background p-4">
              <p className="text-sm font-bold text-heading">API base URL</p>
              <code className="font-mono text-xs text-muted-foreground">
                {API_BASE_URL}
              </code>
              <p className="mt-1 text-xs text-muted-foreground">
                Same-origin by default; override with{" "}
                <code className="font-mono">VITE_API_BASE_URL</code> for a split
                deployment.
              </p>
            </div>
          </CardContent>
        </Card>
        </div>
      </div>
    </>
  );
}

function CatalogBlock({
  title,
  entries,
  tone,
}: {
  title: string;
  entries: [string, { title: string; message: string; hint?: string; severity?: string }][];
  tone: "danger" | "warning";
}) {
  return (
    <details className="rounded-lg border border-border bg-background p-4">
      <summary className="cursor-pointer text-sm font-bold text-heading">
        {title} ({entries.length})
      </summary>
      <ul className="mt-3 space-y-2">
        {entries.map(([code, entry]) => (
          <li key={code} className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={tone}>{code}</Badge>
              <span className="text-sm font-medium">{entry.title}</span>
              {entry.severity ? (
                <span className="text-xs capitalize text-muted-foreground">
                  {entry.severity}
                </span>
              ) : null}
            </div>
            <p className="text-xs text-muted-foreground">{entry.message}</p>
          </li>
        ))}
      </ul>
      <p className="mt-3 flex items-start gap-1.5 text-xs text-muted-foreground">
        <Info className="mt-0.5 size-3 shrink-0" aria-hidden="true" />
        Codes and text come from{" "}
        <code className="font-mono">config/diagnostics.json</code> — the same
        catalog the CLI prints from.
      </p>
    </details>
  );
}
