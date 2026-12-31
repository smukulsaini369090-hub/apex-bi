import { z } from "zod";

export const ISO_TIMESTAMP_REGEX =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/;
export const SHA256_HEX_REGEX = /^[a-f0-9]{64}$/;

export const JsonScalarSchema = z.union([
  z.string(),
  z.number().finite(),
  z.boolean(),
  z.null(),
]);
export type JsonScalar = z.infer<typeof JsonScalarSchema>;

export const IsoTimestampSchema = z.string().regex(ISO_TIMESTAMP_REGEX);
export const Sha256HexSchema = z.string().regex(SHA256_HEX_REGEX);
export const NonEmptyStrSchema = z.string().min(1);
export const UnitIntervalSchema = z.number().finite().min(0).max(1);
export const ScorePercentSchema = z.number().finite().min(0).max(100);

export const EngineTypeSchema = z.enum([
  "duckdb",
  "polars",
  "python_sandbox",
  "statsmodels",
  "sklearn",
  "composite",
]);
export const CodeLanguageSchema = z.enum(["sql", "python"]);
export const SourceFormatSchema = z.enum([
  "csv",
  "tsv",
  "xlsx",
  "json",
  "ndjson",
  "parquet",
  "sqlite",
]);
export const SemanticTypeSchema = z.enum([
  "currency",
  "percentage",
  "datetime",
  "categorical",
  "identifier",
  "free_text",
  "numeric_continuous",
  "numeric_discrete",
  "boolean",
  "geo",
]);
export const TimeGranularitySchema = z.enum([
  "second",
  "minute",
  "hour",
  "day",
  "week",
  "month",
  "quarter",
  "year",
]);
export const PIITypeSchema = z.enum([
  "email",
  "phone",
  "credit_card",
  "ssn",
  "ip_address",
]);
export const SeverityLevelSchema = z.enum(["low", "medium", "high", "critical"]);
export const HealthDimensionNameSchema = z.enum([
  "completeness",
  "consistency",
  "uniqueness",
  "validity",
  "timeliness",
]);
export const HealthFindingSeveritySchema = z.enum(["info", "warning", "critical"]);
export const HealthGradeSchema = z.enum(["A", "B", "C", "D", "F"]);
export const CleaningOperationSchema = z.enum([
  "drop_duplicates",
  "trim_whitespace",
  "parse_currency",
  "normalize_dates",
  "coerce_type",
  "impute_nulls",
  "standardize_casing",
  "flag_outliers",
  "drop_outliers",
]);
export const TargetViewSchema = z.enum(["dataset_cleaned", "dataset_raw"]);
export const FilterOperatorSchema = z.enum([
  "eq",
  "neq",
  "in",
  "not_in",
  "gt",
  "gte",
  "lt",
  "lte",
  "between",
  "contains",
]);
export const ValueFormatSchema = z.enum([
  "number",
  "compact_number",
  "currency",
  "percentage",
  "duration",
  "ratio",
]);
export const DeltaDirectionSchema = z.enum(["up", "down", "flat"]);
export const WidgetStatusSchema = z.enum(["planned", "verified", "error"]);
export const ChartTypeSchema = z.enum([
  "line",
  "area",
  "bar",
  "stacked_bar",
  "combo_dual_axis",
  "scatter",
  "heatmap",
  "treemap",
  "funnel",
  "waterfall",
  "boxplot",
  "kpi_sparkline",
]);
export const SeriesChartTypeSchema = z.enum(["line", "area", "bar", "scatter"]);
export const AxisTypeSchema = z.enum(["category", "time", "value"]);
export const BusinessDomainSchema = z.enum([
  "sales",
  "ecommerce",
  "finance",
  "saas",
  "hr",
  "marketing",
  "operations",
  "generic",
]);
export const ForecastModelSchema = z.enum([
  "holt_winters",
  "sarimax",
  "linear_seasonal",
  "naive_drift",
]);
export const SimulationModeSchema = z.enum(["exact_algebraic", "empirical_elasticity"]);
export const SimulationDriverRoleSchema = z.enum([
  "multiplicative",
  "discount",
  "additive_cost",
  "additive_revenue",
  "empirical",
]);
export const SimulationGranularitySchema = z.enum(["day", "week", "month", "quarter"]);
export type SimulationGranularity = z.infer<typeof SimulationGranularitySchema>;
export const AnomalyDetectorSchema = z.enum(["modified_zscore", "isolation_forest"]);
export type AnomalyDetector = z.infer<typeof AnomalyDetectorSchema>;
export const AnomalyDirectionSchema = z.enum([
  "spike",
  "drop",
  "multivariate_outlier",
]);
export const ChatRoleSchema = z.enum(["user", "assistant"]);
export const FactCheckStatusSchema = z.enum([
  "passed",
  "corrected",
  "not_applicable",
  "failed",
]);

