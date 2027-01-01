import {
  AISettingsStatusSchema,
  AISettingsTestResultSchema,
  ChatTurnSchema,
  CleaningRecipeSchema,
  DataHealthReportSchema,
  DatasetProfileSchema,
  ForecastResultSchema,
  HealthResponseSchema,
  SimulationResultSchema,
  VerifiedQueryResultSchema,
  type AISettingsSaveRequest,
  type AISettingsStatus,
  type AISettingsTestRequest,
  type AISettingsTestResult,
  type AnomalyDetector,
  type AnomalyPoint,
  type ChartSpec,
  type ChatTurn,
  type CleaningRecipe,
  type CleaningStep,
  type DataHealthReport,
  type DatasetProfile,
  type ForecastResult,
  type GlobalFilter,
  type HealthResponse,
  type SimulationDriverInput,
  type SimulationGranularity,
  type SimulationResult,
  type VerifiedQueryResult,
} from "@apex-bi/contracts";
import { z } from "zod";
import { buildApiHeaders, getApiBaseUrl, setDetectedPublicMode } from "./runtimeConfig";
import {
  AnomaliesResponseSchema,
  AnomalyRootCauseResponseSchema,
  ApiErrorEnvelopeSchema,
  CleaningApplyResponseSchema,
  DashboardEnvelopeSchema,
  DashboardFilterResponseSchema,
  PinWidgetResponseSchema,
  SampleDatasetInfoSchema,
  SheetsInfoResponseSchema,
  WorkspaceDeleteResponseSchema,
  WorkspaceSummarySchema,
  WorkspaceUploadResponseSchema,
  type AnomaliesResponse,
  type AnomalyRootCauseResponse,
  type CleaningApplyResponse,
  type DashboardEnvelope,
  type DashboardFilterResponse,
  type PinWidgetResponse,
  type SampleDatasetInfo,
  type SheetsInfoResponse,
  type TimeGranularityDrill,
  type WorkspaceDeleteResponse,
  type WorkspaceSummary,
  type WorkspaceUploadResponse,
} from "./schemas";

export function getResolvedApiBaseUrl(): string {
  return getApiBaseUrl();
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
  }
}

async function fetchValidatedJson<TSchema extends z.ZodType>(
  path: string,
  schema: TSchema,
  init?: RequestInit & { timeoutMs?: number },
): Promise<z.infer<TSchema>> {
  const controller = new AbortController();
  const timeoutMs = init?.timeoutMs ?? 15_000;
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...buildApiHeaders(false),
        ...(init?.headers ?? {}),
      },
      cache: "no-store",
      signal: init?.signal ?? controller.signal,
    });
    const publicHdr = response.headers.get("X-Apex-Public-Mode");
    if (publicHdr === "true" || publicHdr === "false") {
      setDetectedPublicMode(publicHdr === "true");
    }

    if (!response.ok) {
      let message = `Request failed with HTTP ${response.status}.`;
      let code = "http_error";
      try {
        const rawErr: unknown = await response.json();
        const parsedErr = ApiErrorEnvelopeSchema.safeParse(rawErr);
        if (parsedErr.success) {
          message = parsedErr.data.error.message;
          code = parsedErr.data.error.code;
        }
      } catch {
        // Keep generic message.
      }
      throw new ApiClientError(message, response.status, code);
    }

    const rawJson: unknown = await response.json();
    const parsed = schema.safeParse(rawJson);
    if (!parsed.success) {
      throw new ApiClientError(
        `Response failed contract validation for ${path}.`,
        502,
        "contract_mismatch",
      );
    }
    return parsed.data;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiClientError("Request timed out reaching local API.", 408, "timeout");
    }
    throw new ApiClientError(
      "Unable to reach local APEX BI API. Ensure apps/api is running.",
      0,
      "network_error",
    );
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export function checkApiHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return fetchValidatedJson("/health", HealthResponseSchema, {
    timeoutMs: 5_000,
    ...(signal ? { signal } : {}),
  });
}

export function listWorkspaces(): Promise<WorkspaceSummary[]> {
  return fetchValidatedJson("/api/v1/workspaces", z.array(WorkspaceSummarySchema));
}

export function listSampleDatasets(): Promise<SampleDatasetInfo[]> {
  return fetchValidatedJson("/api/v1/workspaces/samples", z.array(SampleDatasetInfoSchema));
}

export function loadSampleDataset(
  sampleId: SampleDatasetInfo["sample_id"],
): Promise<WorkspaceUploadResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/samples/${encodeURIComponent(sampleId)}`,
    WorkspaceUploadResponseSchema,
    {
      method: "POST",
      timeoutMs: 60_000,
    },
  );
}

export function renameWorkspace(
  workspaceId: string,
  datasetName: string,
): Promise<WorkspaceSummary> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}`,
    WorkspaceSummarySchema,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_name: datasetName }),
    },
  );
}

