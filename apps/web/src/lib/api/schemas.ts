import {
  AnomalyDetectorSchema,
  AnomalyPointSchema,
  ChartSpecSchema,
  ChatTurnSchema,
  CleaningRecipeSchema,
  DataHealthReportSchema,
  DashboardSpecSchema,
  DatasetProfileSchema,
  DriverContributionSchema,
  GlobalFilterSchema,
  KPISpecSchema,
  LineageMetaSchema,
  SimulationGranularitySchema,
  SourceFormatSchema,
} from "@apex-bi/contracts";
import { z } from "zod";

export const ApiErrorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    request_id: z.string().optional(),
  }),
});
export type ApiErrorEnvelope = z.infer<typeof ApiErrorEnvelopeSchema>;

export const WorkspaceUploadResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  dataset_name: z.string().min(1),
  source_format: SourceFormatSchema,
  available_sheets: z.array(z.string()),
  selected_sheet: z.string().nullable().optional(),
  profile_raw: DatasetProfileSchema,
  profile_cleaned: DatasetProfileSchema,
  health_raw: DataHealthReportSchema,
  health_cleaned: DataHealthReportSchema,
  recipe: CleaningRecipeSchema,
});
export type WorkspaceUploadResponse = z.infer<typeof WorkspaceUploadResponseSchema>;

export const WorkspaceSummarySchema = z.strictObject({
  workspace_id: z.string().min(1),
  dataset_name: z.string().min(1),
  source_format: SourceFormatSchema,
  file_size_bytes: z.number().int().min(0),
  raw_version_hash: z.string().min(1),
  cleaned_version_hash: z.string().nullable().optional(),
  selected_sheet: z.string().nullable().optional(),
  available_sheets: z.array(z.string()),
  created_at: z.string().min(1),
  updated_at: z.string().min(1),
  row_count: z.number().int().min(0).nullable().optional(),
  column_count: z.number().int().min(0).nullable().optional(),
  health_score: z.number().finite().min(0).max(100).nullable().optional(),
  health_grade: z.string().nullable().optional(),
  has_dashboard: z.boolean().optional(),
  pinned_count: z.number().int().min(0).optional(),
});
export type WorkspaceSummary = z.infer<typeof WorkspaceSummarySchema>;

export const WorkspaceDeleteResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  deleted: z.boolean(),
});
export type WorkspaceDeleteResponse = z.infer<typeof WorkspaceDeleteResponseSchema>;

export const SampleDatasetInfoSchema = z.strictObject({
  sample_id: z.enum(["ecommerce", "finance", "saas"]),
  title: z.string().min(1),
  subtitle: z.string().min(1),
  filename: z.string().min(1),
  source_format: SourceFormatSchema,
  file_size_bytes: z.number().int().min(0),
  available: z.boolean(),
});
export type SampleDatasetInfo = z.infer<typeof SampleDatasetInfoSchema>;

export const SheetsInfoResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  available_sheets: z.array(z.string()),
  selected_sheet: z.string().nullable().optional(),
});
export type SheetsInfoResponse = z.infer<typeof SheetsInfoResponseSchema>;

export const CleaningApplyResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  recipe: CleaningRecipeSchema,
  profile_cleaned: DatasetProfileSchema,
  health_cleaned: DataHealthReportSchema,
});
export type CleaningApplyResponse = z.infer<typeof CleaningApplyResponseSchema>;

export const FactCheckClaimSchema = z.strictObject({
  raw_text: z.string(),
  parsed_value: z.number(),
  unit_kind: z.enum(["currency", "percent", "compact", "number"]),
  verified: z.boolean(),
  matched_key: z.string().nullable().optional(),
  matched_value: z.number().nullable().optional(),
});

export const FactCheckReportSchema = z.strictObject({
  status: z.enum(["passed", "corrected", "flagged"]),
  correction_attempts: z.number().int().min(0),
  total_claims_checked: z.number().int().min(0),
  verified_claims: z.array(FactCheckClaimSchema),
  unverified_claims: z.array(FactCheckClaimSchema),
  cited_keys_valid: z.array(z.string()),
  cited_keys_missing: z.array(z.string()),
  repaired_claims_count: z.number().int().min(0).optional(),
  fallback_used: z.boolean().optional(),
  verified: z.boolean().optional(),
});
export type FactCheckReport = z.infer<typeof FactCheckReportSchema>;

export const DashboardEnvelopeSchema = z.strictObject({
  workspace_id: z.string().min(1),
  dashboard: DashboardSpecSchema,
  current_dataset_version_hash: z.string().min(1),
  is_stale: z.boolean(),
  fact_check: FactCheckReportSchema.nullable().optional(),
  pinned_charts: z.array(ChartSpecSchema).optional(),
  updated_at: z.string().min(1),
});
export type DashboardEnvelope = z.infer<typeof DashboardEnvelopeSchema>;

