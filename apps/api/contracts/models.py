"""Single-source-of-truth Pydantic v2 contracts for APEX BI.

Every model uses ``extra="forbid"`` and strict scalar validation so Draft 2020-12
JSON Schemas and Zod v4 mirrors reject identical malformed payloads.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

JsonScalar = str | int | float | bool | None

IsoTimestamp = Annotated[
    str,
    Field(
        pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$",
        description="ISO-8601 timestamp with timezone offset or Z suffix.",
    ),
]

Sha256Hex = Annotated[
    str,
    Field(
        pattern=r"^[a-f0-9]{64}$",
        description="Lowercase SHA-256 hex digest.",
    ),
]

NonEmptyStr = Annotated[str, Field(min_length=1)]
UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]
ScorePercent = Annotated[float, Field(ge=0.0, le=100.0)]

EngineType = Literal[
    "duckdb",
    "polars",
    "python_sandbox",
    "statsmodels",
    "sklearn",
    "composite",
]
CodeLanguage = Literal["sql", "python"]
SourceFormat = Literal["csv", "tsv", "xlsx", "json", "ndjson", "parquet", "sqlite"]
SemanticType = Literal[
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
]
TimeGranularity = Literal["second", "minute", "hour", "day", "week", "month", "quarter", "year"]
PIIType = Literal["email", "phone", "credit_card", "ssn", "ip_address"]
SeverityLevel = Literal["low", "medium", "high", "critical"]
HealthDimensionName = Literal["completeness", "consistency", "uniqueness", "validity", "timeliness"]
HealthFindingSeverity = Literal["info", "warning", "critical"]
HealthGrade = Literal["A", "B", "C", "D", "F"]
CleaningOperation = Literal[
    "drop_duplicates",
    "trim_whitespace",
    "parse_currency",
    "normalize_dates",
    "coerce_type",
    "impute_nulls",
    "standardize_casing",
    "flag_outliers",
    "drop_outliers",
]
TargetView = Literal["dataset_cleaned", "dataset_raw"]
FilterOperator = Literal[
    "eq", "neq", "in", "not_in", "gt", "gte", "lt", "lte", "between", "contains"
]
ValueFormat = Literal["number", "compact_number", "currency", "percentage", "duration", "ratio"]
DeltaDirection = Literal["up", "down", "flat"]
WidgetStatus = Literal["planned", "verified", "error"]
ChartType = Literal[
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
]
SeriesChartType = Literal["line", "area", "bar", "scatter"]
AxisType = Literal["category", "time", "value"]
BusinessDomain = Literal[
    "sales", "ecommerce", "finance", "saas", "hr", "marketing", "operations", "generic"
]
ForecastModel = Literal["holt_winters", "sarimax", "linear_seasonal", "naive_drift"]
AnomalyDetector = Literal["modified_zscore", "isolation_forest"]
AnomalyDirection = Literal["spike", "drop", "multivariate_outlier"]
ChatRole = Literal["user", "assistant"]
FactCheckStatus = Literal["passed", "corrected", "not_applicable", "failed"]
SimulationMode = Literal["exact_algebraic", "empirical_elasticity"]
SimulationDriverRole = Literal[
    "multiplicative", "discount", "additive_cost", "additive_revenue", "empirical"
]
SimulationGranularity = Literal["day", "week", "month", "quarter"]


class ContractModel(BaseModel):
    """Base contract model enforcing closed schemas across Python and TypeScript."""

    model_config = ConfigDict(extra="forbid", strict=True)


class LineageMeta(ContractModel):
    """Mandatory deterministic execution lineage attached to every analytical output."""

    query_id: NonEmptyStr
    engine: EngineType
    code: NonEmptyStr
    code_language: CodeLanguage
    rows_scanned: Annotated[int, Field(ge=0)]
    rows_returned: Annotated[int, Field(ge=0)]
    nulls_excluded: Annotated[int, Field(ge=0)]
    execution_ms: Annotated[float, Field(ge=0.0)]
    dataset_version_hash: Sha256Hex
    cache_hit: bool
    executed_at: IsoTimestamp


class ValueFrequency(ContractModel):
    """Top-K categorical frequency entry."""

    value: str | None
    count: Annotated[int, Field(ge=0)]
    ratio: UnitInterval


class NumericStats(ContractModel):
    """Deterministic distribution summary for numeric columns."""

    min: float
    max: float
    mean: float
    median: float
    std: Annotated[float, Field(ge=0.0)]
    p5: float
    p25: float
    p75: float
    p95: float
    skewness: float | None = None
    outlier_count: Annotated[int, Field(ge=0)]


class ColumnProfile(ContractModel):
    """Statistical and semantic profile for a single dataset column."""

    name: NonEmptyStr
    physical_dtype: NonEmptyStr
    semantic_type: SemanticType
    null_count: Annotated[int, Field(ge=0)]
    null_rate: UnitInterval
    distinct_count: Annotated[int, Field(ge=0)]
    cardinality_ratio: UnitInterval
    sample_values: Annotated[list[JsonScalar], Field(max_length=5)]
    numeric_stats: NumericStats | None = None
    top_values: list[ValueFrequency] = Field(default_factory=list)
    min_date: str | None = None
    max_date: str | None = None
    detected_formats: list[str] = Field(default_factory=list)


class PIIWarning(ContractModel):
    """Redacted PII detection warning for governance review."""

    column_name: NonEmptyStr
    pii_type: PIIType
    match_count: Annotated[int, Field(ge=1)]
    sample_redacted: NonEmptyStr
    severity: SeverityLevel


class DatasetProfile(ContractModel):
    """Full structural and statistical profile of an ingested dataset."""

    workspace_id: NonEmptyStr
    dataset_name: NonEmptyStr
    source_format: SourceFormat
    dataset_version_hash: Sha256Hex
    sheet_name: str | None = None
    row_count: Annotated[int, Field(ge=0)]
    column_count: Annotated[int, Field(ge=0)]
    file_size_bytes: Annotated[int, Field(ge=0)]
    duplicate_row_count: Annotated[int, Field(ge=0)]
    duplicate_row_rate: UnitInterval
    encoding: NonEmptyStr
    has_time_dimension: bool
    primary_time_column: str | None = None
    time_granularity: TimeGranularity | None = None
    time_gap_count: Annotated[int, Field(ge=0)]
    columns: list[ColumnProfile]
    pii_warnings: list[PIIWarning] = Field(default_factory=list)
    profiled_at: IsoTimestamp
    profile_duration_ms: Annotated[float, Field(ge=0.0)]


class HealthDimension(ContractModel):
    """Weighted sub-score contributing to the 0-100 Data Health Score."""

    name: HealthDimensionName
    score: ScorePercent
    weight: UnitInterval
    summary: NonEmptyStr
    affected_columns: list[str] = Field(default_factory=list)


class HealthFinding(ContractModel):
    """Diagnostic issue surfaced during data health evaluation."""

    finding_id: NonEmptyStr
    dimension: HealthDimensionName
    severity: HealthFindingSeverity
    column_name: str | None = None
    message: NonEmptyStr
    affected_count: Annotated[int, Field(ge=0)]
    recommended_action: NonEmptyStr


class DataHealthReport(ContractModel):
    """Transparent, weighted 0-100 Data Health Score report."""

    workspace_id: NonEmptyStr
    dataset_version_hash: Sha256Hex
    overall_score: ScorePercent
    grade: HealthGrade
    dimensions: Annotated[list[HealthDimension], Field(min_length=5, max_length=5)]
    findings: list[HealthFinding] = Field(default_factory=list)
    evaluated_at: IsoTimestamp


class CleaningStep(ContractModel):
    """Single toggleable, reversible step inside a CleaningRecipe."""

    step_id: NonEmptyStr
    operation: CleaningOperation
    column_name: str | None = None
    enabled: bool
    reversible: bool
    rationale: NonEmptyStr
    params: dict[str, JsonScalar] = Field(default_factory=dict)
    estimated_affected_rows: Annotated[int, Field(ge=0)]


class CleaningDiffSummary(ContractModel):
    """Before vs. after quantitative diff produced after cleaning materialization."""

    rows_before: Annotated[int, Field(ge=0)]
    rows_after: Annotated[int, Field(ge=0)]
    nulls_before: Annotated[int, Field(ge=0)]
    nulls_after: Annotated[int, Field(ge=0)]
    duplicates_removed: Annotated[int, Field(ge=0)]
    outliers_flagged: Annotated[int, Field(ge=0)]
    columns_modified: list[str]
    health_score_before: ScorePercent
    health_score_after: ScorePercent
    materialization_ms: Annotated[float, Field(ge=0.0)]


class CleaningRecipe(ContractModel):
    """Non-destructive transformation plan applied to raw.parquet -> cleaned.parquet."""

    recipe_id: NonEmptyStr
    workspace_id: NonEmptyStr
    source_version_hash: Sha256Hex
    target_version_hash: Sha256Hex | None = None
    steps: list[CleaningStep]
    diff_summary: CleaningDiffSummary | None = None
    updated_at: IsoTimestamp


class GlobalFilter(ContractModel):
    """Parameterized cross-filter pill propagated across dashboard queries."""

    column: NonEmptyStr
    operator: FilterOperator
    values: Annotated[list[JsonScalar], Field(min_length=1)]


class QueryRequest(ContractModel):
    """Validated analytical SQL query request sent to the DuckDB sandbox."""

    workspace_id: NonEmptyStr
    target_view: TargetView = "dataset_cleaned"
    sql: Annotated[str, Field(min_length=1, max_length=20000)]
    params: list[JsonScalar] = Field(default_factory=list)
    limit: Annotated[int, Field(ge=1, le=10000)] = 1000
    timeout_ms: Annotated[int, Field(ge=100, le=60000)] = 15000
    use_cache: bool = True
    active_filters: list[GlobalFilter] = Field(default_factory=list)


class QueryColumn(ContractModel):
    """Output column metadata returned by a verified query."""

    name: NonEmptyStr
    dtype: NonEmptyStr


class VerifiedQueryResult(ContractModel):
    """Deterministic query output paired with complete provenance lineage."""

    columns: list[QueryColumn]
    rows: list[dict[str, JsonScalar]]
    row_count: Annotated[int, Field(ge=0)]
    truncated: bool
    summary_stats: dict[str, JsonScalar] = Field(default_factory=dict)
    lineage: LineageMeta


class KPISpec(ContractModel):
    """Executive KPI card specification and verified value payload."""

    kpi_id: NonEmptyStr
    title: NonEmptyStr
    metric_column: str | None = None
    value_format: ValueFormat
    currency_code: str | None = None
    sql: NonEmptyStr
    value: float | str | None = None
    previous_value: float | None = None
    delta_abs: float | None = None
    delta_pct: float | None = None
    delta_direction: DeltaDirection | None = None
    positive_is_good: bool = True
    sparkline: list[float] = Field(default_factory=list)
    status: WidgetStatus
    error_message: str | None = None
    lineage: LineageMeta | None = None

    @model_validator(mode="after")
    def require_lineage_when_verified(self) -> KPISpec:
        if self.status == "verified" and self.lineage is None:
            raise ValueError("Verified KPISpec must include lineage metadata.")
        return self


class AxisEncoding(ContractModel):
    """Chart axis mapping derived strictly from dataset column names."""

    field: NonEmptyStr
    label: NonEmptyStr
    type: AxisType


class SeriesEncoding(ContractModel):
    """Chart series binding and colorblind-safe semantic palette slot."""

    field: NonEmptyStr
    label: NonEmptyStr
    axis_index: Annotated[int, Field(ge=0, le=1)] = 0
    chart_type: SeriesChartType | None = None
    value_format: ValueFormat = "number"
    color_slot: Annotated[int, Field(ge=1, le=8)] = 1


class ChartLayout(ContractModel):
    """Responsive 12-column grid placement for a dashboard widget."""

    col_span: Annotated[int, Field(ge=1, le=12)]
    row_span: Annotated[int, Field(ge=1, le=6)]
    order: Annotated[int, Field(ge=0)]


class ChartSpec(ContractModel):
    """Schema-driven ECharts widget definition and verified query payload."""

    chart_id: NonEmptyStr
    title: NonEmptyStr
    subtitle: str | None = None
    chart_type: ChartType
    sql: NonEmptyStr
    x_axis: AxisEncoding
    y_axes: Annotated[list[AxisEncoding], Field(min_length=1)]
    series: Annotated[list[SeriesEncoding], Field(min_length=1)]
    drill_hierarchy: list[str] = Field(default_factory=list)
    cross_filter_column: str | None = None
    layout: ChartLayout
    data: list[dict[str, JsonScalar]] = Field(default_factory=list)
    status: WidgetStatus
    error_message: str | None = None
    lineage: LineageMeta | None = None

    @model_validator(mode="after")
    def require_lineage_when_verified(self) -> ChartSpec:
        if self.status == "verified" and self.lineage is None:
            raise ValueError("Verified ChartSpec must include lineage metadata.")
        return self


class DashboardSpec(ContractModel):
    """Complete autonomous dashboard blueprint bound to a dataset snapshot."""

    dashboard_id: NonEmptyStr
    workspace_id: NonEmptyStr
    dataset_version_hash: Sha256Hex
    title: NonEmptyStr
    domain: BusinessDomain
    executive_summary: NonEmptyStr
    kpis: list[KPISpec]
    charts: list[ChartSpec]
    active_filters: list[GlobalFilter] = Field(default_factory=list)
    generated_at: IsoTimestamp
    fact_checked: bool


class ForecastBacktest(ContractModel):
    """Holdout accuracy metrics describing forecast reliability."""

    holdout_periods: Annotated[int, Field(ge=1)]
    mape: Annotated[float, Field(ge=0.0)]
    rmse: Annotated[float, Field(ge=0.0)]
    mae: Annotated[float, Field(ge=0.0)]


class TimeSeriesPoint(ContractModel):
    """Observed historical time-series data point."""

    timestamp: NonEmptyStr
    value: float


class ForecastPoint(ContractModel):
    """Predicted time-series point with strictly ordered confidence bounds."""

    timestamp: NonEmptyStr
    point: float
    lower_80: float
    upper_80: float
    lower_95: float
    upper_95: float

    @model_validator(mode="after")
    def verify_confidence_band_order(self) -> ForecastPoint:
        if not (self.lower_95 <= self.lower_80 <= self.point <= self.upper_80 <= self.upper_95):
            raise ValueError(
                "Forecast confidence intervals must satisfy "
                "lower_95 <= lower_80 <= point <= upper_80 <= upper_95."
            )
        return self


class ForecastResult(ContractModel):
    """Deterministic statistical time-series forecast result."""

    forecast_id: NonEmptyStr
    workspace_id: NonEmptyStr
    metric_column: NonEmptyStr
    time_column: NonEmptyStr
    horizon_periods: Annotated[int, Field(ge=1)]
    model_used: ForecastModel
    backtest: ForecastBacktest
    historical: list[TimeSeriesPoint]
    forecast: Annotated[list[ForecastPoint], Field(min_length=1)]
    lineage: LineageMeta


class AnomalyPoint(ContractModel):
    """Deterministic univariate or multivariate anomaly record."""

    anomaly_id: NonEmptyStr
    workspace_id: NonEmptyStr
    metric_column: NonEmptyStr
    dimension_label: str | None = None
    timestamp: str | None = None
    row_index: Annotated[int, Field(ge=0)] | None = None
    observed_value: float
    expected_value: float
    deviation_score: Annotated[float, Field(ge=0.0)]
    detector: AnomalyDetector
    direction: AnomalyDirection
    severity: SeverityLevel
    root_cause_summary: str | None = None
    lineage: LineageMeta


class DriverContribution(ContractModel):
    """Variance/root-cause driver contribution for waterfall decompositions."""

    dimension: NonEmptyStr
    segment: NonEmptyStr
    baseline_value: float
    current_value: float
    delta_abs: float
    contribution_pct: float


class ChatTurn(ContractModel):
    """Single message inside the fact-checked conversational AI analyst."""

    turn_id: NonEmptyStr
    session_id: NonEmptyStr
    workspace_id: NonEmptyStr
    role: ChatRole
    message: NonEmptyStr
    active_filters: list[GlobalFilter] = Field(default_factory=list)
    cited_result_keys: list[str] = Field(default_factory=list)
    fact_check_status: FactCheckStatus
    inline_charts: list[ChartSpec] = Field(default_factory=list)
    root_cause_drivers: list[DriverContribution] = Field(default_factory=list)
    lineage: list[LineageMeta] = Field(default_factory=list)
    created_at: IsoTimestamp


class SimulationDriverInput(ContractModel):
    """Single user-adjusted driver percentage slider input (-50% to +100%)."""

    column: NonEmptyStr
    delta_pct: Annotated[float, Field(ge=-50.0, le=100.0)]


class SimulationRequest(ContractModel):
    """Strict request payload for real-time What-If scenario simulation."""

    workspace_id: NonEmptyStr
    target_metric: str | None = None
    time_column: str | None = None
    granularity: SimulationGranularity = "month"
    drivers: list[SimulationDriverInput] = Field(default_factory=list)
    active_filters: list[GlobalFilter] = Field(default_factory=list)


class SimulationDriverInfo(ContractModel):
    """Auto-detected numeric driver metadata and mathematical role."""

    column: NonEmptyStr
    label: NonEmptyStr
    baseline_mean: float
    elasticity: float
    role: SimulationDriverRole
    current_delta_pct: Annotated[float, Field(ge=-50.0, le=100.0)]


class SimulationKpiDelta(ContractModel):
    """Baseline vs. simulated KPI comparison with exact deltas."""

    metric: NonEmptyStr
    label: NonEmptyStr
    baseline: float
    simulated: float
    delta_abs: float
    delta_pct: float | None = None


class SimulationSeriesPoint(ContractModel):
    """Aligned baseline vs. simulated time-series curve point."""

    timestamp: NonEmptyStr
    baseline: float
    simulated: float


class SimulationResult(ContractModel):
    """Deterministic What-If scenario result with explicit mathematical basis."""

    simulation_id: NonEmptyStr
    workspace_id: NonEmptyStr
    target_metric: NonEmptyStr
    simulation_mode: SimulationMode
    formula_description: NonEmptyStr
    drivers: list[SimulationDriverInfo]
    kpis: list[SimulationKpiDelta]
    series: list[SimulationSeriesPoint]
    row_count: Annotated[int, Field(ge=0)]
    execution_ms: Annotated[float, Field(ge=0.0)]
    lineage: LineageMeta


AISettingsStatusValue = Literal["connected", "offline_mode", "env_configured"]
AISettingsSource = Literal["frontend", "env", "none"]
AISettingsProvider = Literal["gemini", "openai_compat", "none"]
AISettingsInputProvider = Literal["gemini", "openai_compat"]
AIKeyCheckStatus = Literal["valid", "invalid", "rate_limited", "error"]


class AIKeyCheckResult(ContractModel):
    """Per-key masked connectivity test result (never contains plaintext secrets)."""

    masked_preview: NonEmptyStr
    status: AIKeyCheckStatus
    http_status: Annotated[int, Field(ge=0, le=599)] | None = None
    reason: NonEmptyStr


class AISettingsStatus(ContractModel):
    """Public masked runtime AI configuration status (zero plaintext secret egress)."""

    status: AISettingsStatusValue
    source: AISettingsSource
    provider: AISettingsProvider
    masked_keys: list[str] = Field(default_factory=list)
    key_count: Annotated[int, Field(ge=0)] = 0
    base_url: str | None = None
    fast_model: str | None = None
    reasoning_model: str | None = None
    available_models: list[str] = Field(default_factory=list)
    offline_features_ready: bool = True
    ai_features_ready: bool
    updated_at: IsoTimestamp | None = None


class AISettingsTestRequest(ContractModel):
    """Request payload to probe Gemini or OpenAI-compatible credentials before saving."""

    provider: AISettingsInputProvider
    api_keys: Annotated[list[NonEmptyStr], Field(max_length=5)] = Field(default_factory=list)
    base_url: str | None = None
    fast_model: str | None = None
    reasoning_model: str | None = None


class AISettingsTestResult(ContractModel):
    """Plain-English connectivity probe outcome with recommended models."""

    ok: bool
    provider: AISettingsInputProvider
    http_status: Annotated[int, Field(ge=0, le=599)]
    headline: NonEmptyStr
    guidance: str | None = None
    detected_models: list[str] = Field(default_factory=list)
    recommended_fast_model: str | None = None
    recommended_reasoning_model: str | None = None
    verified_key_count: Annotated[int, Field(ge=0)] = 0
    per_key_results: list[AIKeyCheckResult] = Field(default_factory=list)


class AISettingsSaveRequest(ContractModel):
    """Validated payload to atomically persist and hot-reload runtime AI settings."""

    provider: AISettingsInputProvider
    api_keys: Annotated[list[NonEmptyStr], Field(max_length=5)] = Field(default_factory=list)
    base_url: str | None = None
    fast_model: str | None = None
    reasoning_model: str | None = None
    keep_existing_keys: bool = False


CONTRACT_REGISTRY: dict[str, type[ContractModel]] = {
    "LineageMeta": LineageMeta,
    "DatasetProfile": DatasetProfile,
    "DataHealthReport": DataHealthReport,
    "CleaningRecipe": CleaningRecipe,
    "QueryRequest": QueryRequest,
    "VerifiedQueryResult": VerifiedQueryResult,
    "KPISpec": KPISpec,
    "ChartSpec": ChartSpec,
    "DashboardSpec": DashboardSpec,
    "ForecastResult": ForecastResult,
    "AnomalyPoint": AnomalyPoint,
    "ChatTurn": ChatTurn,
    "SimulationRequest": SimulationRequest,
    "SimulationResult": SimulationResult,
    "AISettingsStatus": AISettingsStatus,
    "AISettingsTestRequest": AISettingsTestRequest,
    "AISettingsTestResult": AISettingsTestResult,
    "AISettingsSaveRequest": AISettingsSaveRequest,
}