export const LineageMetaSchema = z.strictObject({
  query_id: NonEmptyStrSchema,
  engine: EngineTypeSchema,
  code: NonEmptyStrSchema,
  code_language: CodeLanguageSchema,
  rows_scanned: z.number().int().min(0),
  rows_returned: z.number().int().min(0),
  nulls_excluded: z.number().int().min(0),
  execution_ms: z.number().finite().min(0),
  dataset_version_hash: Sha256HexSchema,
  cache_hit: z.boolean(),
  executed_at: IsoTimestampSchema,
});
export type LineageMeta = z.infer<typeof LineageMetaSchema>;

export const ValueFrequencySchema = z.strictObject({
  value: z.string().nullable(),
  count: z.number().int().min(0),
  ratio: UnitIntervalSchema,
});
export type ValueFrequency = z.infer<typeof ValueFrequencySchema>;

export const NumericStatsSchema = z.strictObject({
  min: z.number().finite(),
  max: z.number().finite(),
  mean: z.number().finite(),
  median: z.number().finite(),
  std: z.number().finite().min(0),
  p5: z.number().finite(),
  p25: z.number().finite(),
  p75: z.number().finite(),
  p95: z.number().finite(),
  skewness: z.number().finite().nullable().optional(),
  outlier_count: z.number().int().min(0),
});
export type NumericStats = z.infer<typeof NumericStatsSchema>;

export const ColumnProfileSchema = z.strictObject({
  name: NonEmptyStrSchema,
  physical_dtype: NonEmptyStrSchema,
  semantic_type: SemanticTypeSchema,
  null_count: z.number().int().min(0),
  null_rate: UnitIntervalSchema,
  distinct_count: z.number().int().min(0),
  cardinality_ratio: UnitIntervalSchema,
  sample_values: z.array(JsonScalarSchema).max(5),
  numeric_stats: NumericStatsSchema.nullable().optional(),
  top_values: z.array(ValueFrequencySchema).optional(),
  min_date: z.string().nullable().optional(),
  max_date: z.string().nullable().optional(),
  detected_formats: z.array(z.string()).optional(),
});
export type ColumnProfile = z.infer<typeof ColumnProfileSchema>;

export const PIIWarningSchema = z.strictObject({
  column_name: NonEmptyStrSchema,
  pii_type: PIITypeSchema,
  match_count: z.number().int().min(1),
  sample_redacted: NonEmptyStrSchema,
  severity: SeverityLevelSchema,
});
export type PIIWarning = z.infer<typeof PIIWarningSchema>;

export const DatasetProfileSchema = z.strictObject({
  workspace_id: NonEmptyStrSchema,
  dataset_name: NonEmptyStrSchema,
  source_format: SourceFormatSchema,
  dataset_version_hash: Sha256HexSchema,
  sheet_name: z.string().nullable().optional(),
  row_count: z.number().int().min(0),
  column_count: z.number().int().min(0),
  file_size_bytes: z.number().int().min(0),
  duplicate_row_count: z.number().int().min(0),
  duplicate_row_rate: UnitIntervalSchema,
  encoding: NonEmptyStrSchema,
  has_time_dimension: z.boolean(),
  primary_time_column: z.string().nullable().optional(),
  time_granularity: TimeGranularitySchema.nullable().optional(),
  time_gap_count: z.number().int().min(0),
  columns: z.array(ColumnProfileSchema),
  pii_warnings: z.array(PIIWarningSchema).optional(),
  profiled_at: IsoTimestampSchema,
  profile_duration_ms: z.number().finite().min(0),
});
export type DatasetProfile = z.infer<typeof DatasetProfileSchema>;

