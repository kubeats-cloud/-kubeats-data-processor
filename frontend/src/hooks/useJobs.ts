/**
 * TanStack Query hooks over the typed client.
 *
 * All server state lives here: the components never call `api` directly, so
 * cache invalidation after a mutation happens in exactly one place.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";

import { ApiError, POLL_INTERVAL_MS, api } from "@/services/api";
import type {
  JobMode,
  JobOut,
  MappingRequest,
  PreviewQuery,
  PreviewTarget,
  UploadSlot,
  WarningsQuery,
} from "@/types/api";
import { isActive } from "@/utils/jobState";

export const queryKeys = {
  health: ["health"] as const,
  diagnostics: ["diagnostics"] as const,
  jobs: (limit: number) => ["jobs", limit] as const,
  job: (jobId: string) => ["job", jobId] as const,
  status: (jobId: string) => ["job", jobId, "status"] as const,
  sheets: (jobId: string) => ["job", jobId, "sheets"] as const,
  columns: (jobId: string) => ["job", jobId, "columns"] as const,
  summary: (jobId: string) => ["job", jobId, "summary"] as const,
  warnings: (jobId: string, query: WarningsQuery) =>
    ["job", jobId, "warnings", query] as const,
  preview: (jobId: string, target: PreviewTarget, query: PreviewQuery) =>
    ["job", jobId, "preview", target, query] as const,
};

/** Never retry a diagnostics rejection or a state conflict - it is not flaky. */
function retryPolicy(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError) {
    if (error.status >= 400 && error.status < 500) return false;
  }
  return failureCount < 2;
}

const BASE_OPTIONS = { retry: retryPolicy, staleTime: 5_000 } as const;

// ------------------------------------------------------------------- meta

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => api.health(signal),
    retry: retryPolicy,
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

export function useDiagnostics() {
  return useQuery({
    queryKey: queryKeys.diagnostics,
    queryFn: ({ signal }) => api.diagnostics(signal),
    retry: retryPolicy,
    // the catalog only changes with a config deploy
    staleTime: 5 * 60_000,
  });
}

// --------------------------------------------------------------- job reads

export function useJobList(limit = 25) {
  return useQuery({
    queryKey: queryKeys.jobs(limit),
    queryFn: ({ signal }) => api.listJobs(limit, signal),
    ...BASE_OPTIONS,
    refetchInterval: 5_000,
  });
}

export function useJob(jobId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.job(jobId ?? "none"),
    queryFn: ({ signal }) => api.getJob(jobId!, signal),
    enabled: Boolean(jobId),
    ...BASE_OPTIONS,
  });
}

/**
 * Poll /status while the job is in flight, then stop.
 *
 * The interval is the only timer in the UI and it drives *fetching*, never
 * the displayed progress - every number rendered comes from the response.
 */
export function useJobStatus(jobId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.status(jobId ?? "none"),
    queryFn: ({ signal }) => api.status(jobId!, signal),
    enabled: Boolean(jobId) && enabled,
    retry: retryPolicy,
    staleTime: 0,
    refetchInterval: (query) => {
      const job = query.state.data as JobOut | undefined;
      if (!job) return POLL_INTERVAL_MS;
      return isActive(job.state) ? POLL_INTERVAL_MS : false;
    },
    refetchIntervalInBackground: false,
  });
}

export function useSheets(jobId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.sheets(jobId ?? "none"),
    queryFn: ({ signal }) => api.sheets(jobId!, signal),
    enabled: Boolean(jobId) && enabled,
    ...BASE_OPTIONS,
  });
}

export function useColumns(jobId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.columns(jobId ?? "none"),
    queryFn: ({ signal }) => api.columns(jobId!, signal),
    enabled: Boolean(jobId) && enabled,
    ...BASE_OPTIONS,
  });
}

export function useSummary(jobId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.summary(jobId ?? "none"),
    queryFn: ({ signal }) => api.summary(jobId!, signal),
    enabled: Boolean(jobId) && enabled,
    ...BASE_OPTIONS,
  });
}

export function useWarnings(
  jobId: string | undefined,
  query: WarningsQuery,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.warnings(jobId ?? "none", query),
    queryFn: ({ signal }) => api.warnings(jobId!, query, signal),
    enabled: Boolean(jobId) && enabled,
    ...BASE_OPTIONS,
  });
}

/**
 * One page of a generated sheet. `placeholderData` keeps the previous page
 * on screen while the next one loads, so paging a wide table does not flash
 * an empty grid.
 */
export function usePreview(
  jobId: string | undefined,
  target: PreviewTarget,
  query: PreviewQuery,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.preview(jobId ?? "none", target, query),
    queryFn: ({ signal }) => api.preview(jobId!, target, query, signal),
    enabled: Boolean(jobId) && enabled,
    retry: retryPolicy,
    staleTime: 10_000,
    placeholderData: (previous) => previous,
  } satisfies UseQueryOptions<Awaited<ReturnType<typeof api.preview>>>);
}

// --------------------------------------------------------------- mutations

export function useCreateJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (mode: JobMode) => api.createJob(mode),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useUploadFile(jobId: string | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ slot, file }: { slot: UploadSlot; file: File }) =>
      api.upload(jobId!, slot, file),
    onSuccess: (job) => {
      client.setQueryData(queryKeys.job(job.job_id), job);
      // a new file invalidates the detected sheets, the mapping and validation
      void client.invalidateQueries({ queryKey: ["job", job.job_id] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useSetMapping(jobId: string | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: MappingRequest) => api.setMapping(jobId!, payload),
    onSuccess: (job) => {
      client.setQueryData(queryKeys.job(job.job_id), job);
      void client.invalidateQueries({ queryKey: ["job", job.job_id, "columns"] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useValidateJob(jobId: string | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.validate(jobId!),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["job", jobId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useProcessJob(jobId: string | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.process(jobId!),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["job", jobId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useCancelJob(jobId: string | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.cancel(jobId!),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["job", jobId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useDeleteJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.deleteJob(jobId),
    onSuccess: (_result, jobId) => {
      client.removeQueries({ queryKey: ["job", jobId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
