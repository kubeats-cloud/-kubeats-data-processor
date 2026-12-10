import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError, NetworkError, api } from "@/services/api";
import { clearToken, setToken } from "@/services/auth";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(console, "warn").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    clearToken();
  });

  it("defaults the base URL to the local backend", () => {
    expect(API_BASE_URL).toMatch(/\/api\/v1$/);
  });

  it("posts the mode when creating a job", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ job_id: "x", mode: "two" }));
    await api.createJob("two");

    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe(`${API_BASE_URL}/jobs`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ mode: "two" });
  });

  it("serialises preview query parameters and drops empty ones", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ rows: [] }));
    await api.preview("job1", "master", {
      page: 2,
      page_size: 25,
      search: null,
      warnings_only: true,
    });

    const [url] = fetchMock.mock.calls[0]!;
    expect(url).toContain("/jobs/job1/preview/master?");
    expect(url).toContain("page=2");
    expect(url).toContain("page_size=25");
    expect(url).toContain("warnings_only=true");
    expect(url).not.toContain("search");
  });

  it("sends the slot and the file as multipart on upload", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ job_id: "job1" }));
    const file = new File(["x"], "book.xlsx");
    await api.upload("job1", "workbook", file);

    const [, init] = fetchMock.mock.calls[0]!;
    const form = init.body as FormData;
    expect(form.get("slot")).toBe("workbook");
    expect((form.get("file") as File).name).toBe("book.xlsx");
    // the browser must set the multipart boundary itself
    expect(init.headers["Content-Type"]).toBeUndefined();
  });

  it("maps a diagnostics body onto ApiError", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        {
          code: "E001",
          title: "Invalid or unreadable workbook",
          message: "'bad.xlsx' could not be opened as an Excel workbook.",
          hint: "Legacy .xls and renamed .csv files all fail here.",
          context: { path: "bad.xlsx" },
        },
        422,
      ),
    );

    await expect(api.sheets("job1")).rejects.toMatchObject({
      code: "E001",
      status: 422,
      title: "Invalid or unreadable workbook",
      hint: "Legacy .xls and renamed .csv files all fail here.",
    });
  });

  it("flags E-codes as diagnostics and 409s as state conflicts", async () => {
    const diagnostic = new ApiError(422, { code: "E003", message: "no sheet" }, "");
    const conflict = new ApiError(409, { code: "not_ready", message: "not yet" }, "");
    expect(diagnostic.isDiagnostic).toBe(true);
    expect(diagnostic.isStateConflict).toBe(false);
    expect(conflict.isDiagnostic).toBe(false);
    expect(conflict.isStateConflict).toBe(true);
  });

  it("falls back to an http_ code when the body is not a diagnostics body", async () => {
    fetchMock.mockResolvedValue(new Response("boom", { status: 500 }));
    await expect(api.health()).rejects.toMatchObject({ code: "http_500" });
  });

  it("raises NetworkError with actionable text when the backend is down", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.health()).rejects.toBeInstanceOf(NetworkError);
    await expect(api.health()).rejects.toThrow(/uvicorn app\.main:app/);
  });

  it("never logs a request or response body on failure", async () => {
    const warn = vi.spyOn(console, "warn");
    fetchMock.mockResolvedValue(
      jsonResponse({ code: "E002", message: "student@example.com not found" }, 422),
    );
    await expect(api.validate("job1")).rejects.toThrow();

    const logged = warn.mock.calls.flat().join(" ");
    expect(logged).toContain("E002");
    expect(logged).not.toContain("student@example.com");
  });

  it("maps the report download to the /report URL segment", async () => {
    fetchMock.mockResolvedValue(
      new Response(new Blob(["{}"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="processing_warnings.json"' },
      }),
    );
    const file = await api.download("job1", "report");
    expect(fetchMock.mock.calls[0]![0]).toContain("/download/report");
    expect(file.filename).toBe("processing_warnings.json");
  });

  it("falls back to a sensible filename when the header is absent", async () => {
    fetchMock.mockResolvedValue(new Response(new Blob(["x"]), { status: 200 }));
    const file = await api.download("job1", "master");
    expect(file.filename).toBe("master.xlsx");
  });

  it("turns a download rejection into an ApiError", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ code: "not_ready", message: "job is created" }, 409),
    );
    await expect(api.download("job1", "master")).rejects.toMatchObject({
      code: "not_ready",
      status: 409,
    });
  });

  // ----------------------------------------------------------- bearer token

  it("sends NO Authorization header on a local install", async () => {
    clearToken();
    fetchMock.mockResolvedValue(jsonResponse({ status: "ok" }));
    await api.health();

    const [, init] = fetchMock.mock.calls[0]!;
    expect(init.headers).not.toHaveProperty("Authorization");
  });

  it("sends the bearer token on every request once one is configured", async () => {
    setToken("deployment-secret");
    // a fresh Response per call: a body can only be read once
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ status: "ok" })));

    await api.health();
    await api.listJobs();
    await api.createJob("combined");

    expect(fetchMock.mock.calls).toHaveLength(3);
    for (const [, init] of fetchMock.mock.calls) {
      expect(init.headers.Authorization).toBe("Bearer deployment-secret");
    }
  });

  it("sends the token on a download too", async () => {
    setToken("deployment-secret");
    fetchMock.mockResolvedValue(
      new Response(new Blob(["x"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="m.xlsx"' },
      }),
    );
    await api.download("job1", "master");

    const [, init] = fetchMock.mock.calls[0]!;
    expect(init.headers.Authorization).toBe("Bearer deployment-secret");
  });

  it("picks up a token set after the module loaded, with no reload", async () => {
    clearToken();
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ status: "ok" })));
    await api.health();
    expect(fetchMock.mock.calls[0]![1].headers).not.toHaveProperty(
      "Authorization",
    );

    setToken("pasted-later");
    await api.health();
    expect(fetchMock.mock.calls[1]![1].headers.Authorization).toBe(
      "Bearer pasted-later",
    );
  });

  it("flags a 401 as an auth failure, distinct from a transport error", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        {
          code: "auth_required",
          title: "Authentication required",
          message: "This deployment requires a bearer token.",
        },
        401,
      ),
    );

    await expect(api.listJobs()).rejects.toBeInstanceOf(ApiError);
    fetchMock.mockResolvedValue(
      jsonResponse(
        {
          code: "auth_required",
          title: "Authentication required",
          message: "This deployment requires a bearer token.",
        },
        401,
      ),
    );
    try {
      await api.listJobs();
    } catch (error) {
      const apiError = error as ApiError;
      expect(apiError.isAuthFailure).toBe(true);
      expect(apiError.isDiagnostic).toBe(false);
      expect(apiError.isStateConflict).toBe(false);
    }
  });

  it("does not flag other failures as auth failures", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ code: "job_not_found", message: "no" }, 404),
    );
    try {
      await api.getJob("job1");
    } catch (error) {
      expect((error as ApiError).isAuthFailure).toBe(false);
    }
  });
});
