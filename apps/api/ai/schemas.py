"""Structured planning, narrative, and fact-checking schemas for Phase 3 orchestration."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from contracts.models import (
    AxisEncoding,
    BusinessDomain,
    ChartLayout,
    ChartSpec,
    ChartType,
    DashboardSpec,
    SeriesEncoding,
    ValueFormat,
)


class LLMPlanModel(BaseModel):
    """Base model for LLM drafts (tolerates benign extra annotations from local routers)."""

    model_config = ConfigDict(extra="ignore")


class DomainStrategy(LLMPlanModel):
    """Stage 1 output from the Domain & Schema Strategist (FAST tier)."""

    domain: BusinessDomain
    dashboard_title: Annotated[str, Field(min_length=3, max_length=120)]
    primary_metrics: Annotated[list[str], Field(min_length=1, max_length=8)]
    primary_time_column: str | None = None
    recommended_dimensions: list[str] = Field(default_factory=list)
    rationale: str = ""


class KPIBlueprint(LLMPlanModel):
    """Planned executive KPI query generated in Stage 2 (before verified execution)."""

    kpi_id: Annotated[str, Field(min_length=1, max_length=64)]
    title: Annotated[str, Field(min_length=1, max_length=80)]
    metric_column: str | None = None
    value_format: ValueFormat = "number"
    currency_code: str | None = None
    sql: Annotated[str, Field(min_length=1, max_length=10000)]
    delta_sql: str | None = None
    positive_is_good: bool = True


class ChartBlueprint(LLMPlanModel):
    """Planned ECharts visualization query generated in Stage 2 (before verified execution)."""

    chart_id: Annotated[str, Field(min_length=1, max_length=64)]
    title: Annotated[str, Field(min_length=1, max_length=100)]
    subtitle: str | None = None
    chart_type: ChartType
    sql: Annotated[str, Field(min_length=1, max_length=15000)]
    x_axis: AxisEncoding
    y_axes: Annotated[list[AxisEncoding], Field(min_length=1)]
    series: Annotated[list[SeriesEncoding], Field(min_length=1)]
    drill_hierarchy: list[str] = Field(default_factory=list)
    cross_filter_column: str | None = None
    layout: ChartLayout

    @model_validator(mode="before")
    @classmethod
    def _clamp_presentation_bounds(cls, data: object) -> object:
        """Clamp purely visual layout/color indices emitted by LLMs (never modifies math/SQL)."""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        raw_series = out.get("series")
        if isinstance(raw_series, list):
            normalized_series: list[object] = []
            for idx, item in enumerate(raw_series):
                if isinstance(item, dict):
                    s = dict(item)
                    if isinstance(s.get("color_slot"), int) and not isinstance(
                        s.get("color_slot"), bool
                    ):
                        raw_slot = s["color_slot"]
                        s["color_slot"] = ((raw_slot) % 8) + 1 if raw_slot < 1 else min(8, raw_slot)
                    elif s.get("color_slot") is None:
                        s["color_slot"] = (idx % 8) + 1
                    if isinstance(s.get("axis_index"), int) and not isinstance(
                        s.get("axis_index"), bool
                    ):
                        s["axis_index"] = 0 if s["axis_index"] <= 0 else 1
                    normalized_series.append(s)
                else:
                    normalized_series.append(item)
            out["series"] = normalized_series
        raw_layout = out.get("layout")
        if isinstance(raw_layout, dict):
            lay = dict(raw_layout)
            if isinstance(lay.get("col_span"), int) and not isinstance(lay.get("col_span"), bool):
                lay["col_span"] = max(1, min(12, lay["col_span"]))
            if isinstance(lay.get("row_span"), int) and not isinstance(lay.get("row_span"), bool):
                lay["row_span"] = max(1, min(6, lay["row_span"]))
            if isinstance(lay.get("order"), int) and not isinstance(lay.get("order"), bool):
                lay["order"] = max(0, lay["order"])
            out["layout"] = lay
        return out


class DashboardBlueprint(LLMPlanModel):
    """Stage 2 output from the Dashboard Blueprint Architect (REASONING tier)."""

    title: Annotated[str, Field(min_length=3, max_length=120)]
    domain: BusinessDomain
    kpis: Annotated[list[KPIBlueprint], Field(min_length=1, max_length=8)]
    charts: Annotated[list[ChartBlueprint], Field(min_length=1, max_length=10)]


class SelfHealedSQL(LLMPlanModel):
    """Corrected DuckDB SQL produced during Stage 3 self-healing retries."""

    sql: Annotated[str, Field(min_length=1, max_length=15000)]
    fix_summary: str = ""


class NarrativeDraft(LLMPlanModel):
    """Stage 4 output from the Executive Narrator citing exact executed JSON keys."""

    executive_summary: Annotated[str, Field(min_length=10, max_length=2500)]
    key_takeaways: list[str] = Field(default_factory=list)
    cited_keys: list[str] = Field(default_factory=list)


class FactCheckClaim(BaseModel):
    """Individual numeric claim checked against the deterministic JSON result pool."""

    model_config = ConfigDict(extra="forbid")

    raw_text: str
    parsed_value: float
    unit_kind: Literal["currency", "percent", "compact", "number"]
    verified: bool
    matched_key: str | None = None
    matched_value: float | None = None


class FactCheckReport(BaseModel):
    """Full deterministic numeric fact-check audit persisted alongside DashboardSpec."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["passed", "corrected", "flagged"]
    correction_attempts: int = 0
    total_claims_checked: int
    verified_claims: list[FactCheckClaim] = Field(default_factory=list)
    unverified_claims: list[FactCheckClaim] = Field(default_factory=list)
    cited_keys_valid: list[str] = Field(default_factory=list)
    cited_keys_missing: list[str] = Field(default_factory=list)
    repaired_claims_count: int = 0
    fallback_used: bool = False
    verified: bool = True


class DashboardEnvelope(BaseModel):
    """Response payload for GET /api/v1/workspaces/{id}/dashboard."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    dashboard: DashboardSpec
    current_dataset_version_hash: str
    is_stale: bool
    fact_check: FactCheckReport | None = None
    pinned_charts: list[ChartSpec] = Field(default_factory=list)
    updated_at: str
