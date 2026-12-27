import type {
  AgentDetails,
  AgentDetailFilter,
  AgentSummary,
  CreateRunResponse,
  DemoAccessStatus,
  DirectorGovernanceRecord,
  DirectorObservation,
  DirectorMemory,
  RunSummary,
  ScenarioSummary,
  SystemMetrics,
  SystemOverview,
  TickResponse,
  TimelineFilter,
  TimelineResponse,
  WorldEvent,
  WorldPulse,
  WorldSnapshot,
} from "@/lib/types";
import { reportApplicationError } from "@/lib/observability";

export type {
  AgentDetails,
  AgentDetailFilter,
  AgentSummary,
  CreateRunResponse,
  DemoAccessStatus,
  DirectorGovernanceRecord,
  DirectorObservation,
  DirectorMemory,
  RunSummary,
  ScenarioSummary,
  SystemMetrics,
  SystemOverview,
  TickResponse,
  TimelineEvent,
  TimelineFilter,
  TimelineResponse,
  TimelineRunInfo,
  WorldClock,
  WorldEvent,
  WorldPulse,
  WorldLocation,
  WorldSnapshot,
} from "@/lib/types";

export type ApiResult<T> = {
  data: T | null;
  error: string | null;
  errorCode: string | null;
  errorDetail: string | null;
  status: number | null;
  requestId?: string;
};

type ErrorPayload = {
  detail?: string | Array<{ msg?: string }>;
  code?: string;
};

type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  timeoutMs?: number;
  headers?: Record<string, string>;
};

declare global {
  interface Window {
    __TRUMANWORLD_CONFIG__?: {
      apiBaseUrl?: string;
    };
  }
}

const DEFAULT_API_BASE_URL = "/api";
const DEFAULT_INTERNAL_API_BASE_URL = "http://127.0.0.1:18080/api";
const DEMO_ADMIN_STORAGE_KEY = "trumanworld.demo_admin_password";
const RAILWAY_BACKEND_API_BASE_URL = process.env.RAILWAY_SERVICE_BACKEND_URL
  ? `https://${process.env.RAILWAY_SERVICE_BACKEND_URL.replace(/\/$/, "")}/api`
  : undefined;

function normalizeRequestId(value: string | null | undefined): string | null {
  return value && /^[A-Za-z0-9._:-]{8,128}$/.test(value) ? value : null;
}

function requestPath(url: string): string {
  try {
    return new URL(url, "http://trumanworld.local").pathname;
  } catch {
    return "invalid-url";
  }
}

function isFrameworkControlFlowError(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  const digest = "digest" in error ? String(error.digest) : "";
  return digest.includes("DYNAMIC_SERVER_USAGE") || error.message.includes("Dynamic server usage");
}

async function readErrorPayload(response: Response): Promise<ErrorPayload | null> {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return null;
  }

  try {
    return (await response.json()) as ErrorPayload;
  } catch {
    return null;
  }
}

function normalizeError(
  response: Response,
  payload: ErrorPayload | null,
  requestId: string | null,
) {
  const detail = payload?.detail;
  const firstValidationMessage =
    Array.isArray(detail) && detail.length > 0 ? detail[0]?.msg ?? null : null;

  return {
    data: null,
    error:
      response.status === 404
        ? "not_found"
        : response.status === 401
          ? "unauthorized"
          : response.status === 422
            ? "validation_error"
            : "request_failed",
    errorCode: payload?.code ?? null,
    errorDetail: typeof detail === "string" ? detail : firstValidationMessage,
    status: response.status,
    ...(requestId ? { requestId } : {}),
  } satisfies ApiResult<never>;
}

function resolveApiBaseUrl() {
  if (typeof window === "undefined") return getInternalApiBaseUrl();
  const runtimeBaseUrl =
    window.__TRUMANWORLD_CONFIG__?.apiBaseUrl?.replace(/\/$/, "");
  const publicBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "");

  return runtimeBaseUrl ?? publicBaseUrl ?? DEFAULT_API_BASE_URL;
}

export function getApiBaseUrl() {
  return resolveApiBaseUrl();
}

export function getInternalApiBaseUrl() {
  return (
    process.env.INTERNAL_API_BASE_URL?.replace(/\/$/, "") ??
    RAILWAY_BACKEND_API_BASE_URL ??
    DEFAULT_INTERNAL_API_BASE_URL
  );
}

