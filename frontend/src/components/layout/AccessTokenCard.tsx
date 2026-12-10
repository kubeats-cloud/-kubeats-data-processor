/**
 * The access-token field, for a deployment with `KU_AUTH_ENABLED=true`.
 *
 * It renders in one of two states, driven by `/health` rather than by a guess:
 *
 * - **auth off** (the local default): a one-line note saying no token is
 *   needed, and no field at all — the common case should ask nothing of the
 *   operator. A token already stored still shows the field, so it can be
 *   cleared after a server stops requiring one.
 * - **auth on**: the field, plus whether the token currently stored actually
 *   works — which is knowable because `/health` is the one route that answers
 *   without a token, so a successful `/health` alongside a failing `/jobs`
 *   means "the server is up and your token is wrong".
 *
 * The token is a shared deployment secret, not a personal credential (there is
 * no login to exchange it for a session — see regression finding 17), so it is
 * stored per browser in `localStorage` and shown as a password field. It is
 * never logged.
 */
import { Check, KeyRound, ShieldAlert, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useHealth, useJobList } from "@/hooks/useJobs";
import { ApiError } from "@/services/api";
import { canPersist, getToken, hasToken, setToken } from "@/services/auth";

export function AccessTokenCard() {
  const health = useHealth();
  // the job list is the cheapest PROTECTED call, so its result is what
  // tells us whether the stored token is actually accepted
  const jobs = useJobList(1);

  const [draft, setDraft] = useState(() => getToken());
  const [saved, setSaved] = useState(false);
  const [revealed, setRevealed] = useState(false);

  // clear the "Saved" tick a moment after it appears
  useEffect(() => {
    if (!saved) return;
    const timer = window.setTimeout(() => setSaved(false), 2000);
    return () => window.clearTimeout(timer);
  }, [saved]);

  const authEnabled = health.data?.settings?.auth_enabled === true;
  const stored = hasToken();
  // /health answers without a token, so a 401 anywhere else is the token's
  // fault rather than the server being down
  const rejected =
    jobs.error instanceof ApiError && jobs.error.isAuthFailure;
  const working = authEnabled && stored && !rejected && !jobs.isError;

  const save = () => {
    setToken(draft);
    setSaved(true);
    // every query refetches with the new header
    void jobs.refetch();
    void health.refetch();
  };

  if (!authEnabled && !stored && !health.isError) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck aria-hidden="true" className="size-4" />
            Access
          </CardTitle>
          <CardDescription>
            This server does not require an access token, so there is nothing to
            configure. A shared deployment can require one — the field appears
            here when it does.
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound aria-hidden="true" className="size-4" />
          Access token
        </CardTitle>
        <CardDescription>
          {authEnabled
            ? "This server requires a token on every request. Paste the one you were given; it is kept in this browser only."
            : "This server does not currently require a token. The one stored here will simply be ignored."}
        </CardDescription>
      </CardHeader>

      <CardContent className="space-y-3">
        <div className="space-y-1.5">
          <Label htmlFor="api-token">Bearer token</Label>
          <div className="flex gap-2">
            <Input
              id="api-token"
              type={revealed ? "text" : "password"}
              autoComplete="off"
              spellCheck={false}
              placeholder={stored ? "•••••• (stored)" : "paste the token"}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") save();
              }}
            />
            <Button
              type="button"
              variant="outline"
              onClick={() => setRevealed((shown) => !shown)}
            >
              {revealed ? "Hide" : "Show"}
            </Button>
            <Button type="button" onClick={save} disabled={draft === getToken()}>
              {saved ? (
                <>
                  <Check aria-hidden="true" className="size-4" /> Saved
                </>
              ) : (
                "Save"
              )}
            </Button>
          </div>
        </div>

        {rejected ? (
          <p
            role="status"
            className="flex items-center gap-1.5 text-sm text-destructive"
          >
            <ShieldAlert aria-hidden="true" className="size-4" />
            The server rejected this token. Check it with whoever set the server
            up.
          </p>
        ) : null}

        {working ? (
          <p
            role="status"
            className="flex items-center gap-1.5 text-sm text-muted-foreground"
          >
            <ShieldCheck aria-hidden="true" className="size-4" />
            Token accepted.
          </p>
        ) : null}

        {stored ? (
          <Button
            type="button"
            variant="ghost"
            className="px-0 text-xs text-muted-foreground"
            onClick={() => {
              setToken("");
              setDraft("");
              void jobs.refetch();
            }}
          >
            Forget the stored token
          </Button>
        ) : null}

        {!canPersist() ? (
          <p className="text-xs text-muted-foreground">
            This browser is blocking stored site data, so the token will be
            forgotten when the tab closes.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
