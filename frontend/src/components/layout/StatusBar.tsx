/**
 * The bottom status strip: "Local workspace · <theme> · <build>".
 *
 * Every one of the three is a fact rather than decoration:
 *
 *  - "Local workspace" is literally true - the engine is local and
 *    deterministic, and nothing in this app reaches an outside service.
 *  - the theme is the resolved one, so "System" reads as the Light or Dark it
 *    actually resolved to.
 *  - the build is the API version the UI is talking to, read from /health. It
 *    is blank-safe: while the health check is in flight the segment is simply
 *    omitted rather than showing a placeholder version that is not real.
 */
import { useHealth } from "@/hooks/useJobs";
import { useTheme } from "@/hooks/useTheme";

export function StatusBar() {
  const { resolved } = useTheme();
  const health = useHealth();
  const build = health.data?.api_version;

  return (
    <footer className="flex h-8 shrink-0 items-center justify-center gap-2 border-t border-border bg-card px-6 text-2xs text-muted-foreground">
      <span>Local workspace</span>
      <span aria-hidden="true">&middot;</span>
      <span>{resolved === "dark" ? "Dark" : "Light"}</span>
      {build ? (
        <>
          <span aria-hidden="true">&middot;</span>
          <span>Build {build}</span>
        </>
      ) : null}
    </footer>
  );
}