export function buildApiUrl(path: string) {
  return `${resolveApiBaseUrl()}${path}`;
}

export function getDemoAdminPassword() {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(DEMO_ADMIN_STORAGE_KEY);
}

export function setDemoAdminPassword(password: string) {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(DEMO_ADMIN_STORAGE_KEY, password);
}

export function clearDemoAdminPassword() {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(DEMO_ADMIN_STORAGE_KEY);
}

function buildDemoAdminHeaders() {
  const password = getDemoAdminPassword();
  const headers: Record<string, string> = {};
  if (password) {
    headers["x-demo-admin-password"] = password;
  }
  return headers;
}

async function requestResultUrl<T>(
  url: string,
  { method = "GET", body, timeoutMs = 10000, headers = {} }: RequestOptions = {},
): Promise<ApiResult<T>> {
  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  try {
    const response = await fetch(url, {
      method,
      cache: "no-store",
      signal: controller.signal,
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...buildDemoAdminHeaders(),
        ...headers,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });

    const requestId = normalizeRequestId(response.headers?.get?.("x-request-id"));

    if (!response.ok) {
      if (response.status >= 500) {
        reportApplicationError(new Error(`Backend returned ${response.status}`), {
          event: "api_request_failed",
          method,
          path: requestPath(url),
          requestId,
          status: response.status,
        });
      }
      return normalizeError(response, await readErrorPayload(response), requestId);
    }

    return {
      data: (await response.json()) as T,
      error: null,
      errorCode: null,
      errorDetail: null,
      status: response.status,
      ...(requestId ? { requestId } : {}),
    };
  } catch (error) {
    if (!isFrameworkControlFlowError(error)) {
      reportApplicationError(error, {
        event: timedOut ? "api_request_timeout" : "api_network_error",
        method,
        path: requestPath(url),
        timeoutMs,
      });
    }
    return {
      data: null,
      error: timedOut ? "timeout_error" : "network_error",
      errorCode: null,
      errorDetail: null,
      status: null,
    };
  } finally {
    clearTimeout(timeoutId);
  }
}

async function fetchResultUrl<T>(url: string, options?: RequestOptions): Promise<ApiResult<T>> {
  return requestResultUrl<T>(url, options);
}

async function fetchResult<T>(path: string, options?: RequestOptions): Promise<ApiResult<T>> {
  return fetchResultUrl<T>(buildApiUrl(path), options);
}

async function postResult<T>(path: string, body: unknown): Promise<ApiResult<T>> {
  return requestResultUrl<T>(buildApiUrl(path), {
    method: "POST",
    body,
    timeoutMs: 10000,
  });
}

export async function getRunResult(runId: string): Promise<ApiResult<RunSummary>> {
  return fetchResult<RunSummary>(`/runs/${runId}`);
}

export async function getTimelineResult(
  runId: string,
  filter?: TimelineFilter,
): Promise<ApiResult<TimelineResponse>> {
  const params = buildTimelineParams(filter);
  const query = params.toString() ? `?${params.toString()}` : "";
  return fetchResult<TimelineResponse>(`/runs/${runId}/timeline${query}`);
}

function buildTimelineParams(filter?: TimelineFilter): URLSearchParams {
  const params = new URLSearchParams();
  if (!filter) return params;
  if (filter.tick_from != null) params.set("tick_from", String(filter.tick_from));
  if (filter.tick_to != null) params.set("tick_to", String(filter.tick_to));
  if (filter.world_datetime_from) params.set("world_datetime_from", filter.world_datetime_from);
  if (filter.world_datetime_to) params.set("world_datetime_to", filter.world_datetime_to);
  if (filter.event_type) params.set("event_type", filter.event_type);
  if (filter.agent_id) params.set("agent_id", filter.agent_id);
  if (filter.limit != null) params.set("limit", String(filter.limit));
  if (filter.offset != null) params.set("offset", String(filter.offset));
  if (filter.order_desc != null) params.set("order_desc", String(filter.order_desc));
  return params;
}

export async function getRunEventsResult(
  runId: string,
  eventType?: string,
  limit = 500,
  sinceTick?: number,
): Promise<ApiResult<{ run_id: string; events: WorldEvent[]; total: number; latest_tick: number }>> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (eventType) params.set("event_type", eventType);
  if (sinceTick != null) params.set("since_tick", String(sinceTick));
  return fetchResult<{ run_id: string; events: WorldEvent[]; total: number; latest_tick: number }>(
    `/runs/${runId}/events?${params.toString()}`,
  );
}