export const HealthDimensionSchema = z.strictObject({
  name: HealthDimensionNameSchema,
  score: ScorePercentSchema,
  weight: UnitIntervalSchema,
  summary: NonEmptyStrSchema,
  affected_columns: z.array(z.string()).optional(),
});
export type HealthDimension = z.infer<typeof HealthDimensionSchema>;

export const HealthFindingSchema = z.strictObject({
  finding_id: NonEmptyStrSchema,
  dimension: HealthDimensionNameSchema,
  severity: HealthFindingSeveritySchema,
  column_name: z.string().nullable().optional(),
  message: NonEmptyStrSchema,
  affected_count: z.number().int().min(0),
  recommended_action: NonEmptyStrSchema,
});
export type HealthFinding = z.infer<typeof HealthFindingSchema>;

export const DataHealthReportSchema = z.strictObject({
  workspace_id: NonEmptyStrSchema,
  dataset_version_hash: Sha256HexSchema,
  overall_score: ScorePercentSchema,
  grade: HealthGradeSchema,
  dimensions: z.array(HealthDimensionSchema).min(5).max(5),
  findings: z.array(HealthFindingSchema).optional(),
  evaluated_at: IsoTimestampSchema,
});
export type DataHealthReport = z.infer<typeof DataHealthReportSchema>;

export const CleaningStepSchema = z.strictObject({
  step_id: NonEmptyStrSchema,
  operation: CleaningOperationSchema,
  column_name: z.string().nullable().optional(),
  enabled: z.boolean(),
  reversible: z.boolean(),
  rationale: NonEmptyStrSchema,
  params: z.record(z.string(), JsonScalarSchema).optional(),
  estimated_affected_rows: z.number().int().min(0),
});
export type CleaningStep = z.infer<typeof CleaningStepSchema>;

export const CleaningDiffSummarySchema = z.strictObject({
  rows_before: z.number().int().min(0),
  rows_after: z.number().int().min(0),
  nulls_before: z.number().int().min(0),
  nulls_after: z.number().int().min(0),
  duplicates_removed: z.number().int().min(0),
  outliers_flagged: z.number().int().min(0),
  columns_modified: z.array(z.string()),
  health_score_before: ScorePercentSchema,
  health_score_after: ScorePercentSchema,
  materialization_ms: z.number().finite().min(0),
});
export type CleaningDiffSummary = z.infer<typeof CleaningDiffSummarySchema>;

export const CleaningRecipeSchema = z.strictObject({
  recipe_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  source_version_hash: Sha256HexSchema,
  target_version_hash: Sha256HexSchema.nullable().optional(),
  steps: z.array(CleaningStepSchema),
  diff_summary: CleaningDiffSummarySchema.nullable().optional(),
  updated_at: IsoTimestampSchema,
});
export type CleaningRecipe = z.infer<typeof CleaningRecipeSchema>;

export const GlobalFilterSchema = z.strictObject({
  column: NonEmptyStrSchema,
  operator: FilterOperatorSchema,
  values: z.array(JsonScalarSchema).min(1),
});
export type GlobalFilter = z.infer<typeof GlobalFilterSchema>;

export const QueryRequestSchema = z.strictObject({
  workspace_id: NonEmptyStrSchema,
  target_view: TargetViewSchema.optional(),
  sql: z.string().min(1).max(20000),
  params: z.array(JsonScalarSchema).optional(),
  limit: z.number().int().min(1).max(10000).optional(),
  timeout_ms: z.number().int().min(100).max(60000).optional(),
  use_cache: z.boolean().optional(),
  active_filters: z.array(GlobalFilterSchema).optional(),
});
export type QueryRequest = z.infer<typeof QueryRequestSchema>;

