/**
 * The one typed client for every Phase 2 endpoint (19 paths / 21 operations).
 *
 * Contract rules this file enforces so no caller has to think about them:
 *  - every non-2xx body is the backend's `ErrorBody`; it is rethrown as an
 *    `ApiError` carrying the diagnostics code, message and hint verbatim, so
 *    the UI shows the same actionable text the CLI prints;
 *  - no business logic. The client sends and shapes, nothing else;
 *  - no PII is ever logged. Failures log the method, path and code only;
 *  - every request carries the bearer token when one is configured, so the
 *    same build works against a local install (auth off, no token) and a
 *    shared deployment (`KU_AUTH_ENABLED=true`). See `./auth`.
 */
import type {
  CancelOut,
  ColumnsOut,
  CreateJobRequest,
  DeleteOut,
  DiagnosticsOut,
  DownloadKind,
  ErrorBody,
  HealthOut,
  JobListOut,
  JobMode,
  JobOut,
  MappingRequest,
  PreviewOut,
  PreviewQuery,
  PreviewTarget,
  ProcessAcceptedOut,
  SheetsOut,
  SummaryOut,
  UploadSlot,
  ValidationOut,
  WarningsOut,
  WarningsQuery,
} from "@/types/api";

import { authHeaders } from "./auth";

/**
 * Same-origin by default.
 *
 * An absolute default (`http://127.0.0.1:8000/api/v1`) only works when the API
 * happens to be on that exact host and port. It breaks the single-process
 * install (`KU_SERVE_FRONTEND=true`) on any other port, and behind nginx it
 * sends the browser to localhost instead of the server everyone is using. The
 * relative path resolves against whatever origin served the page, which is the
 * right answer in every deployment: single-process, Docker, and behind a
 * proxy. In dev the Vite server proxies `/api` to the backend (vite.config.ts),
 * so this works there too.
 *
 * `VITE_API_BASE_URL` still overrides it for a split deployment where the UI
 * and the API are on different origins.
 */
const DEFAULT_BASE_URL = "/api/v1";

export const API_BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  DEFAULT_BASE_URL;

export const POLL_INTERVAL_MS: number = Number(
  import.meta.env.VITE_POLL_INTERVAL_MS ?? 700,
);

/** A failed API call, carrying the backend's diagnostics body when present. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly title: string;
  readonly hint: string;
  readonly context: Record<string, unknown>;
  readonly body: ErrorBody | null;

  constructor(status: number, body: ErrorBody | null, fallback: string) {
    super(body?.message || fallback);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
    this.code = body?.code ?? `http_${status}`;
    this.title = body?.title ?? "Request failed";
    this.hint = body?.hint ?? "";
    this.context = body?.context ?? {};
  }

  /** True for the engine's blocking diagnostics (E001-E006). */
  get isDiagnostic(): boolean {
    return /^E\d{3}$/.test(this.code);
  }

  /** True when the job is simply not in a state that allows this yet. */
  get isStateConflict(): boolean {
    return this.status === 409;
  }

  /**
   * True when the deployment requires a bearer token this client did not
   * supply, or supplied wrongly. Distinguished from every other failure
   * because the fix is a specific one: paste the token on the Settings page.
   */
  get isAuthFailure(): boolean {
    return this.status === 401;
  }
}

/** Thrown when the backend cannot be reached at all. */
export class NetworkError extends Error {
  constructor(public override readonly cause: unknown) {
    super(
      "Cannot reach the KU Beats API. Start the backend with " +
        "`cd backend && uvicorn app.main:app --reload`, then retry.",
    );
    this.name = "NetworkError";
  }
}

function buildQuery(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, typeof value === "boolean" ? String(value) : String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function parseError(response: Response): Promise<ErrorBody | null> {
  try {
    const data: unknown = await response.json();
    if (data && typeof data === "object" && "message" in data) {
      return data as ErrorBody;
    }
    return null;
  } catch {
    return null;
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "DELETE";
  json?: unknown;
  body?: BodyInit;
  signal?: AbortSignal;
  /** Expect a file rather than JSON. */
  blob?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", json, body, signal, blob } = options;
  const url = `${API_BASE_URL}${path}`;
  // read per request, not once at module load: the operator can paste a token
  // on the Settings page without reloading the app
  const headers: Record<string, string> = { ...authHeaders() };
  let payload: BodyInit | undefined = body;

  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(json);
  }

  let response: Response;
  try {
    response = await fetch(url, { method, headers, body: payload, signal });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new NetworkError(cause);
  }

  if (!response.ok) {
    const errorBody = await parseError(response);
    // path + code only: request bodies and responses can contain student data
    console.warn(
      `[api] ${method} ${path} -> ${response.status} ${errorBody?.code ?? ""}`,
    );
    throw new ApiError(response.status, errorBody, response.statusText);
  }

  if (blob) return (await response.blob()) as T;
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** A downloaded file plus the filename the server suggested. */
export interface DownloadedFile {
  blob: Blob;
  filename: string;
}

function filenameFrom(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (utf8?.[1]) return decodeURIComponent(utf8[1]);
  const plain = /filename="?([^";]+)"?/i.exec(disposition);
  return plain?.[1] ?? fallback;
}