export async function getWorldResult(runId: string): Promise<ApiResult<WorldSnapshot>> {
  return fetchResult<WorldSnapshot>(`/runs/${runId}/world`, { timeoutMs: 30000 });
}

export async function getWorldPulseResult(runId: string): Promise<ApiResult<WorldPulse>> {
  return fetchResult<WorldPulse>(`/runs/${runId}/world/pulse`, { timeoutMs: 15000 });
}

export async function getDirectorMemoriesResult(
  runId: string,
  limit = 50,
): Promise<ApiResult<{ run_id: string; memories: DirectorMemory[]; total: number }>> {
  return fetchResult<{ run_id: string; memories: DirectorMemory[]; total: number }>(
    `/runs/${runId}/director/memories?limit=${limit}`,
  );
}

export async function getDirectorObservationResult(
  runId: string,
): Promise<ApiResult<DirectorObservation>> {
  return fetchResult<DirectorObservation>(`/runs/${runId}/director/observation`);
}

export async function getDirectorGovernanceRecordsResult(
  runId: string,
  filter?: {
    limit?: number;
    decision?: string;
    agent_id?: string;
  },
): Promise<ApiResult<{ run_id: string; records: DirectorGovernanceRecord[]; total: number }>> {
  const params = new URLSearchParams();
  if (filter?.limit != null) params.set("limit", String(filter.limit));
  if (filter?.decision) params.set("decision", filter.decision);
  if (filter?.agent_id) params.set("agent_id", filter.agent_id);
  const query = params.toString() ? `?${params.toString()}` : "";
  return fetchResult<{ run_id: string; records: DirectorGovernanceRecord[]; total: number }>(
    `/runs/${runId}/director/governance-records${query}`,
  );
}

export async function getAgentResult(
  runId: string,
  agentId: string,
  filter?: AgentDetailFilter,
): Promise<ApiResult<AgentDetails>> {
  const params = buildAgentDetailParams(filter);
  const query = params.toString() ? `?${params.toString()}` : "";
  return fetchResult<AgentDetails>(`/runs/${runId}/agents/${agentId}${query}`, { timeoutMs: 20000 });
}

export async function listAgentsResult(
  runId: string,
): Promise<ApiResult<{ run_id: string; agents: AgentSummary[] }>> {
  return fetchResult<{ run_id: string; agents: AgentSummary[] }>(`/runs/${runId}/agents`);
}

function buildAgentDetailParams(filter?: AgentDetailFilter): URLSearchParams {
  const params = new URLSearchParams();
  if (!filter) return params;
  if (filter.event_type) params.set("event_type", filter.event_type);
  if (filter.event_query) params.set("event_query", filter.event_query);
  if (filter.include_routine_events != null) {
    params.set("include_routine_events", String(filter.include_routine_events));
  }
  if (filter.event_limit != null) params.set("event_limit", String(filter.event_limit));
  if (filter.memory_type) params.set("memory_type", filter.memory_type);
  if (filter.memory_category) params.set("memory_category", filter.memory_category);
  if (filter.memory_query) params.set("memory_query", filter.memory_query);
  if (filter.min_memory_importance != null) {
    params.set("min_memory_importance", String(filter.min_memory_importance));
  }
  if (filter.related_agent_id) params.set("related_agent_id", filter.related_agent_id);
  if (filter.memory_limit != null) params.set("memory_limit", String(filter.memory_limit));
  return params;
}

export async function listScenariosResult(): Promise<ApiResult<ScenarioSummary[]>> {
  return fetchResult<ScenarioSummary[]>("/scenarios");
}

export async function createRunResult(
  name: string,
  scenarioType?: string,
  seedDemo = true,
  tickMinutes = 5,
  ordinaryResidents = 0,
): Promise<ApiResult<CreateRunResponse>> {
  const payload: Record<string, unknown> = {
    name,
    seed_demo: seedDemo,
    tick_minutes: tickMinutes,
  };
  if (ordinaryResidents) payload.ordinary_residents = ordinaryResidents;
  if (scenarioType) {
    payload.scenario_type = scenarioType;
  }
  return postResult<CreateRunResponse>("/runs", payload);
}