export const QueryColumnSchema = z.strictObject({
  name: NonEmptyStrSchema,
  dtype: NonEmptyStrSchema,
});
export type QueryColumn = z.infer<typeof QueryColumnSchema>;

export const VerifiedQueryResultSchema = z.strictObject({
  columns: z.array(QueryColumnSchema),
  rows: z.array(z.record(z.string(), JsonScalarSchema)),
  row_count: z.number().int().min(0),
  truncated: z.boolean(),
  summary_stats: z.record(z.string(), JsonScalarSchema).optional(),
  lineage: LineageMetaSchema,
});
export type VerifiedQueryResult = z.infer<typeof VerifiedQueryResultSchema>;

export const KPISpecSchema = z
  .strictObject({
    kpi_id: NonEmptyStrSchema,
    title: NonEmptyStrSchema,
    metric_column: z.string().nullable().optional(),
    value_format: ValueFormatSchema,
    currency_code: z.string().nullable().optional(),
    sql: NonEmptyStrSchema,
    value: z.union([z.number().finite(), z.string()]).nullable().optional(),
    previous_value: z.number().finite().nullable().optional(),
    delta_abs: z.number().finite().nullable().optional(),
    delta_pct: z.number().finite().nullable().optional(),
    delta_direction: DeltaDirectionSchema.nullable().optional(),
    positive_is_good: z.boolean().optional(),
    sparkline: z.array(z.number().finite()).optional(),
    status: WidgetStatusSchema,
    error_message: z.string().nullable().optional(),
    lineage: LineageMetaSchema.nullable().optional(),
  })
  .superRefine((val, ctx) => {
    if (val.status === "verified" && (val.lineage === null || val.lineage === undefined)) {
      ctx.addIssue({
        code: "custom",
        message: "Verified KPISpec must include lineage metadata.",
        path: ["lineage"],
      });
    }
  });
export type KPISpec = z.infer<typeof KPISpecSchema>;

export const AxisEncodingSchema = z.strictObject({
  field: NonEmptyStrSchema,
  label: NonEmptyStrSchema,
  type: AxisTypeSchema,
});
export type AxisEncoding = z.infer<typeof AxisEncodingSchema>;

export const SeriesEncodingSchema = z.strictObject({
  field: NonEmptyStrSchema,
  label: NonEmptyStrSchema,
  axis_index: z.number().int().min(0).max(1).optional(),
  chart_type: SeriesChartTypeSchema.nullable().optional(),
  value_format: ValueFormatSchema.optional(),
  color_slot: z.number().int().min(1).max(8).optional(),
});
export type SeriesEncoding = z.infer<typeof SeriesEncodingSchema>;

export const ChartLayoutSchema = z.strictObject({
  col_span: z.number().int().min(1).max(12),
  row_span: z.number().int().min(1).max(6),
  order: z.number().int().min(0),
});
export type ChartLayout = z.infer<typeof ChartLayoutSchema>;

export const ChartSpecSchema = z
  .strictObject({
    chart_id: NonEmptyStrSchema,
    title: NonEmptyStrSchema,
    subtitle: z.string().nullable().optional(),
    chart_type: ChartTypeSchema,
    sql: NonEmptyStrSchema,
    x_axis: AxisEncodingSchema,
    y_axes: z.array(AxisEncodingSchema).min(1),
    series: z.array(SeriesEncodingSchema).min(1),
    drill_hierarchy: z.array(z.string()).optional(),
    cross_filter_column: z.string().nullable().optional(),
    layout: ChartLayoutSchema,
    data: z.array(z.record(z.string(), JsonScalarSchema)).optional(),
    status: WidgetStatusSchema,
    error_message: z.string().nullable().optional(),
    lineage: LineageMetaSchema.nullable().optional(),
  })
  .superRefine((val, ctx) => {
    if (val.status === "verified" && (val.lineage === null || val.lineage === undefined)) {
      ctx.addIssue({
        code: "custom",
        message: "Verified ChartSpec must include lineage metadata.",
        path: ["lineage"],
      });
    }
  });
