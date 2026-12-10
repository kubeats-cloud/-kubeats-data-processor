/**
 * The bearer token for a shared deployment.
 *
 * The backend's `KU_AUTH_ENABLED` is **off** by default, and on a local
 * single-operator install there is nothing to configure here: no token is
 * stored, no `Authorization` header is sent, and every call works. This module
 * only matters when the API is deployed with auth on
 * (see `docs/deployment.md`), where every `/api/v1` route except `/health`
 * needs `Authorization: Bearer <KU_AUTH_SECRET>`.
 *
 * Where the token lives, and why:
 *
 * - **`localStorage`, per browser.** It has to survive a reload, and the
 *   deployment's secret is a *shared team credential* rather than a personal
 *   one — there is no login to exchange it for a session (regression finding
 *   17: role-based access is future scope). An operator pastes it once on the
 *   Settings page.
 * - **Never logged, never rendered.** `Settings` shows it as a password field
 *   and this module never puts it in a console line.
 * - Reads and writes are wrapped: `localStorage` throws outright in a Safari
 *   private window and when a browser is set to block site data, and an
 *   unusable token store must degrade to "no token" rather than break the app.
 *
 * `VITE_API_TOKEN` is read as a fallback for a build that wants the token
 * baked in. It is a convenience for a kiosk-style install, not a
 * recommendation: anything in a Vite env var ends up in the shipped bundle.
 */

const STORAGE_KEY = "ku-beats.api-token";

type Listener = (token: string) => void;

const listeners = new Set<Listener>();

/** A token compiled into the bundle, if the build supplied one. */
const BUILD_TIME_TOKEN: string =
  (import.meta.env.VITE_API_TOKEN as string | undefined)?.trim() ?? "";

function read(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** The token to send, or "" when there is none. */
export function getToken(): string {
  return (read() ?? BUILD_TIME_TOKEN).trim();
}

export function hasToken(): boolean {
  return getToken() !== "";
}

/** Store (or, with an empty value, clear) the token and notify subscribers. */
export function setToken(token: string): void {
  const trimmed = token.trim();
  try {
    if (trimmed === "") window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, trimmed);
  } catch {
    // a browser blocking site data: the token is simply not persisted, and
    // the operator is told so by the Settings page
  }
  for (const listener of listeners) listener(trimmed);
}

export function clearToken(): void {
  setToken("");
}

/** True when the token could not be persisted (private window, blocked data). */
export function canPersist(): boolean {
  try {
    const probe = `${STORAGE_KEY}.probe`;
    window.localStorage.setItem(probe, "1");
    window.localStorage.removeItem(probe);
    return true;
  } catch {
    return false;
  }
}

/** Subscribe to token changes. Returns the unsubscribe function. */
export function onTokenChange(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * The auth headers for one request: `{}` when no token is configured.
 *
 * Sending nothing is correct for the default deployment — the backend ignores
 * a stray `Authorization` header when auth is off, but there is no reason to
 * send one.
 */
export function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}
