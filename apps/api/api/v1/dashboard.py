"""Phase 3 Dashboard API: SSE autonomous generation & persisted DashboardSpec loader."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ai.orchestrator import generate_dashboard_stream
from ai.provider import LLMProvider, get_llm_provider
from ai.schemas import DashboardEnvelope, FactCheckReport
from contracts.models import ChartSpec, DashboardSpec, GlobalFilter, KPISpec
from core.config import Settings
from core.public_mode import resolve_byok_gemini_provider, resolve_workspace_root
from engine.cross_filter import TimeGranularityDrill, recompute_dashboard_with_filters
from engine.errors import WorkspaceNotFoundError
from engine.storage import (
    WorkspacePaths,
    load_dashboard_spec,
    load_pinned_widgets,
    load_workspace_meta,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["dashboard"])
_SSE_KEEPALIVE_SEC = 10.0
_ACTIVE_BUILDS: set[str] = set()
_ACTIVE_BUILDS_LOCK = asyncio.Lock()


class DashboardFilterRequest(BaseModel):
    """Strict request for parallel parameterized cross-filtering & drill-downs."""

    model_config = ConfigDict(extra="forbid", strict=True)

    active_filters: list[GlobalFilter] = Field(default_factory=list)
    time_granularity: TimeGranularityDrill | None = None


class DashboardFilterResponse(BaseModel):
    """Filtered KPI, chart, and pinned widget payloads with fresh LineageMeta."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workspace_id: str
    kpis: list[KPISpec]
    charts: list[ChartSpec]
    pinned_charts: list[ChartSpec]
    matched_rows: int
    total_rows: int
    execution_ms: float
    active_filters: list[GlobalFilter]
    time_granularity: TimeGranularityDrill | None = None


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _resolve_provider(request: Request) -> LLMProvider:
    override: LLMProvider | None = getattr(request.app.state, "llm_provider_override", None)
    if override is not None:
        return override
    cfg = _get_settings(request)
    byok = resolve_byok_gemini_provider(request, cfg)
    if byok is not None:
        return byok
    return get_llm_provider(cfg)


def _encode_sse_frame(event: str, data: dict[str, object]) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


@router.post("/{workspace_id}/dashboard/generate", response_model=None)
async def generate_dashboard_sse(
    request: Request,
    workspace_id: str,
) -> StreamingResponse | JSONResponse:
    """Run the 5-stage autonomous pipeline with keepalives & duplicate-build guard."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)
    # Fail closed immediately (404 / 503) before starting SSE stream if workspace or LLM missing.
    await asyncio.to_thread(paths.require_exists)
    provider = _resolve_provider(request)

    async with _ACTIVE_BUILDS_LOCK:
        if paths.workspace_id in _ACTIVE_BUILDS:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "build_already_running",
                        "message": "A dashboard build is already running for this workspace.",
                    }
                },
            )
        _ACTIVE_BUILDS.add(paths.workspace_id)

    async def _event_generator() -> AsyncIterator[str]:
        stream_iter = generate_dashboard_stream(
            paths=paths,
            provider=provider,
            sql_timeout_ms=cfg.apex_sql_timeout_ms,
            max_rows_cap=cfg.apex_sql_max_rows,
            memory_limit_mb=cfg.apex_python_max_memory_mb,
            max_sql_concurrency=cfg.dashboard_max_sql_concurrency,
        ).__aiter__()
        pending_task: asyncio.Task[dict[str, object]] | None = None
        try:
            while True:
                if await request.is_disconnected():
                    break
                if pending_task is None:
                    pending_task = asyncio.create_task(stream_iter.__anext__())
                done, _ = await asyncio.wait({pending_task}, timeout=_SSE_KEEPALIVE_SEC)
                if not done:
                    yield ": keepalive\n\n"
                    continue
                try:
                    evt = pending_task.result()
                except StopAsyncIteration:
                    break
                finally:
                    pending_task = None
                event_name = str(evt["event"])
                event_data = evt["data"]
                if isinstance(event_data, dict):
                    yield _encode_sse_frame(event_name, event_data)
        finally:
            if pending_task is not None and not pending_task.done():
                pending_task.cancel()
            async with _ACTIVE_BUILDS_LOCK:
                _ACTIVE_BUILDS.discard(paths.workspace_id)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{workspace_id}/dashboard", response_model=DashboardEnvelope)
async def get_workspace_dashboard(request: Request, workspace_id: str) -> DashboardEnvelope:
    """Return the persisted DashboardSpec with stale-version hash detection."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _load() -> DashboardEnvelope:
        meta = load_workspace_meta(paths)
        saved = load_dashboard_spec(paths)
        if saved is None:
            raise WorkspaceNotFoundError(
                f"No generated dashboard found for workspace '{workspace_id}'.",
                code="dashboard_not_found",
            )
        current_hash = str(meta.get("cleaned_version_hash") or meta["raw_version_hash"])
        saved_hash = str(saved["dataset_version_hash"])
        dashboard = DashboardSpec.model_validate_json(str(saved["dashboard_json"]))
        fact_check = (
            FactCheckReport.model_validate_json(str(saved["fact_check_json"]))
            if saved.get("fact_check_json")
            else None
        )
        pinned = [ChartSpec.model_validate_json(p) for p in load_pinned_widgets(paths)]
        return DashboardEnvelope(
            workspace_id=paths.workspace_id,
            dashboard=dashboard,
            current_dataset_version_hash=current_hash,
            is_stale=(saved_hash != current_hash),
            fact_check=fact_check,
            pinned_charts=pinned,
            updated_at=str(saved["updated_at"]),
        )

    return await asyncio.to_thread(_load)


@router.post("/{workspace_id}/dashboard/filter", response_model=DashboardFilterResponse)
async def filter_workspace_dashboard(
    request: Request,
    workspace_id: str,
    body: DashboardFilterRequest,
) -> DashboardFilterResponse:
    """Recompute KPIs, charts, and pinned widgets concurrently using parameterized filters."""
    cfg = _get_settings(request)
    paths = WorkspacePaths.for_workspace(resolve_workspace_root(request, cfg), workspace_id)

    def _load_state() -> tuple[DashboardSpec | None, list[ChartSpec]]:
        saved = load_dashboard_spec(paths)
        dashboard = (
            DashboardSpec.model_validate_json(str(saved["dashboard_json"])) if saved else None
        )
        pinned = [ChartSpec.model_validate_json(p) for p in load_pinned_widgets(paths)]
        return dashboard, pinned

    dashboard, pinned_charts = await asyncio.to_thread(_load_state)
    result = await recompute_dashboard_with_filters(
        paths=paths,
        dashboard=dashboard,
        pinned_charts=pinned_charts,
        active_filters=body.active_filters,
        time_granularity=body.time_granularity,
        max_rows_cap=cfg.apex_sql_max_rows,
        sql_timeout_ms=cfg.apex_sql_timeout_ms,
        memory_limit_mb=cfg.apex_python_max_memory_mb,
        max_concurrency=max(4, cfg.dashboard_max_sql_concurrency),
    )
    return DashboardFilterResponse(workspace_id=paths.workspace_id, **result)