export type ChartSpec = z.infer<typeof ChartSpecSchema>;

export const DashboardSpecSchema = z.strictObject({
  dashboard_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  dataset_version_hash: Sha256HexSchema,
  title: NonEmptyStrSchema,
  domain: BusinessDomainSchema,
  executive_summary: NonEmptyStrSchema,
  kpis: z.array(KPISpecSchema),
  charts: z.array(ChartSpecSchema),
  active_filters: z.array(GlobalFilterSchema).optional(),
  generated_at: IsoTimestampSchema,
  fact_checked: z.boolean(),
});
export type DashboardSpec = z.infer<typeof DashboardSpecSchema>;

export const ForecastBacktestSchema = z.strictObject({
  holdout_periods: z.number().int().min(1),
  mape: z.number().finite().min(0),
  rmse: z.number().finite().min(0),
  mae: z.number().finite().min(0),
});
export type ForecastBacktest = z.infer<typeof ForecastBacktestSchema>;

export const TimeSeriesPointSchema = z.strictObject({
  timestamp: NonEmptyStrSchema,
  value: z.number().finite(),
});
export type TimeSeriesPoint = z.infer<typeof TimeSeriesPointSchema>;

export const ForecastPointSchema = z
  .strictObject({
    timestamp: NonEmptyStrSchema,
    point: z.number().finite(),
    lower_80: z.number().finite(),
    upper_80: z.number().finite(),
    lower_95: z.number().finite(),
    upper_95: z.number().finite(),
  })
  .superRefine((val, ctx) => {
    if (
      !(
        val.lower_95 <= val.lower_80 &&
        val.lower_80 <= val.point &&
        val.point <= val.upper_80 &&
        val.upper_80 <= val.upper_95
      )
    ) {
      ctx.addIssue({
        code: "custom",
        message:
          "Forecast confidence intervals must satisfy lower_95 <= lower_80 <= point <= upper_80 <= upper_95.",
      });
    }
  });
export type ForecastPoint = z.infer<typeof ForecastPointSchema>;

export const ForecastResultSchema = z.strictObject({
  forecast_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  metric_column: NonEmptyStrSchema,
  time_column: NonEmptyStrSchema,
  horizon_periods: z.number().int().min(1),
  model_used: ForecastModelSchema,
  backtest: ForecastBacktestSchema,
  historical: z.array(TimeSeriesPointSchema),
  forecast: z.array(ForecastPointSchema).min(1),
  lineage: LineageMetaSchema,
});
export type ForecastResult = z.infer<typeof ForecastResultSchema>;

export const AnomalyPointSchema = z.strictObject({
  anomaly_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  metric_column: NonEmptyStrSchema,
  dimension_label: z.string().nullable().optional(),
  timestamp: z.string().nullable().optional(),
  row_index: z.number().int().min(0).nullable().optional(),
  observed_value: z.number().finite(),
  expected_value: z.number().finite(),
  deviation_score: z.number().finite().min(0),
  detector: AnomalyDetectorSchema,
  direction: AnomalyDirectionSchema,
  severity: SeverityLevelSchema,
  root_cause_summary: z.string().nullable().optional(),
  lineage: LineageMetaSchema,
});
export type AnomalyPoint = z.infer<typeof AnomalyPointSchema>;

export const DriverContributionSchema = z.strictObject({
  dimension: NonEmptyStrSchema,
  segment: NonEmptyStrSchema,
  baseline_value: z.number().finite(),
  current_value: z.number().finite(),
  delta_abs: z.number().finite(),
  contribution_pct: z.number().finite(),
});
export type DriverContribution = z.infer<typeof DriverContributionSchema>;

export const ChatTurnSchema = z.strictObject({
  turn_id: NonEmptyStrSchema,
  session_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  role: ChatRoleSchema,
  message: NonEmptyStrSchema,
  active_filters: z.array(GlobalFilterSchema).optional(),
  cited_result_keys: z.array(z.string()).optional(),
  fact_check_status: FactCheckStatusSchema,
  inline_charts: z.array(ChartSpecSchema).optional(),
  root_cause_drivers: z.array(DriverContributionSchema).optional(),
  lineage: z.array(LineageMetaSchema).optional(),
  created_at: IsoTimestampSchema,
});
export type ChatTurn = z.infer<typeof ChatTurnSchema>;