export async function startRunResult(runId: string): Promise<ApiResult<RunSummary>> {
  return postResult<RunSummary>(`/runs/${runId}/start`, {});
}

export async function pauseRunResult(runId: string): Promise<ApiResult<RunSummary>> {
  return postResult<RunSummary>(`/runs/${runId}/pause`, {});
}

export async function resumeRunResult(runId: string): Promise<ApiResult<RunSummary>> {
  return postResult<RunSummary>(`/runs/${runId}/resume`, {});
}

export async function advanceRunTickResult(runId: string): Promise<ApiResult<TickResponse>> {
  return postResult<TickResponse>(`/runs/${runId}/tick`, {});
}

export async function injectDirectorEventResult(
  runId: string,
  input: {
    event_type: string;
    payload: Record<string, unknown>;
    location_id?: string;
    importance?: number;
  },
): Promise<ApiResult<{ run_id: string; status: string }>> {
  return postResult<{ run_id: string; status: string }>(`/runs/${runId}/director/events`, input);
}

async function deleteResult<T>(path: string): Promise<ApiResult<T>> {
  return requestResultUrl<T>(buildApiUrl(path), { method: "DELETE" });
}

export async function deleteRunResult(
  runId: string,
): Promise<ApiResult<{ run_id: string; status: string }>> {
  return deleteResult<{ run_id: string; status: string }>(`/runs/${runId}`);
}

export async function restoreAllRunsResult(): Promise<ApiResult<RunSummary[]>> {
  return postResult<RunSummary[]>("/runs/restore-all", {});
}

export async function getDemoAccessStatusResult(): Promise<ApiResult<DemoAccessStatus>> {
  return fetchResult<DemoAccessStatus>("/system/access");
}

export async function fetchApiResult<T>(
  url: string,
  timeoutMs = 10000,
): Promise<ApiResult<T>> {
  return fetchResultUrl<T>(url, { timeoutMs });
}

function sumMetricLines(
  metricsText: string,
  metricName: string,
  labels: Record<string, string> | null,
): number {
  // 指标可能带额外 label（backend/provider/task_type），需按子集匹配并求和
  const linePattern = new RegExp(`^${metricName}(?:\\{([^}]*)\\})?\\s+([0-9.eE+-]+)$`, "gm");
  let total = 0;
  for (const match of metricsText.matchAll(linePattern)) {
    const labelText = match[1] ?? "";
    if (
      labels &&
      !Object.entries(labels).every(([key, value]) => labelText.includes(`${key}="${value}"`))
    ) {
      continue;
    }
    total += Number(match[2]);
  }
  return total;
}

function readMetricValue(metricsText: string, metricName: string): number {
  return sumMetricLines(metricsText, metricName, null);
}

function readLabeledMetricValue(
  metricsText: string,
  metricName: string,
  labels: Record<string, string>,
): number {
  return sumMetricLines(metricsText, metricName, labels);
}

export async function getSystemMetrics(): Promise<SystemMetrics | null> {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000);

    const response = await fetch(buildApiUrl("/metrics"), {
      cache: "no-store",
      signal: controller.signal,
      headers: {
        Accept: "text/plain",
      },
    });

    clearTimeout(timeoutId);

    if (!response.ok) {
      return null;
    }

    const metricsText = await response.text();

    return {
      processResidentMemoryBytes: readMetricValue(metricsText, "process_resident_memory_bytes"),
      processVirtualMemoryBytes: readMetricValue(metricsText, "process_virtual_memory_bytes"),
      processCpuSecondsTotal: readMetricValue(metricsText, "process_cpu_seconds_total"),
      processOpenFileDescriptors: readMetricValue(metricsText, "process_open_fds") || null,
      activeRuns: readMetricValue(metricsText, "trumanworld_active_runs"),
      tickTotal: {
        inlineSuccess: readLabeledMetricValue(metricsText, "trumanworld_tick_total", {
          mode: "inline",
          status: "success",
        }),
        inlineError: readLabeledMetricValue(metricsText, "trumanworld_tick_total", {
          mode: "inline",
          status: "error",
        }),
        isolatedSuccess: readLabeledMetricValue(metricsText, "trumanworld_tick_total", {
          mode: "isolated",
          status: "success",
        }),
        isolatedError: readLabeledMetricValue(metricsText, "trumanworld_tick_total", {
          mode: "isolated",
          status: "error",
        }),
      },
      llmCallTotal: readMetricValue(metricsText, "trumanworld_llm_call_total"),
      llmCostUsdTotal: readMetricValue(metricsText, "trumanworld_llm_cost_usd_total"),
      llmTokensTotal: {
        input: readLabeledMetricValue(metricsText, "trumanworld_llm_tokens_total", {
          token_type: "input",
        }),
        output: readLabeledMetricValue(metricsText, "trumanworld_llm_tokens_total", {
          token_type: "output",
        }),
        cacheRead: readLabeledMetricValue(metricsText, "trumanworld_llm_tokens_total", {
          token_type: "cache_read",
        }),
        cacheCreation: readLabeledMetricValue(metricsText, "trumanworld_llm_tokens_total", {
          token_type: "cache_creation",
        }),
      },
      scrapedAt: Date.now(),
    };
  } catch {
    return null;
  }
}