// ---------------------------------------------------------------- endpoints

export const api = {
  // -- meta (2)

  health: (signal?: AbortSignal) =>
    request<HealthOut>("/health", { signal }),

  diagnostics: (signal?: AbortSignal) =>
    request<DiagnosticsOut>("/diagnostics", { signal }),

  // -- job basics (4)

  listJobs: (limit = 50, signal?: AbortSignal) =>
    request<JobListOut>(`/jobs${buildQuery({ limit })}`, { signal }),

  createJob: (mode: JobMode) =>
    request<JobOut>("/jobs", {
      method: "POST",
      json: { mode } satisfies CreateJobRequest,
    }),

  getJob: (jobId: string, signal?: AbortSignal) =>
    request<JobOut>(`/jobs/${jobId}`, { signal }),

  deleteJob: (jobId: string) =>
    request<DeleteOut>(`/jobs/${jobId}`, { method: "DELETE" }),

  // -- input (5)

  /**
   * Multipart upload into one slot. The backend caps the STREAM at
   * KU_MAX_UPLOAD_MB and rejects non-zip / macro-bearing / externally-linked
   * workbooks as E001, so there is deliberately no client-side gate beyond
   * the file picker's accept filter.
   */
  upload: (jobId: string, slot: UploadSlot, file: File) => {
    const form = new FormData();
    form.set("slot", slot);
    form.set("file", file, file.name);
    return request<JobOut>(`/jobs/${jobId}/upload`, {
      method: "POST",
      body: form,
    });
  },

  sheets: (jobId: string, signal?: AbortSignal) =>
    request<SheetsOut>(`/jobs/${jobId}/sheets`, { signal }),

  columns: (jobId: string, signal?: AbortSignal) =>
    request<ColumnsOut>(`/jobs/${jobId}/columns`, { signal }),

  setMapping: (jobId: string, payload: MappingRequest) =>
    request<JobOut>(`/jobs/${jobId}/mapping`, { method: "POST", json: payload }),

  validate: (jobId: string) =>
    request<ValidationOut>(`/jobs/${jobId}/validate`, { method: "POST" }),

  // -- running (3)

  process: (jobId: string) =>
    request<ProcessAcceptedOut>(`/jobs/${jobId}/process`, { method: "POST" }),

  status: (jobId: string, signal?: AbortSignal) =>
    request<JobOut>(`/jobs/${jobId}/status`, { signal }),

  cancel: (jobId: string) =>
    request<CancelOut>(`/jobs/${jobId}/cancel`, { method: "POST" }),

  // -- results (4)

  summary: (jobId: string, signal?: AbortSignal) =>
    request<SummaryOut>(`/jobs/${jobId}/summary`, { signal }),

  warnings: (jobId: string, query: WarningsQuery = {}, signal?: AbortSignal) =>
    request<WarningsOut>(`/jobs/${jobId}/warnings${buildQuery({ ...query })}`, {
      signal,
    }),

  preview: (
    jobId: string,
    target: PreviewTarget,
    query: PreviewQuery = {},
    signal?: AbortSignal,
  ) =>
    request<PreviewOut>(
      `/jobs/${jobId}/preview/${target}${buildQuery({ ...query })}`,
      { signal },
    ),

  // -- downloads (3)

  download: async (jobId: string, kind: DownloadKind): Promise<DownloadedFile> => {
    const url = `${API_BASE_URL}/jobs/${jobId}/download/${kind}`;
    let response: Response;
    try {
      // the token has to be on this one too: a download is an /api/v1 route
      // like any other, and it is fetched rather than linked precisely so the
      // header can be attached
      response = await fetch(url, { headers: { ...authHeaders() } });
    } catch (cause) {
      throw new NetworkError(cause);
    }
    if (!response.ok) {
      const errorBody = await parseError(response);
      console.warn(
        `[api] GET /jobs/:id/download/${kind} -> ${response.status} ${
          errorBody?.code ?? ""
        }`,
      );
      throw new ApiError(response.status, errorBody, response.statusText);
    }
    return {
      blob: await response.blob(),
      filename: filenameFrom(
        response.headers.get("content-disposition"),
        kind === "report" ? "processing_warnings.json" : `${kind}.xlsx`,
      ),
    };
  },
};

export type Api = typeof api;