export const SimulationDriverInputSchema = z.strictObject({
  column: NonEmptyStrSchema,
  delta_pct: z.number().finite().min(-50).max(100),
});
export type SimulationDriverInput = z.infer<typeof SimulationDriverInputSchema>;

export const SimulationRequestSchema = z.strictObject({
  workspace_id: NonEmptyStrSchema,
  target_metric: z.string().nullable().optional(),
  time_column: z.string().nullable().optional(),
  granularity: SimulationGranularitySchema.optional(),
  drivers: z.array(SimulationDriverInputSchema).optional(),
  active_filters: z.array(GlobalFilterSchema).optional(),
});
export type SimulationRequest = z.infer<typeof SimulationRequestSchema>;

export const SimulationDriverInfoSchema = z.strictObject({
  column: NonEmptyStrSchema,
  label: NonEmptyStrSchema,
  baseline_mean: z.number().finite(),
  elasticity: z.number().finite(),
  role: SimulationDriverRoleSchema,
  current_delta_pct: z.number().finite().min(-50).max(100),
});
export type SimulationDriverInfo = z.infer<typeof SimulationDriverInfoSchema>;

export const SimulationKpiDeltaSchema = z.strictObject({
  metric: NonEmptyStrSchema,
  label: NonEmptyStrSchema,
  baseline: z.number().finite(),
  simulated: z.number().finite(),
  delta_abs: z.number().finite(),
  delta_pct: z.number().finite().nullable().optional(),
});
export type SimulationKpiDelta = z.infer<typeof SimulationKpiDeltaSchema>;

export const SimulationSeriesPointSchema = z.strictObject({
  timestamp: NonEmptyStrSchema,
  baseline: z.number().finite(),
  simulated: z.number().finite(),
});
export type SimulationSeriesPoint = z.infer<typeof SimulationSeriesPointSchema>;

export const SimulationResultSchema = z.strictObject({
  simulation_id: NonEmptyStrSchema,
  workspace_id: NonEmptyStrSchema,
  target_metric: NonEmptyStrSchema,
  simulation_mode: SimulationModeSchema,
  formula_description: NonEmptyStrSchema,
  drivers: z.array(SimulationDriverInfoSchema),
  kpis: z.array(SimulationKpiDeltaSchema),
  series: z.array(SimulationSeriesPointSchema),
  row_count: z.number().int().min(0),
  execution_ms: z.number().finite().min(0),
  lineage: LineageMetaSchema,
});
export type SimulationResult = z.infer<typeof SimulationResultSchema>;

export const AISettingsStatusValueSchema = z.enum([
  "connected",
  "offline_mode",
  "env_configured",
]);
export type AISettingsStatusValue = z.infer<typeof AISettingsStatusValueSchema>;

export const AISettingsSourceSchema = z.enum(["frontend", "env", "none"]);
export type AISettingsSource = z.infer<typeof AISettingsSourceSchema>;

export const AISettingsProviderSchema = z.enum(["gemini", "openai_compat", "none"]);
export type AISettingsProvider = z.infer<typeof AISettingsProviderSchema>;

export const AISettingsInputProviderSchema = z.enum(["gemini", "openai_compat"]);
export type AISettingsInputProvider = z.infer<typeof AISettingsInputProviderSchema>;

export const AIKeyCheckStatusSchema = z.enum(["valid", "invalid", "rate_limited", "error"]);
export type AIKeyCheckStatus = z.infer<typeof AIKeyCheckStatusSchema>;

export const AIKeyCheckResultSchema = z.strictObject({
  masked_preview: NonEmptyStrSchema,
  status: AIKeyCheckStatusSchema,
  http_status: z.number().int().min(0).max(599).nullable().optional(),
  reason: NonEmptyStrSchema,
});
export type AIKeyCheckResult = z.infer<typeof AIKeyCheckResultSchema>;

