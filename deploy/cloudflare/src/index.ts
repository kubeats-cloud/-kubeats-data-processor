/**
 * KU LeadOps API — the Worker in front of the FastAPI container.
 *
 * This file is deliberately thin. It starts the container, forwards the
 * request to it unchanged, and returns the response unchanged. It contains
 * no business rule, no validation, no routing table and no knowledge of the
 * 36-/14-column contract — all of that stays in the Python application,
 * which is byte-for-byte the same image that runs under `docker compose`.
 *
 * ---------------------------------------------------------------------
 * Why exactly ONE container instance
 * ---------------------------------------------------------------------
 * Every request is routed to a single named Durable Object, so there is one
 * container for the whole deployment. That is not a cost decision, it is a
 * correctness one: the job store is in-process (`InMemoryJobStore`) and the
 * job's files live on the container's own disk. A second instance would own
 * a different set of jobs and would answer `GET /jobs/{id}/status` for a job
 * it has never seen — the same reason the Dockerfile runs uvicorn with
 * `--workers 1`.
 *
 * This is also why the `durable_object` scheduling policy is used and
 * `max_instances` is not set: under that policy Wrangler rejects the field,
 * and horizontally scaling this particular application would break it. To
 * serve more operators, make the container bigger (`INSTANCE_TYPE` below),
 * not more numerous.
 *
 * ---------------------------------------------------------------------
 * Ephemeral by design
 * ---------------------------------------------------------------------
 * When the container sleeps, its disk and its in-memory job list go with it.
 * A job must therefore be started, finished AND downloaded inside one
 * session. There is no durable history on this deployment. The idle timeout
 * below is what keeps a run alive between a client's status polls.
 */
import { DurableObject } from "cloudflare:workers";

/** Must match the port the Dockerfile's uvicorn binds (EXPOSE 8000). */
const CONTAINER_PORT = 8000;

/**
 * Instance size. 1 vCPU / 6 GiB / 12 GB disk.
 *
 * Sized for headroom on a large run: a 100,000-lead job peaks at ~125 MB RSS
 * and the exports are a few hundred MB on disk, so 6 GiB / 12 GB is
 * comfortable. The engine is single-threaded, so more vCPU would not make a
 * run faster.
 */
const INSTANCE_TYPE = "standard-2";

/**
 * Fallback idle timeout, in ms, if KU_CONTAINER_IDLE_MS is unset.
 *
 * The clock starts when the DURABLE OBJECT goes idle, not when the job ends.
 * `POST /process` returns 202 immediately and the work continues inside the
 * container, so what actually holds the container open is the client's
 * `GET /status` polling (every ~700 ms from the UI). Two minutes leaves room
 * for a slow network or a backgrounded tab without keeping a container warm
 * — and therefore billable — for long after everyone has gone home.
 *
 * Raise it if operators report jobs dying when they switch tabs. Lower it to
 * save money at the cost of that risk.
 */
const DEFAULT_IDLE_MS = 120_000;

/** Cloudflare's documented ceiling for setInactivityTimeout: 6 hours. */
const MAX_IDLE_MS = 6 * 60 * 60 * 1000;

/**
 * Cold-start readiness.
 *
 * `container.start()` returns as soon as the container is SCHEDULED, not when
 * the application inside it is listening — so forwarding immediately after a
 * start races uvicorn's boot and the first request after an idle period comes
 * back 5xx. There is no "wait for port" primitive in the Durable Object
 * Container API, so readiness is established the way the docs suggest: by
 * polling the application's own health endpoint until it answers.
 *
 * `/api/v1/health` is the right probe. It is unauthenticated even when
 * KU_AUTH_ENABLED is true (that is exactly why it exists), it touches no job
 * state, and a 200 from it means the config loaded and the app is serving.
 *
 * The budget is a hard cap. If the container genuinely cannot come up, the
 * caller gets a clean 503 with a Retry-After rather than a hung request.
 */