function toCamelCaseSystemOverview(input: {
  collected_at: number;
  components: Record<
    string,
    {
      status: "available" | "unavailable";
      rss_bytes: number;
      unique_bytes?: number | null;
      vms_bytes: number;
      cpu_seconds: number;
      cpu_percent: number;
      process_count: number;
    }
  >;
}): SystemOverview {
  return {
    collectedAt: input.collected_at,
    components: {
      backend: {
        status: input.components.backend.status,
        rssBytes: input.components.backend.rss_bytes,
        uniqueBytes: input.components.backend.unique_bytes ?? null,
        vmsBytes: input.components.backend.vms_bytes,
        cpuSeconds: input.components.backend.cpu_seconds,
        cpuPercent: input.components.backend.cpu_percent,
        processCount: input.components.backend.process_count,
      },
      frontend: {
        status: input.components.frontend.status,
        rssBytes: input.components.frontend.rss_bytes,
        uniqueBytes: input.components.frontend.unique_bytes ?? null,
        vmsBytes: input.components.frontend.vms_bytes,
        cpuSeconds: input.components.frontend.cpu_seconds,
        cpuPercent: input.components.frontend.cpu_percent,
        processCount: input.components.frontend.process_count,
      },
      postgres: {
        status: input.components.postgres.status,
        rssBytes: input.components.postgres.rss_bytes,
        uniqueBytes: input.components.postgres.unique_bytes ?? null,
        vmsBytes: input.components.postgres.vms_bytes,
        cpuSeconds: input.components.postgres.cpu_seconds,
        cpuPercent: input.components.postgres.cpu_percent,
        processCount: input.components.postgres.process_count,
      },
      total: {
        status: input.components.total.status,
        rssBytes: input.components.total.rss_bytes,
        uniqueBytes: input.components.total.unique_bytes ?? null,
        vmsBytes: input.components.total.vms_bytes,
        cpuSeconds: input.components.total.cpu_seconds,
        cpuPercent: input.components.total.cpu_percent,
        processCount: input.components.total.process_count,
      },
    },
  };
}

export async function getSystemOverview(): Promise<SystemOverview | null> {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000);

    const response = await fetch(buildApiUrl("/system/overview"), {
      cache: "no-store",
      signal: controller.signal,
      headers: {
        Accept: "application/json",
      },
    });

    clearTimeout(timeoutId);

    if (!response.ok) {
      return null;
    }

    const payload = (await response.json()) as {
      collected_at: number;
      components: Record<
        string,
        {
          status: "available" | "unavailable";
          rss_bytes: number;
          vms_bytes: number;
          cpu_seconds: number;
          cpu_percent: number;
          process_count: number;
        }
      >;
    };
    return toCamelCaseSystemOverview(payload);
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// 应用设置（单机模式）
// ---------------------------------------------------------------------------

export type AppSettings = {
  llm_provider: string;
  llm_api_key: string;
  llm_base_url: string;
  llm_model: string;
  scheduler_interval_seconds: number;
  file_path?: string;
};

export async function getAppSettingsResult(): Promise<ApiResult<AppSettings>> {
  return fetchResult<AppSettings>("/app-settings");
}

export async function updateAppSettingsResult(
  settings: Omit<AppSettings, "file_path">,
): Promise<ApiResult<AppSettings>> {
  return requestResultUrl<AppSettings>(buildApiUrl("/app-settings"), {
    method: "PUT",
    body: settings,
    timeoutMs: 10000,
  });
}