export function deleteWorkspace(workspaceId: string): Promise<WorkspaceDeleteResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}`,
    WorkspaceDeleteResponseSchema,
    { method: "DELETE" },
  );
}

export type ExportFormat = "pdf" | "pptx" | "csv" | "xlsx" | "parquet";

function parseFilenameFromHeader(headerVal: string | null, fallback: string): string {
  if (!headerVal) {
    return fallback;
  }
  const utf8Match = /filename\*=UTF-8''([^;\s]+)/i.exec(headerVal);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      return fallback;
    }
  }
  const plainMatch = /filename="([^"]+)"/i.exec(headerVal);
  return plainMatch?.[1] ?? fallback;
}

export async function downloadWorkspaceExport(
  workspaceId: string,
  format: ExportFormat,
  options?: {
    targetView?: "dataset_cleaned" | "dataset_raw";
    activeFilters?: GlobalFilter[];
    anomalies?: AnomalyPoint[];
  },
): Promise<{ filename: string; bytes: number }> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), 90_000);
  try {
    const body =
      format === "pdf" || format === "pptx"
        ? { anomalies: options?.anomalies ?? [] }
        : {
            target_view: options?.targetView ?? "dataset_cleaned",
            active_filters: options?.activeFilters ?? [],
          };
    const response = await fetch(
      `${getApiBaseUrl()}/api/v1/workspaces/${encodeURIComponent(workspaceId)}/export/${format}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", ...buildApiHeaders(false) },
        body: JSON.stringify(body),
        signal: controller.signal,
      },
    );
    if (!response.ok) {
      let message = `Export failed with HTTP ${response.status}.`;
      try {
        const rawErr: unknown = await response.json();
        const parsed = ApiErrorEnvelopeSchema.safeParse(rawErr);
        if (parsed.success) {
          message = parsed.data.error.message;
        }
      } catch {
        // Keep generic message.
      }
      throw new ApiClientError(message, response.status, "export_error");
    }
    const blob = await response.blob();
    const filename = parseFilenameFromHeader(
      response.headers.get("Content-Disposition"),
      `apex_bi_export.${format}`,
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { filename, bytes: blob.size };
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export function uploadDatasetWithProgress(
  file: File,
  options?: {
    datasetName?: string;
    sheetName?: string;
    mergeSheets?: boolean;
    sheetsJson?: string[];
    onProgress?: (percent: number) => void;
  },
): Promise<WorkspaceUploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${getApiBaseUrl()}/api/v1/workspaces/upload`, true);
    xhr.setRequestHeader("Accept", "application/json");
    for (const [k, v] of Object.entries(buildApiHeaders(false))) {
      xhr.setRequestHeader(k, v);
    }
    xhr.timeout = 120_000;

    if (options?.onProgress) {
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable && evt.total > 0) {
          options.onProgress?.(Math.min(99, Math.round((evt.loaded / evt.total) * 100)));
        }
      };
    }

    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        reject(new ApiClientError("Server returned non-JSON upload response.", xhr.status));
        return;
      }

      if (xhr.status < 200 || xhr.status >= 300) {
        const parsedErr = ApiErrorEnvelopeSchema.safeParse(body);
        reject(
          new ApiClientError(
            parsedErr.success
              ? parsedErr.data.error.message
              : `Upload failed with HTTP ${xhr.status}.`,
            xhr.status,
            parsedErr.success ? parsedErr.data.error.code : "upload_error",
          ),
        );
        return;
      }

      const parsed = WorkspaceUploadResponseSchema.safeParse(body);
      if (!parsed.success) {
        reject(
          new ApiClientError(
            "Upload response failed contract validation.",
            502,
            "contract_mismatch",
          ),
        );
        return;
      }
      options?.onProgress?.(100);
      resolve(parsed.data);
    };

    xhr.onerror = () => {
      reject(new ApiClientError("Upload failed due to a network error.", 0, "network_error"));
    };
    xhr.ontimeout = () => {
      reject(new ApiClientError("Upload timed out.", 408, "timeout"));
    };

    const formData = new FormData();
    formData.append("file", file);
    if (options?.datasetName) {
      formData.append("dataset_name", options.datasetName);
    }
    if (options?.sheetName) {
      formData.append("sheet_name", options.sheetName);
    }
    if (options?.mergeSheets) {
      formData.append("merge_sheets", "true");
    }
    if (options?.sheetsJson && options.sheetsJson.length > 0) {
      formData.append("sheets_json", JSON.stringify(options.sheetsJson));
    }

    xhr.send(formData);
  });
}

export function getWorkspaceSheets(workspaceId: string): Promise<SheetsInfoResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/sheets`,
    SheetsInfoResponseSchema,
  );
}

export function selectWorkspaceSheets(
  workspaceId: string,
  payload: { sheet_name?: string; sheet_names?: string[]; merge_sheets?: boolean },
): Promise<WorkspaceUploadResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/sheets/select`,
    WorkspaceUploadResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    },
  );
}

export function getWorkspaceProfile(
  workspaceId: string,
  view: "cleaned" | "raw",
): Promise<DatasetProfile> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/profile?view=${view}`,
    DatasetProfileSchema,
  );
}