export const TimeGranularityDrillSchema = z.enum(["year", "quarter", "month", "day"]);
export type TimeGranularityDrill = z.infer<typeof TimeGranularityDrillSchema>;

export const DashboardFilterResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  kpis: z.array(KPISpecSchema),
  charts: z.array(ChartSpecSchema),
  pinned_charts: z.array(ChartSpecSchema),
  matched_rows: z.number().int().min(0),
  total_rows: z.number().int().min(0),
  execution_ms: z.number().finite().min(0),
  active_filters: z.array(GlobalFilterSchema),
  time_granularity: TimeGranularityDrillSchema.nullable().optional(),
});
export type DashboardFilterResponse = z.infer<typeof DashboardFilterResponseSchema>;

export const PinWidgetResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  chart_id: z.string().min(1),
  pinned: z.boolean(),
  total_pinned: z.number().int().min(0),
});
export type PinWidgetResponse = z.infer<typeof PinWidgetResponseSchema>;

export const StageStartedDataSchema = z.object({
  stage: z.string(),
  stage_index: z.number().int(),
  provider: z.string().optional(),
  model: z.string().optional(),
  max_retries: z.number().int().optional(),
});

export const StageCompletedDataSchema = z.object({
  stage: z.string(),
  stage_index: z.number().int(),
  domain: z.string().optional(),
  dashboard_title: z.string().optional(),
  planned_kpis: z.number().int().optional(),
  planned_charts: z.number().int().optional(),
  verified_kpis: z.number().int().optional(),
  verified_charts: z.number().int().optional(),
  omitted_kpis: z.number().int().optional(),
  omitted_charts: z.number().int().optional(),
  fact_check_status: z.string().optional(),
});

export const SelfHealRetryDataSchema = z.object({
  widget_id: z.string(),
  widget_kind: z.string(),
  attempt: z.number().int(),
  max_retries: z.number().int(),
  error: z.string(),
});

export const KpiReadyDataSchema = z.object({
  kpi: KPISpecSchema,
});

export const ChartReadyDataSchema = z.object({
  chart: ChartSpecSchema,
});

export const SseErrorDataSchema = z.object({
  code: z.string(),
  message: z.string(),
});

export type PipelineSSEEvent =
  | { event: "stage_started"; data: z.infer<typeof StageStartedDataSchema> }
  | { event: "stage_completed"; data: z.infer<typeof StageCompletedDataSchema> }
  | { event: "kpi_ready"; data: z.infer<typeof KpiReadyDataSchema> }
  | { event: "chart_ready"; data: z.infer<typeof ChartReadyDataSchema> }
  | { event: "self_heal_retry"; data: z.infer<typeof SelfHealRetryDataSchema> }
  | { event: "fact_check_result"; data: FactCheckReport }
  | { event: "dashboard_complete"; data: DashboardEnvelope }
  | { event: "error"; data: z.infer<typeof SseErrorDataSchema> };

export function parsePipelineSSEEvent(eventName: string, rawJson: string): PipelineSSEEvent | null {
  let decoded: unknown;
  try {
    decoded = JSON.parse(rawJson);
  } catch {
    return null;
  }

  switch (eventName) {
    case "stage_started": {
      const r = StageStartedDataSchema.safeParse(decoded);
      return r.success ? { event: "stage_started", data: r.data } : null;
    }
    case "stage_completed": {
      const r = StageCompletedDataSchema.safeParse(decoded);
      return r.success ? { event: "stage_completed", data: r.data } : null;
    }
    case "kpi_ready": {
      const r = KpiReadyDataSchema.safeParse(decoded);
      return r.success ? { event: "kpi_ready", data: r.data } : null;
    }
    case "chart_ready": {
      const r = ChartReadyDataSchema.safeParse(decoded);
      return r.success ? { event: "chart_ready", data: r.data } : null;
    }
    case "self_heal_retry": {
      const r = SelfHealRetryDataSchema.safeParse(decoded);
      return r.success ? { event: "self_heal_retry", data: r.data } : null;
    }
    case "fact_check_result": {
      const r = FactCheckReportSchema.safeParse(decoded);
      return r.success ? { event: "fact_check_result", data: r.data } : null;
    }
    case "dashboard_complete": {
      const r = DashboardEnvelopeSchema.safeParse(decoded);
      return r.success ? { event: "dashboard_complete", data: r.data } : null;
    }
    case "error": {
      const r = SseErrorDataSchema.safeParse(decoded);
      return r.success ? { event: "error", data: r.data } : null;
    }
    default:
      return null;
  }
}