const READY_BUDGET_MS = 15_000;
const READY_FIRST_DELAY_MS = 150;
const READY_MAX_DELAY_MS = 1_000;
const READY_PROBE_PATH = "/api/v1/health";

const sleep = (ms: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, ms));

interface Env {
  API_CONTAINER: DurableObjectNamespace<KuBeatsApiContainer>;

  // plain vars, from wrangler.jsonc
  KU_CORS_ORIGINS?: string;
  KU_RULE_MODE?: string;
  KU_AUTH_ENABLED?: string;
  KU_MAX_UPLOAD_MB?: string;
  KU_VERIFY_OUTPUTS?: string;
  KU_MAX_CONCURRENT_JOBS?: string;
  KU_CONTAINER_IDLE_MS?: string;

  // secret, from `wrangler secret put KU_AUTH_SECRET`. Never in a file.
  KU_AUTH_SECRET?: string;
}

function idleMs(env: Env): number {
  const parsed = Number(env.KU_CONTAINER_IDLE_MS);
  if (!Number.isFinite(parsed) || parsed <= 0) return DEFAULT_IDLE_MS;
  return Math.min(parsed, MAX_IDLE_MS);
}

/**
 * The container's environment.
 *
 * Only keys with a value are included — the Python settings layer has its
 * own defaults for everything, and passing an empty string would override a
 * good default with a blank. `KU_SERVE_FRONTEND` is pinned off because Pages
 * serves the SPA on this deployment; the image still contains the build, it
 * is simply not mounted.
 */
function containerEnv(env: Env): Record<string, string> {
  const vars: Record<string, string | undefined> = {
    KU_SERVE_FRONTEND: "false",
    KU_API_HOST: "0.0.0.0",
    KU_API_PORT: String(CONTAINER_PORT),
    KU_DEBUG: "false",
    KU_RULE_MODE: env.KU_RULE_MODE,
    KU_CORS_ORIGINS: env.KU_CORS_ORIGINS,
    KU_MAX_UPLOAD_MB: env.KU_MAX_UPLOAD_MB,
    KU_VERIFY_OUTPUTS: env.KU_VERIFY_OUTPUTS,
    KU_MAX_CONCURRENT_JOBS: env.KU_MAX_CONCURRENT_JOBS,
    KU_AUTH_ENABLED: env.KU_AUTH_ENABLED,
    KU_AUTH_SECRET: env.KU_AUTH_SECRET,
  };

  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(vars)) {
    if (value !== undefined && value !== "") out[key] = value;
  }
  return out;
}