export const AISettingsStatusSchema = z.strictObject({
  status: AISettingsStatusValueSchema,
  source: AISettingsSourceSchema,
  provider: AISettingsProviderSchema,
  masked_keys: z.array(z.string()).optional(),
  key_count: z.number().int().min(0).optional(),
  base_url: z.string().nullable().optional(),
  fast_model: z.string().nullable().optional(),
  reasoning_model: z.string().nullable().optional(),
  available_models: z.array(z.string()).optional(),
  offline_features_ready: z.boolean().optional(),
  ai_features_ready: z.boolean(),
  updated_at: IsoTimestampSchema.nullable().optional(),
});
export type AISettingsStatus = z.infer<typeof AISettingsStatusSchema>;

export const AISettingsTestRequestSchema = z.strictObject({
  provider: AISettingsInputProviderSchema,
  api_keys: z.array(NonEmptyStrSchema).max(5).optional(),
  base_url: z.string().nullable().optional(),
  fast_model: z.string().nullable().optional(),
  reasoning_model: z.string().nullable().optional(),
});
export type AISettingsTestRequest = z.infer<typeof AISettingsTestRequestSchema>;

export const AISettingsTestResultSchema = z.strictObject({
  ok: z.boolean(),
  provider: AISettingsInputProviderSchema,
  http_status: z.number().int().min(0).max(599),
  headline: NonEmptyStrSchema,
  guidance: z.string().nullable().optional(),
  detected_models: z.array(z.string()).optional(),
  recommended_fast_model: z.string().nullable().optional(),
  recommended_reasoning_model: z.string().nullable().optional(),
  verified_key_count: z.number().int().min(0).optional(),
  per_key_results: z.array(AIKeyCheckResultSchema).optional(),
});
export type AISettingsTestResult = z.infer<typeof AISettingsTestResultSchema>;

export const AISettingsSaveRequestSchema = z.strictObject({
  provider: AISettingsInputProviderSchema,
  api_keys: z.array(NonEmptyStrSchema).max(5).optional(),
  base_url: z.string().nullable().optional(),
  fast_model: z.string().nullable().optional(),
  reasoning_model: z.string().nullable().optional(),
  keep_existing_keys: z.boolean().optional(),
});
export type AISettingsSaveRequest = z.infer<typeof AISettingsSaveRequestSchema>;

export const CONTRACT_SCHEMAS = {
  LineageMeta: LineageMetaSchema,
  DatasetProfile: DatasetProfileSchema,
  DataHealthReport: DataHealthReportSchema,
  CleaningRecipe: CleaningRecipeSchema,
  QueryRequest: QueryRequestSchema,
  VerifiedQueryResult: VerifiedQueryResultSchema,
  KPISpec: KPISpecSchema,
  ChartSpec: ChartSpecSchema,
  DashboardSpec: DashboardSpecSchema,
  ForecastResult: ForecastResultSchema,
  AnomalyPoint: AnomalyPointSchema,
  ChatTurn: ChatTurnSchema,
  SimulationRequest: SimulationRequestSchema,
  SimulationResult: SimulationResultSchema,
  AISettingsStatus: AISettingsStatusSchema,
  AISettingsTestRequest: AISettingsTestRequestSchema,
  AISettingsTestResult: AISettingsTestResultSchema,
  AISettingsSaveRequest: AISettingsSaveRequestSchema,
} as const;

export type ContractName = keyof typeof CONTRACT_SCHEMAS;

export const HealthResponseSchema = z.strictObject({
  status: z.enum(["ok", "degraded"]),
  service: NonEmptyStrSchema,
  version: NonEmptyStrSchema,
  environment: z.enum(["development", "test", "production"]),
  llm_provider: z.enum(["gemini", "openai_compat", "disabled"]),
  workspace_root_writable: z.boolean(),
  timestamp: IsoTimestampSchema,
});
export type HealthResponse = z.infer<typeof HealthResponseSchema>;
