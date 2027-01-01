"""Phase 6 Predictive API: forecasting, anomaly detection, attribution, and What-If simulator."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from contracts.models import (
    AnomalyDetector,
    AnomalyPoint,
    ChartSpec,
    DriverContribution,
    ForecastResult,
    GlobalFilter,
    LineageMeta,
    SimulationRequest,
    SimulationResult,
)
from core.config import Settings
from core.public_mode import resolve_workspace_root
from engine.anomalies import (
    AnomalyGranularity,
    attribute_anomaly_root_cause,
    detect_anomalies,
)
from engine.forecasting import ForecastGranularity, run_time_series_forecast
from engine.simulator import run_what_if_simulation
from engine.storage import WorkspacePaths

router = APIRouter(prefix="/api/v1/workspaces", tags=["predictive"])


class ForecastRequest(BaseModel):
    """Strict POST body for deterministic time-series forecasting."""

    model_config = ConfigDict(extra="forbid", strict=True)

    metric_column: str = Field(min_length=1)
    time_column: str = Field(min_length=1)
    granularity: ForecastGranularity = "month"
    horizon_periods: int = Field(default=30, ge=1, le=365)
    active_filters: list[GlobalFilter] = Field(default_factory=list)


class AnomaliesRequest(BaseModel):
    """Strict POST body for deterministic univariate/multivariate anomaly detection."""

    model_config = ConfigDict(extra="forbid", strict=True)

    metric_column: str = Field(min_length=1)
    detector: AnomalyDetector = "modified_zscore"
    time_column: str | None = None
    granularity: AnomalyGranularity = "month"
    z_threshold: float = Field(default=3.5, ge=1.5, le=10.0)
    contamination: float = Field(default=0.02, gt=0.0, le=0.25)
    active_filters: list[GlobalFilter] = Field(default_factory=list)
    max_results: int = Field(default=50, ge=1, le=200)


class AnomaliesResponse(BaseModel):
    """Ranked anomaly detections paired with execution lineage."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    metric_column: str
    detector: AnomalyDetector
    granularity: AnomalyGranularity
    threshold: float
    anomalies: list[AnomalyPoint]
    lineage: LineageMeta


class AnomalyRootCauseRequest(BaseModel):
    """Request deterministic variance attribution for a clicked anomaly bucket."""

    model_config = ConfigDict(extra="forbid", strict=True)

    metric_column: str = Field(min_length=1)
    time_column: str = Field(min_length=1)
    granularity: AnomalyGranularity = "month"
    anomaly_timestamp: str = Field(min_length=4)
    active_filters: list[GlobalFilter] = Field(default_factory=list)
    top_k: int = Field(default=6, ge=1, le=20)


class AnomalyRootCauseResponse(BaseModel):
    """Additive period-over-period driver attribution for an anomaly bucket."""

    model_config = ConfigDict(extra="forbid", strict=True)

    metric_column: str
    dimension: str
    baseline_label: str
    current_label: str
    baseline_total: float
    current_total: float
    total_delta: float
    delta_pct: float | None = None
    drivers: list[DriverContribution]
    waterfall_chart: ChartSpec
    lineage: LineageMeta


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/{workspace_id}/forecast", response_model=ForecastResult)
async def forecast_metric(
    request: Request,
    workspace_id: str,
    body: ForecastRequest,
) -> ForecastResult:
    """Run deterministic forecasting with zero-leakage holdout backtesting."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    return await asyncio.to_thread(
        run_time_series_forecast,
        paths,
        metric_column=body.metric_column,
        time_column=body.time_column,
        granularity=body.granularity,
        horizon_periods=body.horizon_periods,
        active_filters=body.active_filters,
    )


@router.post("/{workspace_id}/anomalies", response_model=AnomaliesResponse)
async def find_anomalies(
    request: Request,
    workspace_id: str,
    body: AnomaliesRequest,
) -> AnomaliesResponse:
    """Detect univariate MAD z-score or multivariate Isolation Forest anomalies."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    anomalies, lineage = await asyncio.to_thread(
        detect_anomalies,
        paths,
        metric_column=body.metric_column,
        detector=body.detector,
        time_column=body.time_column,
        granularity=body.granularity,
        z_threshold=body.z_threshold,
        contamination=body.contamination,
        active_filters=body.active_filters,
        max_results=body.max_results,
    )
    return AnomaliesResponse(
        workspace_id=paths.workspace_id,
        metric_column=body.metric_column,
        detector=body.detector,
        granularity=body.granularity,
        threshold=body.z_threshold if body.detector == "modified_zscore" else body.contamination,
        anomalies=anomalies,
        lineage=lineage,
    )


@router.post("/{workspace_id}/anomalies/root-cause", response_model=AnomalyRootCauseResponse)
async def anomaly_root_cause(
    request: Request,
    workspace_id: str,
    body: AnomalyRootCauseRequest,
) -> AnomalyRootCauseResponse:
    """Decompose an anomalous time bucket against its immediately preceding period."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    rc = await asyncio.to_thread(
        attribute_anomaly_root_cause,
        paths,
        metric_column=body.metric_column,
        time_column=body.time_column,
        granularity=body.granularity,
        anomaly_timestamp=body.anomaly_timestamp,
        active_filters=body.active_filters,
        top_k=body.top_k,
    )
    return AnomalyRootCauseResponse(
        metric_column=rc.metric_column,
        dimension=rc.dimension,
        baseline_label=rc.baseline_label,
        current_label=rc.current_label,
        baseline_total=rc.baseline_total,
        current_total=rc.current_total,
        total_delta=rc.total_delta,
        delta_pct=rc.delta_pct,
        drivers=rc.drivers,
        waterfall_chart=rc.waterfall_chart,
        lineage=rc.lineage,
    )


@router.post("/{workspace_id}/simulate", response_model=SimulationResult)
async def simulate_scenario(
    request: Request,
    workspace_id: str,
    body: SimulationRequest,
) -> SimulationResult:
    """Run real-time What-If simulation using exact algebraic or empirical elasticity math."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    return await asyncio.to_thread(
        run_what_if_simulation,
        paths,
        target_metric=body.target_metric,
        time_column=body.time_column,
        granularity=body.granularity,
        driver_inputs=body.drivers,
        active_filters=body.active_filters,
    )