export function getWorkspaceHealth(
  workspaceId: string,
  view: "cleaned" | "raw",
): Promise<DataHealthReport> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/health?view=${view}`,
    DataHealthReportSchema,
  );
}

export function getWorkspaceRecipe(workspaceId: string): Promise<CleaningRecipe> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/recipe`,
    CleaningRecipeSchema,
  );
}

export function applyWorkspaceCleaning(
  workspaceId: string,
  payload: { toggles?: Record<string, boolean>; steps?: CleaningStep[] },
): Promise<CleaningApplyResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/cleaning/apply`,
    CleaningApplyResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    },
  );
}

export interface RowsQueryParams {
  view: "cleaned" | "raw";
  page: number;
  pageSize: number;
  sortBy?: string | null;
  sortDir?: "asc" | "desc";
  search?: string;
}

export function getWorkspaceRows(
  workspaceId: string,
  params: RowsQueryParams,
): Promise<VerifiedQueryResult> {
  const qs = new URLSearchParams({
    view: params.view,
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.sortBy) {
    qs.set("sort_by", params.sortBy);
    qs.set("sort_dir", params.sortDir ?? "asc");
  }
  if (params.search && params.search.trim()) {
    qs.set("search", params.search.trim());
  }
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/rows?${qs.toString()}`,
    VerifiedQueryResultSchema,
    { timeoutMs: 20_000 },
  );
}

export function getWorkspaceDashboard(workspaceId: string): Promise<DashboardEnvelope> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/dashboard`,
    DashboardEnvelopeSchema,
  );
}

export function filterWorkspaceDashboard(
  workspaceId: string,
  payload: { active_filters: GlobalFilter[]; time_granularity?: TimeGranularityDrill | null },
): Promise<DashboardFilterResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/dashboard/filter`,
    DashboardFilterResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 25_000,
    },
  );
}

export function getChatHistory(workspaceId: string, limit = 100): Promise<ChatTurn[]> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/chat/history?limit=${limit}`,
    z.array(ChatTurnSchema),
  );
}

export function pinChartWidget(
  workspaceId: string,
  chart: ChartSpec,
): Promise<PinWidgetResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/widgets/pin`,
    PinWidgetResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chart }),
    },
  );
}

export function unpinChartWidget(
  workspaceId: string,
  chartId: string,
): Promise<PinWidgetResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/widgets/${encodeURIComponent(chartId)}`,
    PinWidgetResponseSchema,
    { method: "DELETE" },
  );
}

export function runForecast(
  workspaceId: string,
  payload: {
    metric_column: string;
    time_column: string;
    granularity: SimulationGranularity;
    horizon_periods: number;
    active_filters?: GlobalFilter[];
  },
): Promise<ForecastResult> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/forecast`,
    ForecastResultSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    },
  );
}

export function detectAnomalies(
  workspaceId: string,
  payload: {
    metric_column: string;
    detector: AnomalyDetector;
    time_column?: string | null;
    granularity?: SimulationGranularity;
    z_threshold?: number;
    contamination?: number;
    active_filters?: GlobalFilter[];
    max_results?: number;
  },
): Promise<AnomaliesResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/anomalies`,
    AnomaliesResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    },
  );
}

export function getAnomalyRootCause(
  workspaceId: string,
  payload: {
    metric_column: string;
    time_column: string;
    granularity: SimulationGranularity;
    anomaly_timestamp: string;
    active_filters?: GlobalFilter[];
    top_k?: number;
  },
): Promise<AnomalyRootCauseResponse> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/anomalies/root-cause`,
    AnomalyRootCauseResponseSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 25_000,
    },
  );
}

export function runSimulation(
  workspaceId: string,
  payload: {
    workspace_id: string;
    target_metric?: string | null;
    time_column?: string | null;
    granularity?: SimulationGranularity;
    drivers?: SimulationDriverInput[];
    active_filters?: GlobalFilter[];
  },
): Promise<SimulationResult> {
  return fetchValidatedJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/simulate`,
    SimulationResultSchema,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 20_000,
    },
  );
}

export function getAiSettingsStatus(signal?: AbortSignal): Promise<AISettingsStatus> {
  return fetchValidatedJson("/api/v1/settings/ai", AISettingsStatusSchema, {
    timeoutMs: 8_000,
    ...(signal ? { signal } : {}),
  });
}

export function testAiSettings(
  payload: AISettingsTestRequest,
): Promise<AISettingsTestResult> {
  return fetchValidatedJson("/api/v1/settings/ai/test", AISettingsTestResultSchema, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    timeoutMs: 25_000,
  });
}

export function saveAiSettings(
  payload: AISettingsSaveRequest,
): Promise<AISettingsStatus> {
  return fetchValidatedJson("/api/v1/settings/ai", AISettingsStatusSchema, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    timeoutMs: 12_000,
  });
}

export function disconnectAiSettings(): Promise<AISettingsStatus> {
  return fetchValidatedJson("/api/v1/settings/ai", AISettingsStatusSchema, {
    method: "DELETE",
    timeoutMs: 10_000,
  });
}