export class KuBeatsApiContainer extends DurableObject<Env> {
  /**
   * In-flight (or settled) readiness for the CURRENT container.
   *
   * Durable Object `fetch` calls interleave at `await` points, so several
   * requests can arrive while the container is still booting. They all await
   * this one promise rather than each running its own probe — and, more
   * importantly, a request that arrives just after another has called
   * `start()` waits for readiness instead of seeing `running === true` and
   * racing ahead into the same 5xx.
   *
   * Cleared when the container is found stopped (it slept) and when a probe
   * fails, so a later request retries rather than inheriting a cached "no".
   */
  private readyPromise: Promise<boolean> | null = null;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    // A DO can be revived onto an already-running container (for example
    // after an eviction). Re-arm the timeout in that case, or the container
    // inherits the platform default rather than ours.
    const container = ctx.container;
    if (container?.running) {
      void ctx.blockConcurrencyWhile(() =>
        container.setInactivityTimeout(idleMs(env)),
      );
    }
  }

  override async fetch(request: Request): Promise<Response> {
    const container = this.ctx.container;
    if (!container) {
      // Only reachable if the container binding is missing from the config.
      return new Response(
        JSON.stringify({
          code: "container_unavailable",
          title: "Container not configured",
          message:
            "This Worker has no container binding. Check the containers " +
            "block in wrangler.jsonc and redeploy.",
          hint: "",
          context: {},
        }),
        { status: 500, headers: { "content-type": "application/json" } },
      );
    }

    if (!(await this.ensureReady())) {
      // The container did not come up inside the budget. A 503 with a
      // Retry-After is the honest answer: it says "not yet", not "broken",
      // and it is what a client should back off on. The body matches the
      // API's own error shape so the UI renders it like any other failure.
      return new Response(
        JSON.stringify({
          code: "container_starting",
          title: "The processing engine is still starting",
          message:
            "The engine runs in a container that sleeps when idle and did " +
            "not finish starting within " +
            `${Math.round(READY_BUDGET_MS / 1000)} seconds. Retry in a moment.`,
          hint: "If this persists, check `wrangler tail` for a container that is failing to boot.",
          context: {},
        }),
        {
          status: 503,
          headers: {
            "content-type": "application/json",
            "retry-after": "5",
            "cache-control": "no-store",
          },
        },
      );
    }

    // The container port speaks plain HTTP. The incoming request's URL is
    // https://, and forwarding it as-is fails with "Connecting to a container
    // using HTTPS is not currently supported; use HTTP instead." So the
    // SCHEME is rewritten and nothing else: same method, path, query, headers
    // and body, so the Python app still decides everything including CORS,
    // auth and routing. The hop is Worker-to-container inside Cloudflare's
    // network, not over the public internet - the browser's connection to the
    // Worker stays HTTPS.
    const target = new URL(request.url);
    target.protocol = "http:";

    return await container
      .getTcpPort(CONTAINER_PORT)
      .fetch(new Request(target, request));
  }

  /**
   * Make sure the container is up AND answering before anything is forwarded.
   *
   * Returns false only after the whole budget has been spent; it never
   * throws and never waits unbounded.
   */
  private async ensureReady(): Promise<boolean> {
    const container = this.ctx.container;
    if (!container) return false;

    // A stopped container invalidates any readiness we established for the
    // previous one — this is the idle-sleep case.
    if (!container.running) this.readyPromise = null;

    if (!this.readyPromise) {
      const attempt = this.startAndProbe(container);
      this.readyPromise = attempt;
      // Do not cache a failure: the next request should try again.
      void attempt.then((ok) => {
        if (!ok && this.readyPromise === attempt) this.readyPromise = null;
      });
    }
    return this.readyPromise;
  }

  private async startAndProbe(
    container: NonNullable<DurableObjectState["container"]>,
  ): Promise<boolean> {
    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: INSTANCE_TYPE,
        // The engine is local and deterministic and makes no outbound call.
        // Keeping the container off the internet means a hostile workbook
        // cannot phone home even if it somehow got past the upload guard.
        enableInternet: false,
        env: containerEnv(this.env),
      });
      await container.setInactivityTimeout(idleMs(this.env));
    }

    const port = container.getTcpPort(CONTAINER_PORT);
    const deadline = Date.now() + READY_BUDGET_MS;
    let delay = READY_FIRST_DELAY_MS;

    while (Date.now() < deadline) {
      try {
        const probe = await port.fetch(`http://container${READY_PROBE_PATH}`);
        // Drain the body: an unread response holds the connection open.
        await probe.body?.cancel();
        if (probe.ok) return true;
      } catch {
        // Nothing listening on the port yet. That is the normal state for
        // the first second or two of a cold start, not an error worth
        // logging on every attempt.
      }
      await sleep(delay);
      // Gentle backoff: tight at first so a warm-ish start is not delayed,
      // then easing off so a genuinely dead container is not hammered.
      delay = Math.min(Math.round(delay * 1.5), READY_MAX_DELAY_MS);
    }

    console.warn(
      `container did not answer ${READY_PROBE_PATH} within ${READY_BUDGET_MS}ms`,
    );
    return false;
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    // One named instance => one container. See the note at the top of this
    // file: the in-process job store makes this a correctness requirement,
    // not a tuning choice.
    const id = env.API_CONTAINER.idFromName("ku-leadops-api");
    return await env.API_CONTAINER.get(id).fetch(request);
  },
} satisfies ExportedHandler<Env>;