export const CopilotThinkingDataSchema = z.object({
  stage: z.string(),
  session_id: z.string(),
});

export const CopilotQueryExecDataSchema = z.object({
  mode: z.string(),
  sql: z.string().optional(),
  metric: z.string().nullable().optional(),
  dimension: z.string().nullable().optional(),
});

export const CopilotRootCauseDataSchema = z.object({
  metric_column: z.string(),
  dimension: z.string(),
  baseline_label: z.string(),
  current_label: z.string(),
  baseline_total: z.number(),
  current_total: z.number(),
  total_delta: z.number(),
  delta_pct: z.number().nullable().optional(),
  drivers: z.array(DriverContributionSchema),
});

export const CopilotTokenDataSchema = z.object({
  delta: z.string(),
});

export const CopilotTurnCompleteDataSchema = z.object({
  turn: ChatTurnSchema,
});

export type CopilotSSEEvent =
  | { event: "thinking"; data: z.infer<typeof CopilotThinkingDataSchema> }
  | { event: "query_executing"; data: z.infer<typeof CopilotQueryExecDataSchema> }
  | { event: "self_heal_retry"; data: z.infer<typeof SelfHealRetryDataSchema> }
  | { event: "root_cause_ready"; data: z.infer<typeof CopilotRootCauseDataSchema> }
  | { event: "chart_ready"; data: z.infer<typeof ChartReadyDataSchema> }
  | { event: "token"; data: z.infer<typeof CopilotTokenDataSchema> }
  | { event: "fact_check_result"; data: FactCheckReport }
  | { event: "turn_complete"; data: z.infer<typeof CopilotTurnCompleteDataSchema> }
  | { event: "error"; data: z.infer<typeof SseErrorDataSchema> };

export function parseCopilotSSEEvent(eventName: string, rawJson: string): CopilotSSEEvent | null {
  let decoded: unknown;
  try {
    decoded = JSON.parse(rawJson);
  } catch {
    return null;
  }

  switch (eventName) {
    case "thinking": {
      const r = CopilotThinkingDataSchema.safeParse(decoded);
      return r.success ? { event: "thinking", data: r.data } : null;
    }
    case "query_executing": {
      const r = CopilotQueryExecDataSchema.safeParse(decoded);
      return r.success ? { event: "query_executing", data: r.data } : null;
    }
    case "self_heal_retry": {
      const r = SelfHealRetryDataSchema.safeParse(decoded);
      return r.success ? { event: "self_heal_retry", data: r.data } : null;
    }
    case "root_cause_ready": {
      const r = CopilotRootCauseDataSchema.safeParse(decoded);
      return r.success ? { event: "root_cause_ready", data: r.data } : null;
    }
    case "chart_ready": {
      const r = ChartReadyDataSchema.safeParse(decoded);
      return r.success ? { event: "chart_ready", data: r.data } : null;
    }
    case "token": {
      const r = CopilotTokenDataSchema.safeParse(decoded);
      return r.success ? { event: "token", data: r.data } : null;
    }
    case "fact_check_result": {
      const r = FactCheckReportSchema.safeParse(decoded);
      return r.success ? { event: "fact_check_result", data: r.data } : null;
    }
    case "turn_complete": {
      const r = CopilotTurnCompleteDataSchema.safeParse(decoded);
      return r.success ? { event: "turn_complete", data: r.data } : null;
    }
    case "error": {
      const r = SseErrorDataSchema.safeParse(decoded);
      return r.success ? { event: "error", data: r.data } : null;
    }
    default:
      return null;
  }
}

export const AnomaliesResponseSchema = z.strictObject({
  workspace_id: z.string().min(1),
  metric_column: z.string().min(1),
  detector: AnomalyDetectorSchema,
  granularity: SimulationGranularitySchema,
  threshold: z.number().finite(),
  anomalies: z.array(AnomalyPointSchema),
  lineage: LineageMetaSchema,
});
export type AnomaliesResponse = z.infer<typeof AnomaliesResponseSchema>;

export const AnomalyRootCauseResponseSchema = z.strictObject({
  metric_column: z.string().min(1),
  dimension: z.string().min(1),
  baseline_label: z.string().min(1),
  current_label: z.string().min(1),
  baseline_total: z.number().finite(),
  current_total: z.number().finite(),
  total_delta: z.number().finite(),
  delta_pct: z.number().finite().nullable().optional(),
  drivers: z.array(DriverContributionSchema),
  waterfall_chart: ChartSpecSchema,
  lineage: LineageMetaSchema,
});
export type AnomalyRootCauseResponse = z.infer<typeof AnomalyRootCauseResponseSchema>;
